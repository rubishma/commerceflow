"""商品、竞品、经营订单共享预览/提交校验路径。仅新增，修改商品走独立接口。"""
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from statistics import median
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from . import db, sheets

router = APIRouter(prefix="/api", tags=["商品及批量数据"])
FIELDS = {
    "products": dict(sku="SKU", name="商品名称", brand="品牌", category="一级分类", subcategory="二级分类",
                     material="材质", color="颜色", size="尺寸", weight="重量", cost="成本价", price="销售价",
                     stock="库存", scene="适用场景", audience="目标人群", features="商品特点", listed="上架日期",
                     status="商品状态", note="备注"),
    "competitors": dict(brand="品牌", name="商品名称", category="商品分类", price="商品价格", promo="促销价格",
                        sales="销量", reviews="评价数量", features="商品卖点", listed="上新日期", activity="活动类型",
                        day="采集日期"),
    "orders": dict(order_id="订单号", sku="SKU", day="订单日期", qty="数量", price="成交单价",
                   amount="订单金额", status="订单状态"),
}
FILES = ("01_商品标准导入模板.xlsx", "02_商品正常数据示例.xlsx", "03_商品异常数据测试.xlsx",
         "04_竞品价格数据.xlsx", "05_经营订单数据.xlsx", "06_库存数据.xlsx", "07_AI提效评估记录表.xlsx")
CATEGORIES = {
    "桌面收纳": ["收纳盒", "笔筒", "整理架", "理线盒", "托盘"],
    "家居装饰": ["花瓶", "相框", "摆件", "挂饰", "花盆"],
    "创意灯具": ["台灯", "夜灯", "壁灯", "落地灯", "吊灯"],
    "厨房用品": ["调味罐", "沥水篮", "餐垫", "杯架", "隔热垫"],
    "生活百货": ["纸巾盒", "衣架", "挂钩", "脏衣篮", "雨伞架"],
    "办公用品": ["文件夹", "书立", "鼠标垫", "便签本", "文件盘"],
    "复古家居": ["座钟", "首饰盒", "烛台", "果盘", "壁镜"],
    "卫浴用品": ["皂盒", "漱口杯", "毛巾架", "牙刷架", "浴室垫"],
}
STATUSES = ["在售", "待上架", "已下架"]
ORDER_STATUSES = ["已完成", "已退款", "已取消"]
KEYS = {"products": ("sku",), "orders": ("order_id",), "competitors": ("brand", "name", "day")}
ALIASES = {"sku": ["商品编码", "货号"], "name": ["品名", "名称"], "category": ["分类", "一级分类", "商品分类"],
           "price": ["售价", "单价", "价格"], "weight": ["重量（克）", "重量(g)"], "features": ["卖点"],
           "status": ["状态"], "day": ["日期"], "qty": ["件数"], "amount": ["金额"]}
NUMBERS = {"weight", "price", "cost", "stock", "promo", "reviews", "sales", "amount", "qty"}
INTEGERS = {"qty", "sales", "reviews", "stock"}
MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def seed(force=False):
    """Only seed an empty catalog. Database replacement belongs to the reset script."""
    from scripts.seed import build, examples
    goods, orders, peers = build()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        for kind, entries in (("products", goods), ("orders", orders), ("competitors", peers)):
            if not c.execute(f"SELECT 1 FROM {kind} LIMIT 1").fetchone():
                insert(c, kind, entries)
    examples(goods, orders, peers, force=force)


def insert(c, kind, entries):
    keys = FIELDS[kind]
    sql = f"INSERT INTO {kind} ({','.join(keys)}) VALUES ({','.join(':'+k for k in keys)})"
    cursor = c.executemany(sql, entries)
    # 触发器等原因可能跳过某行而不抛异常。此时不允许把部分入库误报为整批成功。
    if cursor.rowcount != len(entries):
        raise HTTPException(409, "实际写入数与有效行数不一致，本批已回滚，请核对后重试")


def attachment(data, filename):
    return Response(data, media_type=MEDIA, headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename)})


@router.get("/files/{number}")
def file_by_id(number: int):
    if not 1 <= number <= len(FILES):
        raise HTTPException(404, "找不到此样表")
    name = FILES[number-1]
    path = db.ROOT / "data" / name
    if not path.is_file():
        raise HTTPException(404, "演示样表缺失，请重新运行 scripts/seed.py")
    return FileResponse(path, filename=name, media_type=MEDIA)


