"""审核工作台回归。仅访问随机回环端口，写入 pytest 临时库和 CF_QA_DIR。"""
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def isolated_server(tmp_path, out):
    # 端口由操作系统在服务子进程中分配，一直持有监听套接字，避免误连已运行的演示库。
    code = """
import os, socket, uvicorn
from pathlib import Path
with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    Path(os.environ['CF_TEST_PORT_FILE']).write_text(str(port), encoding='ascii')
    uvicorn.Server(uvicorn.Config('backend.main:app', host='127.0.0.1', port=port)).run(sockets=[sock])
"""
    db = tmp_path / "review.db"
    port_path = tmp_path / "review.port"
    env = dict(os.environ, CF_AI_MODE="offline", CF_AI_KEY="", CF_AI_CHECK="0",
               CF_AI_URL="", CF_DB=str(db), CF_TEST_PORT_FILE=str(port_path),
               CF_NO_BROWSER="1", PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
    with (out / "review-server.log").open("w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-B", "-c", code], cwd=ROOT, env=env,
                                stdout=log, stderr=log)
        try:
            with httpx.Client(trust_env=False, timeout=5) as client:
                for _ in range(200):
                    if proc.poll() is not None:
                        raise RuntimeError("审核测试服务提前退出，见 review-server.log")
                    if port_path.exists() and (port := port_path.read_text("ascii").strip()):
                        url = f"http://127.0.0.1:{int(port)}"
                        try:
                            if client.get(url + "/api/health").is_success:
                                break
                        except httpx.TransportError:
                            pass
                    time.sleep(.15)
                else:
                    raise RuntimeError("审核测试服务未启动，见 review-server.log")
                assert db.is_file()
                assert client.get(url + "/api/engine").json()["mode"] == "offline"
                assert client.get(url + "/api/metrics").json()["generated"] == 0
                yield url, client
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=15)


