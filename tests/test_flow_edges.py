"""1.1 流程边界。每项使用独立离线库，既不读取也不重置日常演示库。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend import catalog, content, db, flows
from scripts.seed import build


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("CF_DB", str(tmp_path / "edge.db"))
    monkeypatch.setenv("CF_AI_MODE", "offline")
    monkeypatch.setenv("CF_AI_KEY", "")
    db.init()
    with db.connect() as c:
        catalog.insert(c, "products", build()[0][:3])
    content.seed()
    app = FastAPI()
    app.include_router(flows.router)
    app.include_router(content.router)
    with TestClient(app) as client:
        yield client
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0] == 0
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def count(table):
    with db.connect() as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.mark.parametrize("kind,payload", [("E", {"days": 7}), ("B", {"threshold": 15})])
def test_cross_source_default_exclusion(api, kind, payload):
    first = api.post(f"/api/flows/n8n/{kind}/start", json={})
    second = api.post(f"/api/flows/{kind}/run", json=payload)
    result = [first.status_code, second.status_code, count("flow_runs")]
    print("cross-source", kind, result)
    assert result == [200, 409, 1]


def test_external_replay_after_lost_response(api):
    start = "/api/flows/n8n/C/start"
    key = {"Idempotency-Key": "report-20261227-001"}
    run_id = api.post(start, json={}, headers=key).json()["id"]
    url = f"/api/flows/n8n/C/{run_id}/steps/"
    for idx in range(1, 7):
        final = api.post(url + str(idx), headers=key)
        assert final.status_code == 200
    replay = api.post(url + "6", headers=key)
    repeated = api.post(start, json={}, headers=key)
    result = [replay.status_code, repeated.json()["id"], count("flow_runs"), count("flow_nodes"), count("reports")]
    print("lost-response", result)
    assert result == [200, run_id, 1, 6, 1]
    assert replay.json() == final.json()
    assert api.post(url + "6").status_code == 409
    assert api.post(url + "6", headers={"Idempotency-Key": "other"}).status_code == 409
    assert api.post(start, json={"end": "2026-12-27"}, headers=key).status_code == 409
    assert api.post("/api/flows/C/run", json={}, headers=key).status_code == 409


def test_concurrent_local_submissions(api):
    key = {"Idempotency-Key": "single-report-100"}
    wait = Barrier(4)

    def submit(_):
        wait.wait(timeout=10)
        return api.post("/api/flows/C/run", json={}, headers=key)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))
    codes = sorted(r.status_code for r in results)
    print("concurrent", codes, count("flow_runs"), count("reports"))
    assert codes == [200]*4
    assert len({r.json()["id"] for r in results}) == count("flow_runs") == count("reports") == 1
    assert count("flow_nodes") == 6


def test_retry_when_job_already_recovering(api, monkeypatch):
    run_id = api.post("/api/flows/A/run", json={"skus": ["CF-0001", "MISSING"]}).json()["id"]
    original = flows.details(run_id)
    assert original["status"] == "失败" and original["output"]["count"] == 1
    job = original["output"]["job_id"]
    # 暂停在任务状态已提交、实际后台线程还未开始的间隙。
    monkeypatch.setattr(content, "start_batch", lambda jid: None)
    task_retry = api.post(f"/api/jobs/{job}/retry", json={})
    flow_retry = api.post(f"/api/flows/run/{run_id}/retry", json={})
    result = [task_retry.status_code, flow_retry.status_code, count("flow_runs")]
    print("job-retry", result)
    assert result == [200, 409, 1]


def test_lost_run_then_stale_recovery(api):
    flow_id = api.post("/api/flows/n8n/E/start", json={}).json()["id"]
    with db.connect() as c:
        flows._reserve(c, flows.fetch(c, flow_id), 1)
        c.execute("UPDATE flow_runs SET updated_at='2000-01-01 00:00:00' WHERE id=?", (flow_id,))
    flows.recover(stale_only=True)
    info = flows.details(flow_id)
    result = [info["status"], info["stage"], info["nodes"][0]["status"]]
    print("interrupted", result)
    assert result == ["失败", 1, "失败"]


def test_mixed_failures_match_local_and_external(api):
    payload = {"skus": ["CF-0001", "MISSING"]}
    local = api.post("/api/flows/A/run", json=payload).json()["id"]
    remote = api.post("/api/flows/n8n/A/start", json=payload).json()["id"]
    for stage in range(1, 9):
        response = api.post(f"/api/flows/n8n/A/{remote}/steps/{stage}")
        assert response.status_code == (422 if stage == 8 else 200)
    states = [flows.details(rid) for rid in [local, remote]]
    for state in states:
        out = state["output"]
        assert (state["status"], state["stage"], out["count"], out["failed"]) == ("失败", 8, 1, 1)
        assert list(out["errors"]) == ["MISSING"]
        retry = api.post(f"/api/flows/run/{state['id']}/retry", json={})
        assert retry.status_code == 200 and retry.json()["input"]["skus"] == ["MISSING"]
        assert api.post(f"/api/flows/run/{state['id']}/retry", json={}).status_code == 409
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM contents WHERE seed=0").fetchone()[0] == 2



def test_replayed_failure_and_out_of_order(api):
    key = {"Idempotency-Key": "bad-sku-1"}
    run = api.post("/api/flows/n8n/A/start", headers=key, json={"skus": ["UNKNOWN"]}).json()
    url = f"/api/flows/n8n/A/{run['id']}/steps/"
    assert api.post(url+"2", headers=key).status_code == 409
    assert api.post(url+"1", headers=key).status_code == 200
    fail = api.post(url+"2", headers=key)
    replay = api.post(url+"2", headers=key)
    assert fail.status_code == replay.status_code == 422 and fail.json() == replay.json()
    assert count("flow_nodes") == 2 and count("flow_runs") == 1
    assert api.post("/api/flows/E/run", headers={"Idempotency-Key": "spaces invalid"}).status_code == 422


def test_recovery_preserves_reason_after_late_worker(api, monkeypatch):
    run_id = flows.new_run("C", {}, "n8n")
    original = flows.business_step

    def late(kind, stage, state):
        result = original(kind, stage, state)
        flows.recover()
        return result

    monkeypatch.setattr(flows, "business_step", late)
    assert api.post(f"/api/flows/n8n/C/{run_id}/steps/1").status_code == 422
    record = flows.details(run_id)
    assert record["stage"] == 1 and record["error"] == "服务重启，执行中断"
    assert record["nodes"][0]["error"] == record["error"]
    assert count("reports") == 0


def test_non_destructive_upgrade(monkeypatch, tmp_path):
    monkeypatch.setenv("CF_DB", str(tmp_path / "old.db"))
    monkeypatch.setenv("CF_AI_MODE", "offline")
    with db.connect() as c:
        c.executescript("""
            CREATE TABLE flow_runs(id INTEGER PRIMARY KEY,kind TEXT,source TEXT,status TEXT,
                started_at TEXT,ms INTEGER DEFAULT 0,error TEXT DEFAULT '',stage INTEGER DEFAULT 0,
                retry_of INTEGER,payload TEXT,state TEXT,output TEXT DEFAULT '{}',updated_at TEXT);
            INSERT INTO flow_runs(id,kind,source,status,payload,state) VALUES(1,'C','seed','成功','{}','{}');
            INSERT INTO flow_runs(id,kind,source,status,payload,state) VALUES(2,'B','seed','成功','{}','{}');
        """)
    db.init()
    db.init()
    assert count("flow_runs") == 2
    assert flows.details(1)["status"] == "成功"
    assert flows.new_run("E", {}, "n8n") == 3