def _select(c, q, category, status, sort, desc, skus, page=None, size=20, pending=False):
    if sort not in FIELDS["products"]:
        raise HTTPException(400, "排序字段不在商品表内")
    clauses, params = [], []
    if q.strip():
        clauses.append("instr(lower(sku||' '||name||' '||brand||' '||subcategory),lower(?))>0")
        params.append(q.strip())
    for key, val in (("category", category), ("status", status)):
        if val:
            clauses.append(key+"=?")
            params.append(val)
    if pending:
        clauses.append('NOT EXISTS (SELECT 1 FROM contents WHERE contents.sku=products.sku)')
    if skus:
        ids = list(dict.fromkeys(k.strip().upper() for k in skus.split(",") if k.strip()))
        if not ids or len(ids) > 10000:
            raise HTTPException(400, "请传入 1 至 10000 个 SKU")
        clauses.append("sku IN (" + ",".join("?"*len(ids)) + ")")
        params.extend(ids)
    sql = " FROM products" + (" WHERE " + " AND ".join(clauses) if clauses else "")
    total = c.execute("SELECT count(*)" + sql, params).fetchone()[0]
    sql += f" ORDER BY {sort} {'DESC' if desc else 'ASC'},sku"
    if page:
        sql += " LIMIT ? OFFSET ?"
        params += [size, (page-1)*size]
    return [dict(r) for r in c.execute("SELECT *"+sql, params)], total


@router.get("/products")
def products(q: str = "", category: str = "", status: str = "", sort: str = "sku",
             desc: bool = False, page: int = Query(1, ge=1, le=100000),
             size: int = Query(20, ge=1, le=10000), skus: str = "", pending: bool = False):
    with db.connect() as c:
        items, total = _select(c, q, category, status, sort, desc, skus, page, size, pending)
    return dict(items=items, total=total, categories=list(CATEGORIES), subcategories=CATEGORIES,
                fields=FIELDS["products"], statuses=STATUSES)


@router.get("/products/export")
def export(q: str = "", category: str = "", status: str = "", sort: str = "sku",
           desc: bool = False, skus: str = "", pending: bool = False):
    with db.connect() as c:
        items, _ = _select(c, q, category, status, sort, desc, skus, pending=pending)
    fields = FIELDS["products"]
    return attachment(sheets.xlsx(fields.values(), ([r[k] for k in fields] for r in items), "商品明细"),
                      "商品明细.xlsx")


REFUND_NAMES = {"退款金额", "退款金额（可选）", "退款额", "已退款金额", "退款金额（元）", "退款金额(元)", "refund", "refund_amount"}


def _number(value, key, label):
    """以十进制核对范围与小数位，非有限数、指数、布尔值均不能进入计算。"""
    integer = key in INTEGERS
    minimum = Decimal(0) if key in {"stock", "reviews", "sales", "cost", "refund"} else Decimal("0.01")
    if re.fullmatch(r"-?[0-9]{1,10}(\.[0-9]{1,8})?", value):
        number = Decimal(value)
        if minimum <= number <= 9999999999 and number == round(number, 0 if integer else 2):
            return int(number) if integer else float(number)
    desc = "非负" if minimum == 0 else "正"
    raise ValueError(f"{label}应为{desc}整数" if integer else f"{label}应为{desc}数，最多两位小数")


def _refund(v, raw, errors):
    # 原模板没有独立退款列，延续整单终态口径。显式提供该列时必须与状态及原金额相符。
    if "refund" not in raw:
        return
    value = raw["refund"]
    value = "" if value is None else str(value).strip()
    v["refund"] = value
    if not value:
        if v["status"] == "已退款":
            errors.append("已退款订单请补填退款金额，须等于原订单金额")
        return
    try:
        refund = v["refund"] = _number(value, "refund", "退款金额")
    except ValueError as exc:
        errors.append(str(exc))
        return
    if v["status"] != "已退款":
        if refund != 0:
            errors.append("已完成或已取消订单的退款金额应为空或零，请核对订单状态")
    elif isinstance(v["amount"], float):
        if refund > v["amount"]:
            errors.append("退款金额不能超过原订单金额")
        elif refund < v["amount"]:
            errors.append("仅支持整单退款，退款金额应等于原订单金额，请单独核对部分退款")


