"""流程、统计边界、重试、JSON 和交付文件。所有测试使用隔离数据库。"""
from io import BytesIO
import json
import sqlite3

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend import content_store, db, flows
from backend.flows_spec import SPEC, file_path, make_workflow


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CF_DB", str(tmp_path / "flows.db"))
    monkeypatch.setenv("CF_AI_MODE", "offline")
    db.init()
    with db.connect() as c:
        content_store.init(c)
    app = FastAPI()
    app.include_router(flows.router)
    with TestClient(app) as api:
        yield api


def sample():
    with db.connect() as c:
        c.executemany("INSERT INTO products(sku,name,category,stock,price) VALUES(?,?,?,?,?)",
                      [("A", "铁艺灯", "照明", 5, 95.0), ("B", "磨砂灯", "照明", 151, 105.0)])
        c.executemany("INSERT INTO orders VALUES(?,?,?,?,?,?,?)", [
            ("1", "A", "2026-01-30", 1, 100, 100, "已完成"),
            ("2", "A", "2026-02-01", 1, 10.01, 10.01, "已完成"),
            ("3", "A", "2026-01-31", 6, 10.99, 65.94, "已完成"),
            ("4", "B", "2026-01-31", 1, 100, 100, "已取消"),
            ("5", "B", "2026-01-31", 1, 100, 100, "已退款")])
        c.executemany("INSERT INTO competitors VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
            ("甲", "灯", "照明", 100, 100, 10, 1, "圆形、暖色", "2026-01-01", "无", "2026-01-02"),
            ("甲", "灯", "照明", 100, 85, 11, 2, "圆形、暖色", "2026-01-01", "立减", "2026-02-01"),
            ("乙", "灯", "照明", 35, 35, 12, 2, "圆形", "2026-01-31", "无", "2026-01-31")])


def test_orders_and_edit_export(client):
    sample()
    with pytest.raises(sqlite3.IntegrityError), db.connect() as c:
        c.execute("INSERT INTO orders SELECT * FROM orders WHERE order_id='1'")
    r = client.post("/api/reports", json={"start": "2026-01-31", "end": "2026-02-01"})
    assert r.status_code == 200, r.text
    m = r.json()["metrics"]
    assert (m["orders"], m["units"], m["revenue"]) == (2, 7, 75.95)
    assert m["refunds"] == m["cancelled"] == 1 and m["refunded"] == 100
    assert m["amount_mom"] == -24.05 and m["orders_mom"] == 100
    assert m["top"][0]["sku"] == "A" and len(m["top"]) == 1
    assert m["low"] == m["high"] == 1 and m["changes"] == 1
    assert client.get("/api/reports").json()["latest"]["id"] == r.json()["id"]
    path = f"/api/reports/{r.json()['id']}"
    body = "# 月末盘点\n\n=1+2\n\n复核库存"
    assert client.put(path, json=dict(markdown=body)).json()["metrics"] == m
    assert client.get(path+"/export?fmt=md").content.decode("utf-8") == body
    word = Document(BytesIO(client.get(path+"/export?fmt=docx").content))
    assert "复核库存" in [p.text for p in word.paragraphs]
    sheet = load_workbook(BytesIO(client.get(path+"/export?fmt=xlsx").content)).active
    assert sheet.freeze_panes and sheet.auto_filter.ref
    assert any(cell.value == "=1+2" and cell.data_type == "s" for cell in sheet["C"])
    assert client.put(path, json=dict(markdown="\x00")).status_code == 422


def test_inventory_market(client):
    sample()
    result = client.get("/api/market?category=照明").json()
    assert result["count"] == 2 and result["new_count"] == 1
    assert result["avg"] == 60 and result["own_avg"] == 100
    assert result["comparison"][0]["diff"] == 40
    assert result["promo_rate"] == 50 and result["features"][0]["name"] == "圆形"
    assert result["items"][0]["alert"] and result["items"][0]["change"] == -15
    assert result["items"][1]["change"] is None
    assert sum(i["count"] for i in result["bands"]) == 2
    assert len(client.get("/api/market/history?brand=甲&name=灯").json()["items"]) == 2
    file = load_workbook(BytesIO(client.get("/api/market/export").content))
    assert file.active.max_row == 3 and len(file.sheetnames) == 2
    rows = client.get("/api/inventory?days=7").json()["items"]
    assert rows[0]["sales"] == 8 and rows[0]["days"] == 4.38 and rows[0]["alert"] == "低库存"
    assert rows[1]["days"] is None and rows[1]["alert"] == "高库存"


