"""经营、竞品和库存统计。分步函数只操作 JSON 可存储的状态。"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
import re

from . import db


def money(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def avg(values):
    return money(sum(Decimal(str(v)) for v in values) / len(values)) if values else None


def ratio(n, d):
    return money(Decimal(str(n)) * 100 / Decimal(str(d))) if d else None


def pct(value):
    return "无可比基数" if value is None else f"{value:+.2f}%"


def amount(value):
    return "暂无数据" if value is None else f"¥{value:,.2f}"


def window(c, table, start=None, end=None, days=7):
    last = end or c.execute(f"SELECT MAX(day) FROM {table}").fetchone()[0]
    try:
        if any(value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) for value in (start, last)):
            raise ValueError
        b = date.fromisoformat(last) if last else date.today()
        a = date.fromisoformat(start) if start else b - timedelta(days=days - 1)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    if not date(1900, 1, 1) <= a <= b or (b - a).days >= 366:
        raise ValueError("请按先后顺序选择 1900 年以来最多 366 天")
    return a.isoformat(), b.isoformat()


def count_rows(counter, limit=None):
    return [{"name": name, "count": count} for name, count in counter.most_common(limit)]


def market_read(state):
    with db.connect() as c:
        start, end = window(c, "competitors", state.get("start"), state.get("end"))
        cat = state.get("category") or ""
        cats = [r[0] for r in c.execute("SELECT DISTINCT category FROM competitors ORDER BY 1")]
        records = c.execute("""
            SELECT brand,name,category,COALESCE(NULLIF(promo,0),price) AS price,
                   price AS list_price,sales,reviews,features AS feature,
                   activity,day AS date,listed AS launch
            FROM competitors WHERE day BETWEEN ? AND ? AND (?='' OR category=?)
            ORDER BY day,brand,name""", (start, end, cat, cat))
        items, trend, activities = {}, defaultdict(list), Counter()
        for row in records:
            key = row["brand"], row["name"]
            prior = items.get(key)
            items[key] = {**dict(row), "first": prior["first"] if prior else row["price"],
                          "first_date": prior["first_date"] if prior else row["date"]}
            trend[row["date"]].append(row["price"])
            activities[row["activity"] or "无"] += 1
        own = defaultdict(list)
        for category, price in c.execute(
            "SELECT category,price FROM products WHERE ?='' OR category=?", (cat, cat)
        ):
            own[category].append(price)
    return dict(start=start, end=end, category=cat, threshold=state.get("threshold", 15),
                categories=cats, items=list(items.values()),
                own={key: avg(prices) for key, prices in own.items()},
                own_avg=avg([p for values in own.values() for p in values]),
                trend=[dict(date=d, price=avg(prices)) for d, prices in trend.items()],
                activities=count_rows(activities),
                promo_rate=ratio(sum(activities.values()) - activities["无"], sum(activities.values())))


def market_match(s):
    with db.connect() as c:
        for item in s["items"]:
            row = c.execute("""
                SELECT day, COALESCE(NULLIF(promo,0),price) FROM competitors
                WHERE brand=? AND name=? AND day<? ORDER BY day DESC LIMIT 1""",
                (item["brand"], item["name"], s["start"])).fetchone()
            first_date, first = item.pop("first_date"), item.pop("first")
            if not row and first_date != item["date"]:
                row = first_date, first
            item.update(previous_date=row[0] if row else None, previous=row[1] if row else None)
    return s


def market_change(s):
    for item in s["items"]:
        item["change"] = ratio(money(item["price"] - item["previous"]), item["previous"]) if item["previous"] else None
    s["items"].sort(key=lambda i: abs(i["change"]) if i["change"] is not None else -1, reverse=True)
    return s


def market_flag(s):
    for i in s["items"]:
        i["alert"] = i["change"] is not None and abs(i["change"]) >= s["threshold"]
    s["alerts"] = [dict(label=i["brand"] + " · " + i["name"],
                        message=f"{i['previous_date']} 至 {i['date']}，{amount(i['previous'])} → "
                                f"{amount(i['price'])}（{pct(i['change'])}）")
                   for i in s["items"] if i["alert"]]
    return s


def market_report(s):
    items = s["items"]
    grouped = defaultdict(list)
    bands = Counter()
    labels = ["<50", "50–<100", "100–<200", "200–<500", "≥500"]
    for i in items:
        grouped[i["category"]].append(i["price"])
        bands[sum(i["price"] >= x for x in (50, 100, 200, 500))] += 1
    s["bands"] = [dict(name=label, count=bands[j]) for j, label in enumerate(labels)]
    s["comparison"] = []
    own = s.pop("own")
    for cat, prices in sorted(grouped.items()):
        ours, theirs = own.get(cat), avg(prices)
        s["comparison"].append(dict(category=cat, own=ours, market=theirs,
                                    diff=money(ours - theirs) if ours is not None else None))
    hottest = sorted(items, key=lambda i: i["sales"], reverse=True)[:20]
    features = Counter()
    for i in hottest:
        features.update(sorted({x.strip() for x in re.split(r"[，,;；、|/。\n]+", i["feature"] or "") if x.strip()}))
    s.update(count=len(items), avg=avg([i["price"] for i in items]),
             new_count=sum(s["start"] <= (i["launch"] or "") <= s["end"] for i in items),
             features=count_rows(features, 10))
    lines = [f"# 竞品分析周报 · {s['category'] or '全部品类'}",
             f"{s['start']} 至 {s['end']} ｜ 模拟经营样本",
             f"跟踪 {s['count']} 款，本期上新 {s['new_count']} 款。竞品均价 {amount(s['avg'])}，自有现价均值 {amount(s['own_avg'])}。",
             "## 价格变化",
             f"绝对变化达到 {s['threshold']}% 的商品有 {len(s['alerts'])} 款。"]
    lines += [f"- {a['label']} · {a['message']}" for a in s["alerts"]]
    lines += ["## 同品类对照"]
    lines += [f"- {i['category']} · 自有 {amount(i['own'])}，竞品 {amount(i['market'])}" for i in s["comparison"]]
    activity = f"{s['promo_rate']:.2f}%" if s["promo_rate"] is not None else "暂无数据"
    lines += ["## 活动与卖点",
              f"区间内全部商品采样记录的活动占比为 {activity}。",
              "各类活动采样次数（含无活动）：" + ("、".join(f"{a['name']} {a['count']}" for a in s["activities"]) or "暂无数据"),
              "按最新销量排序，前 20 款常见卖点：" + ("、".join(f"{a['name']}（{a['count']} 款）" for a in s["features"]) or "暂无数据"),
              "按品牌和商品名匹配，比较期末有效价与期初之前最近一次有效价；缺少历史时使用区间内更早的首条记录。只有一次采样时不计算变化。"]
    if s["alerts"]:
        lines.append("优先核对异常商品的促销日期与规格，再评估同类商品的定价空间。")
    elif not items:
        lines.append("所选区间没有竞品快照，请调整日期或核实导入范围。")
    s["markdown"] = "\n\n".join(lines)
    return s


MARKET = (market_read, market_match, market_change, market_flag, market_report)


def apply_all(functions, payload):
    for fn in functions:
        payload = fn(payload)
    return payload


def market(payload):
    return apply_all(MARKET, payload)


def inventory_read(s):
    days = s.get("days", 7)
    with db.connect() as c:
        start, end = window(c, "orders", None, s.get("end"), days)
        rows = c.execute("""
            SELECT p.sku,p.name,p.stock,COALESCE(SUM(o.qty),0) AS sales
            FROM products p LEFT JOIN orders o ON p.sku=o.sku
            AND o.day BETWEEN ? AND ? AND o.status='已完成'
            GROUP BY p.sku ORDER BY p.sku""", (start, end))
        items = [dict(row) for row in rows]
        observed = c.execute(
            "SELECT COUNT(DISTINCT day) FROM orders WHERE day BETWEEN ? AND ?", (start, end)).fetchone()[0]
    return dict(start=start, end=end, days=days, observed=observed, items=items)


def inventory_average(s):
    for i in s["items"]:
        i["avg"] = money(i["sales"] / s["days"]) if s["observed"] else None
    return s


def inventory_days(s):
    for i in s["items"]:
        i["days"] = money(i["stock"] * s["days"] / i["sales"]) if i["sales"] else None
    return s


def inventory_flag(s):
    for i in s["items"]:
        remaining = i["days"]
        if i["stock"] < 5 or (remaining is not None and remaining < 7):
            i["alert"] = "低库存"
        elif i["stock"] >= 150 or (remaining is not None and remaining >= 90):
            i["alert"] = "高库存"
        else:
            i["alert"] = "正常"
    s["items"].sort(key=lambda i: (i["alert"] == "正常", i["stock"]))
    return s


def inventory_message(s):
    s["alerts"] = []
    for i in s["items"]:
        if i["alert"] == "正常":
            continue
        text = f"预计可售 {i['days']} 天" if i["days"] is not None else "销量不足，暂不估算可售天数"
        action = "核查补货周期" if i["alert"] == "低库存" else "复核采购与去库存计划"
        s["alerts"].append(dict(label=f"{i['sku']} · {i['name']}",
                                message=f"{i['alert']}，现存 {i['stock']} 件，{text}，{action}"))
    return s


INVENTORY = (inventory_read, inventory_average, inventory_days, inventory_flag, inventory_message)


def inventory(payload):
    return apply_all(INVENTORY, payload)


def report_read(s):
    """以订单日为准，只读取按日、SKU、订单状态汇总的数字，不复制订单号。"""
    with db.connect() as c:
        start, end = window(c, "orders", s.get("start"), s.get("end"))
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        n = (b - a).days + 1
        previous = (a - timedelta(days=n)).isoformat()
        rows = c.execute("""
            SELECT o.day,o.sku,COALESCE(p.name,o.sku) AS name,o.status,
                COUNT(*) AS orders,SUM(o.qty) AS units,
                SUM(CAST(ROUND(o.amount*100,0) AS INTEGER)) AS cents
            FROM orders o LEFT JOIN products p ON o.sku=p.sku
            WHERE o.day BETWEEN ? AND ? GROUP BY o.day,o.sku,o.status ORDER BY o.day,o.sku""",
            (previous, end))
        data = [dict(row) for row in rows]
        created = c.execute("""
            SELECT COUNT(*),COALESCE(SUM(seed),0) FROM contents
            WHERE substr(created_at,1,10) BETWEEN ? AND ?""", (start, end)).fetchone()
        runs = c.execute("""
            SELECT COUNT(*),COALESCE(SUM(status='成功'),0),COALESCE(SUM(status='失败'),0)
            FROM flow_runs WHERE substr(started_at,1,10) BETWEEN ? AND ?
            AND status!='运行中'""", (start, end)).fetchone()
    return dict(start=start, end=end, previous=previous, previous_end=(a-timedelta(days=1)).isoformat(),
                length=n, data=data, created=created[0], seed_count=created[1],
                runs=runs[0], succeeded=runs[1], failed=runs[2])


def summarize(rows):
    done = [r for r in rows if r["status"] == "已完成"]
    return dict(revenue=sum(r["cents"] for r in done) / 100,
                orders=sum(r["orders"] for r in done),
                units=sum(r["units"] for r in done),
                refunds=sum(r["orders"] for r in rows if r["status"] == "已退款"),
                refunded=sum(r["cents"] for r in rows if r["status"] == "已退款") / 100,
                cancelled=sum(r["orders"] for r in rows if r["status"] == "已取消"),
                observed=len({r["day"] for r in rows}))


def aggregate(s):
    records = s.pop("data")
    current = [r for r in records if r["day"] >= s["start"]]
    metrics = summarize(current)
    metrics["prior"] = summarize([r for r in records if r["day"] < s["start"]])
    ranks = {}
    for r in current:
        if r["status"] == "已完成":
            row = ranks.setdefault(r["sku"], dict(sku=r["sku"], name=r["name"], units=0, cents=0))
            row["units"] += r["units"]
            row["cents"] += r["cents"]
    top = sorted(ranks.values(), key=lambda i: (-i["units"], -i["cents"], i["sku"]))[:10]
    for item in top:
        item["revenue"] = item.pop("cents") / 100
    s["metrics"] = {**metrics, "top": top}
    return s


def compare(s):
    m = s["metrics"]
    prior = m["prior"]
    for metric, k in (("revenue", "amount_mom"), ("orders", "orders_mom")):
        m[k] = ratio(money(m[metric] - prior[metric]), prior[metric]) if m["observed"] else None
    return s


def anomalies(s):
    m = s["metrics"]
    stock = inventory(dict(days=7, end=s["end"]))["items"]
    for k, label in (("low", "低库存"), ("high", "高库存")):
        affected = [i for i in stock if i["alert"] == label]
        m[k] = len(affected)
        m[k+"_sample"] = [i["sku"] for i in affected[:5]]
    monitored = market(dict(start=s["start"], end=s["end"]))
    m.update(market_avg=monitored["avg"], new_count=monitored["new_count"],
             changes=len(monitored["alerts"]), alerts=monitored["alerts"][:5])
    alerts = []
    if m["observed"] < s["length"] or m["prior"]["observed"] < s["length"]:
        alerts.append("存在无订单记录日，不能区分零成交与漏采。环比仅比较已录入记录，解读前请核实覆盖范围。")
    if m["amount_mom"] is not None and m["amount_mom"] <= -10:
        alerts.append("成交金额环比下降至少 10%。")
    if m["refunds"] or m["cancelled"]:
        alerts.append(f"已退款 {m['refunds']} 单（{amount(m['refunded'])}），取消 {m['cancelled']} 单，均已从成交口径排除。")
    if s["failed"]:
        alerts.append(f"{s['failed']} 次流程失败，请在工作流中心复查。")
    m.update(anomalies=alerts, created=s["created"], seed_count=s["seed_count"],
             runs=s["runs"], succeeded=s["succeeded"], failed=s["failed"])
    return s


def draft_report(s):
    m = s["metrics"]
    title = f"运营周报 · {s['start']} 至 {s['end']}"
    lines = [f"# {title}",
             f"虚拟经营数据 ｜ 上期 {s['previous']} 至 {s['previous_end']} ｜ 每期 {s['length']} 天",
             "## 01 经营概况"]
    if m["observed"]:
        lines += [f"成交金额 {amount(m['revenue'])}（环比 {pct(m['amount_mom'])}），"
                  f"成交 {m['orders']} 单（环比 {pct(m['orders_mom'])}），销量 {m['units']} 件。"]
    else:
        lines += ["本期未录入订单，暂无可比数据。"]
    lines += [f"本期有记录 {m['observed']} 天，上期有记录 {m['prior']['observed']} 天。"]
    if m["prior"]["observed"]:
        lines += [f"上期成交 {amount(m['prior']['revenue'])}，共 {m['prior']['orders']} 单。"]
    lines += ["## 02 商品销量榜"]
    lines += [f"- {idx}. {i['sku']} · {i['name']} ｜ {i['units']} 件 ｜ {amount(i['revenue'])}"
              for idx, i in enumerate(m["top"], 1)] or ["暂无已完成交易。"]
    lines += ["## 03 库存与经营异常",
              "现库存结合报告期末前 7 天销量推算，非历史库存快照。"]
    for k, label in (("low", "低库存"), ("high", "高库存")):
        examples = "、".join(m[k+"_sample"])
        lines.append(f"- {label} {m[k]} 款" + (f" ｜ 示例 {examples}" if examples else ""))
    lines += [f"- {text}" for text in m["anomalies"]] or ["未触发经营异常规则。"]
    lines += ["## 04 竞品价格",
              f"有效价均值 {amount(m['market_avg'])}。上新 {m['new_count']} 款，绝对涨跌达到 15% 的有 {m['changes']} 款。"]
    lines += [f"- {i['label']} ｜ {i['message']}" for i in m["alerts"]]
    lines += ["## 05 内容与自动化",
              f"按记录日期，新增内容 {m['created']} 组（初始化样例 {m['seed_count']} 组）。"
              f"已结束流程 {m['runs']} 次，成功 {m['succeeded']} 次，失败 {m['failed']} 次。",
              "## 06 下周行动"]
    actions = []
    if m["observed"] < s["length"]:
        actions.append("先核对订单导入范围，补齐缺失日期，再判断环比。")
    if m["top"]:
        actions.append(f"复核销量第一的 {m['top'][0]['sku']} 的转化文案与备货计划。")
    if m["low"]:
        actions.append(f"为 {m['low']} 款低库存商品核实在途数量和交货期。")
    if m["high"]:
        actions.append("按高库存清单核对近七日动销，暂缓不必要的补单。")
    if m["changes"]:
        actions.append("对照竞品价格明细复核活动日期、规格和毛利空间，再决定是否调价。")
    if m["refunds"]:
        actions.append("按退款商品抽查规格描述和客服记录，确认退货原因。")
    lines += [f"- {a}" for a in actions] or ["按日复核新增订单和库存。"]
    lines += ["## 指标口径",
              "订单号唯一，按订单日归集已完成订单实计金额、单数和件数。退款及取消订单单列。"
              "环比为（本期－上期）÷上期，上期为零或本期无记录时不计算。"
              "库存不足 5 件或预计不足 7 天为低库存。其余商品中，不少于 150 件或可售至少 90 天为高库存。"
              "竞品按品牌、名称匹配区间末次有效价与期初前最近价格，缺历史时用区间首次价格。"]
    return dict(start=s["start"], end=s["end"], title=title, metrics=m,
                markdown="\n\n".join(lines))


WEEKLY = (report_read, aggregate, compare, anomalies, draft_report)


def word(markdown):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.2)
    section.top_margin = section.bottom_margin = Cm(2.2)
    def text(p, value, size=10.5, color="293D3B", bold=False):
        run = p.add_run(value)
        run.font.size = Pt(size)
        run.font.name = "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        run.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)

    head = section.header.paragraphs[0]
    tail = section.footer.paragraphs[0]
    for p in (head, tail):
        stops = p.paragraph_format.tab_stops
        stops.clear_all()
        stops.add_tab_stop(Cm(16.6), WD_TAB_ALIGNMENT.RIGHT)
    text(head, "商流  /  COMMERCEFLOW\t经营分析   ·   个人实践", 9, "006357", True)
    text(tail, "模拟经营数据   /   仅供演示\t", 9, "506D66")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    tail._p.append(field)

    def add_row(table, values, first=False):
        row = table.add_row()
        if first:
            row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for j, (cell, value) in enumerate(zip(row.cells, values)):
            bg = OxmlElement("w:shd")
            bg.set(qn("w:fill"), "D7EDE7" if first else "F2F8F6" if len(table.rows)%2 == 0 else "FFFFFF")
            cell._tc.get_or_add_tcPr().append(bg)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(3)
            if j > 2:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            text(p, value, 10, "006357" if first else "293D3B", first)

    rank_line = re.compile(r"^- (\d+)\. (\S+) · (.+?) ｜ (\d+) 件 ｜ ¥([\d,.]+)$")
    table = None
    keep_group = False
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        h1, h2, bullet = line.startswith("# "), line.startswith("## "), line.startswith("- ")
        rank = rank_line.fullmatch(line)
        if rank:
            if table is None:
                table = doc.add_table(rows=0, cols=5)
                table.autofit = False
                for col, width in zip(table.columns, (1.55, 3.25, 5.7, 2.65, 3.45)):
                    col.width = Cm(width)
                add_row(table, ("排名", "SKU", "商品名称", "成交件数", "成交额（元）"), True)
            add_row(table, rank.groups())
            continue
        table = None
        if h1 or h2:
            keep_group = line == "## 04 竞品价格"
        style = "Heading 1" if h1 else "Heading 2" if h2 else "List Bullet" if bullet else "Normal"
        p = doc.add_paragraph(style=style)
        p.paragraph_format.keep_with_next = h1 or h2 or keep_group
        p.paragraph_format.space_before = Pt(10 if h2 else 0)
        p.paragraph_format.space_after = Pt(5)
        text(p, line.split(" ", 1)[1] if h1 or h2 or bullet else line,
             18 if h1 else 13 if h2 else 10.5, "006357" if h1 or h2 else "293D3B", h1 or h2)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()