def _clean(kind, raw):
    values, errors, warnings = {}, [], []
    for key, label in FIELDS[kind].items():
        v = raw.get(key)
        if isinstance(v, datetime):
            v = v.date()
        value = "" if v is None else str(v)
        if value != value.strip():
            warnings.append(f"{label}已去除首尾空格")
            value = value.strip()
        if isinstance(v, sheets.CellError):
            errors.append(f"{label}是 Excel 错误值 {value}，请核对后粘贴为有效值")
        elif not value:
            if key != "note":
                errors.append(f"请补填{label}")
        elif len(value) > (1000 if key in ("features", "note") else 120) or sheets.ILLEGAL.search(value):
            errors.append(f"{label}过长或含控制符，请精简")
            value = value[:120]
        elif key in ("sku", "order_id"):
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value):
                errors.append(f"{label}只支持字母、数字、下划线、点和短横线，最多 64 位且以字母或数字开头")
            if key == "sku":
                value = value.upper()
        elif key in NUMBERS:
            try:
                value = _number(value, key, label)
            except ValueError as exc:
                errors.append(str(exc))
        elif key in ("day", "listed"):
            try:
                value = datetime.strptime(value.replace("/", "-"), "%Y-%m-%d").date()
                if not date(1900, 1, 1) <= value <= date.today():
                    raise ValueError()
                value = value.isoformat()
            except ValueError:
                errors.append(f"{label}须为 1900 年至今天的有效日期，如 2026-10-08")
                value = str(value)
        elif key == "category" and value not in CATEGORIES:
            errors.append("分类不存在，请参照模板的字段说明")
        elif key == "status":
            choices = STATUSES if kind == "products" else ORDER_STATUSES
            if value not in choices:
                errors.append(f"{label}请选择{'、'.join(choices)}")
        values[key] = value
    if kind == "orders":
        _refund(values, raw, errors)
    return values, errors, warnings


def _identity(p):
    return tuple(p[k].casefold() for k in ("brand", "name", "size", "color"))


def validate(c, kind, raw_rows, edit=None):
    """校验以数据库快照为准。提交在写锁内重跑，避免并发预览重复入库。"""
    products_by_sku = {r["sku"]: dict(r) for r in c.execute("SELECT * FROM products")}
    key = KEYS[kind]
    known = set(tuple(r) for r in c.execute(f"SELECT {','.join(key)} FROM {kind}"))
    rows = []
    for num, raw in raw_rows:
        data, errors, warnings = _clean(kind, raw)
        rows.append(dict(row=num, data=data, errors=errors, warnings=warnings))
    id_count = Counter(tuple(r["data"][k] for k in key) for r in rows)
    prices = defaultdict(list)
    identities = Counter()
    if kind == "products":
        for sku, p in products_by_sku.items():
            if sku != edit:
                identities[_identity(p)] += 1
            prices[p["subcategory"]].append(p["price"])
        medians = {k: median(v) for k, v in prices.items()}
        identities.update(_identity(r["data"]) for r in rows)
    for record in rows:
        v, errors, warnings = record["data"], record["errors"], record["warnings"]
        pk = tuple(v[k] for k in key)
        label = "、".join(FIELDS[kind][k] for k in key)
        if all(pk) and not edit:
            if id_count[pk] > 1:
                errors.append(f"文件内{label}重复，请保留一条")
            if pk in known:
                errors.append(f"{label}已存在，请勿重复导入")
        if kind == "products":
            if v["category"] in CATEGORIES and v["subcategory"] not in CATEGORIES[v["category"]]:
                errors.append("一二级分类不匹配，二级可选" + "、".join(CATEGORIES[v["category"]]))
            if identities[_identity(v)] > 1:
                warnings.append("同品牌、名称、颜色和尺寸疑似重复，请核实款式")
            if not errors:
                if v["price"] < v["cost"]:
                    warnings.append("售价低于成本价，请核实促销政策")
                base = products_by_sku[edit]["price"] if edit else medians.get(v["subcategory"])
                if base and abs(v["price"]/base - 1) > .5:
                    warnings.append("售价比原价偏离超过 50%，请核实" if edit else
                                    "售价比同小类中位数偏离超过 50%，请核实")
        elif kind == "orders":
            item = products_by_sku.get(v["sku"])
            if not item:
                errors.append("SKU 不存在，请先导入商品")
            if not errors:
                if Decimal(str(v["price"])) * v["qty"] != Decimal(str(v["amount"])):
                    errors.append("订单金额不等于成交单价乘数量，请核对")
                if v["day"] < item["listed"]:
                    errors.append("订单日期早于商品上架日期，请核对")
        elif not errors:
            if v["listed"] > v["day"]:
                errors.append("上新日期不能晚于采集日期")
            if v["promo"] > v["price"]:
                errors.append("促销价格不能高于商品价格")
            if v["activity"] == "无" and v["promo"] != v["price"]:
                warnings.append("无活动但促销价与原价不同，请核实")
    return rows


