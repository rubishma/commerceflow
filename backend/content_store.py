"""版本快照与审核门禁。所有批量写操作在同一事务内提交。"""
import json
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from . import db
from .content_engine import (
    FIELDS, Generation, Template, assert_product, check, dump, facts,
    now, offline, prompt, structured, templates,
)
from .sheets import xlsx

router = APIRouter(prefix="/api")


def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS fact_revisions(
        sku TEXT PRIMARY KEY, rev INTEGER NOT NULL CHECK(rev>0));
    CREATE TABLE IF NOT EXISTS templates(
        id INTEGER PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL, deleted INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS template_versions(
        template_id INTEGER REFERENCES templates(id), version INTEGER, data TEXT NOT NULL, created_at TEXT,
        PRIMARY KEY(template_id,version));
    CREATE TABLE IF NOT EXISTS jobs(
        id INTEGER PRIMARY KEY, created_at TEXT, status TEXT, mode TEXT, config TEXT, elapsed_ms INTEGER DEFAULT 0,
        seed INTEGER DEFAULT 0, request_id TEXT UNIQUE, origin TEXT DEFAULT 'batch');
    CREATE TABLE IF NOT EXISTS job_items(
        id INTEGER PRIMARY KEY, job_id INTEGER REFERENCES jobs(id), sku TEXT, variant INTEGER, status TEXT,
        error TEXT DEFAULT '', content_id INTEGER, elapsed_ms INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0,
        UNIQUE(job_id,sku,variant));
    CREATE TABLE IF NOT EXISTS contents(
        id INTEGER PRIMARY KEY, sku TEXT, job_id INTEGER REFERENCES jobs(id), body TEXT, checks TEXT, ai_check TEXT,
        status TEXT, reason TEXT DEFAULT '', version INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT, mode TEXT,
        facts TEXT, edits INTEGER DEFAULT 0, first_review TEXT DEFAULT '', regenerated INTEGER DEFAULT 0, seed INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS draft_revisions(
        content_id INTEGER PRIMARY KEY REFERENCES contents(id) ON DELETE CASCADE, rev INTEGER NOT NULL);
    CREATE TRIGGER IF NOT EXISTS record_draft_rev AFTER INSERT ON contents
    BEGIN
        INSERT INTO draft_revisions VALUES(NEW.id,COALESCE((SELECT rev FROM fact_revisions WHERE sku=NEW.sku),0));
    END;
    CREATE INDEX IF NOT EXISTS ix_content_sku ON contents(sku);
    CREATE TABLE IF NOT EXISTS content_versions(
        content_id INTEGER REFERENCES contents(id), version INTEGER, body TEXT, status TEXT, reason TEXT, action TEXT,
        created_at TEXT, checks TEXT, PRIMARY KEY(content_id,version));
    CREATE TABLE IF NOT EXISTS ai_calls(
        id INTEGER PRIMARY KEY, job_id INTEGER REFERENCES jobs(id), sku TEXT, model TEXT, created_at TEXT,
        input_tokens INTEGER, output_tokens INTEGER, elapsed_ms INTEGER, success INTEGER);
    """)


    # Only facts included in published text advance the revision. Undoing an edit is a new revision.
    from .content_engine import COLUMNS
    changed = " OR ".join(f"OLD.{key} IS NOT NEW.{key}" for key in COLUMNS if key != "sku")
    c.execute(f"""CREATE TRIGGER IF NOT EXISTS advance_fact_rev AFTER UPDATE ON products
        WHEN {changed}
        BEGIN
            INSERT INTO fact_revisions(sku,rev) VALUES(NEW.sku,1)
            ON CONFLICT(sku) DO UPDATE SET rev=rev+1;
        END""")
    c.execute("""CREATE TRIGGER IF NOT EXISTS retire_fact_rev AFTER DELETE ON products
        BEGIN
            INSERT INTO fact_revisions(sku,rev) VALUES(OLD.sku,1)
            ON CONFLICT(sku) DO UPDATE SET rev=rev+1;
        END""")


def ensure(row, label):
    if not row:
        raise HTTPException(404, label + "不存在")
    return row


class Version(BaseModel):
    version: int = Field(ge=1)


def read_template(c, tid=None, version=None):
    if tid is None:
        row = c.execute("SELECT * FROM templates WHERE deleted=0 ORDER BY id LIMIT 1").fetchone()
        if not row:
            return Template(name="默认上架").model_dump()
    elif version is None:
        row = c.execute("SELECT * FROM templates WHERE id=? AND deleted=0", (tid,)).fetchone()
    else:
        row = c.execute("SELECT template_id id,* FROM template_versions WHERE template_id=? AND version=?",
                        (tid, version)).fetchone()
    ensure(row, "模板或版本")
    return dict(id=row["id"], version=row["version"], **json.loads(row["data"]))


def save_template(c, model, tid=None):
    data = model.model_dump_json()
    if tid is None:
        tid = c.execute("INSERT INTO templates(version,data) VALUES(1,?)", (data,)).lastrowid
    else:
        ensure(c.execute("UPDATE templates SET data=?,version=version+1 WHERE id=? AND deleted=0",
                         (data, tid)).rowcount, "模板")
    c.execute("INSERT INTO template_versions SELECT id,version,data,? FROM templates WHERE id=?", (now(), tid))
    return read_template(c, tid)


def seed_templates(c):
    if not c.execute("SELECT 1 FROM templates").fetchone():
        for row in templates():
            save_template(c, Template(**row))


@router.get("/templates")
def list_templates():
    with db.connect() as c:
        return [dict(id=t["id"], version=t["version"], **json.loads(t["data"]))
                for t in c.execute("SELECT * FROM templates WHERE deleted=0 ORDER BY id")]


@router.post("/templates")
def create_template(data: Template):
    with db.connect() as c:
        return save_template(c, data)


@router.get("/templates/export.json")
def export_templates():
    return Response(dump(list_templates()), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="commerceflow-templates.json"'})


@router.post("/templates/import")
def import_templates(data: list[Template]):
    if not 1 <= len(data) <= 100:
        raise HTTPException(422, "请每次导入 1 至 100 个模板")
    with db.connect() as c:
        return [save_template(c, t) for t in data]


@router.put("/templates/{tid}")
def replace_template(tid: int, data: Template):
    with db.connect() as c:
        return save_template(c, data, tid)


@router.delete("/templates/{tid}")
def delete_template(tid: int):
    with db.connect() as c:
        ensure(c.execute("UPDATE templates SET deleted=1 WHERE id=? AND deleted=0", (tid,)).rowcount, "模板")
    return {"id": tid}


@router.get("/templates/{tid}/versions")
def history_templates(tid: int):
    with db.connect() as c:
        read_template(c, tid)
        return [dict(id=tid, version=t["version"], created_at=t["created_at"], **json.loads(t["data"]))
                for t in c.execute("SELECT * FROM template_versions WHERE template_id=? ORDER BY version DESC", (tid,))]


@router.post("/templates/{tid}/restore")
def restore_template(tid: int, data: Version):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = Template(**read_template(c, tid, data.version))
        old.note = f"从第 {data.version} 版恢复"
        return save_template(c, old, tid)


class Sample(BaseModel):
    sku: str = ""


def product(c, sku):
    return facts(c.execute("SELECT * FROM products WHERE sku=?", (sku,)).fetchone())


@router.post("/templates/{tid}/test")
def sample_template(tid: int, data: Sample):
    with db.connect() as c:
        p = product(c, data.sku) if data.sku else facts(c.execute("SELECT * FROM products ORDER BY sku LIMIT 1").fetchone())
        cfg = dict(Generation(skus=["sample"]).model_dump(), template=read_template(c, tid))
    try:
        assert_product(p)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    body = offline(p, cfg, 1)
    return dict(body=body, mode="offline", prompt="\n".join(m["content"] for m in prompt(p, cfg, 1)),
                checks=check(body, p, cfg))


def snapshot(c, cid, action):
    c.execute("""INSERT INTO content_versions SELECT id,version,body,status,reason,?,updated_at,checks
                 FROM contents WHERE id=?""", (action, cid))


def archive_draft(c, job_id, item_id, p, body, issues, audit, mode, seed=False, stamp=None, fact_rev=None):
    item = c.execute("SELECT * FROM job_items WHERE id=? AND job_id=?", (item_id, job_id)).fetchone()
    if item["content_id"]:
        return item["content_id"]
    rev = c.execute("SELECT rev FROM fact_revisions WHERE sku=?", (p['sku'],)).fetchone()
    if (fact_rev is not None and fact_rev != (rev[0] if rev else 0)) or product(c, p["sku"]) != p:
        raise ValueError("商品资料已变动，请重新生成")
    repeated = c.execute("SELECT 1 FROM contents WHERE sku=? AND job_id<>? AND seed=? LIMIT 1",
                         (p["sku"], job_id, int(seed))).fetchone()
    stamp = stamp or now()
    cid = c.execute("""INSERT INTO contents(sku,job_id,body,checks,ai_check,status,created_at,updated_at,
                     mode,facts,regenerated,seed) VALUES(?,?,?,?,?,'待审核',?,?,?,?,?,?)""",
                    (p["sku"], job_id, dump(body), dump(issues), audit, stamp, stamp, mode,
                     dump(p), int(bool(repeated)), int(seed))).lastrowid
    snapshot(c, cid, "重新生成" if repeated else "生成")
    c.execute("UPDATE job_items SET status='已完成',content_id=? WHERE id=?", (cid, item_id))
    return cid


# Old v1.0 snapshots have revision zero. Also check raw facts for changes made before upgrading.
from .content_engine import COLUMNS as FACT_KEYS
_MISMATCH = " OR ".join(
    f"NULLIF(p.{key}, '') IS NOT json_extract(c.facts,'$.{key}')" for key in FACT_KEYS
)
SELECT = f"""SELECT c.*,j.config,COALESCE(d.rev,0) AS fact_rev,COALESCE(r.rev,0) AS current_rev,
    (COALESCE(d.rev,0) != COALESCE(r.rev,0) OR {_MISMATCH}) AS stale
    FROM contents c JOIN jobs j ON c.job_id=j.id
    LEFT JOIN products p ON p.sku=c.sku LEFT JOIN fact_revisions r ON r.sku=c.sku
    LEFT JOIN draft_revisions d ON d.content_id=c.id"""


def unpack(row):
    result = dict(ensure(row, "素材"))
    for key in ("body", "checks", "facts", "config"):
        result[key] = json.loads(result[key])
    # 同一任务配置会重复出现，仅返回展示所需字段。
    cfg = result["config"]
    result["config"] = {k: v for k, v in cfg.items() if k not in ("template", "reasons", "skus")}
    result["config"]["template_name"] = cfg["template"]["name"]
    result["config"]["template_version"] = cfg["template"].get("version")
    result["stale"] = bool(result["stale"])
    return dict(result, name=result["facts"]["name"], category=result["facts"]["category"])


@router.get("/contents")
def contents(status: str = "", sku: str = "", q: str = "", job_id: int | None = None):
    conditions, values = [], []
    for col, value in (("status", status), ("sku", sku), ("job_id", job_id)):
        if value:
            conditions.append(f"c.{col}=?")
            values.append(value)
    if q.strip():
        conditions.append("instr(lower(c.sku||c.facts||c.body),lower(?))>0")
        values.append(q.strip())
    sql = SELECT + (" WHERE " + " AND ".join(conditions) if conditions else "") + " ORDER BY c.id DESC"
    with db.connect() as c:
        return [unpack(row) for row in c.execute(sql, values)]


def lookup(c, cid):
    return ensure(c.execute(SELECT + " WHERE c.id=?", (cid,)).fetchone(), "素材")


def verify_current(c, row):
    if row["stale"] or product(c, row["sku"]) != json.loads(row["facts"]):
        raise HTTPException(409, f"{row['sku']} 的商品事实已变化，请先重新生成并审核")
    if json.loads(row["checks"]):
        raise HTTPException(409, f"{row['sku']} 仍有规则问题，请修改后再审核")


@router.get("/contents/export.xlsx")
def export_contents(ids: str):
    try:
        keys = list(dict.fromkeys(int(x) for x in ids.split(",") if x.strip()))
    except ValueError:
        raise HTTPException(422, "素材编号无效") from None
    if not 1 <= len(keys) <= 1500 or any(not 1 <= k <= 2**63 - 1 for k in keys):
        raise HTTPException(422, "请提供 1 至 1500 个有效编号")
    rows = []
    with db.connect() as c:
        c.execute("BEGIN")
        for cid in keys:
            row = lookup(c, cid)
            if row["status"] not in ("已通过", "已归档"):
                raise HTTPException(409, f"素材 {cid} 未通过审核，整批取消导出")
            verify_current(c, row)
            body = json.loads(row["body"])
            rows.append([row["sku"], json.loads(row["facts"])["name"], cid, row["version"], row["status"],
                         row["updated_at"], row["mode"], *[body[k] for k in FIELDS]])
    headers = ["SKU", "商品名称", "素材编号", "版本", "状态", "审核或归档时间", "模式", *FIELDS]
    return Response(xlsx(headers, rows, "审核素材"),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote("已审核素材.xlsx")})


@router.get("/contents/{cid}")
def content(cid: int):
    with db.connect() as c:
        return unpack(lookup(c, cid))


@router.get("/contents/{cid}/versions")
def history(cid: int):
    with db.connect() as c:
        lookup(c, cid)
        return [{**dict(r), "body": json.loads(r["body"]), "checks": json.loads(r["checks"])}
                for r in c.execute("SELECT * FROM content_versions WHERE content_id=? ORDER BY version DESC", (cid,))]


@router.get("/contents/{cid}/approved")
def copy_approved(cid: int, version: int):
    """Copy only the reviewed revision the operator actually saw."""
    with db.connect() as c:
        c.execute("BEGIN")
        row = lookup(c, cid)
        if row["version"] != version or row["status"] not in ("已通过", "已归档"):
            raise HTTPException(409, "内容版本或审核状态已变，请刷新")
        verify_current(c, row)
        return json.loads(row["body"])


class Edit(BaseModel):
    body: dict[str, str]
    version: int | None = None


def edit(c, cid, data, action):
    row = lookup(c, cid)
    if data.version is not None and data.version != row["version"]:
        raise HTTPException(409, "版本已更新，请刷新后再试")
    try:
        body = structured(data.body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    issues = check(body, json.loads(row["facts"]), json.loads(row["config"]))
    c.execute("""UPDATE contents SET body=?,checks=?,ai_check='修改后未执行 AI 检查',edits=edits+1,status='待审核',
                 reason='',version=version+1,updated_at=? WHERE id=?""", (dump(body), dump(issues), now(), cid))
    snapshot(c, cid, action)
    return unpack(lookup(c, cid))


@router.put("/contents/{cid}")
def update_content(cid: int, data: Edit):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        return edit(c, cid, data, "人工修改")


@router.post("/contents/{cid}/restore")
def restore_content(cid: int, data: Version):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = ensure(c.execute("SELECT body FROM content_versions WHERE content_id=? AND version=?",
                               (cid, data.version)).fetchone(), "版本")
        return edit(c, cid, Edit(body=json.loads(old[0])), f"恢复第 {data.version} 版")


class Review(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1500)
    status: Literal["已通过", "已驳回", "待修改", "已归档"]
    reason: str = Field("", max_length=500)
    versions: dict[int, int] = Field(default_factory=dict)


def decide(c, cid, status, reason="", stamp=None, expected=None):
    row = lookup(c, cid)
    if expected is not None and expected != row["version"]:
        raise HTTPException(409, "素材已变化，请刷新后重新审核")
    if status == "已归档":
        if row["status"] != "已通过":
            raise HTTPException(409, "仅能归档已通过的素材")
    elif row["status"] != "待审核":
        raise HTTPException(409, "仅能审核待审核素材，请先编辑或重新生成")
    if status in ("已通过", "已归档"):
        verify_current(c, row)
    if status in ("已驳回", "待修改") and not reason.strip():
        raise HTTPException(422, "请填写具体修改或驳回原因")
    c.execute("""UPDATE contents SET status=?,reason=?,version=version+1,updated_at=?,
                 first_review=CASE WHEN first_review='' THEN ? ELSE first_review END WHERE id=?""",
              (status, reason.strip(), stamp or now(), status, cid))
    snapshot(c, cid, status)


@router.post("/review")
def review(data: Review):
    ids = set(data.ids)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        for cid in ids:
            decide(c, cid, data.status, data.reason, expected=data.versions.get(cid))
    return {"count": len(ids)}
