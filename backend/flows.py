"""商流单机流程引擎。外部编排和内建执行器共享 advance，每次只推进一个业务节点。"""
from datetime import datetime, timedelta
from typing import Annotated, Literal
from threading import BoundedSemaphore
import json
import re
import time

from fastapi import APIRouter, BackgroundTasks, Body, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from . import analysis, db
from .flows_spec import SPEC, file_path
from .sheets import xlsx

router = APIRouter(prefix="/api", tags=["流程与分析"])
COLUMNS = "id,kind,source,status,started_at,ms,error,stage,retry_of"
ACTIVE, OK, FAILED = "运行中", "成功", "失败"
SLOTS = BoundedSemaphore(2)
RequestKey = Annotated[str | None, Header(alias="Idempotency-Key")]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def init(c):
    c.executescript("""
        CREATE TABLE IF NOT EXISTS flow_runs(
            id INTEGER PRIMARY KEY,kind TEXT,source TEXT,status TEXT,started_at TEXT,
            ms INTEGER DEFAULT 0,error TEXT DEFAULT '',stage INTEGER DEFAULT 0,
            retry_of INTEGER,payload TEXT,state TEXT,output TEXT DEFAULT '{}',updated_at TEXT
        );
        CREATE INDEX IF NOT EXISTS ix_runs_kind ON flow_runs(kind,status,id);
        CREATE TABLE IF NOT EXISTS flow_nodes(
            run_id INTEGER REFERENCES flow_runs(id) ON DELETE CASCADE,
            stage INTEGER,name TEXT,status TEXT,started_at TEXT,ms INTEGER DEFAULT 0,
            input TEXT,output TEXT DEFAULT '{}',error TEXT DEFAULT '',PRIMARY KEY(run_id,stage)
        );
        CREATE TABLE IF NOT EXISTS flow_alerts(
            run_id INTEGER REFERENCES flow_runs(id) ON DELETE CASCADE,
            label TEXT,message TEXT
        );
        CREATE TABLE IF NOT EXISTS flow_artifacts(
            run_id INTEGER PRIMARY KEY REFERENCES flow_runs(id) ON DELETE CASCADE,
            snapshot TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reports(
            id INTEGER PRIMARY KEY, title TEXT,start TEXT,end TEXT,created_at TEXT,
            markdown TEXT,metrics TEXT,run_id INTEGER UNIQUE REFERENCES flow_runs(id)
        );
    """)
    if "request_key" not in {r[1] for r in c.execute("PRAGMA table_info(flow_runs)")}:
        c.execute("ALTER TABLE flow_runs ADD COLUMN request_key TEXT")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS ix_run_request_key ON flow_runs(request_key)
                 WHERE request_key IS NOT NULL""")


def stamp():
    return datetime.now().isoformat(" ", timespec="seconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def preview(value, depth=0):
    if isinstance(value, dict):
        if depth > 3:
            return f"{len(value)} 项"
        return {str(k): (v if k in ("content_ids", "errors") and depth == 0 else preview(v, depth+1))
                for k, v in list(value.items())[:60 if depth == 0 else 12]
                if k != "_flow_id" and not re.search(r"(secret|password|authorization|api.?key|bearer|system_prompt)", str(k), re.I)}
    if isinstance(value, (list, tuple)):
        if depth > 2:
            return f"{len(value)} 条"
        return [preview(v, depth+1) for v in value[:2]] + ([f"共 {len(value)} 条"] if len(value) > 2 else [])
    if isinstance(value, str):
        return value[:160] + ("…" if len(value) > 160 else "")
    return value


def error_text(e):
    if isinstance(e, HTTPException):
        value = str(e.detail)
    elif isinstance(e, (str, ValueError)):
        value = str(e)
    else:
        value = f"{type(e).__name__}，请检查该节点的输入和本地服务状态"
    return re.sub(r"(?i)(?:sk-[\w-]+|Bearer\s+\S+|(?:token|key|password)\s*[:=]\s*\S+)", "[已隐藏]", value)[:280]


def recover(stale_only=False):
    """单进程重启后不得把未提交的节点记为成功。n8n 长期断连也释放任务。"""
    cutoff = (datetime.now() - timedelta(minutes=35)).isoformat(" ", timespec="seconds")
    reason = "外部流程超过 35 分钟无进度" if stale_only else "服务重启，执行中断"
    with db.connect() as c:
        c.execute("""UPDATE flow_runs SET status=?,error=?,state='{}',
            stage=COALESCE((SELECT MAX(n.stage) FROM flow_nodes n WHERE n.run_id=flow_runs.id),stage)
            WHERE status=? AND (?=0 OR (source='n8n' AND updated_at<?))""",
                  (FAILED, reason, ACTIVE, int(stale_only), cutoff))
        c.execute("""UPDATE flow_nodes SET status=?,error=?
            WHERE status=? AND run_id IN (SELECT id FROM flow_runs WHERE status=?)""",
                  (FAILED, reason, ACTIVE, FAILED))
    from . import content
    content.recover_flows()


def busy():
    recover(stale_only=True)
    with db.connect() as c:
        return bool(c.execute("SELECT 1 FROM flow_runs WHERE status=? LIMIT 1", (ACTIVE,)).fetchone())


def normalize(kind, payload):
    values = {k: v for k, v in payload.items() if v not in ("", None)}
    if kind == "B":
        values["threshold"] = float(values.get("threshold", 15))
    elif kind == "E":
        values.setdefault("days", 7)
    return dict(sorted(values.items()))


def _insert_run(c, kind, payload, source, retry_of=None, request_key=None):
    """调用方持有 IMMEDIATE 写锁，确认资格、去重和入队在同一事务完成。"""
    if kind not in SPEC:
        raise HTTPException(404, "流程不存在")
    data = encode(normalize(kind, payload))
    if request_key is not None:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_key):
            raise HTTPException(422, "请求编号须为 1 至 128 位字母、数字或 . _ : -")
        old = c.execute("SELECT * FROM flow_runs WHERE request_key=?", (request_key,)).fetchone()
        if old:
            if (kind, source, data) != (old["kind"], old["source"], old["payload"]):
                raise HTTPException(409, "同一请求编号不能变更来源、流程或参数")
            return old["id"], False
    if retry_of and c.execute("SELECT 1 FROM flow_runs WHERE retry_of=?", (retry_of,)).fetchone():
        raise HTTPException(409, "此记录已重试，请查看最新执行记录")
    if source not in ("batch", "seed"):
        if c.execute("""SELECT 1 FROM flow_runs WHERE status=? AND kind=? AND payload=?""",
                     (ACTIVE, kind, data)).fetchone():
            raise HTTPException(409, "相同输入的流程正在执行，请查看运行记录")
        if c.execute("SELECT COUNT(*) FROM flow_runs WHERE status=?", (ACTIVE,)).fetchone()[0] >= 8:
            raise HTTPException(429, "待运行流程较多，请稍后再试")
    now = stamp()
    run_id = c.execute("""INSERT INTO flow_runs
        (kind,source,status,started_at,payload,state,updated_at,retry_of,request_key)
        VALUES(?,?,?,?,?,?,?,?,?)""", (kind, source, ACTIVE, now, data, data, now, retry_of, request_key)).lastrowid
    return run_id, True


def new_run(kind: str, payload: dict, source="batch") -> int:
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        return _insert_run(c, kind, payload, source)[0]


def fetch(c, run_id):
    row = c.execute("SELECT * FROM flow_runs WHERE id=?", (run_id,)).fetchone()
    if not row:
        raise HTTPException(404, "未找到执行记录")
    return row


def _reserve(c, row, stage):
    if row["status"] != ACTIVE or row["stage"] + 1 != stage:
        raise HTTPException(409, f"请按顺序执行节点，当前状态 {row['status']}，已执行 {row['stage']} 步")
    if not 1 <= stage <= len(SPEC[row["kind"]]["steps"]):
        raise HTTPException(404, "节点不存在")
    if c.execute("SELECT 1 FROM flow_nodes WHERE run_id=? AND stage=?", (row["id"], stage)).fetchone():
        raise HTTPException(409, "节点正在运行，请勿重复提交")
    state = json.loads(row["state"])
    c.execute("UPDATE flow_runs SET updated_at=? WHERE id=?", (stamp(), row["id"]))
    c.execute("""INSERT INTO flow_nodes(run_id,stage,name,status,started_at,input)
        VALUES(?,?,?,?,?,?)""", (row["id"], stage, SPEC[row["kind"]]["steps"][stage-1],
                                ACTIVE, stamp(), encode(preview(state))))
    return state


def _finish(c, row, stage, result, ms, error=""):
    last = stage == len(SPEC[row["kind"]]["steps"])
    status = FAILED if error else OK if last else ACTIVE
    output = encode(preview(result))
    c.execute("""UPDATE flow_nodes SET status=?,ms=?,output=?,error=?
        WHERE run_id=? AND stage=?""", (FAILED if error else OK, ms, output, error, row["id"], stage))
    c.execute("""UPDATE flow_runs SET status=?,ms=ms+?,stage=?,output=?,state=?,error=?,updated_at=?
        WHERE id=?""", (status, ms, stage, output, encode(result) if status == ACTIVE else "{}",
                        error, stamp(), row["id"]))
    return dict(id=row["id"], stage=stage, status=status, output=json.loads(output))


def log_step(run_id: int, stage: int, state: dict, ms: int, error=""):
    """内容中心已执行的阶段在这里登记，不再触发一次模型。"""
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = fetch(c, run_id)
        _reserve(c, row, stage)
        _finish(c, row, stage, state, max(0, round(ms)), error_text(error) if error else "")


def business_step(kind, stage, state):
    if kind in ("A", "D"):
        from . import content
        return content.step(kind, stage, state)
    pipeline = {"B": analysis.MARKET, "C": analysis.WEEKLY, "E": analysis.INVENTORY}[kind]
    if stage <= len(pipeline):
        return pipeline[stage - 1](state)
    return state


def publish(c, row, state):
    if row["kind"] == "C":
        report_id = c.execute("""INSERT INTO reports(title,start,end,created_at,markdown,metrics,run_id)
            VALUES(?,?,?,?,?,?,?)""", (state["title"], state["start"], state["end"], stamp(),
                                       state["markdown"], encode(state["metrics"]), row["id"])).lastrowid
        return dict(report_id=report_id, title=state["title"], revenue=state["metrics"]["revenue"],
                    orders=state["metrics"]["orders"])
    if row["kind"] in ("B", "E"):
        c.execute("INSERT INTO flow_artifacts(run_id,snapshot) VALUES(?,?)", (row["id"], encode(state)))
        c.executemany("INSERT INTO flow_alerts VALUES(?,?,?)",
                      [(row["id"], i["label"], i["message"]) for i in state["alerts"]])
        return dict(count=len(state["items"]), alert_count=len(state["alerts"]),
                    start=state["start"], end=state["end"], alerts=state["alerts"])
    return state


def advance(run_id, stage, external_kind=None, request_key=None):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = fetch(c, run_id)
        kind = row["kind"]
        if external_kind and (kind != external_kind or row["source"] != "n8n"):
            raise HTTPException(409, "流程类型或运行来源不匹配")
        if external_kind and request_key != row["request_key"]:
            raise HTTPException(409, "请沿用创建本次执行时的请求编号")
        if external_kind and request_key is not None:
            node = c.execute("SELECT * FROM flow_nodes WHERE run_id=? AND stage=?", (run_id, stage)).fetchone()
            if node and node["status"] == OK:
                return dict(id=run_id, stage=stage, status=OK if stage == len(SPEC[kind]["steps"]) else ACTIVE,
                            output=json.loads(node["output"]))
            if node and node["status"] == FAILED:
                raise HTTPException(422, f"流程 #{run_id} 第 {stage} 步失败，{node['error']}")
        state = _reserve(c, row, stage)
    start = time.perf_counter()
    try:
        if kind in ("A", "D"):
            state["_flow_id"] = run_id
        result = business_step(kind, stage, state)
        last = stage == len(SPEC[kind]["steps"])
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if fetch(c, run_id)["status"] != ACTIVE:
                raise ValueError("当前执行已终止")
            if last:
                result = publish(c, row, result)
            error = ""
            if last and kind in ("A", "D") and result.get("failed"):
                error = f"部分失败 {result['failed']} 条，请按失败 SKU 单独重试"
            summary = _finish(c, row, stage, result, round((time.perf_counter()-start)*1000), error)
    except Exception as exc:
        error = error_text(exc) or "节点执行异常"
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = fetch(c, run_id)
            if current["status"] == ACTIVE:
                _finish(c, row, stage, {}, round((time.perf_counter()-start)*1000), error)
            else:
                # 超时回收可能先于后台计算返回，保留已经提交的中断证据。
                error = current["error"] or error
    if error:
        if kind in ("A", "D"):
            from . import content
            content.recover_flows()
        raise HTTPException(422, f"流程 #{run_id} 第 {stage} 步失败，{error}")
    return summary


def execute(run_id, kind):
    with SLOTS:
        for stage in range(1, len(SPEC[kind]["steps"]) + 1):
            try:
                result = advance(run_id, stage)
            except HTTPException:
                return None
        return result["output"]


def seed():
    for kind in "BCE":
        if execute(new_run(kind, SPEC[kind]["example"], "seed"), kind) is None:
            raise RuntimeError(f"工作流 {kind} 初始化失败，详见 flow_runs")


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    skus: list[str] | None = Field(None, min_length=1, max_length=50)
    ids: list[int] | None = Field(None, min_length=1, max_length=50)
    start: str | None = Field(None, max_length=10)
    end: str | None = Field(None, max_length=10)
    category: str | None = Field(None, max_length=80)
    days: int | None = Field(None, ge=1, le=365)
    threshold: float | None = Field(None, gt=0, le=10000)

    def for_kind(self, kind):
        if kind not in SPEC:
            raise HTTPException(404, "流程不存在")
        args = self.model_dump(exclude_none=True)
        allowed = {"A": ["skus"], "D": ["ids"], "B": ["threshold", "start", "end", "category"],
                   "C": ["start", "end"], "E": ["days"]}[kind]
        if any(k not in allowed for k in args):
            raise HTTPException(422, f"此流程仅接受 {'、'.join(allowed)}")
        if self.skus:
            if any(not sku.strip() or len(sku) > 80 for sku in self.skus):
                raise HTTPException(422, "请检查 SKU 长度和空值")
            args["skus"] = list(dict.fromkeys(sku.strip() for sku in self.skus))
        if self.ids:
            if any(i <= 0 or i > 2**63-1 for i in self.ids):
                raise HTTPException(422, "内容 ID 必须为正整数")
            args["ids"] = list(dict.fromkeys(self.ids))
        if kind in ("B", "C"):
            try:
                with db.connect() as c:
                    analysis.window(c, "orders" if kind == "C" else "competitors", self.start, self.end)
            except ValueError as e:
                raise HTTPException(422, str(e))
        return args


@router.get("/flows")
def flows():
    recover(stale_only=True)
    result = []
    with db.connect() as c:
        for kind, definition in SPEC.items():
            latest = c.execute(f"SELECT {COLUMNS} FROM flow_runs WHERE kind=? ORDER BY id DESC LIMIT 1",
                               (kind,)).fetchone()
            total, ended, success = c.execute("""SELECT COUNT(*),SUM(status!=?),SUM(status=?)
                FROM flow_runs WHERE kind=?""", (ACTIVE, OK, kind)).fetchone()
            result.append({**definition, "kind": kind, "total": total,
                           "success_rate": analysis.ratio(success, ended),
                           "latest": dict(latest) if latest else None})
        runs = [dict(r) for r in c.execute(f"SELECT {COLUMNS} FROM flow_runs ORDER BY id DESC LIMIT 100")]
    return dict(flows=result, runs=runs)


@router.get("/flows/run/{run_id}")
def details(run_id: int):
    with db.connect() as c:
        row = fetch(c, run_id)
        result = {key: row[key] for key in COLUMNS.split(",")}
        result.update(input=preview(json.loads(row["payload"])), output=json.loads(row["output"]), nodes=[])
        for r in c.execute("SELECT * FROM flow_nodes WHERE run_id=? ORDER BY stage", (run_id,)):
            result["nodes"].append({**dict(r), "input": json.loads(r["input"]), "output": json.loads(r["output"])})
    return result


@router.post("/flows/{kind}/run")
def run(kind: str, tasks: BackgroundTasks, payload: Inputs = Body(default_factory=Inputs),
        request_key: RequestKey = None):
    args = payload.for_kind(kind)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        run_id, fresh = _insert_run(c, kind, args, "local", request_key=request_key)
    if fresh:
        tasks.add_task(execute, run_id, kind)
    return details(run_id)


def _retry_payload(c, run_id):
    row = fetch(c, run_id)
    if row["status"] != FAILED:
        raise HTTPException(409, "只能重试失败的执行")
    kind = row["kind"]
    args = json.loads(row["payload"])
    if row["source"] == "batch":
        raise HTTPException(409, "请在内容生产中心重试该批次的失败项，以保留生成配置")
    if kind == "D" and not args.get("ids"):
        first = c.execute("SELECT output FROM flow_nodes WHERE run_id=? AND stage=1", (run_id,)).fetchone()
        rejected = json.loads(first[0]).get("rejected") if first else None
        if rejected:
            args["ids"] = [rejected[0]["id"]]
    if kind in ("A", "D"):
        # 兼容 1.0 中个别已重试的任务被标记为 batch 的情况。
        job_id = json.loads(row["output"]).get("job_id")
        items = c.execute("""SELECT i.sku,i.content_id,j.status FROM job_items i JOIN jobs j ON j.id=i.job_id
            WHERE j.origin=? OR (j.origin='batch' AND j.id=?) ORDER BY i.id""",
                          (f"flow:{run_id}", job_id)).fetchall()
        if any(item["status"] in ("运行中", "已暂停") for item in items):
            raise HTTPException(409, "关联生产任务尚未结束，不能重复重试")
        if items:
            remaining = [r["sku"] for r in items if not r["content_id"]]
            if not remaining:
                raise HTTPException(409, "素材已经写入，请直接查看审核队列，避免重复生成")
            if kind == "A":
                args = {"skus": remaining}
            else:
                ids = [r[0] for r in c.execute("SELECT id,sku FROM contents WHERE status='已驳回'")
                       if r["sku"] in remaining and r["id"] in args.get("ids", [])]
                if args.get("ids") and len(ids) != len(remaining):
                    raise HTTPException(409, "原始驳回记录已变更，请重新选择")
                if ids:
                    args = {"ids": ids}
    return kind, args


@router.post("/flows/run/{run_id}/retry")
def retry(run_id: int, tasks: BackgroundTasks):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        kind, args = _retry_payload(c, run_id)
        new_id, _ = _insert_run(c, kind, args, "local", retry_of=run_id)
    tasks.add_task(execute, new_id, kind)
    return details(new_id)


@router.get("/flows/{kind}/download")
def download(kind: str):
    if kind not in SPEC:
        raise HTTPException(404, "流程不存在")
    return FileResponse(file_path(kind), filename=file_path(kind).name, media_type="application/json")


@router.post("/flows/n8n/{kind}/start")
def external(kind: str, payload: Inputs = Body(default_factory=Inputs), request_key: RequestKey = None):
    args = payload.for_kind(kind)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        run_id, _ = _insert_run(c, kind, args, "n8n", request_key=request_key)
        return dict(id=run_id, kind=kind, status=fetch(c, run_id)["status"])


@router.post("/flows/n8n/{kind}/{run_id}/steps/{stage}")
def external_step(kind: str, run_id: int, stage: int, request_key: RequestKey = None):
    with SLOTS:
        return advance(run_id, stage, kind, request_key)


@router.get("/alerts")
def alerts(kind: Literal["B", "E"]):
    with db.connect() as c:
        latest = c.execute("SELECT MAX(id) FROM flow_runs WHERE kind=? AND status=?", (kind, OK)).fetchone()[0]
        return dict(run_id=latest, items=[dict(r) for r in c.execute(
            "SELECT label,message FROM flow_alerts WHERE run_id=? ORDER BY rowid", (latest,))])



def attachment(content, filename, mime):
    return Response(content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/market")
def market(category: str = "", start: str = "", end: str = "",
           threshold: float = Query(15, gt=0, le=10000)):
    try:
        return analysis.market(dict(category=category, start=start, end=end, threshold=threshold))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/market/history")
def history(brand: str, name: str):
    with db.connect() as c:
        return dict(items=[dict(r) for r in c.execute("""
            SELECT day AS date,COALESCE(NULLIF(promo,0),price) AS price,activity,sales
            FROM competitors WHERE brand=? AND name=? ORDER BY day""", (brand, name))])


@router.get("/market/export")
def export_market(category: str = "", start: str = "", end: str = "",
                  threshold: float = Query(15, gt=0, le=10000)):
    return market_xlsx(market(category, start, end, threshold))


def market_xlsx(report):
    headers = ["品牌", "商品名称", "分类", "采集日期", "标价", "有效价", "基准日期", "基准价",
               "涨跌幅（%）", "异常", "销量", "评价数", "活动", "上新日期", "卖点"]
    rows = [[i["brand"], i["name"], i["category"], i["date"], i["list_price"], i["price"],
             i["previous_date"], i["previous"], i["change"], "是" if i["alert"] else "否",
             i["sales"], i["reviews"], i["activity"], i["launch"], i["feature"]] for i in report["items"]]
    notes = [["竞品分析", "模拟样本", line] for line in report["markdown"].splitlines() if line.strip()]
    return attachment(xlsx(headers, rows, "竞品价格明细", notes=notes), f"market-{report['end']}.xlsx", XLSX)


@router.get("/flows/run/{run_id}/result.xlsx")
def export_result(run_id: int):
    with db.connect() as c:
        row = fetch(c, run_id)
        if row["status"] != OK or row["kind"] not in ("B", "C", "E"):
            raise HTTPException(409, "仅支持导出已成功的竞品、周报和库存流程结果")
        if row["kind"] == "C":
            report_id = json.loads(row["output"])["report_id"]
            return export(report_id, "xlsx")
        artifact = c.execute("SELECT snapshot FROM flow_artifacts WHERE run_id=?", (run_id,)).fetchone()
        if not artifact:
            raise HTTPException(404, "此历史记录没有结果快照，请重新执行")
        data = json.loads(artifact[0])
    if row["kind"] == "B":
        return market_xlsx(data)
    headers = ["SKU", "商品名称", "库存", "销量", "日均销量", "可售天数", "预警类型", "统计起点", "统计终点"]
    rows = [[r["sku"], r["name"], r["stock"], r["sales"], r["avg"], r["days"], r["alert"],
             data["start"], data["end"]] for r in data["items"]]
    notes = [["库存", "运行时快照", "低库存优先。库存小于5件或可售不足7天为低库存，库存至少150件或可售至少90天为高库存。"],
             ["可售天数", "按已完成订单", "未取到销量时留空。低库存请核对在途数量与交货周期，高库存请核对采购计划。"]]
    return attachment(xlsx(headers, rows, "库存预警", notes=notes), f"inventory-{run_id}.xlsx", XLSX)


@router.get("/inventory")
def inventory(days: int = Query(7, ge=1, le=365)):
    return analysis.inventory(dict(days=days))


def load_report(c, report_id):
    row = c.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not row:
        raise HTTPException(404, "没有这份周报")
    return {**dict(row), "metrics": json.loads(row["metrics"])}


@router.get("/reports")
def reports():
    with db.connect() as c:
        items = [dict(i) for i in c.execute("SELECT id,title,start,end,created_at FROM reports ORDER BY id DESC")]
        return dict(items=items, latest=load_report(c, items[0]["id"]) if items else None)


@router.get("/reports/{report_id}")
def report(report_id: int):
    with db.connect() as c:
        return load_report(c, report_id)


@router.post("/reports")
def write_report(payload: Inputs = Body(default_factory=Inputs)):
    run_id = new_run("C", payload.for_kind("C"), "local")
    result = execute(run_id, "C")
    if not result:
        raise HTTPException(422, details(run_id)["error"])
    return report(result["report_id"])


class ReportEdit(BaseModel):
    markdown: str = Field(min_length=1, max_length=100000)


@router.put("/reports/{report_id}")
def edit_report(report_id: int, payload: ReportEdit):
    if not payload.markdown.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", payload.markdown):
        raise HTTPException(422, "周报不能为空或包含非法控制字符")
    with db.connect() as c:
        c.execute("UPDATE reports SET markdown=? WHERE id=?", (payload.markdown, report_id))
        return load_report(c, report_id)


@router.get("/reports/{report_id}/export")
def export(report_id: int, fmt: Literal["md", "xlsx", "docx"] = "md"):
    data = report(report_id)
    body, m = data["markdown"], data["metrics"]
    name = f"commerceflow-{data['end']}-{report_id}.{fmt}"
    if fmt == "md":
        return attachment(body.encode("utf-8"), name, "text/markdown")
    if fmt == "docx":
        return attachment(analysis.word(body), name, DOCX)
    rows = [
        ["经营指标", "统计区间", data["start"] + " 至 " + data["end"]],
        ["经营指标", "成交额（元）", m["revenue"]],
        ["经营指标", "成交订单", m["orders"]],
        ["经营指标", "销售件数", m["units"]],
        ["经营指标", "退款订单", m["refunds"]],
        ["经营指标", "取消订单", m["cancelled"]],
        ["经营指标", "成交额环比（%）", m["amount_mom"]],
        ["经营指标", "订单量环比（%）", m["orders_mom"]],
        ["库存", "高库存款数", m["high"]],
        ["库存", "低库存款数", m["low"]]
    ]
    for line in body.splitlines():
        if line.strip():
            rows.extend([["周报正文", data["end"], line[n:n+200]] for n in range(0, len(line), 200)])
    return attachment(xlsx(["模块", "指标", "数值或正文"], rows, "运营周报"), name, XLSX)
