"""固定种子的虚拟家居店。以独立脚本或由 backend.catalog.seed 调用。"""
import argparse
import random
import sys
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import catalog, db, sheets
from backend.catalog import CATEGORIES, FIELDS, FILES, STATUSES

END = date(2026, 12, 27)
START = END - timedelta(days=97)
SEED = 180428
COLORS = ["松针绿", "杏仁白", "栗棕色", "烟灰色", "湖蓝色", "蜜桃色"]
# 品类内的五个系列与 CATEGORIES 的二级分类顺序对应。
# 规格为宽、深、高（厘米），重量单位为克，价格为元。
STYLES = [
    ("书房", "桌面整理爱好者", [
        ("云屿", "ABS", (16, 10, 8), 210, 29, "分格收纳、圆角盒身"),
        ("留白", "铁艺", (9, 9, 11), 155, 22, "直筒开口、镂空筒身"),
        ("森间", "竹木", (35, 18, 25), 1180, 92, "双层置物、开放取放"),
        ("云窗", "ABS", (28, 12, 11), 330, 39, "侧边出线、上盖可取"),
        ("清砚", "竹木", (24, 15, 3), 270, 32, "浅边围合、椭圆轮廓"),
    ]),
    ("客厅", "软装爱好者", [
        ("溪石", "陶瓷", (12, 12, 18), 540, 62, "窄口插花、釉面瓶身"),
        ("远山", "原木", (16, 2, 21), 270, 35, "背板可拆、横竖摆放"),
        ("云丘", "树脂", (15, 6, 12), 340, 48, "山形轮廓、平底设计"),
        ("暮织", "棉绳", (25, 2, 40), 160, 49, "手结纹理、流苏垂坠"),
        ("谷雨", "陶土", (16, 16, 14), 680, 36, "底部排水、配套托碟"),
    ]),
    ("阅读角", "氛围布置爱好者", [
        ("晚风", "铝合金", (16, 18, 36), 820, 139, "旋转灯头、按键开关"),
        ("新月", "硅胶", (11, 11, 13), 215, 55, "月牙造型、轻触开关"),
        ("岸边", "铁艺", (15, 20, 23), 710, 128, "壁面固定、弧形灯罩"),
        ("秋影", "铁艺与亚麻", (35, 35, 140), 3850, 269, "布艺灯罩、脚踏开关"),
        ("林下", "藤编", (32, 32, 26), 920, 189, "藤编纹理、吊线安装"),
    ]),
    ("家庭厨房", "日常下厨人群", [
        ("微盐", "玻璃", (8, 8, 12), 220, 26, "透明罐身、配套量勺"),
        ("小泉", "不锈钢", (26, 21, 12), 330, 43, "网面沥水、双侧提手"),
        ("麦田", "棉麻", (38, 28, 0.5), 90, 18, "织物纹理、包边缝线"),
        ("枝头", "竹木", (18, 18, 30), 370, 42, "枝状挂杆、圆形底座"),
        ("叶脉", "硅胶", (16, 16, 1), 105, 16, "表面凹纹、挂孔设计"),
    ]),
    ("日常家居", "小户型住户", [
        ("方隅", "竹木", (20, 12, 10), 320, 30, "顶部抽取、滑动底盖"),
        ("细枝", "原木", (40, 2, 21), 115, 19, "弧面肩托、两侧凹槽"),
        ("豆点", "铝合金", (6, 5, 6), 72, 16, "螺钉固定、圆头挂点"),
        ("折影", "棉麻", (32, 32, 48), 490, 55, "双侧提手、折叠篮身"),
        ("听雨", "铁艺", (24, 20, 43), 1060, 76, "底部接水、伞位分隔"),
    ]),
    ("办公桌", "学生及上班族", [
        ("信笺", "PP", (23, 2, 31), 180, 15, "侧面标签、内置压夹"),
        ("页岸", "钢板", (12, 15, 18), 445, 28, "直角支撑、成对摆放"),
        ("原野", "橡胶与织布", (26, 21, 0.4), 170, 24, "缝线包边、布面纹理"),
        ("晨记", "纸张", (8, 8, 1), 75, 12, "方形纸页、背面带胶"),
        ("分序", "铁艺", (26, 33, 8), 550, 42, "侧边开口、网面托底"),
    ]),
    ("复古客厅", "复古收藏爱好者", [
        ("旧时", "原木", (19, 7, 21), 710, 118, "指针表盘、木纹外框"),
        ("藏珍", "绒布与木材", (17, 12, 8), 350, 69, "绒布内衬、分格放置"),
        ("暮光", "黄铜", (9, 9, 19), 295, 83, "高脚造型、圆形托碟"),
        ("琥珀", "玻璃", (24, 24, 8), 810, 59, "浮雕纹理、宽口盘身"),
        ("时光", "铁艺与玻璃", (38, 3, 45), 1750, 129, "拱形镜面、背部挂孔"),
    ]),
    ("浴室", "家庭用户", [
        ("雾岛", "PP", (13, 9, 4), 82, 15, "双层沥水、托盘可拆"),
        ("浅湾", "陶瓷", (8, 8, 11), 248, 23, "弧形杯把、釉面杯身"),
        ("水岸", "铝合金", (43, 10, 8), 390, 55, "双杆分层、壁面安装"),
        ("晨露", "ABS", (15, 7, 11), 125, 22, "分孔取放、底托可拆"),
        ("细浪", "棉绒", (60, 40, 1), 430, 45, "绒面织物、包边设计"),
    ]),
]


