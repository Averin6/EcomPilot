from app import *
import browser_fixture
from contextlib import closing
import storage,threading,sqlite3,openpyxl
from patchright.sync_api import sync_playwright
work=R/'.test-work'
work.mkdir(exist_ok=True)
tmp=tempfile.TemporaryDirectory(dir=work)
storage.ROOT=Path(tmp.name)
class TestHandler(Handler):
    legacy=True
    def log_message(self,*args):pass
    def do_GET(self):
        if self.legacy:
            self.send_response(200);self.send_header('Content-Type','text/html;charset=utf-8');self.end_headers();self.wfile.write((work/'presql.html').read_bytes())
        else:super().do_GET()
server=ThreadingHTTPServer(('127.0.0.1',0),TestHandler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)
with zipfile.ZipFile('../demo.zip') as z:pic=z.read('images/1.jpg')
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 def new():
    p=b.new_page(viewport={'width':1550,'height':990});browser_fixture.sign_in(p,server);p.set_default_timeout(8500);p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda e:e.accept());p.goto(url);return p
 errors=[];p=new()
 def wait(s):p.wait_for_selector(s,timeout=26000)
 def click(s):p.click(s)
 def dl(s,path):
    with p.expect_download(timeout=20000) as info:click(s)
    info.value.save_as(path)
 def saved():p.wait_for_function("document.querySelector('#dbState').innerText.includes('已保存')")
 try:
    wait('#name');p.fill('#name','Projeto legado')
    p.set_input_files('#photo',{'name':'sku.jpg','mimeType':'image/jpeg','buffer':pic})
    wait('#body img');TestHandler.legacy=False;p.reload();wait('#name')
    assert p.input_value('#name')=='Projeto legado';wait('#body img');print('MIGRATED')
    click('#launchGraph');click('#manageTemplates');click('#excelPreset');click('[data-node=b15]')
    dl('#dlXlsx',work/'products-import.xlsx')
    p.set_input_files('#productFile',work/'products-import.xlsx');wait('#sheetName');click('#importSheet');wait('.itemDetail:nth-child(3)')
    el=p.locator('.itemDetail').first;el.locator('summary').first.click();el.locator('input[type=file]').set_input_files({'name':'sku.jpg','mimeType':'image/jpeg','buffer':pic});el.locator('.editRow').click()
    wait('#batchAll:enabled');click('#batchAll');wait('#batchAll:enabled');print(p.inner_text('#batchMsg'));assert '已处理 3' in p.inner_text('#batchMsg')
    dl('#resultXlsx',work/'products-result.xlsx')
    book=openpyxl.load_workbook(work/'products-result.xlsx')
    assert book.sheetnames==['商品清单','处理结果','质检记录'] and all(s.max_row==4 for s in book)
    assert book.worksheets[0]['D2'].value==2199 and 'Patinete' in book.worksheets[1]['E2'].value and '1080' in book.worksheets[2]['D2'].value
    print('EXCEL OK')
    p.set_input_files('#productFile',work/'products-result.xlsx');wait('#sheetName');assert p.locator('#sheetName option').count()==3
    p.screenshot(path=work/'excel-workflow.png')
    click('#closePanel');click('#leave');saved()
    click('#assetLaunch');wait('.asset');p.select_option('#assetType','image');p.fill('#assetQ','PAT-01');wait('#assetGrid .asset img')
    with closing(sqlite3.connect(storage.ROOT/'ecompilot.sqlite3')) as c:
        blob=c.execute("select f.body from assets a join files f using(digest) where a.kind='package' and a.sku='PAT-01'").fetchone()[0]
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            images=[z.read(n) for n in z.namelist() if n.startswith('images/')]
        assert len(images)==9
        indexed={r[0] for r in c.execute("select f.body from assets a join files f using(digest) where a.kind='image' and a.sku='PAT-01'")}
        assert set(images)==indexed
        print('ZIP and unique asset count',len(images),len(indexed))
    p.wait_for_function("document.querySelectorAll('#assetGrid .asset').length=="+str(len(indexed))+" && [...document.querySelectorAll('#assetGrid img')].every(i=>i.naturalWidth>0)")
    p.screenshot(path=work/'library.png')
    click('.asset .thumb');wait('#media img');click('#media button')
    click('.asset button:has-text("☆")');wait('.asset button:has-text("★")')
    click('#stars');p.wait_for_function("document.querySelectorAll('#assetGrid .asset').length==1")
    dl('.asset button:has-text("下载")',work/'asset.jpg')
    assert (work/'asset.jpg').read_bytes().startswith(b'\xff\xd8')
    click('#assets button:has-text("返回工作台")')
    click('#new');p.fill('#name','Segundo produto');saved();click('#assetLaunch')
    wait('.asset');click('.asset button:has-text("设为参考图")');wait('#body img');saved()
    dl('#dbBackup',work/'test-backup.sqlite3')
    with closing(sqlite3.connect(work/'test-backup.sqlite3')) as c:
        assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
        assert c.execute("select count(*) from docs where kind='projects'").fetchone()[0]==2
        print('DB AND LIBRARY OK',c.execute('select kind,count(*) from assets group by kind').fetchall())
    p.close();p=new();wait('#name');assert p.input_value('#name')=='Segundo produto';wait('#body img')
    click('#assetLaunch');click('#stars');wait('.asset button:has-text("★")');assert not errors
    print('FRESH BROWSER RECOVERY OK')
    old={'id':'existing','name':'archive','loopItems':[{'row':{'sku':'old-sku'},'files':[base64.b64encode(blob).decode()]}]}
    storage.api(dict(op='migrate',doc=old))
    assert storage.api(dict(op='library',project='existing',type='image'))['count']==len(indexed)
    storage.api(dict(op='put',doc=old,version=1))
    try:storage.api(dict(op='put',doc=old,version=1))
    except ValueError:pass
    else:raise AssertionError('stale write')
    assert storage.api(dict(op='migrate',doc=old))==2
    print('ARCHIVE MIGRATION AND CONFLICT OK')
 finally:
    print(errors,p.inner_text('#notice'));p.screenshot(path=work/'sql-end.png');b.close();server.shutdown()

