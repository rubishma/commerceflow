"""API and fixture tests; each test uses a disposable database and no model service."""
import csv
import io
import json
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from backend import catalog, db, sheets
from scripts.seed import build, END, START


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CF_DB", str(tmp_path / "catalog_test.db"))
    with db.connect() as c:
        c.executescript((db.ROOT / "backend" / "schema.sql").read_text("utf8"))
    catalog.seed()
    app = FastAPI()
    app.include_router(catalog.router)
    with TestClient(app) as http:
        yield http


def source(i):
    return (db.ROOT / "data" / catalog.FILES[i-1]).read_bytes()


def upload(client, blob, action="preview", kind="products", filename="test.xlsx", mapping=None):
    return client.post(f"/api/import/{kind}/{action}",
                       files={"file": (filename, blob)}, data={"mapping": json.dumps(mapping or {})})


def csv_file(rows):
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def test_seed_integrity():
    products, orders, rivals = build()
    assert (products, orders, rivals) == build()
    assert len(products) == len(set(p["sku"] for p in products)) == 320
    assert len(set(p["category"] for p in products)) == 8
    assert len(orders) == len(set(o["order_id"] for o in orders)) == 4576
    assert len(set(o["day"] for o in orders)) == 98
    assert len(set((r["brand"], r["name"]) for r in rivals)) == 120
    assert len(rivals) == len(set((r["brand"], r["name"], r["day"]) for r in rivals)) == 3521
    goods = {p["sku"]: p for p in products}
    sold = Counter()
    for row in orders:
        p = goods[row["sku"]]
        assert p["listed"] <= row["day"] <= END.isoformat()
        assert p["cost"] < row["price"] <= p["price"]
        assert Decimal(str(row["price"]))*row["qty"] == Decimal(str(row["amount"]))
        if row["status"] == "已完成":
            sold[row["sku"]] += row["qty"]
    assert set(o["status"] for o in orders) == set(catalog.ORDER_STATUSES)
    for r in rivals:
        assert r["listed"] <= r["day"] <= END.isoformat()
        assert 0 < r["promo"] <= r["price"]
        if r["activity"] == "无":
            assert r["promo"] == r["price"]
    inventory = load_workbook(io.BytesIO(source(6))).active
    for sku, _, initial, net, final, day in inventory.iter_rows(min_row=2, values_only=True):
        assert net == sold[sku] and initial-net == final == goods[sku]["stock"]
        assert day.date() == END


def test_download_template_and_examples(client):
    for n in range(1, 8):
        download = client.get(f"/api/files/{n}")
        assert download.status_code == 200 and download.content == source(n)
        book = load_workbook(io.BytesIO(download.content))
        sheet = book.active
        assert sheet.freeze_panes == "B2" and sheet.auto_filter.ref
        assert len(sheet.conditional_formatting) and "字段说明" in book.sheetnames
        if n == 7:
            assert sheet["H2"].data_type == "f"
            assert "E101-F101-G101" in sheet["H101"].value
    assert client.get("/api/files/0").status_code == 404
    assert upload(client, source(1)).json()["total"] == 0


def test_preview_commit_duplicates_and_errors(client):
    result = upload(client, source(3)).json()
    assert [result[k] for k in ("total", "valid", "blocked", "warnings")] == [15, 4, 11, 4]
    assert result["rows"][3]["row"] == 5 and "库存" in str(result["rows"][3]["errors"])
    assert result["rows"][6]["data"]["name"].strip() == result["rows"][6]["data"]["name"]
    issues = load_workbook(io.BytesIO(upload(client, source(3), "errors").content)).active
    assert issues.max_row == 16 and issues["A5"].value == 5
    assert client.get("/api/products").json()["total"] == 320
    valid = upload(client, source(2), "commit").json()
    assert valid["imported"] == 10 and valid["skus"][0] == "CF-0321"
    repeat = upload(client, source(2), "commit").json()
    assert repeat["imported"] == 0 and repeat["blocked"] == 10
    assert client.get("/api/products").json()["total"] == 330
    with db.connect() as c:
        assert c.execute("SELECT blocked FROM imports WHERE kind='products'").fetchone()[0] == 10


