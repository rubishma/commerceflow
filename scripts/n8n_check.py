"""在全新的 work/flows_n8n_* 目录、独立端口、离线演示库复测 n8n CLI。

先安装项目依赖及本地 npm 包 n8n@2.50.21，再运行 python scripts/n8n_check.py。
不安装依赖，不写入日常演示库，不读取已存在的 n8n 用户目录。
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = "127.0.0.1"
DEFAULT_CLI = ROOT / "work/automation/node_modules/n8n/bin/n8n"
STAGES = {"A": 8, "B": 6, "C": 6, "D": 7, "E": 6}
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fresh_env(folder, n8n_port, broker):
    # 避免继承已有 n8n 数据库、凭据及模型环境变量。
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("N8N_", "CF_", "DB_", "QUEUE_", "EXECUTIONS_"))}
    env.update(CF_DB=str(folder / "demo.db"), CF_AI_MODE="offline", CF_AI_KEY="",
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHON_DOTENV_DISABLED="1",
               N8N_USER_FOLDER=str(folder / "user"), N8N_DIAGNOSTICS_ENABLED="false",
               N8N_VERSION_NOTIFICATIONS_ENABLED="false", N8N_TEMPLATES_ENABLED="false",
               N8N_COMMUNITY_PACKAGES_ENABLED="false", N8N_LISTEN_ADDRESS=LOOPBACK,
               N8N_RUNNERS_BROKER_PORT=str(broker), N8N_PORT=str(n8n_port),
               N8N_PERSONALIZATION_ENABLED="false", NO_PROXY="localhost,127.0.0.1")
    return env


def run(args):
    cli = args.cli.resolve()
    node = shutil.which("node")
    require(node and cli.is_file(), "请先准备 Node.js、n8n 包，或用 --cli 指向包内 bin/n8n")
    require(len({args.port, args.n8n_port, args.broker}) == 3, "请提供三个独立空闲端口")
    for port in (args.port, args.n8n_port, args.broker):
        require(1024 <= port <= 65535, "请选择 1024 至 65535 的端口")
        with socket.socket() as sock:
            sock.bind((LOOPBACK, port))
    require(len(list((ROOT / "data").glob("0?_*.xlsx"))) == 7, "请先初始化七份示例表")
    (ROOT / "work").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="flows_n8n_", dir=ROOT / "work"))
    print("独立运行目录", folder, flush=True)
    env = fresh_env(folder, args.n8n_port, args.broker)
    graphs = folder / "graphs"
    graphs.mkdir()
    api = f"http://{LOOPBACK}:{args.port}"
    opener = build_opener(ProxyHandler({}))

    def get(path, binary=False):
        with opener.open(api + "/api/" + path, timeout=10) as response:
            return response.read() if binary else json.load(response)

    def invoke(name, *params):
        path = folder / f"{name}.log"
        with path.open("wb") as out:
            result = subprocess.run([node, str(cli), *params], env=env, cwd=folder, timeout=180,
                                    stdout=out, stderr=subprocess.STDOUT, creationflags=FLAGS)
        require(result.returncode == 0, f"n8n {name} 运行失败，详见 {path.name}")
        return path.read_text(encoding="utf-8", errors="replace")

    originals = sorted((ROOT / "workflows").glob("*.json"))
    require([p.name[0] for p in originals] == list(STAGES), "请检查 A 至 E 这五份配置文件")
    for src in originals:
        raw = src.read_text(encoding="utf-8")
        require(raw.count("http://127.0.0.1:8765") == 1, "预期仅有一个本地 base 参数")
        (graphs / src.name).write_text(raw.replace("http://127.0.0.1:8765", api), encoding="utf-8")

    with (folder / "backend.log").open("wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", LOOPBACK, "--port", str(args.port)],
            env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, creationflags=FLAGS)
        try:
            for _ in range(150):
                require(server.poll() is None, "接口进程提前退出，检查 backend.log")
                try:
                    if get("health").get("ok"):
                        break
                except OSError:
                    time.sleep(0.3)
            else:
                raise RuntimeError("接口启动超时")
            require(get("engine")["mode"] == "offline" and (folder / "demo.db").exists(),
                    "未确认隔离库和离线引擎，已停止")
            version = json.loads((cli.parent.parent / "package.json").read_text(encoding="utf8"))["version"]
            invoke("import", "import:workflow", "--separate", "--input=" + str(graphs) + os.sep)
            userdb = folder / "user/.n8n/database.sqlite"
            require(userdb.is_file(), "未找到独立 n8n 数据库")
            conn = sqlite3.connect(userdb.as_uri() + "?mode=ro", uri=True)
            try:
                imported = conn.execute("SELECT name,id FROM workflow_entity ORDER BY name").fetchall()
            finally:
                conn.close()
            require(len(imported) == 5, "工作流导入数不等于 5")
            summary = {"version": version, "port": args.port, "imported": len(imported), "results": {}}
            for name, workflow_id in imported:
                key = name.split(" ")[1]
                require(key in STAGES, "无法识别工作流名称")
                text = invoke(key, "execute", "--id=" + str(workflow_id))
                require(re.search(r'"status":\s*"success",\s*"finished":\s*true', text),
                        f"执行 {key} 未确认成功，请查阅 {key}.log")
                rows = [r for r in get("flows")["runs"] if r["kind"] == key and r["source"] == "n8n"]
                require(len(rows) == 1 and rows[0]["status"] == "成功", f"{key} 没有匹配的成功记录")
                run_id = rows[0]["id"]
                record = get(f"flows/run/{run_id}")
                require([n["stage"] for n in record["nodes"] if n["status"] == "成功"]
                        == list(range(1, STAGES[key] + 1)), "商流节点序列不完整")
                # Re-send the actual last HTTP request, as if the response had been lost.
                with sqlite3.connect((folder / "demo.db").as_uri() + "?mode=ro", uri=True) as check:
                    token = check.execute("SELECT request_key FROM flow_runs WHERE id=?", (run_id,)).fetchone()[0]
                    require(token and token.startswith("cf-") and "undefined" not in token, "未收到 n8n 执行编号")
                    def counts():
                        return [check.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
                                ("flow_runs", "flow_nodes", "reports", "contents", "flow_alerts")]
                    previous = counts()
                    req = Request(f"{api}/api/flows/n8n/{key}/{run_id}/steps/{STAGES[key]}",
                                  data=b"", headers={"Idempotency-Key":token}, method="POST")
                    with opener.open(req, timeout=10) as reply:
                        replay = json.load(reply)
                    require(replay["output"] == record["output"] and counts() == previous, "重放产生重复写入")
                    print(key, "末节点原请求重放通过，同结果且未重复写入", flush=True)
                out = record["output"]
                if key in "AD":
                    ids = out["content_ids"]
                    require(len(ids) == out["count"] == (10 if key == "A" else 1), "待审数量不符")
                    require(all(get(f"contents/{cid}")["status"] == "待审核" for cid in ids), "有内容未进入待审")
                else:
                    book = get(f"flows/run/{run_id}/result.xlsx", True)
                    require(book.startswith(b"PK"), "缺少 Excel 结果文件")
                    (folder / f"{key}.xlsx").write_bytes(book)
                    if key == "C":
                        report = get(f"reports/{out['report_id']}")
                        require(report["metrics"]["orders"] == out["orders"] > 0, "周报订单未对应")
                    else:
                        alerts = get(f"alerts?kind={key}")
                        require(alerts["run_id"] == run_id and len(alerts["items"]) == out["alert_count"],
                                f"{key} 提醒数不一致")
                summary["results"][key] = dict(id=run_id, stages=record["stage"], output=out)
                print(key, "通过", record["stage"], "个节点", flush=True)
            require(set(summary["results"]) == set(STAGES), "存在未执行的工作流")
            summary["model_calls"] = get("metrics")["calls"]
            require(summary["model_calls"] == 0, "出现非预期模型调用记录")
            (folder / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
            print(f"n8n {version} 已导入并执行 5 条流程，业务节点 {sum(STAGES.values())} 个，模型调用为零")
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--n8n-port", type=int, default=15678)
    parser.add_argument("--broker", type=int, default=15679)
    parser.add_argument("--cli", type=Path, default=DEFAULT_CLI)
    run(parser.parse_args())

