import json
import os
from pathlib import Path
import pytest
from unittest.mock import patch

from backend import content, db, metrics
from backend.catalog import insert
from scripts.seed import build


def report(case, jid, expected):
    info = metrics.metrics()
    task = content.job(jid)
    item_times = [i["elapsed_ms"] for i in task["items"]]
    result = "OK" if info["saved"] == expected else "DIFF"
    assert info["calls"] == 0
    assert info["saved"] == expected
    if expected is None:
        assert info["elapsed"] is None and info["avg"] is None and info["timing_gaps"] == [jid]
    print(f"{result:4} {case:10} | {task['status']} 明细毫秒={item_times} "
          f"批次毫秒={task['elapsed_ms']} 成功套数={info['units']} "
          f"累计={info['elapsed']} 均耗时={info['avg']} 节省小时={info['saved']} 参考={expected}")


def exercise(folder, case):
    os.environ["CF_DB"] = str(Path(folder) / f"{case}.db")
    db.init()
    metrics.save_baseline(metrics.Baseline(minutes=6))
    a, b = build()[0][:2]
    with db.connect() as c:
        content.seed_templates(c)
        insert(c, "products", [a])
        skus = [a["sku"]] if case == "zero" else [a["sku"], b["sku"]]
        jid, _ = content.create(c, content.Generation(skus=skus, concurrency=1))
        cfg = json.loads(c.execute("SELECT config FROM jobs WHERE id=?", (jid,)).fetchone()[0])
    job = content.job(jid)
    with patch.object(content, "elapsed", return_value=0 if case == "zero" else 59000):
        content.run_item(jid, job["items"][0], cfg, "offline")
    assert content.job(jid)["done"] == 1
    if case == "zero":
        with db.connect() as c:
            content.finish(c, jid, 0)
        report("成功但零计时", jid, None)
        return
    if case == "break":
        content.recover()  # 一条成功，另一条还在等待；未完成批次计时。
        report("中断恢复", jid, None)
    else:
        with patch.object(content, "elapsed", return_value=1000):
            content.run_item(jid, job["items"][1], cfg, "offline")
        with db.connect() as c:
            content.finish(c, jid, 60000)
        report("部分失败计时完整", jid, .083)
    assert content.job(jid)["failed"] == 1
    with db.connect() as c:
        insert(c, "products", [b])
    # 同一批次只重试失败项。同步调用，避免后台线程逃出临时目录。
    with patch.object(content, "start_batch", content.batch), patch.object(content, "elapsed", return_value=30000):
        content.control(jid, "retry", {})
    assert content.job(jid)["done"] == 2
    report("中断后重试" if case == "break" else "普通重试", jid, None if case == "break" else .175)



@pytest.mark.parametrize("scenario", ["break","zero","normal"])
def test_timing(tmp_path,monkeypatch,scenario):
    monkeypatch.setenv("CF_AI_MODE","offline")
    monkeypatch.setenv("CF_AI_KEY","")
    monkeypatch.setenv("CF_DB",str(tmp_path/"isolation.db"))
    exercise(tmp_path,scenario)


def test_old_and_new_times(tmp_path,monkeypatch):
    monkeypatch.setenv("CF_DB",str(tmp_path/"old.db"))
    db.init()
    with db.connect() as c:
        c.execute("alter table jobs drop column timing_complete")
        c.execute("insert into jobs(id,elapsed_ms,status) values(1,7000,'已完成')")
    db.init()
    with db.connect() as c:
        c.execute("insert into jobs(id,elapsed_ms,status) values(2,30000,'已完成')")
        c.execute("insert into job_items(job_id,status) values(2,'已完成')")
    db.init()
    info=metrics.save_baseline(metrics.Baseline(minutes=6))
    assert info['measured_ms']==30000 and info['timing_gaps']==[1]
    assert info['saved'] is None and info['elapsed'] is None
