from app import *
import browser_fixture
import storage,jobs,threading,time,sqlite3
from patchright.sync_api import sync_playwright
from contextlib import closing
work=R/'.test-work'
work.mkdir(exist_ok=True)
tmp=tempfile.TemporaryDirectory(dir=work)
storage.ROOT=Path(tmp.name)
class TestHandler(Handler):
    def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),TestHandler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 errors=[]
 def new(path=''):
    p=b.new_page(viewport={'width':1560,'height':980});browser_fixture.sign_in(p,server);p.set_default_timeout(10000)
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('dialog',lambda e:e.accept());p.goto(url+path);return p
 p=new()
 def click(s):p.click(s)
 def wait(s):p.wait_for_selector(s,timeout=20000)
 def submit(name,count=4):
    click('#enqueue');p.fill('#taskTitle',name);p.select_option('#parallelism',str(count));click('#submitJob')
    wait('#submittedLink')
    return p.locator('#submittedLink').get_attribute('href').split('#')[1]
 def query(job):return jobs.PYQUEUE.api({'op':'detail','id':job})
 def state(job):return next(x for x in jobs.PYQUEUE.api({'op':'list'}) if x['id']==job)['status']
 def until(job,wanted):
    for i in range(180):
        if state(job) in wanted:return
        time.sleep(.2)
    raise AssertionError((state(job),query(job)))
 try:
    wait('#name');click('#launchGraph');click('#manageTemplates');click('#batchPreset');click('[data-node=b15]')
    click('#loadExample');wait('.itemDetail:nth-child(3)')
    first=submit('巴西新品 · 关页后台验收')
    p.close()
    print('AFTER CLOSE',state(first))
    assert state(first)=='运行中'
    until(first,['需复核','完成','失败','部分失败'])
    p=new('/history#'+first);wait('#stages tr')
    print(p.inner_text('#info'))
    data=query(first)
    assert state(first)=='需复核',data
    assert len(data)==21 and all(r['end'] for r in data)
    def overlap(x,y):return min(x['end'],y['end'])>max(x['start'],y['start'])
    assert any(overlap(x,y) and x['sku']!=y['sku'] for x in data for y in data)
    assert any(overlap(x,y) and x['sku']==y['sku'] and x['node']!=y['node'] for x in data for y in data)
    print('PEAK',max(sum(r['start']<=x['start']<r['end'] for r in data) for x in data))
    p.screenshot(path=work/'jobs-history.png')
    click('#stages tr:nth-child(2)');wait('#inspect');assert 'net_margin' in p.inner_text('#output');click('#inspect button')
    with p.expect_download() as dl:click('#actions button:has-text("下载结果")')
    dl.value.save_as(work/'jobs-result.zip')
    with zipfile.ZipFile(work/'jobs-result.zip') as z:
        assert z.testzip()==None and len(z.namelist())==7
        print(z.read('summary.csv').decode('utf-8-sig'))
        for f in z.namelist():
            if f.endswith('.zip'):
                with zipfile.ZipFile(io.BytesIO(z.read(f))) as sub:
                    assert sub.testzip()==None and sub.read('copy.txt') and sub.read('qa.txt')
    with p.expect_download() as dl:click('#actions button:has-text("导出 Excel")')
    dl.value.save_as(work/'jobs-report.xlsx')
    book=jobs.excel_io.load_workbook(work/'jobs-report.xlsx')
    assert book.sheetnames==['商品清单','处理结果','质检记录'] and book.worksheets[1].max_row==4
    assert 'Patinete' in book.worksheets[1]['E2'].value
    click('#rail a[href="/"]');wait('#name');click('#launchGraph')
    second=submit('串行队列验收',1);third=submit('取消验收',1)
    assert state(third)=='排队中'
    click('#submittedLink');click('#actions button:has-text("取消任务")')
    until(third,['已取消']);until(second,['需复核'])
    click('#rail a[href="/"]');wait('#name');click('#launchGraph');click('#resetGraph')
    approval=submit('标准上架 · 审核与继续')
    until(approval,['待确认']);click('#submittedLink');wait('#actions button:has-text("确认并继续")')
    click('#actions button:has-text("确认并继续")')
    until(approval,['完成','需复核','失败']);print('APPROVAL',state(approval));assert state(approval)=='需复核'
    click('#rail a[href="/"]');wait('#name');click('#launchGraph');click('#manageTemplates');click('#batchPreset');click('[data-node=b15]')
    el=p.locator('.itemDetail').nth(1);el.locator('summary').first.click();el.locator('[data-column=price]').fill('oops');el.locator('.editRow').click();wait('#batchAll:enabled')
    failed=submit('异常隔离 · 单项失败');until(failed,['部分失败']);click('#submittedLink');click('#stages tr:has-text("失败")');wait('#inspect')
    assert 'price' in p.inner_text('#output')
    print('ISOLATED FAILURE, FIFO, CANCEL, REVIEW, DOWNLOAD OK')
    assert not errors
 finally:
    print('ERRORS',errors)
    if not p.is_closed():p.screenshot(path=work/'jobs-end.png')
    b.close();server.shutdown()
