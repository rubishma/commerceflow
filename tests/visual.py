from pathlib import Path
import os,sys
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
url=os.getenv('CF_TEST_URL','http://127.0.0.1:8765')
routes=dict(dashboard='内容生产趋势',products='选择本页前 10 款',studio='开始生成',review='审核 / 编辑',library='业务素材库',flows='运行工作流',market='监控明细',inventory='当前库存',reports='周报正文',templates='编辑与测试',metrics='任务计时明细',home='产品实景')
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel=os.getenv('CF_BROWSER','chrome'))
    page=browser.new_page(locale='zh-CN')
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
    page.on('response',lambda r:errors.append((r.status,r.url)) if r.status>=400 else None)
    page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(url+'/') else r.abort())
    for w,h in [(1366,768),(390,844),(1920,1080)]:
        page.set_viewport_size(dict(width=w,height=h))
        for name,text in routes.items():
            page.goto(url+'/#'+('' if name=='home' else name))
            page.locator('main').get_by_text(text,exact=False).first.wait_for(timeout=6000)
            page.wait_for_timeout(400)
            if name=='home':
                page.locator('.shot img').scroll_into_view_if_needed()
                page.wait_for_timeout(200)
                page.evaluate('window.scrollTo(0,0)')
            if name in ('dashboard','market'):
                page.locator('canvas').first.wait_for(timeout=5000)
            if page.evaluate('document.documentElement.scrollWidth>innerWidth+1'):
                errors.append(('overflow',w,name,page.evaluate('document.documentElement.scrollWidth')))
            if not page.locator('main').inner_text(): errors.append(('empty',w,name))
            path=(root/'screenshots' if w==1366 and '--publish' in sys.argv else Path(os.getenv('CF_QA_DIR') or root/'work'))/((name if w==1366 else str(w)+name)+'.png')
            page.screenshot(path=path,full_page=True)
            print(w,name,flush=True)
    browser.close()
    print(errors)
    assert not errors