def money(x):
    return float(Decimal(str(x)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def product(index, rng):
    category = list(CATEGORIES)[index % 8]
    model, variant = (index // 8) % 5, index // 40
    scene, audience, styles = STYLES[index % 8]
    name, material, sizes, weight, price, features = styles[model]
    sub = CATEGORIES[category][model]
    large = variant % 2
    color = COLORS[variant//2]
    size = "×".join(f"{x * (1.17 if large else 1):.1f}".removesuffix(".0") for x in sizes) + " cm"
    retail = money(price*(1 + large*.18 + rng.uniform(-.05, .05)))
    stock = rng.randint(12, 103)
    if index % 13 == 0:
        stock = rng.randint(0, 4)
    elif index % 17 == 0:
        stock = rng.randint(155, 220)
    return dict(sku=f"CF-{index+1:04}", name=f"{name}{sub}", brand="木禾日用",
                category=category, subcategory=sub, material=material, color=color,
                size=size, weight=round(weight*(1 + large*.28)),
                cost=money(retail*rng.uniform(.40, .65)), price=retail, stock=stock,
                scene=scene, audience=audience, features=features,
                listed=(START - timedelta(days=rng.randrange(2, 120))).isoformat()
                if index < 320 else END.isoformat(), status="在售" if index < 320 else "待上架",
                note="")


def sales(goods, rng, days):
    weights = [3 if i % 7 == 0 else 1 for i in range(len(goods))]
    for day in days:
        promo = (day.month, day.day) in {(10, 1), (11, 11), (12, 12), (12, 25)}
        count = rng.randint(33, 52) + 8*(day.weekday() >= 5) + 41*promo
        for index, p in enumerate(rng.choices(goods, weights=weights, k=count)):
            status = rng.choices(catalog.ORDER_STATUSES, weights=[92, 5, 3])[0]
            qty = rng.choices([1, 2, 3], weights=[84, 13, 3])[0]
            price = money(p["price"]*(0.82 if promo else rng.choice([1, 1, 1, .95])))
            yield dict(order_id=f"M{day:%Y%m%d}{index+1:04}", sku=p["sku"], day=day.isoformat(),
                       qty=qty, price=price, amount=money(price*qty), status=status)


def competitors(goods, rng):
    for i in range(120):
        p = goods[i]
        brand = ["拾光小家", "晚禾居", "青屿集", "见山生活", "南栖社"][(i//40+i) % 5]
        name = ["朝露", "溪谷", "林风"][i//40] + p["subcategory"]
        base = money(p["price"]*rng.uniform(.75, 1.33))
        listed = (START - timedelta(days=rng.randint(5, 180)) if i < 92
                  else START + timedelta(days=min(97, 18+(i-92)*3)))
        reviews = rng.randint(5, 95) if listed < START else 0
        for offset in range(99):
            day = START + timedelta(days=offset)
            if day < listed or (offset < 77 and offset % 7 != 0):
                continue
            price = money(base*rng.uniform(.975, 1.025))
            activity = "无"
            if (day.month, day.day) in {(11, 11), (12, 12), (12, 25)}:
                activity = "节日折扣"
            elif offset >= 95 and i % 11 == 0:
                activity = "限时直降"
            elif (offset+i) % 9 == 0:
                activity = "会员日"
            promo = money(price*{"无": 1, "会员日": .93, "限时直降": .72, "节日折扣": .82}[activity])
            units = rng.randint(9, 87)*(2 if activity != "无" else 1)
            if (day-listed).days < 7:
                units = max(1, int(units*((day-listed).days + 1)/7))
            reviews += rng.randint(0, min(6, units))
            yield dict(brand=brand, name=name, category=p["category"], price=price,
                       promo=promo, sales=units, reviews=reviews, features=p["features"],
                       listed=listed.isoformat(), activity=activity, day=day.isoformat())


def build():
    rng = random.Random(SEED)
    goods = [product(i, rng) for i in range(320)]
    orders = list(sales(goods, rng, [START + timedelta(days=n) for n in range(98)]))
    peers = [row for row in competitors(goods, random.Random(SEED+1)) if row["day"] <= END.isoformat()]
    return goods, orders, sorted(peers, key=lambda r: (r["day"], r["brand"], r["name"]))


def anomalies(goods, normal):
    bad = [row.copy() for row in normal] + [dict(row, sku=f"CF-X{n}") for n, row in enumerate(normal[:5])]
    bad[0].update(sku=goods[0]["sku"])
    bad[1].update(name="")
    bad[2].update(cost="待核对")
    bad[3].update(stock=-9)
    bad[4].update(listed="2026-02-30")
    bad[5].update(subcategory="挂饰")
    bad[6].update(name="  "+bad[6]["name"]+" ")
    bad[7].update(sku=bad[8]["sku"])
    bad[9].update(price=1)
    bad[10].update(price=999)
    bad[11] = dict(goods[2], sku="CF-X1")
    bad[12].update(weight="")
    bad[13].update(sku="")
    bad[14].update(stock=3.7)
    return bad


def product_rules(ws, n):
    sheets.rule(ws, f"A2:A{n}", f'AND(A2<>"",COUNTIF($A$2:$A${n},A2)>1)')
    sheets.rule(ws, f"L2:L{n}", 'AND(L2<>"",OR(L2<0,IFERROR(MOD(L2,1)<>0,TRUE)))')
    sheets.rule(ws, f"K2:K{n}", 'AND(K2<>"",K2<J2)', "FFE4C7")
    sheets.rule(ws, f"B2:B{n}", 'AND(A2<>"",B2="")')
    sheets.rule(ws, f"P2:P{n}", 'AND(A2<>"",OR(P2="",ISTEXT(P2)))')


def order_rules(ws, n):
    sheets.rule(ws, f"G2:G{n}", 'G2="已退款"', "FFE4C7")
    sheets.rule(ws, f"G2:G{n}", 'G2="已取消"', "E5EBEC")
    sheets.rule(ws, f"F2:F{n}", "ROUND(D2*E2,2)<>F2")


def peer_rules(ws, n):
    sheets.rule(ws, f"E2:E{n}", "E2<=D2*0.85", "FFE4C7")


def stock_rules(ws, n):
    sheets.rule(ws, f"E2:E{n}", "E2<5")
    sheets.rule(ws, f"E2:E{n}", "E2>=150", "FFE4C7")


def timer_rules(ws, n):
    for row in range(2, n+1):
        ws[f"H{row}"] = f'=IF(COUNT(E{row}:G{row})<3,"",E{row}-F{row}-G{row})'
    sheets.rule(ws, f"H2:H{n}", 'AND(H2<>"",H2<0)', "FFE4C7")


def table(kind, rows):
    return [[r[k] for k in FIELDS[kind]] for r in rows]


PRODUCT_HELP = [
    ("填写方法", "第一行保留字段名，第二行起一款一行", "仅备注选填。首个工作表用于导入，不能使用公式。"),
    ("SKU", "文本，最多 64 位，以字母或数字开头", "字母统一大写，另支持下划线、点和短横线。不同规格分配不同 SKU。"),
    ("商品名称、品牌", "使用供应商核对后的实际名称", "木禾日用为本项目虚拟店铺。"),
    ("材质、颜色、尺寸", "逐项核实，尺寸附单位", "例如竹木、栗棕色、24×15×3 cm。"),
    ("重量", "克，正数，最多两位小数", "不带单位输入，示例 270。"),
    ("成本价、销售价", "人民币元，最多两位小数", "成本不可为负，销售价须大于零。低于成本需复核。"),
    ("库存", "当前可售件数，非负整数", "零库存可录入。订单导入不会重复扣减库存。"),
    ("适用场景、目标人群", "使用位置及面向人群", "例如书房、桌面整理爱好者。"),
    ("商品特点", "仅写可核对的结构、材质等特点", "多条用顿号分隔。未经核实的性能、测试结论不得补写。"),
    ("上架日期", "实际或拟上架日期，年-月-日", "演示限定 1900 年至今天，不接受未来日期。"),
    ("商品状态、备注", "下拉选择状态，备注选填", "在售、待上架、已下架。若存在异常，在备注补充复核情况。"),
    ("一级分类", "二级分类可选值见下方", "一级分类与二级分类须对应。"),
    *((key, "、".join(values), "请选择一项填入二级分类。") for key, values in CATEGORIES.items()),
]


def examples(goods, orders, peers, force=False):
    directory = db.ROOT / "data"
    directory.mkdir(exist_ok=True)
    if not force and all((directory / name).is_file() for name in FILES):
        return
    rng = random.Random(SEED+2)
    normal = [product(i, rng) for i in range(320, 330)]
    future = END + timedelta(days=1)
    sample_orders = list(sales(goods, rng, [future]))
    sample_peers = [r for r in competitors(goods, random.Random(SEED+1)) if r["day"] == future.isoformat()]
    sold = Counter()
    for order in orders:
        if order["status"] == "已完成":
            sold[order["sku"]] += order["qty"]

    def write(number, *args, **kwargs):
        path = directory / FILES[number-1]
        if force or not path.is_file():
            data = sheets.xlsx(*args, **kwargs)
            path.write_bytes(data)

    for number, title, records in [(1, "商品模板", []), (2, "新品资料", normal),
                                   (3, "异常测试", anomalies(goods, normal))]:
        write(number, FIELDS["products"].values(), table("products", records), title,
              notes=PRODUCT_HELP, validations={"一级分类": list(CATEGORIES), "商品状态": STATUSES},
              reserve=100 if number == 1 else 0, custom=product_rules)
    import_note = ("补录方法", "第一张表是虚拟初始数据，重复导入会被阻止", "将新增样例工作表单独另存为工作簿，即可演示次日补录。")
    write(4, FIELDS["competitors"].values(), table("competitors", peers), "竞品采集",
          extra=table("competitors", sample_peers), custom=peer_rules, notes=[
              import_note, ("品牌、商品名称", "二者共同标识一款竞品", "加上采集日期后必须唯一。"),
              ("商品分类", "填写自有商品对应的一级分类", "用于比较对应品类的价格。"),
              ("商品价格、促销价格", "人民币元，促销价格不得超过原价", "无活动时填相同价格。促销价格低于或等于原价的 85% 时突出显示。"),
              ("销量、评价数量", "近七天售出件数、截至采集日的累计评价条数", "快照之间可能重叠，不可直接跨日相加。"),
              ("商品卖点", "记录采集时可见的卖点，顿号分隔", "仅作热销特征统计，不代表自有产品有同样特点。"),
              ("上新日期、采集日期", "年-月-日，上新日期不得晚于采集日", "前 77 天按周采集，末 21 天逐日采集。"),
              ("活动类型", "填活动名称，无活动填无", "示例包括限时直降、会员日及节日折扣。")])
    write(5, FIELDS["orders"].values(), table("orders", orders), "订单明细",
          extra=table("orders", sample_orders), custom=order_rules, notes=[
              import_note, ("订单号、SKU", "订单号唯一，SKU 已在商品库登记", "采用一单一款口径，一单可购买多件。"),
              ("订单日期", "下单日期，年-月-日", f"初始经营期 {START} 至 {END}。"),
              ("数量", "正整数，件", "退款或取消仍保留原始件数，经营销量只计已完成订单。"),
              ("成交单价、订单金额", "人民币元，金额为成交单价乘数量", "单价已考虑折扣。订单金额保留退款及取消前的原始值。"),
              ("订单状态", "已完成、已退款或已取消", "已退款表示整单全额退款，保留原价便于核对。")])
    write(6, ["SKU", "商品名称", "期初库存", "期间净销量", "期末库存", "统计日期"],
          [[p["sku"], p["name"], p["stock"]+sold[p["sku"]], sold[p["sku"]], p["stock"], END]
           for p in goods], "库存对账", custom=stock_rules, notes=[
              ("SKU、商品名称", "初始虚拟商品明细，每行一款", "同款不同规格由 SKU 区分。"),
              ("期初库存", f"{START} 开始时库存，件", "根据期末库存和期间净销量反推，假设期间没有补货。"),
              ("期间净销量", "期间已完成订单的总件数", "全额退款按商品已退回处理，取消订单没有出库。"),
              ("期末库存、统计日期", f"{END} 收盘库存，件", "期初库存减去净销量。少于 5 件和不少于 150 件单独标色。")])
    write(7, ["测试日期", "批次编号", "生成模式", "商品数", "纯人工（秒）", "系统执行（秒）",
              "额外人工（秒）", "差额（秒）", "通过件数", "修改次数", "模型费用（元）", "备注"],
          [], "效率实测", custom=timer_rules, reserve=100, validations={"生成模式": ["离线规则", "真实模型"]},
          notes=[
              ("测试日期、批次编号", "每行记录一次配对测试", "核对同一组商品、质量标准与交付要求，交替测试顺序。"),
              ("生成模式", "离线规则或真实模型", "不要将离线运行记为模型调用。"),
              ("商品数、通过件数", "本批处理款数、首次通过款数", "按 SKU 去重，使用一致审核标准。"),
              ("纯人工（秒）", "人工完成同等任务的实测总耗时", "包括撰写、检查、修改和导出。没有实测时保持空白。"),
              ("系统执行（秒）", "开始至任务结束的实际等待时间", "暂停或中断请在备注中说明。"),
              ("额外人工（秒）", "自动化组执行前和执行后的人工耗时", "包含准备、检查、修改、导出等，避免与系统计时重复。"),
              ("差额（秒）", "三项计时齐全后自动计算", "纯人工耗时减去系统执行与额外人工耗时，负数表示更慢。"),
              ("修改次数", "记录人工保存次数", "同一商品可修改多次。"),
              ("模型费用（元）、备注", "按真实账单填写，无法获取时留空", "备注记录模型、任务编号、重试或意外中断。")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="初始化虚拟商品、订单、竞品数据与七个演示文件")
    parser.add_argument("--refresh-files", action="store_true", help="覆盖项目 data 目录内七个演示表，运行前请备份手动修改")
    args = parser.parse_args()
    db.init()
    catalog.seed(force=args.refresh_files)
    print("已检查基础数据与演示工作簿。各表仅在为空时初始化。")