def test_empty_and_zero_base(client):
    assert client.get("/api/market").json()["avg"] is None
    assert client.get("/api/reports").json()["latest"] is None
    assert client.get("/api/inventory").json()["items"] == []
    assert client.get("/api/flows").json()["runs"] == []
    empty = client.post("/api/reports", json={}).json()
    assert empty["metrics"]["amount_mom"] is None and "未录入" in empty["markdown"]
    sample()
    no_prior = client.post("/api/reports", json={"start": "2026-01-01", "end": "2026-02-01"}).json()
    assert no_prior["metrics"]["prior"]["orders"] == 0
    assert no_prior["metrics"]["orders_mom"] is None
    assert client.get("/api/market?start=2026-02-30").status_code == 422
    assert client.get("/api/inventory?days=0").status_code == 422
    assert client.post("/api/reports", json={"start": "2026-02-02", "end": "2026-02-01"}).status_code == 422
    assert client.post("/api/flows/A/run", json={"key": "fake"}).status_code == 422
    assert client.get("/api/flows/run/123").status_code == 404


@pytest.mark.parametrize("kind", list("ABCDE"))
def test_n8n_graph(kind, client):
    graph = json.loads(file_path(kind).read_text("utf8"))
    assert graph == make_workflow(kind) == client.get(f"/api/flows/{kind}/download").json()
    nodes = graph["nodes"]
    assert len(nodes) == len(SPEC[kind]["steps"]) + 3
    assert all("credentials" not in n for n in nodes)
    for before, after in zip(nodes, nodes[1:]):
        assert graph["connections"][before["name"]]["main"][0][0]["node"] == after["name"]
    for stage, node in enumerate(nodes[3:], 1):
        assert node["parameters"]["url"].endswith("/steps/" + str(stage))


def external_steps(client, kind, payload):
    prefix = f"/api/flows/n8n/{kind}"
    start = client.post(prefix + "/start", json=payload)
    assert start.status_code == 200, start.text
    run = start.json()["id"]
    assert client.post(prefix + "/start", json=payload).status_code == 409
    assert client.post(f"{prefix}/{run}/steps/2").status_code == 409
    for step in range(1, len(SPEC[kind]["steps"])+1):
        res = client.post(f"{prefix}/{run}/steps/{step}")
        assert res.status_code == 200, res.text
        assert client.post(f"{prefix}/{run}/steps/{step}").status_code == 409
    details = client.get(f"/api/flows/run/{run}").json()
    assert details["status"] == "成功" and details["stage"] == len(SPEC[kind]["steps"])
    assert all(n["status"] == "成功" and n["ms"] >= 0 for n in details["nodes"])
    assert client.post(f"/api/flows/run/{run}/retry").status_code == 409
    return details["output"]


def test_external_steps_and_seed(client):
    sample()
    flows.seed()
    assert len(client.get("/api/flows").json()["runs"]) == 3
    for k in "BCE":
        out = external_steps(client, k, SPEC[k]["example"])
        if k in "BE":
            assert out["alert_count"] == len(client.get(f"/api/alerts?kind={k}").json()["items"]) > 0
        else:
            assert client.get(f"/api/reports/{out['report_id']}").json()["metrics"]["orders"] == 3