@router.put("/products/{sku}")
def update(sku: str, payload: dict):
    if (set(payload)-set(FIELDS["products"]) or payload.get("sku", sku) != sku or
            any(isinstance(v, (dict, list, bool)) for v in payload.values())):
        raise HTTPException(400, "SKU 不可更改，请核对字段及类型")
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT * FROM products WHERE sku=?", (sku,)).fetchone()
        if not old:
            raise HTTPException(404, "商品不存在")
        row = validate(c, "products", [(1, {**dict(old), **payload})], edit=sku)[0]
        if row["errors"]:
            raise HTTPException(400, "；".join(row["errors"]))
        item = row["data"]
        first_order = c.execute("SELECT min(day) FROM orders WHERE sku=?", (sku,)).fetchone()[0]
        if first_order and item["listed"] > first_order:
            raise HTTPException(400, "上架日期不能晚于该商品的首笔订单")
        fields = ",".join(k+"=:"+k for k in item if k != "sku")
        c.execute("UPDATE products SET "+fields+" WHERE sku=:sku", item)
        return dict(item=item, warnings=row["warnings"])


def _mapping(headers, fields, mapping):
    try:
        user = json.loads(mapping)
    except (ValueError, RecursionError):
        raise HTTPException(400, "字段映射需要 JSON 对象") from None
    if (not isinstance(user, dict) or not user.keys() <= fields.keys() or
            any(not isinstance(v, str) or (v and v not in headers) for v in user.values())):
        raise HTTPException(400, "字段映射与表头不匹配，请重新预览")
    lookup = {h.casefold(): h for h in headers}
    match = {}
    for key, label in fields.items():
        options = [label, key, *ALIASES.get(key, [])]
        default = next((lookup[x.casefold()] for x in options if x.casefold() in lookup), "")
        match[key] = user.get(key, default) or ""
    if "refund" in fields:
        automatic = [h for h in headers if h.casefold() in REFUND_NAMES]
        if len(automatic) > 1:
            raise HTTPException(400, "找到多个退款金额列，请核实后只保留一列")
        if automatic:
            if "refund" in user and user["refund"] != automatic[0]:
                raise HTTPException(400, "已识别退款金额列，请保留对应映射并核对金额")
            match["refund"] = automatic[0]
    active = [v for v in match.values() if v]
    if len(set(active)) != len(active):
        raise HTTPException(400, "同一列不可重复映射")
    return match


@router.post("/import/{kind}/{action}")
def ingest(kind: str, action: str, file: UploadFile = File(...), mapping: str = Form("{}")):
    if kind not in FIELDS or action not in {"preview", "commit", "errors"}:
        raise HTTPException(404, "未知导入类型或操作")
    try:
        headers, source = sheets.read_sheet(file.filename or "", file.file.read(sheets.MAX_BYTES+1))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    fields = dict(FIELDS[kind])
    if kind == "orders":
        fields["refund"] = "退款金额（可选）"
    match = _mapping(headers, fields, mapping)
    raw_rows = [(i, {k: row.get(h) for k, h in match.items() if h}) for i, row in source]
    with db.connect() as c:
        if action == "commit":
            c.execute("BEGIN IMMEDIATE")
        rows = validate(c, kind, raw_rows)
        valid = [r["data"] for r in rows if not r["errors"]]
        blocked = len(rows) - len(valid)
        warned = sum(bool(r["warnings"]) for r in rows if not r["errors"])
        if action == "errors":
            raw_map = dict(source)
            issues = ([r["row"], "、".join(r["errors"]), "、".join(r["warnings"]),
                       *(raw_map[r["row"]].get(h) for h in headers)]
                      for r in rows if r["errors"] or r["warnings"])
            payload = sheets.xlsx(["原始行号", "阻断错误", "提醒", *headers], issues, "异常明细")
            return attachment(payload, "异常明细.xlsx")
        if action == "commit":
            insert(c, kind, valid)
        c.execute("INSERT OR REPLACE INTO imports(kind,blocked,warnings,total,updated) VALUES(?,?,?,?,?)",
                  (kind, blocked, warned, len(rows), datetime.now().isoformat(timespec="seconds")))
    if len(rows) > 30:
        rows.sort(key=lambda r: (not r["errors"], not r["warnings"]))
    return dict(headers=headers, fields=fields, mapping=match, total=len(rows), valid=len(valid),
                blocked=blocked, warnings=warned, rows=rows[:30],
                imported=len(valid) if action == "commit" else 0,
                skus=[r["sku"] for r in valid] if kind == "products" and action == "commit" else [])

