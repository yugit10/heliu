"""Offline rendering check for the same UI used by the desktop host. Requires Playwright and Edge."""
from pathlib import Path
import tempfile, sys, threading, logging
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server
import app, providers, quotas
from unittest.mock import patch

def mock_inference(role,prompt,stop):
    return "测试输出 · "+role["provider"]+"\n\n|列|值|\n|---|---|\n|x|$x^2$|\n\n```python\nprint(1)\n```\n<script>bad()</script>"

def run():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        providers.catalog=lambda:{k:dict(name=k,ready=True,note="offline") for k in ("codex","deepseek","agy","claude")}
        quotas.Quotas.read=lambda self,name:dict(windows=[dict(label='每周',left=70)],checked=1800000000)
        server=make_server('127.0.0.1',0,app.create_app(Path(folder)/'test.db',mock_inference),threaded=True)
        logging.getLogger('werkzeug').setLevel(logging.ERROR)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        browser=playwright.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport=dict(width=1370,height=880))
        page.set_default_timeout(6500)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:'+str(server.server_port))
        page.wait_for_selector('#nodes .node')
        page.wait_for_selector('#inspector .feeditem')
        page.select_option('#size','save')
        expect(page.locator('#legend')).to_contain_text('最多 1 次')
        page.select_option('#size','auto')
        page.fill('#goal','2加3等于几')
        expect(page.locator('#nodes .node')).to_have_count(1)
        page.click('#start')
        page.click('[data-act="confirm"]')
        page.wait_for_selector('#result article')
        assert '测试输出' in page.inner_text('#result')
        for selector in ['table .katex','code.hljs']:
            page.wait_for_selector('#result '+selector)
        assert page.locator('#result script').count()==0
        page.on("dialog",lambda d:d.accept())
        page.click('#result [data-act=step]')
        page.click('[aria-label="4 星"]')
        expect(page.locator('.stars .lit')).to_have_count(4)
        page.fill('#question','演示问题')
        page.get_by_role('button',name='追问',exact=True).click()
        page.wait_for_selector('.extra .paper')
        page.get_by_role('button',name='仅重跑此步').click()
        page.get_by_role('button',name='对比原版').click()
        expect(page.locator('.diff section')).to_have_count(2)
        page.keyboard.press('Escape')
        page.click('[data-act=stats]')
        page.wait_for_selector('.stats td')
        assert '4.0' in page.inner_text('.stats')
        page.keyboard.press('Escape')
        page.click('[data-act=new]')
        page.keyboard.press('F2')
        page.click('#settings-nav [data-act=limits]')
        page.wait_for_selector('#money-taskCny')
        page.keyboard.press("Escape")
        page.fill('#goal','为科研小组设计实验')
        expect(page.locator('#nodes .node')).to_have_count(6)
        page.click('[data-act=space]')
        page.fill('#panel input','Offline')
        page.fill('#panel textarea','Shared context')
        page.click('#panel .primary')
        page.wait_for_selector('#citations .source')
        page.click('#citations .source')
        page.locator('#panel input[type=file]').set_input_files(dict(name="example.md",mimeType="text/plain",buffer=b"example data"))
        page.wait_for_selector('.fileline')
        page.check('.fileline input')
        page.click('#panel [data-act=close]')
        page.click('[data-act=memories]')
        page.get_by_text('新建记忆',exact=True).click()
        page.fill('#memoryText','研究方案必须写明风险')
        page.get_by_text('保存记忆',exact=True).click()
        page.wait_for_selector('.memcard')
        page.keyboard.press("Escape")
        root=Path(folder)/"notes"
        (root/".obsidian").mkdir(parents=True)
        (root/"sample.md").write_text("实验条件摘录",encoding="utf8")
        page.click('[data-act=vault]')
        page.fill('#panel input',str(root))
        page.get_by_text('连接文件夹',exact=True).click()
        page.get_by_placeholder('搜索标题或正文').fill('实验条件')
        page.get_by_text('搜索',exact=True).click()
        page.check('.memcard input')
        page.get_by_text('完成',exact=True).click()
        expect(page.locator('#citations')).to_contain_text('笔记摘录 1')
        page.fill('#goal','项目内的研究方案')
        expect(page.locator('#citations')).to_contain_text('引用记忆 1')
        page.click('#start')
        page.click('[data-act=confirm]')
        page.wait_for_selector('#result article')
        expect(page.locator('#events .event')).to_have_count(6)
        page.select_option('#projectPick','')
        expect(page.locator('#goal')).to_have_value('为科研小组设计实验')
        page.screenshot(path='.local/window.png')
        assert not errors,errors
        print('Desktop UI offline smoke passed')
        browser.close()
        server.shutdown()

if __name__=='__main__':
    run()
