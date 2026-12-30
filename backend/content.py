"""内容生产中心。批任务按条执行，n8n/工作流中心按节点执行，共用业务函数。"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Literal

from fastapi import Body, HTTPException

from . import db, flows
from .content_engine import (
    Generation, assert_product, dump, engine, facts, now, offline,
    quality, structured, write_copy,
)
from .content_store import (
    archive_draft, decide, ensure, init as init_store, read_template, router, seed_templates,
)

router.get("/engine")(engine)
MODEL_SLOTS = threading.BoundedSemaphore(4)


def init(c):
    init_store(c)
    if "timing_complete" not in {r[1] for r in c.execute("PRAGMA table_info(jobs)")}:
        c.execute("ALTER TABLE jobs ADD COLUMN timing_complete INTEGER NOT NULL DEFAULT 1")
        # 旧批次没有中断标记。保留原始计时，但不推断它覆盖了所有尝试。
        c.execute("UPDATE jobs SET timing_complete=0 WHERE seed=0")
    if "flow_id" not in {r[1] for r in c.execute("PRAGMA table_info(jobs)")}:
        c.execute("ALTER TABLE jobs ADD COLUMN flow_id INTEGER")
    # 兼容旧库。任务中心接手重试时仍保留原流程编号，避免两个入口重复执行。
    if "retry_active" not in {r[1] for r in c.execute("PRAGMA table_info(jobs)")}:
        c.execute("ALTER TABLE jobs ADD COLUMN retry_active INTEGER NOT NULL DEFAULT 0")


def elapsed(start):
    return round((time.perf_counter() - start) * 1000)


def create(c, data, source="batch", stamp=None):
    cfg = data.model_dump(exclude={"request_id"})
    cfg["skus"] = list(dict.fromkeys(s.strip() for s in data.skus))
    if any(not sku or len(sku) > 80 for sku in cfg["skus"]):
        raise HTTPException(422, "请检查 SKU 是否为空或过长")
    if any(len(v) > 500 for v in (*data.banned, *data.reasons.values())):
        raise HTTPException(422, "禁用词和审核意见每条最多 500 字")
    cfg["template"] = read_template(c, data.template_id)
    runtime = engine() if source != "seed" else dict(mode="offline", model="离线规则", models=["离线规则"])
    cfg["model"] = data.model or runtime["model"]
    if cfg["model"] not in runtime["models"]:
        raise HTTPException(422, "请配置有效模型名称")
    if data.request_id:
        row = c.execute("SELECT id,config FROM jobs WHERE request_id=?", (data.request_id,)).fetchone()
        if row:
            if json.loads(row["config"]) != cfg:
                raise HTTPException(409, "此请求编号已用于其他配置")
            return row["id"], False
    if source != "seed":
        active = c.execute("SELECT config FROM jobs WHERE status IN ('运行中','已暂停')").fetchall()
        if len(active) >= 8:
            raise HTTPException(429, "任务较多，请完成现有任务后再试")
        if any(set(cfg["skus"]).intersection(json.loads(r[0])["skus"]) for r in active):
            raise HTTPException(409, "所选商品已有待完成任务，请查看生产进度")
    jid = c.execute("""INSERT INTO jobs(created_at,status,mode,config,seed,request_id,origin)
                       VALUES(?,'运行中',?,?,?,?,?)""", (stamp or now(), runtime["mode"], dump(cfg),
                                                    int(source == "seed"), data.request_id or None, source)).lastrowid
    c.executemany("INSERT INTO job_items(job_id,sku,variant,status) VALUES(?,?,?,'等待中')",
                  [(jid, sku, i + 1) for sku in cfg["skus"] for i in range(data.count)])
    return jid, True


def details(c, jid):
    result = dict(ensure(c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone(), "任务"))
    cfg = json.loads(result["config"])
    cfg["template_name"] = cfg.pop("template")["name"]
    items = [dict(i) for i in c.execute("SELECT * FROM job_items WHERE job_id=? ORDER BY id", (jid,))]
    if not result["flow_id"] and result["origin"].startswith("flow:"):
        result["flow_id"] = int(result["origin"].split(":")[1])
    if result["flow_id"]:
        flow = c.execute("SELECT kind FROM flow_runs WHERE id=?", (result["flow_id"],)).fetchone()
        result["flow_kind"] = flow[0] if flow else None
    result.update(config=cfg, items=items, total=len(items),
                  done=sum(i["status"] == "已完成" for i in items),
                  failed=sum(i["status"] == "失败" for i in items))
    return result


@router.get("/jobs")
def jobs():
    with db.connect() as c:
        return [details(c, j[0]) for j in c.execute("SELECT id FROM jobs ORDER BY id DESC")]


@router.get("/jobs/{jid}")
def job(jid: int):
    with db.connect() as c:
        return details(c, jid)


def failed(c, item, error):
    c.execute("UPDATE job_items SET status='失败',error=? WHERE id=? AND content_id IS NULL", (error, item))


def finish(c, jid, ms):
    if ms <= 0:
        c.execute("UPDATE jobs SET timing_complete=0 WHERE id=?", (jid,))
    result = details(c, jid)
    status = "已完成"
    if result["status"] == "已取消":
        status = "已取消"
    elif result["failed"]:
        status = "部分失败" if result["done"] else "失败"
    c.execute("UPDATE jobs SET status=?,retry_active=0,elapsed_ms=elapsed_ms+? WHERE id=?", (status, ms, jid))
    return dict(job_id=jid, count=result["done"], failed=result["failed"],
                content_ids=[i["content_id"] for i in result["items"] if i["content_id"]],
                errors={i["sku"]: i["error"] for i in result["items"] if i["error"]})


def interrupted(c, jid):
    c.execute("""UPDATE job_items SET status='失败',error='任务中断，请重试'
                 WHERE job_id=? AND status IN ('等待中','运行中')""", (jid,))
    finish(c, jid, 0)


def recover_flows():
    with db.connect() as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone():
            return
        c.execute("BEGIN IMMEDIATE")
        for row in c.execute("""SELECT j.id FROM jobs j JOIN flow_runs f ON j.origin='flow:'||f.id
                                WHERE j.status='运行中' AND j.retry_active=0 AND f.status='失败'""").fetchall():
            interrupted(c, row[0])


def recover():
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        for row in c.execute("SELECT id FROM jobs WHERE status IN ('运行中','已暂停')").fetchall():
            interrupted(c, row[0])


def seed():
    """生成可复现的历史演示批次。模拟记录不参与真实执行计时。"""
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        seed_templates(c)
        if c.execute("SELECT 1 FROM jobs WHERE seed=1").fetchone():
            return
        goods = [facts(r) for r in c.execute("SELECT * FROM products ORDER BY sku LIMIT 160")]
        start, offset = datetime(2026, 12, 14, 10), 0
        for day, n in enumerate([4, 7, 5, 8, 11, 6, 4, 8, 13, 10, 14, 12, 8, 9]):
            batch = goods[offset:offset+n]
            if not batch:
                break
            stamp = (start + timedelta(days=day)).isoformat(" ")
            data = Generation(skus=[p["sku"] for p in batch])
            jid, _ = create(c, data, "seed", stamp)
            cfg = json.loads(c.execute("SELECT config FROM jobs WHERE id=?", (jid,)).fetchone()[0])
            items = c.execute("SELECT id FROM job_items WHERE job_id=? ORDER BY id", (jid,)).fetchall()
            for i, (p, item) in enumerate(zip(batch, items)):
                assert_product(p)
                body = structured(offline(p, cfg, 1))
                checks, audit = quality(body, p, cfg, jid, "offline")
                cid = archive_draft(c, jid, item[0], p, body, checks, audit, "offline", True, stamp)
                index = i + offset
                if checks or index % 9 == 2:
                    decide(c, cid, "已驳回", "请把场景前置，并核对商品资料中的规格。", stamp)
                elif index % 11 == 5:
                    decide(c, cid, "待修改", "请简化营销文案，保留场景。", stamp)
                elif day < 12 or i % 4 == 0:
                    decide(c, cid, "已通过", stamp=stamp)
                    if index % 7 == 0:
                        decide(c, cid, "已归档", stamp=stamp)
            finish(c, jid, 0)
            offset += n


def error_message(exc):
    if type(exc) in (ValueError, RuntimeError):
        return flows.error_text(exc)
    return "处理异常，请检查商品和本机服务后重试"


def require_active_flow(c, run_id, jid=None):
    """迟到的流程节点不能接管已中断、已完成或交给任务中心的条目。"""
    active = c.execute("SELECT 1 FROM flow_runs WHERE id=? AND status='运行中'", (run_id,)).fetchone()
    if not active:
        raise ValueError("原流程已终止，请查看执行记录")
    if jid is not None:
        job = c.execute("""SELECT 1 FROM jobs WHERE id=? AND origin=? AND status='运行中'
                           AND retry_active=0""", (jid, f"flow:{run_id}")).fetchone()
        if not job:
            raise ValueError("原任务已终止或已转交重试")


def stage_for_one(stage, entry, cfg, jid, mode, started=None):
    """按顺序变换一条记录。只在第七步提交素材，异常仅影响当前商品。"""
    if stage == 1:
        with db.connect() as c:
            row = c.execute("""SELECT *, COALESCE((SELECT rev FROM fact_revisions
                               WHERE sku=products.sku),0) AS _rev FROM products WHERE sku=?""",
                            (entry["sku"],)).fetchone()
            entry["input"] = dict(row) if row else {}
            entry["fact_rev"] = entry["input"].pop("_rev", 0)
    elif stage == 2:
        assert_product(entry["input"])
    elif stage == 3:
        entry["facts"] = facts(entry.pop("input"))
    elif stage == 4:
        with MODEL_SLOTS:
            entry["body"] = write_copy(entry["facts"], cfg, entry["variant"], jid, mode)
    elif stage == 5:
        entry["body"] = structured(entry["body"])
    elif stage == 6:
        with MODEL_SLOTS:
            entry["issues"], entry["audit"] = quality(entry["body"], entry["facts"], cfg, jid, mode)
    elif stage == 7:
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if entry.get("_flow_id"):
                require_active_flow(c, entry["_flow_id"], jid)
            elif not c.execute("""SELECT 1 FROM jobs j JOIN job_items i ON j.id=i.job_id
                                WHERE j.id=? AND i.id=? AND i.status='运行中' AND i.attempts=?
                                AND j.status IN ('运行中','已暂停')""",
                               (jid, entry["id"], entry["attempts"])).fetchone():
                return
            entry["content_id"] = archive_draft(c, jid, entry["id"], entry["facts"], entry["body"],
                                                entry["issues"], entry["audit"], mode,
                                                fact_rev=entry.get("fact_rev", 0))
            if started is not None:
                c.execute("UPDATE job_items SET elapsed_ms=elapsed_ms+? WHERE id=?",
                          (elapsed(started), entry["id"]))


def run_item(jid, item, cfg, mode):
    entry = dict(item)
    steps = []
    # 暂停不丢弃模型已返回的结果，仅阻止领取新条目。
    while True:
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            status = c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]
            if status == "运行中":
                claim = c.execute("""UPDATE job_items SET status='运行中',attempts=attempts+1
                                     WHERE id=? AND job_id=? AND status='等待中' AND attempts=?
                                     AND content_id IS NULL""", (entry["id"], jid, entry["attempts"]))
                if not claim.rowcount:
                    return []
                entry["attempts"] += 1
                break
            if status != "已暂停":
                return []
        time.sleep(.2)
    start = time.perf_counter()
    for stage in range(1, 8):
        before = time.perf_counter()
        try:
            stage_for_one(stage, entry, cfg, jid, mode, start)
        except Exception as exc:
            with db.connect() as c:
                c.execute("""UPDATE job_items SET status='失败',error=?,elapsed_ms=elapsed_ms+?
                             WHERE id=? AND status='运行中' AND attempts=?""",
                          (error_message(exc), elapsed(start), entry["id"], entry["attempts"]))
            break
        finally:
            steps.append((time.perf_counter() - before) * 1000)
    return steps


def batch(jid):
    run_id, committed = None, False
    start = time.perf_counter()
    try:
        with db.connect() as c:
            row = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            cfg = json.loads(row["config"])
            items = c.execute("SELECT * FROM job_items WHERE job_id=? AND status='等待中'", (jid,)).fetchall()
        run_id = flows.new_run("A", dict(skus=list(dict.fromkeys(i["sku"] for i in items))))
        with db.connect() as c:
            c.execute("UPDATE jobs SET flow_id=? WHERE id=?", (run_id, jid))
        with ThreadPoolExecutor(max_workers=cfg["concurrency"]) as pool:
            times = list(pool.map(lambda i: run_item(jid, i, cfg, row["mode"]), items))
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            final = finish(c, jid, elapsed(start))
            status = c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]
        committed = True
        # 分条并发时按阶段合计工时，任务墙钟耗时由 jobs.elapsed_ms 独立保存。
        for index in range(1, 8):
            costs = [t[index - 1] for t in times if len(t) >= index]
            flows.log_step(run_id, index, dict(job_id=jid, attempted=len(costs)), sum(costs))
        flows.log_step(run_id, 8, final, 0, "" if status == "已完成" else f"任务{status}，请查看生产明细")
    except Exception:
        # 已提交后只处理当前执行的日志。此时同一任务可能已经开始下一次重试。
        if not committed:
            with db.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                interrupted(c, jid)
        if run_id:
            with db.connect() as c:
                run = flows.fetch(c, run_id)
            if run["status"] == "运行中":
                message = "执行日志中断，已提交素材保留" if committed else "批任务中断，请查看生产明细"
                flows.log_step(run_id, run["stage"] + 1, {"job_id": jid}, 0, message)


def start_batch(jid):
    threading.Thread(target=batch, args=(jid,), daemon=True, name=f"content-{jid}").start()


@router.post("/jobs")
def generate(data: Generation):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        jid, fresh = create(c, data)
        result = details(c, jid)
    if fresh:
        start_batch(jid)
    return result


@router.post("/jobs/{jid}/{action}")
def control(jid: int, action: Literal["pause", "resume", "retry", "cancel"], data: dict = Body(default_factory=dict)):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        task = details(c, jid)
        if task["origin"] != "batch" and action != "retry" and not task["retry_active"]:
            raise HTTPException(409, "由工作流或模拟样例管理的任务不能执行此操作")
        current = task["status"]
        if action == "retry" and current in ("失败", "部分失败"):
            if task["origin"].startswith("flow:"):
                rid = int(task["origin"].split(":")[1])
                row = c.execute("SELECT status FROM flow_runs WHERE id=?", (rid,)).fetchone()
                if not row or row[0] != "失败":
                    raise HTTPException(409, "原流程尚未失败，请查看执行记录")
                if c.execute("SELECT 1 FROM flow_runs WHERE retry_of=?", (rid,)).fetchone():
                    raise HTTPException(409, "原流程已有重试记录，请查看最新执行，避免重复生成")
            sku = data.get("sku")
            if sku is not None and not isinstance(sku, str):
                raise HTTPException(422, "请提供一个 SKU 字符串")
            pending = {i["sku"] for i in task["items"] if i["status"] == "失败" and (sku is None or i["sku"] == sku)}
            active = c.execute("SELECT config FROM jobs WHERE status IN ('运行中','已暂停')").fetchall()
            if len(active) >= 8 or any(pending.intersection(json.loads(r[0])["skus"]) for r in active):
                raise HTTPException(409, "当前已有同商品任务或并发已满，请稍后再试")
            cur = c.execute("""UPDATE job_items SET status='等待中',error=''
                               WHERE job_id=? AND status='失败' AND (? IS NULL OR sku=?)""", (jid, sku, sku))
            if not cur.rowcount:
                raise HTTPException(409, "没有可重试的失败条目")
            c.execute("UPDATE jobs SET retry_active=1 WHERE id=?", (jid,))
            target = "运行中"
        elif action == "pause" and current == "运行中":
            target = "已暂停"
        elif action == "resume" and current == "已暂停":
            target = "运行中"
        elif action == "cancel" and current in ("已暂停", "运行中"):
            target = "已取消"
            c.execute("UPDATE job_items SET status='已取消' WHERE job_id=? AND status IN ('等待中','运行中')", (jid,))
        else:
            raise HTTPException(409, f"任务当前{current}，无法执行此操作")
        c.execute("UPDATE jobs SET status=? WHERE id=?", (target, jid))
        result = details(c, jid)
    if action == "retry":
        start_batch(jid)
    return result


def rejected(state):
    with db.connect() as c:
        ids = state.get("ids") or [r[0] for r in c.execute(
            "SELECT id FROM contents WHERE status='已驳回' ORDER BY id DESC LIMIT 1")]
        if not ids:
            raise ValueError("目前没有可重新生成的已驳回内容")
        rows = [c.execute("SELECT id,sku,version FROM contents WHERE id=? AND status='已驳回'", (cid,)).fetchone()
                for cid in ids]
        if not all(rows):
            raise ValueError("请仅选择状态为已驳回的内容")
        if len({r["sku"] for r in rows}) != len(rows):
            raise ValueError("同一商品请仅选择一套驳回意见")
        state["rejected"] = [dict(r) for r in rows]


def read_reasons(state):
    with db.connect() as c:
        state["reasons"] = {}
        for item in state["rejected"]:
            reason = c.execute("SELECT reason FROM contents WHERE id=? AND version=? AND status='已驳回'",
                               (item["id"], item["version"])).fetchone()
            if not reason or not reason[0].strip():
                raise ValueError("驳回状态有变化或缺少原因，请重新选择")
            state["reasons"][item["sku"]] = reason[0]
        state["skus"] = list(state["reasons"])


def flow_job(state):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        require_active_flow(c, state["_flow_id"])
        data = Generation(skus=state["skus"], reasons=state.get("reasons", {}), template_id=state.get("template_id"))
        jid, _ = create(c, data, "flow:" + str(state.get("_flow_id", 0)))
        state["job_id"] = jid
        for item in c.execute("SELECT id,sku FROM job_items WHERE job_id=?", (jid,)):
            state["entries"][item["sku"]]["id"] = item["id"]
        c.execute("UPDATE job_items SET status='运行中',attempts=attempts+1 WHERE job_id=?", (jid,))


def apply_stages(state, stages):
    jid = state.get("job_id")
    cfg, mode = {}, "offline"
    if jid:
        with db.connect() as c:
            require_active_flow(c, state["_flow_id"], jid)
            row = c.execute("SELECT config,mode FROM jobs WHERE id=?", (jid,)).fetchone()
            cfg, mode = json.loads(row["config"]), row["mode"]
    for entry in state["entries"].values():
        entry["_flow_id"] = state["_flow_id"]
        if entry.get("error"):
            continue
        before = time.perf_counter()
        try:
            for stage in stages:
                stage_for_one(stage, entry, cfg, jid, mode)
        except Exception as exc:
            entry["error"] = error_message(exc)
        entry["ms"] = entry.get("ms", 0) + elapsed(before)


def step(kind: str, stage: int, state: dict):
    """每次只推进一个编排节点。state 由后端保管，调用者只传流程编号。"""
    start = time.perf_counter()
    if kind == "D" and stage == 1:
        rejected(state)
    elif kind == "D" and stage == 2:
        read_reasons(state)
    elif (kind, stage) in (("A", 1), ("D", 3)):
        if not state.get("skus"):
            with db.connect() as c:
                state["skus"] = [r[0] for r in c.execute("SELECT sku FROM products ORDER BY sku LIMIT 10")]
        if not state["skus"]:
            raise ValueError("商品库为空，请先导入")
        state["entries"] = {s: dict(sku=s, variant=1) for s in state["skus"]}
        apply_stages(state, [1] if kind == "A" else [1, 2, 3])
    elif kind == "A" and stage in (2, 3):
        apply_stages(state, [stage])
    elif kind == "D" and stage == 4:
        with db.connect() as c:
            template = c.execute("SELECT id,data FROM templates WHERE deleted=0 ORDER BY id").fetchall()
            state["template_id"] = next((t[0] for t in template if json.loads(t[1])["scene"] == "驳回复核"), None)
        state["revision"] = "根据驳回意见重新组织卖点，事实以最新商品资料为准"
    elif (kind, stage) in (("A", 4), ("D", 5)):
        flow_job(state)
        apply_stages(state, [4])
    elif stage in (5, 6):
        apply_stages(state, [5, 6] if kind == "D" else [stage])
    elif stage == 7:
        apply_stages(state, [7])
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            require_active_flow(c, state["_flow_id"], state["job_id"])
            for entry in state["entries"].values():
                if "error" in entry:
                    failed(c, entry["id"], entry["error"])
                c.execute("UPDATE job_items SET elapsed_ms=?,attempts=1 WHERE id=?", (entry["ms"], entry["id"]))
            result = finish(c, state["job_id"], state.get("ms", 0) + elapsed(start))
        if not result["count"]:
            raise ValueError(next(iter(result["errors"].values()), "生成失败"))
        return result
    elif kind == "A" and stage == 8:
        with db.connect() as c:
            result = details(c, state["job_id"])
            state["count"] = result["done"]
            state["failed"] = result["failed"]
        return state
    else:
        raise ValueError("不支持的内容生产步骤")
    state["ms"] = state.get("ms", 0) + elapsed(start)
    entries = state.get("entries", {})
    if entries and not state.get("job_id") and all(e.get("error") for e in entries.values()):
        raise ValueError(next(iter(entries.values()))["error"])
    return state