def test_review_ux(tmp_path):
    out = Path(os.getenv("CF_QA_DIR") or ROOT / "work" / "review-ux")
    out.mkdir(parents=True, exist_ok=True)
    with isolated_server(tmp_path, out) as (url, client), sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("CF_BROWSER", "chrome"))
        page = browser.new_page(locale="zh-CN", viewport={"width": 1366, "height": 768})
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda res: errors.append((res.url, res.status)) if res.status >= 400 else None)
        page.on("dialog", lambda dialog: dialog.accept())
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
        modal = page.locator(".modal")
        board = page.locator(".rv-board")
        marketing = modal.locator('textarea[aria-label="营销文案"]')

        def button(scope, name):
            return scope.get_by_role("button", name=name, exact=True)

        def line(sku):
            return board.locator("tbody tr").filter(has_text=sku)

        def shot(name):
            page.locator(".toast").wait_for(state="hidden", timeout=8500)
            page.screenshot(path=out / ("review-" + name + ".png"), animations="disabled")

        def edit(sku, addition):
            button(line(sku), "审核 / 编辑").click()
            expect(marketing).to_be_editable()
            marketing.fill(marketing.input_value() + addition)
            button(modal, "保存修改并重新质检").click()
            expect(modal.locator("h2")).to_contain_text("v2")

        try:
            skus = [f"CF-{i:04d}" for i in range(201, 211)]
            good, bad = skus[:2]
            page.goto(url + "/#studio?skus=" + ",".join(skus))
            button(page, "开始生成 · 10 款").click()
            page.get_by_text("成功 10 / 10 套", exact=True).wait_for()
            button(page, "审核本批").click()
            expect(board.locator("tbody tr")).to_have_count(10)
            job_id = int(parse_qs(urlsplit(page.url).fragment.split("?", 1)[1])["job"][0])

            # 只修改第十个字段，验证版本差异定位到这一处。
            edit(good, " 了解更多搭配灵感。")
            modal.locator(".rv-history select").select_option(value="1")
            expect(modal.locator(".rv-compare")).to_contain_text("1 / 10 项文案变化")
            expect(modal.locator(".rv-diff ins")).to_contain_text("了解更多搭配灵感。")
            modal.get_by_label("只看差异").check()
            expect(modal.locator(".rv-field")).to_have_count(1)
            expect(modal.locator(".rv-field")).to_have_attribute("data-field", "营销文案")
            modal.locator(".rv-diff").scroll_into_view_if_needed()
            shot("diff")
            button(modal, "关闭").click()

            # 写入禁词并从规则提示直接跳到有问题的输入框。
            edit(bad, " 全网最低。")
            issue = modal.locator(".rv-issue").filter(has_text="全网最低")
            expect(issue).to_have_count(1)
            expect(button(modal, "通过")).to_be_disabled()
            shot("issue")
            issue.get_by_role("button").click()
            expect(marketing).to_be_focused()
            expect(modal.locator(".rv-mark")).to_have_attribute("data-field", "营销文案")
            button(modal, "关闭").click()

            # 混合选择不得出库或整批通过。仅在操作者明确缩小选择范围后继续。
            board.locator("thead input").check()
            expect(button(board, "通过")).to_be_disabled()
            expect(button(board, "导出已审素材")).to_be_disabled()
            expect(board.locator(".rv-selection")).to_contain_text("规则异常 1 套")
            shot("batch-guard")
            button(board, "仅保留可审核的 9 套").click()
            expect(line(bad).locator("input")).not_to_be_checked()
            expect(board.locator("tbody input:checked")).to_have_count(9)
            expect(button(board, "通过")).to_be_enabled()
            button(board, "通过").click()
            expect(board.locator("tbody").get_by_text("已通过", exact=True)).to_have_count(9)
            expect(line(bad)).to_contain_text("待审核")
            rows = client.get(url + "/api/contents", params={"job_id": job_id}).raise_for_status().json()
            assert {r["sku"] for r in rows if r["status"] == "已通过"} == set(skus) - {bad}
            assert next(r for r in rows if r["sku"] == bad)["checks"]

            # 修改已审商品销售价，旧稿仍可追溯但不能继续发布。
            page.goto(url + "/#products?sku=" + good)
            button(page.locator("tbody"), "编辑").click()
            price = modal.get_by_label("销售价", exact=True)
            prior = price.input_value()
            after = format(Decimal(prior) + Decimal("1.25"), "f")
            price.fill(after)
            button(modal, "保存修改").click()
            expect(modal).to_have_count(0)
            page.goto(url + f"/#library?job={job_id}")
            button(board, "已失效 1").click()
            expect(board.locator("tbody tr")).to_have_count(1)
            line(good).locator("input").check()
            expect(line(good).get_by_title("复制当前已审字段")).to_be_disabled()
            for label in ("通过", "归档", "导出已审素材"):
                expect(button(board, label)).to_be_disabled()
            button(line(good), "查看").click()
            old_value = modal.locator(".rv-invalid del")
            new_value = modal.locator(".rv-invalid strong")
            expect(old_value).to_be_visible()
            assert Decimal(old_value.inner_text()) == Decimal(prior)
            assert Decimal(new_value.inner_text()) == Decimal(after)
            expect(marketing).not_to_be_editable()
            expect(modal.locator("textarea[readonly]")).to_have_count(10)
            expect(button(modal, "重新生成")).to_be_enabled()
            shot("stale")
            button(modal, "重新生成").click()
            page.get_by_text("成功 1 / 1 套", exact=True).wait_for()
            button(page, "审核本批").click()
            expect(line(good)).to_contain_text("待审核")
            expect(line(good)).not_to_contain_text("已失效")
            versions = client.get(url + "/api/contents", params={"sku": good}).raise_for_status().json()
            assert len(versions) == 2
            assert sum(bool(v["stale"]) for v in versions) == 1
            live = next(v for v in versions if not v["stale"])
            assert Decimal(str(live["facts"]["price"])) == Decimal(after)
            assert live["status"] == "待审核"
            assert client.get(url + "/api/metrics").json()["calls"] == 0
            assert not errors, errors
        except Exception:
            print(errors, page.locator("body").inner_text()[-700:])
            page.screenshot(path=out / "review-failure.png")
            raise
        finally:
            browser.close()


def test_timing_notice(tmp_path):
    import sqlite3
    out=Path(os.getenv('CF_QA_DIR') or ROOT/'work'/'timing')
    out.mkdir(parents=True,exist_ok=True)
    with isolated_server(tmp_path,out) as (url,client),sync_playwright() as pw:
        client.put(url+'/api/metrics',json={'minutes':6}).raise_for_status()
        with sqlite3.connect(tmp_path/'review.db') as db:
            db.execute("INSERT INTO jobs(id,mode,status,elapsed_ms,timing_complete) VALUES(500,'offline','已完成',30000,0)")
            db.execute("INSERT INTO job_items(job_id,status) VALUES(500,'已完成')")
        db.close()
        browser=pw.chromium.launch(channel=os.getenv('CF_BROWSER','chrome'))
        p=browser.new_page(viewport={'width':1366,'height':768})
        p.route("**/*",lambda r:r.continue_() if r.request.url.startswith(url+'/') else r.abort())
        p.goto(url+'/#metrics')
        expect(p.get_by_role('button',name='查看 #500')).to_be_visible()
        expect(p.locator('main')).to_contain_text('重试无法补回')
        expect(p.locator('main')).not_to_contain_text('0.1 h')
        p.screenshot(path=out/'timing-notice.png',full_page=True)
        browser.close()
