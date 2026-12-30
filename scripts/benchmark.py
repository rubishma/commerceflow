"""独立计时。运行 python -m scripts.benchmark --save，每次使用自动回收的临时 SQLite。"""
import argparse
import io
import json
import os
import platform
import random
import sqlite3
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import fastapi
import openpyxl


def ms(start):
    return round((time.perf_counter() - start) * 1000)


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def measure(database):
    # 先隔离数据库和模型，再导入会加载 .env 的应用模块。
    from backend import catalog, content, content_engine, content_store, db, flows
    from scripts import seed

    require(db.path() == database and not database.exists(), "必须使用全新的临时库")
    require(content_engine.engine()["mode"] == "offline", "基准脚本仅允许离线执行")
    db.init()
    rng = random.Random(seed.SEED + 2)
    goods = seed.build()[0] + [seed.product(i, rng) for i in range(320, 330)]
    with db.connect() as c:
        catalog.insert(c, "products", goods)
        content_store.seed_templates(c)

    results = []
    for size in (10, 100, 320):
        selection = goods[-10:] if size == 10 else goods[:size]
        skus = [p["sku"] for p in selection]
        data = content_engine.Generation(skus=skus, concurrency=4)
        started = time.perf_counter()
        jid = content.generate(data)["id"]
        while content.job(jid)["status"] in ("运行中", "已暂停") or flows.busy():
            time.sleep(.03)
        wall_ms = ms(started)
        job = content.job(jid)
        rows = content_store.contents(job_id=jid)
        require(len(rows) == job["done"] == size and not job["failed"], "批次未全部完成")
        require(all(len(r["body"]) == 10 and not r["checks"] for r in rows), "素材字段或规则异常")
        require({r["sku"] for r in rows} == set(skus), "SKU 不匹配")

        ids = [r["id"] for r in rows]
        started = time.perf_counter()
        content_store.review(content_store.Review(ids=ids, status="已通过"))
        book = content_store.export_contents(",".join(map(str, ids))).body
        export_ms = ms(started)
        workbook = openpyxl.load_workbook(io.BytesIO(book), read_only=True)
        try:
            exported = list(workbook.active.iter_rows(min_row=2, values_only=True))
            require(len(exported) == size and {r[0] for r in exported} == set(skus), "导出明细不完整")
            require(all(r[4] == "已通过" for r in exported), "导出混入未审核内容")
        finally:
            workbook.close()

        run = flows.details(jid)
        require(run["status"] == "成功" and len(run["nodes"]) == 8, "未找到完整的八阶段日志")
        results.append(dict(skus=size, completed=job["done"], failed=job["failed"],
                            job_ms=job["elapsed_ms"], wall_ms=wall_ms,
                            review_and_export_ms=export_ms, xlsx_bytes=len(book)))
    with db.connect() as c:
        require(c.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0] == 0, "不应存在模型调用记录")
    return results


def main():
    parser = argparse.ArgumentParser(description="离线测量批任务、自动审核和 Excel 导出的应用层耗时")
    parser.add_argument("--save", action="store_true", help="额外保存到 outputs 下新的 JSON 文件")
    args = parser.parse_args()
    stamp = datetime.now().astimezone()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="commerceflow-bench-") as folder:
        path = Path(folder).resolve() / "bench.sqlite"
        with patch.dict(os.environ, CF_DB=str(path), CF_AI_MODE="offline", CF_AI_KEY="", CF_AI_CHECK="0"):
            with patch("httpx.post", side_effect=AssertionError("禁止发起网络请求")) as network:
                rows = measure(path)
                network.assert_not_called()
    result = dict(started=stamp.isoformat(timespec="seconds"), os=platform.platform(),
                  cpu_threads=os.cpu_count(), python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                  fastapi=fastapi.__version__, openpyxl=openpyxl.__version__, mode="offline",
                  ai_calls=0, concurrency=4, count_per_sku=1, rows=rows)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    print(report)
    if args.save:
        dest = root / "outputs" / f"benchmark_{stamp:%Y%m%d_%H%M%S_%f}.json"
        dest.parent.mkdir(exist_ok=True)
        with dest.open("x", encoding="utf-8") as out:
            out.write(report + "\n")


if __name__ == "__main__":
    main()
