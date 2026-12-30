"""同一批虚构输入用于 1.0 复现与 1.1 回归。端点只挂载本地导入模块。"""
import csv
import io
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from backend import catalog, db, sheets

HEADERS = ["订单号", "SKU", "订单日期", "数量", "成交单价", "订单金额", "订单状态"]
REFUND_ROWS = [
    ["R-1", "X1", "2026-01-31", 3, .10, .30, "已完成", 0],
    ["R-2", "X1", "2026-02-01", 3, .10, .30, "已退款", .30],
    ["R-3", "X1", "2026-02-01", 3, .10, .30, "已取消", None],
    ["R-4", "X1", "2026-02-01", 3, .10, .30, "已退款", .29],
    ["R-5", "X1", "2026-02-01", 3, .10, .30, "已退款", .31],
    ["R-6", "X1", "2026-02-01", 3, .10, .30, "已完成", .30],
    ["R-7", "X1", "2026-02-01", 3, .10, .30, "已取消", .30],
    ["R-8", "X1", "2026-02-01", 3, .10, .30, "已退款", "NaN"],
    ["R-9", "X1", "2026-02-01", 3, .10, .30, "已退款", -.3],
    ["R-10", "X1", "2026-02-01", 3, .10, .30, "已退款", .301],
    ["R-11", "X1", "2026-02-01", 3, .10, .30, "已退款", 0],
    ["R-12", "X1", "2026-02-01", 3, .10, .30, "已退款", None],
    ["R-13", "X1", "2026-02-01", 3, .10, .31, "已退款", .31],
]


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CF_DB", str(tmp_path / "edge.db"))
    monkeypatch.setenv("CF_AI_MODE", "offline")
    with db.connect() as c:
        c.executescript((db.ROOT / "backend/schema.sql").read_text("utf8"))
        c.execute("""INSERT INTO products VALUES
                   ('X1','云屿盒','测试品牌','桌面收纳','收纳盒','ABS','绿色','10 cm',10,0.05,0.1,3,
                   '书桌','学生','圆角','2026-01-01','在售','')""")
    app = FastAPI()
    app.include_router(catalog.router)
    with TestClient(app, raise_server_exceptions=False) as http:
        yield http


def upload(client, blob, action="commit", kind="orders", ext="xlsx", mapping="{}"):
    return client.post(f"/api/import/{kind}/{action}", files={"file": ("sample."+ext, blob)},
                       data={"mapping": mapping})


def test_refund_reconciliation(client):
    blob = sheets.xlsx(HEADERS+["退款金额"], REFUND_ROWS)
    preview = upload(client, blob, "preview").json()
    result = upload(client, blob).json()
    with db.connect() as c:
        sums = list(map(tuple, c.execute(
            "SELECT status,count(*),ROUND(SUM(amount),2) FROM orders GROUP BY status ORDER BY status")))
    print("refund: imported,blocked,groups", result["imported"], result["blocked"], sums)
    assert result["imported"] == preview["valid"] == 3
    assert result["blocked"] == preview["blocked"] == 10
    assert {r[0]: r[1:] for r in sums} == {s: (1, .30) for s in catalog.ORDER_STATUSES}
    assert "部分退款" in str(result["rows"][3]["errors"])
    assert "订单金额" in str(result["rows"][4]["errors"])
    issue_file = upload(client, blob, "errors")
    assert load_workbook(io.BytesIO(issue_file.content)).active["K1"].value == "退款金额"


def test_no_refund_column_legacy_contract_and_duplicates(client):
    rows = [r[:7] for r in REFUND_ROWS[:3]]
    result = upload(client, sheets.xlsx(HEADERS, rows)).json()
    assert result["imported"] == 3
    replay = upload(client, sheets.xlsx(HEADERS, rows)).json()
    assert replay["imported"] == 0 and replay["blocked"] == 3
    rows[0][-1] = "已退款"
    changed = upload(client, sheets.xlsx(HEADERS, rows[:1])).json()
    assert changed["blocked"] == 1
    with db.connect() as c:
        assert c.execute("SELECT status FROM orders WHERE order_id='R-1'").fetchone()[0] == "已完成"


