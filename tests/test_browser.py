"""使用临时数据库和本机 Chrome。网页只允许访问本次回环服务。"""
import json,os,subprocess,sys,time,io,socket
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright,expect
from openpyxl import load_workbook
from docx import Document
from backend import db

def test_browser(tmp_path):
    out=Path(os.getenv('CF_QA_DIR') or db.ROOT/'work')
    out.mkdir(parents=True,exist_ok=True)
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    env=dict(os.environ,CF_NO_BROWSER='1',CF_DB=str(tmp_path/'e2e.db'),CF_AI_MODE='offline',CF_AI_KEY='',CF_PORT=str(port))
    with (out/'e2e-server.log').open('w',encoding='utf8') as log:
        proc=subprocess.Popen([sys.executable,'-m','scripts.launch'],env=env,stdout=log,stderr=log)
        try:
            c=httpx.Client(base_url=url+'/api/',trust_env=False,timeout=25)
            for _ in range(100):
                if proc.poll() is not None: raise RuntimeError('本机启动失败')
                try:
                    if c.get('health').is_success: break
                except httpx.HTTPError: pass
                time.sleep(.2)
            assert c.get('engine').json()['mode']=='offline'
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel=os.getenv('CF_BROWSER','chrome'))
                p=browser.new_page(locale='zh-CN',viewport={'width':1366,'height':768})
                p.set_default_timeout(7500)
                errors=[]
                p.on('pageerror',lambda e:errors.append(str(e)))
                p.on('console',lambda e:errors.append(e.text) if e.type=='error' else None)
                p.on('response',lambda r:errors.append((r.url,r.status)) if r.status>=400 else None)
                p.on('dialog',lambda d:d.accept('请将场景放在第一句') if d.type=='prompt' else d.accept())
                p.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url+'/') else r.abort())
                def click(t): p.get_by_role('button',name=t,exact=True).first.click()
                def text(t): p.get_by_text(t,exact=False).first.wait_for()
                def nav(t): p.locator('nav').get_by_text(t,exact=True).click()
                def download(t):
                    with p.expect_download() as ev: click(t)
                    return ev.value.path().read_bytes()
                def shot(name):
                    if os.getenv('CF_CAPTURE')=='1':
                        p.locator('.toast').wait_for(state='hidden', timeout=8500)
                        p.wait_for_timeout(350)
                        p.screenshot(path=db.ROOT/'screenshots'/(name+'.png'),full_page=True)
                try:
                    p.goto(url)
                    click('短视频脚本')
                    expect(p.locator('.folioBody')).to_contain_text('窄口')
                    click('交付表')
                    expect(p.locator('.folioBody')).to_contain_text('17 列')
                    click('进入系统演示')
                    text('内容生产趋势')
                    p.locator('.journey').get_by_role('button',name='样表校验').click()
                    click('试用异常样表')
                    click('仅阻断 11')
                    expect(p.locator('.modal .cf-result.block')).to_have_count(8)
                    click('仅提醒 4')
                    expect(p.locator('.modal .cf-result.warn')).to_have_count(4)
                    click('全部 15')
                    p.get_by_placeholder('原表行号、SKU 或问题关键词').fill('5')
                    expect(p.locator('.modal tbody tr')).to_have_count(1)
                    expect(p.locator('.modal tbody tr td').first).to_have_text('5')
                    click('试用正常样表')
                    text('有效 10')
                    assert c.get('dashboard').json()['products']==320
                    def upload(n):
                        p.locator('.upload input').set_input_files(next((db.ROOT/'data').glob(n+'*.xlsx')))
                    upload('03')
                    text('异常阻断 11')
                    shot('validation')
                    assert load_workbook(io.BytesIO(download('导出异常'))).active.max_row==16
                    upload('02')
                    text('有效 10')
                    click('确认导入')
                    text('已选 10 款')
                    assert c.get('dashboard').json()['products']==330
                    click('批量生成')
                    text('开始生成 · 10 款')
                    click('开始生成 · 10 款')
                    text('10 / 10 套')
                    shot('studio')
                    run=c.get('jobs').json()[0]['flow_id']
                    trace=p.locator('.cf-trace').first
                    expect(trace.locator('summary')).to_contain_text('执行 #'+str(run))
                    trace.locator('summary').click()
                    nodes=trace.locator('.cf-node-buttons button')
                    expect(nodes).to_have_count(8)
                    nodes.first.click()
                    click('下个节点')
                    expect(p.locator('.modalhead')).to_contain_text('节点 2')
                    expect(p.locator('.modal')).to_contain_text('输出预览')
                    click('关闭')
                    click('工作流记录 →')
                    text('查看最近节点日志')
                    shot('flows')
                    click('查看最近节点日志 →')
                    p.locator('.modal').get_by_text('写入待审核队列').first.wait_for()
                    click('关闭')
                    nav('AI 内容生产')
                    text('10 / 10 套')
                    click('审核本批')
                    p.locator('tbody').get_by_text('审核 / 编辑').first.wait_for()
                    shot('review')
                    click('审核 / 编辑')
                    p.locator('.modal textarea').last.wait_for()
                    last=p.locator('.modal textarea').last
                    last.fill(last.input_value()+' 了解更多搭配灵感。')
                    click('保存修改并重新质检')
                    text('已保存，重新进入待审')
                    expect(p.locator('.modalhead h2')).to_contain_text('v2')
                    click('关闭')
                    p.locator('thead input').check()
                    expect(p.get_by_role('button',name='导出已审素材')).to_be_disabled()
                    click('通过')
                    text('已处理 10 套')
                    expect(p.locator('tbody').get_by_text('已通过',exact=True)).to_have_count(10)
                    p.locator('thead input').check()
                    raw=download('导出已审素材')
                    sheet=load_workbook(io.BytesIO(raw)).active
                    assert sheet.max_row==11 and sheet.max_column==17
                    assert {row[4] for row in list(sheet.values)[1:]}=={'已通过'}
                    assert any('搭配灵感' in str(row[-1]) for row in sheet.values)
                    (out/'approved.xlsx').write_bytes(raw)
                    click('归档')
                    expect(p.locator('tbody').get_by_text('已归档',exact=True)).to_have_count(10)
                    nav('竞品分析')
                    text('监控明细')
                    click('价格历史')
                    p.locator('.modal canvas').wait_for()
                    click('关闭')
                    assert load_workbook(io.BytesIO(download('导出分析'))).active.max_row==121
                    nav('运营周报')
                    text('周报正文')
                    click('生成周报')
                    text('新周报已保存')
                    click('编辑正文')
                    body=p.locator('textarea.report')
                    body.fill(body.input_value()+'\n\n人工复核备注')
                    click('保存')
                    text('周报已更新')
                    assert '人工复核备注' in download('Markdown').decode('utf8')
                    assert load_workbook(io.BytesIO(download('Excel'))).active.max_row>10
                    doc=download('Word')
                    assert any('人工复核备注' in a.text for a in Document(io.BytesIO(doc)).paragraphs)
                    (out/'weekly.docx').write_bytes(doc)
                    nav('提效评估')
                    text('任务计时明细')
                    shot('metrics')
                    click('设置基准')
                    p.locator('.modal input').first.fill('6')
                    click('保存基准')
                    text('人工 6 分钟')
                    assert c.get('metrics').json()['generated']==10
                    nav('提示词模板')
                    text('编辑与测试')
                    click('编辑与测试 →')
                    click('离线测试已保存版本')
                    p.locator('pre').wait_for()
                    click('关闭')
                    click('复制')
                    click('保存模板')
                    text('模板已保存')
                    assert len(json.loads(download('导出模板')))==13
                    nav('工作流中心')
                    p.locator('.flowtabs button').nth(4).click()
                    click('运行工作流')
                    click('确认执行')
                    p.locator('.modal').get_by_text('成功',exact=True).first.wait_for()
                    assert load_workbook(io.BytesIO(download('下载执行结果'))).active.max_row>1
                    click('关闭')
                    click('演示指南与重置')
                    click('重置演示数据')
                    p.wait_for_url('**/#dashboard',timeout=30000)
                    text('内容生产趋势')
                    assert c.get('dashboard').json()['products']==320
                    assert c.get('metrics').json()['generated']==0
                    assert list(tmp_path.glob('*.bak'))
                    assert not errors,errors
                except Exception:
                    print(errors,p.locator('body').inner_text()[-600:])
                    p.screenshot(path=out/'failure.png')
                    raise
                finally:
                    browser.close()
        finally:
            c.close()
            proc.terminate()
            proc.wait(timeout=15)

