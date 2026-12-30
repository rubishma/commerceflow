"""仅使用独立临时库，重放任务、流程两个重试入口及中断边界。"""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

with patch.dict(os.environ, PYTHON_DOTENV_DISABLED="1", CF_AI_MODE="offline", CF_AI_KEY=""):
    from backend import content, content_engine, content_store, db, flows


def add(sku):
    with db.connect() as c:
        c.execute("""INSERT INTO products(sku,name,category,price,color,material,scene)
                     VALUES(?,?,'收纳',19,'浅棕','竹木','书房')""", (sku, sku + " 收纳架"))


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("CF_AI_MODE", "offline")
    monkeypatch.setenv("CF_AI_KEY", "")
    monkeypatch.setenv("CF_AI_CHECK", "0")
    monkeypatch.setenv("CF_DB", str(tmp_path / "isolated.db"))
    db.init()
    with db.connect() as c:
        content_store.seed_templates(c)
    add("A")
    app = FastAPI()
    app.include_router(content.router)
    app.include_router(flows.router)
    with TestClient(app) as api:
        yield api
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0] == 0
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def wait(jid):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        job = content.job(jid)
        if job["status"] not in ("运行中", "已暂停") and not flows.busy():
            return job
        time.sleep(.02)
    pytest.fail("任务未按时退出")


def failed_flow(api):
    rid = api.post("/api/flows/A/run", json={"skus": ["A", "B"]}).json()["id"]
    assert flows.details(rid)["status"] == "失败"
    with db.connect() as c:
        jid = c.execute("SELECT id FROM jobs WHERE origin=?", (f"flow:{rid}",)).fetchone()[0]
    assert content.job(jid)["done"] == 1 and content.job(jid)["failed"] == 1
    add("B")
    return rid, jid


def counts():
    with db.connect() as c:
        return dict(c.execute("SELECT sku,count(*) FROM contents GROUP BY sku"))


@pytest.mark.parametrize("job_first", [True, False])
def test_retry_other_entry_cannot_duplicate_success(api, job_first):
    rid, jid = failed_flow(api)
    job_url, flow_url = f"/api/jobs/{jid}/retry", f"/api/flows/run/{rid}/retry"
    first, second = (job_url, flow_url) if job_first else (flow_url, job_url)
    result = api.post(first, json={})
    assert result.status_code == 200
    wait(jid)
    assert counts() == {"A": 1, "B": 1}
    replay = api.post(second, json={})
    wait(jid)
    assert (replay.status_code, counts()) == (409, {"A": 1, "B": 1})


def test_retry_single_sku_wins_only_once(api, monkeypatch):
    jid = api.post("/api/jobs", json={"skus": ["A", "B", "C"]}).json()["id"]
    assert wait(jid)["failed"] == 2
    add("B")
    add("C")
    launched = []
    monkeypatch.setattr(content, "start_batch", launched.append)
    barrier = threading.Barrier(2)

    def retry():
        barrier.wait(5)
        try:
            content.control(jid, "retry", {"sku": "B"})
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: retry(), range(2))) == [200, 409]
    assert launched == [jid]
    content.batch(jid)
    assert counts() == {"A": 1, "B": 1}
    assert content.job(jid)["failed"] == 1
    content.control(jid, "retry", {"sku": "C"})
    content.batch(jid)
    assert counts() == {"A": 1, "B": 1, "C": 1}
    assert [i["attempts"] for i in content.job(jid)["items"]] == [1, 2, 2]


def test_duplicate_worker_must_not_repeat_engine(api, monkeypatch):
    calls = []
    original = content.write_copy
    entered = threading.Event()
    release = threading.Event()

    def delayed(*args):
        calls.append(args[0]["sku"])
        entered.set()
        release.wait(5)
        return original(*args)

    monkeypatch.setattr(content, "write_copy", delayed)
    with db.connect() as c:
        jid, _ = content.create(c, content_engine.Generation(skus=["A"]))
        cfg = json.loads(c.execute("SELECT config FROM jobs WHERE id=?", (jid,)).fetchone()[0])
        item = dict(c.execute("SELECT * FROM job_items WHERE job_id=?", (jid,)).fetchone())
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(content.run_item, jid, item, cfg, "offline")
        assert entered.wait(5)
        try:
            duplicate = pool.submit(content.run_item, jid, item, cfg, "offline")
            duplicate.result(timeout=6)
        finally:
            release.set()
            first.result(timeout=6)
    assert (calls, content.job(jid)["items"][0]["attempts"], counts()) == (["A"], 1, {"A": 1})