def test_failure_retry_recovery(client, monkeypatch):
    sample()
    original = flows.business_step

    def interrupt(kind, stage, state):
        if stage == 3:
            raise ValueError("本地模拟中断 sk-for-test")
        return original(kind, stage, state)

    monkeypatch.setattr(flows, "business_step", interrupt)
    run = client.post("/api/flows/B/run", json={}).json()["id"]
    info = client.get(f"/api/flows/run/{run}").json()
    assert info["status"] == "失败" and info["stage"] == 3 and "sk-for-test" not in info["error"]
    assert not client.get("/api/alerts?kind=B").json()["items"]
    monkeypatch.setattr(flows, "business_step", original)
    retried = client.post(f"/api/flows/run/{run}/retry", json={}).json()
    assert retried["retry_of"] == run
    assert client.get(f"/api/flows/run/{retried['id']}").json()["status"] == "成功"
    abandoned = flows.new_run("E", {}, "n8n")
    assert flows.busy()
    flows.recover()
    assert not flows.busy() and flows.details(abandoned)["status"] == "失败"


def test_batch_logging(client):
    run = flows.new_run("A", {"skus": ["A"]})
    for stage in range(1, 9):
        flows.log_step(run, stage, {"n": stage}, 1)
    row = flows.details(run)
    assert row["status"] == "成功" and row["ms"] == 8 and row["nodes"][4]["input"] == {"n": 4}



def test_demo_all_five_workflows(client):
    """跑真实分步 API 和离线生成器，无网络或外部 n8n 依赖。"""
    from backend import catalog, content
    from scripts.seed import build
    with db.connect() as c:
        for kind, rows in zip(("products", "orders", "competitors"), build()):
            catalog.insert(c, kind, rows)
    content.seed()
    output = {}
    for kind in "ABCDE":
        output[kind] = external_steps(client, kind, SPEC[kind]["example"])
    assert output["A"]["count"] == 10 and output["D"]["count"] == 1
    assert output["B"]["count"] >= 100 and output["E"]["count"] >= 300
    assert output["C"]["orders"] > 0
    with db.connect() as c:
        assert c.execute("SELECT count(*) FROM contents WHERE status='待审核' AND seed=0").fetchone()[0] == 11
        assert c.execute("SELECT count(*) FROM ai_calls").fetchone()[0] == 0
    # 一条错误不妨碍另一条提交；重试只应处理失败 SKU。
    mixed = client.post("/api/flows/A/run", json={"skus": ["CF-0002", "CF-MISSING"]}).json()
    detail = flows.details(mixed["id"])
    assert detail["status"] == "失败" and detail["output"]["count"] == 1
    retry = client.post(f"/api/flows/run/{mixed['id']}/retry", json={}).json()
    assert retry["input"] == {"skus": ["CF-MISSING"]}
    assert flows.details(retry["id"])["status"] == "失败"
    with db.connect() as c:
        assert c.execute("SELECT count(*) FROM contents WHERE status='待审核' AND seed=0").fetchone()[0] == 12



def test_exports_saved_snapshots(client):
    sample()
    flows.seed()
    with db.connect() as c:
        c.execute("UPDATE competitors SET price=200,promo=200")
        c.execute("UPDATE products SET stock=0")
    for row in flows.flows()["runs"]:
        file = client.get(f"/api/flows/run/{row['id']}/result.xlsx")
        assert file.status_code == 200
        book = load_workbook(BytesIO(file.content))
        sheet = book.active
        if row["kind"] == "E":
            assert sorted(v[2] for v in list(sheet.values)[1:]) == [5, 151]
        elif row["kind"] == "B":
            assert sorted(v[5] for v in list(sheet.values)[1:]) == [35, 85]
        else:
            assert sheet["C3"].value == 175.95
    assert client.get("/api/market?start=20260101").status_code == 422


def test_interrupted_after_draft_was_saved(client):
    from backend import catalog, content
    from scripts.seed import build
    with db.connect() as c:
        catalog.insert(c, "products", build()[0][:6])
    content.seed()
    run = flows.new_run("A", {"skus": ["CF-0001"]}, "n8n")
    for idx in range(1, 8):
        flows.advance(run, idx, "A")
    flows.recover()
    assert flows.details(run)["status"] == "失败"
    res = client.post(f"/api/flows/run/{run}/retry")
    assert res.status_code == 409 and "已经写入" in res.json()["detail"]