def test_concurrent_import_is_idempotent(client):
    def commit(_):
        return upload(client, source(2), "commit").json()["imported"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(commit, [1, 2])) == [0, 10]


def test_import_rolls_back(client):
    with db.connect() as c:
        c.execute("""CREATE TRIGGER test_failure BEFORE INSERT ON products WHEN new.sku='CF-0325'
                     BEGIN SELECT RAISE(ABORT, '模拟中途异常'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        upload(client, source(2), "commit")
    assert client.get("/api/products").json()["total"] == 320


def test_sort_filter_update_export(client):
    page = client.get("/api/products?category=桌面收纳&status=在售&page=2&size=4&sort=price&desc=true").json()
    assert len(page["items"]) == 4 and page["total"] == 40
    prices = [item["price"] for item in page["items"]]
    assert sorted(prices, reverse=True) == prices
    assert client.get("/api/products?sort=bad").status_code == 400
    path = "/api/products/CF-0001"
    assert client.put(path, json={"stock": -1}).status_code == 400
    assert client.put(path, json={"sku": "other"}).status_code == 400
    assert client.put(path, json={"price": "NaN"}).status_code == 400
    assert client.put(path, json={"category": "创意灯具"}).status_code == 400
    edited = client.put(path, json={"note": "=1+1", "price": 1, "stock": 0}).json()
    assert len(edited["warnings"]) == 2
    found = client.get("/api/products?q=cf-0001").json()["items"]
    assert len(found) == 1 and found[0]["stock"] == 0
    export = client.get("/api/products/export?skus=CF-0001,CF-0002")
    out = load_workbook(io.BytesIO(export.content)).active
    assert out.max_row == 3 and out["R2"].data_type == "s" and out["R2"].value == "=1+1"


def test_csv_mapping_and_input_limits(client):
    fields = list(catalog.FIELDS["products"].values())
    fields[1] = "展示名称"
    record = list(client.get("/api/products").json()["items"][0].values())
    record[0], record[-1] = "cf-new", "+123"
    data = csv_file([fields, record])
    result = upload(client, data, "commit", filename="catalog.csv", mapping={"name": "展示名称"}).json()
    assert result["skus"] == ["CF-NEW"] and result["warnings"] == 1
    assert upload(client, data, filename="catalog.csv", mapping={"name": "虚假列"}).status_code == 400
    assert upload(client, data, filename="catalog.exe").status_code == 400
    assert upload(client, b"not a workbook").status_code == 400
    assert upload(client, b"x"*(sheets.MAX_BYTES+1), filename="large.csv").status_code == 400
    assert upload(client, b"a,b,a\n1,2,3", filename="bad.csv").status_code == 400
    book = Workbook()
    book.active.append(["SKU"])
    book.active.append(["=2+2"])
    test = io.BytesIO()
    book.save(test)
    assert upload(client, test.getvalue()).status_code == 400


@pytest.mark.parametrize("number,kind", [(4, "competitors"), (5, "orders")])
def test_incremental_import(client, number, kind):
    book = load_workbook(io.BytesIO(source(number)), read_only=True)
    new = list(book["新增样例"].values)
    sample = sheets.xlsx(new[0], new[1:])
    result = upload(client, sample, "commit", kind).json()
    assert result["imported"] == len(new)-1 > 0
    again = upload(client, sample, "commit", kind).json()
    assert again["blocked"] == len(new)-1 and not again["imported"]


def test_order_amount_sku_and_date(client):
    keys = catalog.FIELDS["orders"]
    rows = [["a", "CF-0001", END.isoformat(), 3, .1, .3, "已完成"],
            ["b", "CF-0001", END.isoformat(), 3, .1, .31, "已完成"],
            ["c", "CF-X", END.isoformat(), 1, 1, 1, "已退款"],
            ["d", "CF-0001", "2020-01-01", 1, 1, 1, "已取消"]]
    result = upload(client, sheets.xlsx(keys.values(), rows), "commit", "orders").json()
    assert result["imported"] == 1 and result["blocked"] == 3