def test_late_stage_after_interruption_cannot_publish(api):
    rid = flows.new_run("A", {"skus": ["A"]}, "n8n")
    for stage in range(1, 7):
        flows.advance(rid, stage)
    with db.connect() as c:
        state = json.loads(c.execute("SELECT state FROM flow_runs WHERE id=?", (rid,)).fetchone()[0])
        c.execute("UPDATE flow_runs SET updated_at='2000-01-01 00:00:00' WHERE id=?", (rid,))
    flows.recover(stale_only=True)
    jid = state["job_id"]
    assert content.job(jid)["status"] == "失败"
    # 模拟已经拿到旧节点数据的迟到处理器。
    with pytest.raises((ValueError, HTTPException)):
        content.step("A", 7, state)
    assert counts() == {} and content.job(jid)["status"] == "失败"


def test_flow_retry_claim_is_atomic(api, monkeypatch):
    rid, jid = failed_flow(api)
    launched = []
    monkeypatch.setattr(content, "start_batch", launched.append)
    assert api.post(f"/api/jobs/{jid}/retry", json={"sku": "B"}).status_code == 200
    flows.recover(stale_only=True)
    denied = api.post(f"/api/flows/run/{rid}/retry", json={})
    content.batch(jid)
    assert denied.status_code == 409
    assert counts() == {"A": 1, "B": 1} and content.job(jid)["status"] == "已完成"


def test_real_process_restart_after_partial_commit(api):
    add("B")
    # 子进程已提交 A，领取 B 时退出。父进程按正式启动顺序执行恢复。
    code = """
import json, os
from backend import db, content, content_engine
with db.connect() as c:
    jid,_ = content.create(c, content_engine.Generation(skus=["A", "B"]))
    cfg = json.loads(c.execute("SELECT config FROM jobs WHERE id=?", (jid,)).fetchone()[0])
    item = dict(c.execute("SELECT * FROM job_items WHERE job_id=? ORDER BY id", (jid,)).fetchone())
content.run_item(jid, item, cfg, 'offline')
with db.connect() as c:
    c.execute("UPDATE job_items SET status='运行中' WHERE sku='B'")
os._exit(31)
"""
    crashed = subprocess.run([sys.executable, "-B", "-c", code], env=os.environ.copy(), cwd=db.ROOT, timeout=15)
    assert crashed.returncode == 31
    assert counts() == {"A": 1}
    flows.recover()
    content.recover()
    content.recover()
    task = content.jobs()[0]
    assert task["status"] == "部分失败"
    assert api.post(f"/api/jobs/{task['id']}/retry", json={}).status_code == 200
    assert wait(task["id"])["status"] == "已完成"
    assert counts() == {"A": 1, "B": 1}


def test_late_log_failure_cannot_interrupt_new_attempt(api, monkeypatch):
    """上一轮任务已结束但其工作流日志刚开始写，此时运营已补资料并点击重试。"""
    queued = []
    monkeypatch.setattr(content, "start_batch", queued.append)
    jid = content.generate(content_engine.Generation(skus=["A", "B"]))["id"]
    real_log = flows.log_step

    def raise_once(*args):
        monkeypatch.setattr(flows, "log_step", real_log)
        add("B")
        content.control(jid, "retry", {"sku": "B"})
        raise RuntimeError("模拟首次写入节点日志时中断")

    monkeypatch.setattr(flows, "log_step", raise_once)
    content.batch(jid)
    assert queued == [jid, jid]
    assert content.job(jid)["status"] == "运行中"
    assert flows.details(1)["status"] == "失败"
    content.batch(jid)
    assert counts() == {"A": 1, "B": 1}
    assert not flows.busy()


def test_generation_guard_against_reverted_facts(api, monkeypatch):
    real = content.write_copy

    def raced(*args):
        with db.connect() as c:
            c.execute("UPDATE products SET price=21 WHERE sku='A'")
            c.execute("UPDATE products SET price=19 WHERE sku='A'")
        return real(*args)

    monkeypatch.setattr(content, "write_copy", raced)
    jid = api.post("/api/jobs", json={"skus": ["A"]}).json()["id"]
    assert wait(jid)["status"] == "失败"
    assert counts() == {}
    monkeypatch.setattr(content, "write_copy", real)
    assert api.post(f"/api/jobs/{jid}/retry", json={}).status_code == 200
    assert wait(jid)["status"] == "已完成"
    assert counts() == {"A": 1}