def test_ignored_database_row_does_not_report_success(client):
    with db.connect() as c:
        c.execute("INSERT INTO imports VALUES ('orders',1,0,1,'previous')")
        c.execute("""CREATE TRIGGER simulate_ignore BEFORE INSERT ON orders WHEN NEW.order_id='R-2'
                     BEGIN SELECT RAISE(IGNORE); END""")
    response = upload(client, sheets.xlsx(HEADERS, [r[:7] for r in REFUND_ROWS[:3]]))
    with db.connect() as c:
        stored = c.execute("SELECT count(*) FROM orders").fetchone()[0]
        unchanged = c.execute("SELECT updated FROM imports WHERE kind='orders'").fetchone()[0] == "previous"
    claimed = response.json().get("imported") if response.status_code == 200 else None
    print("ignored row: HTTP,claimed,stored,stats_unchanged", response.status_code, claimed, stored, unchanged)
    assert response.status_code == 409 and stored == 0 and unchanged


def test_excel_error_cell_is_not_a_fact(client):
    book = Workbook()
    sheet = book.active
    sheet.append(list(catalog.FIELDS["products"].values()))
    with db.connect() as c:
        row = list(c.execute("SELECT * FROM products").fetchone())
    for index, value in enumerate(["#N/A", "#DIV/0!", "#VALUE!", "零件收纳盒"]):
        row[0], row[1] = f"TEST-{index}", value
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    result = upload(client, out.getvalue(), kind="products").json()
    print("excel error cells: imported,blocked", result["imported"], result["blocked"])
    assert result["imported"] == 1 and result["blocked"] == 3
    assert "商品名称" in str(result["rows"][0]["errors"])


def test_non_finite_prices_and_wrong_totals(client):
    values = ["NaN", "inf", "-inf", "1e2", "-0", "0.001", True, "", "0.11", 0.1]
    rows = [[f"B-{i}", "X1", "2026-02-01", 3, v, .30, "已完成"] for i, v in enumerate(values)]
    result = upload(client, sheets.xlsx(HEADERS, rows)).json()
    print("bad prices: imported,blocked", result["imported"], result["blocked"])
    assert result["imported"] == 1 and result["blocked"] == 9


def test_long_invalid_csv_value(client):
    stream = io.StringIO()
    csv.writer(stream).writerows([HEADERS, ["TOOLONG", "X1", "2026-01-31", 1, "9"*33000, 1, "已完成"]])
    blob = stream.getvalue().encode()
    response = upload(client, blob, action="errors", ext="csv")
    print("CSV 33000 digits: error export HTTP", response.status_code)
    assert response.status_code == 400 and "32767" in response.json()["detail"]
    assert upload(client, blob, action="preview", ext="csv").status_code == 400
    assert upload(client, blob, ext="csv").status_code == 400


def test_amount_boundary_and_blank_cents(client):
    rows = [
        ["C1", "X1", "2026-02-01", 3, "0.01", "0.03", "已退款", "0.03"],
        ["C2", "X1", "2026-02-01", 3, "0.01", "0.03", "已完成", "-0.01"],
        ["C3", "X1", "2026-02-01", 3, "0.01", "0", "已退款", "0"],
        ["C4", "X1", "2026-02-01", 3, "0.01", "0.02", "已完成", ""],
    ]
    result = upload(client, sheets.xlsx(HEADERS+["退款金额（元）"], rows)).json()
    print("one cent cases: imported,blocked",result["imported"],result["blocked"])
    assert result["imported"] == 1 and result["blocked"] == 3


def test_refund_mapping_and_header_ambiguity(client):
    blob = sheets.xlsx(HEADERS+["退款金额"], REFUND_ROWS[3:4])
    assert upload(client, blob, mapping='{"refund":""}').status_code == 400
    renamed = sheets.xlsx(HEADERS+["退回金额"], REFUND_ROWS[3:4])
    assert upload(client, renamed, mapping='{"refund":"退回金额"}').json()["blocked"] == 1
    ambiguous = sheets.xlsx(HEADERS+["退款金额", "refund"], [REFUND_ROWS[1]+[.29]])
    assert upload(client, ambiguous).status_code == 400

