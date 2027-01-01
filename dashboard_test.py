from app import *
import browser_fixture
import storage,jobs,threading,time,sqlite3
from patchright.sync_api import sync_playwright
from contextlib import closing
work=R/'.test-work'
work.mkdir(exist_ok=True)
# Wait for the worker process (including its scheduler threads) to exit before cleanup on Windows.
if len(sys.argv)==1:
    with tempfile.TemporaryDirectory(dir=work) as folder:
        subprocess.run([sys.executable,'-u',__file__,folder],check=True)
    sys.exit()
storage.ROOT=Path(sys.argv[1])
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
 p=new('/showcase')
 def click(s):p.click(s)
 def wait(s):p.wait_for_selector(s,timeout=7000)
 try:
    wait('#metrics article')
    assert p.locator('#sum').inner_text()=='0'
    click('#tour')
    wait('#steps .steps')
    p.screenshot(path=work/'tour.png')
    p.wait_for_selector('#versions .quality',timeout=60000)
    assert 'left=' in p.url and 'right=' in p.url
    scores=p.locator('#versions .score b').all_text_contents()
    print('quality',scores,p.inner_text('#verdict'))
    assert scores==['90','75']
    assert '白底' in p.inner_text('#versions .quality >> nth=1')
    p.locator('#compare').evaluate('e=>e.scrollIntoView()')
    p.screenshot(path=work/'quality.png')
    click('.quality summary >> nth=1')
    assert '主图' in p.inner_text('.quality details >> nth=1')
    click('.quality summary >> nth=1')
    for i,v in enumerate('AB'):
        with p.expect_download() as dl:click('#meta'+str(i)+' button')
        with zipfile.ZipFile(dl.value.path()) as z:
            with zipfile.ZipFile(io.BytesIO(z.read('0001_BOL-12-GR/materials-1.zip'))) as m:
                assert m.read('images/1.jpg')==Path('cases/bag-'+v.lower()+'.jpg').read_bytes()
                assert ('Zíper' if v=='A' else 'Trabalho') in m.read('copy.txt').decode()
                assert ('❌ white_bg' in m.read('qa.txt').decode())==(i==1)
    print('ZIP x 2 OK')
    click('#rail a[href="/showcase"]');wait('#recent .record')
    assert p.locator('#recent .record').count()==2
    assert p.locator('#metrics b').all_text_contents()==['2','2','2','$0.00']
    p.screenshot(path=work/'dashboard.png',full_page=True)
    click('[data-n="30"]');wait('.bar:nth-child(30)')
    click('#chart button:first-child')
    assert not p.locator('.record').count()
    click('[data-status="需复核"]')
    assert p.locator('.record').count()==2
    click('#reset');click('[data-n="14"]')
    p.wait_for_function("document.querySelectorAll('.bar').length===14")
    p.set_viewport_size({'width':390,'height':844})
    assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
    p.set_viewport_size({'width':1560,'height':980})
    click('#recent a:text-is("查看评分") >> nth=0');wait('#versions .quality')
    assert p.inner_text('#versions .score b')=='75'
    p.goto(url+'/showcase');wait('#metrics article')
    click('#tour');wait('#steps .steps');click('#close')
    p.reload();wait('#track')
    p.wait_for_selector('#track a',timeout=60000)
    click('#track a');wait('#versions .quality')
    assert p.locator('#versions .score b').all_text_contents()==scores
    assert len(jobs.PYQUEUE.api(dict(op='list')))==4
    storage.api({'op':'put','doc':{'name':'缺少参数的草稿','id':'partial','price':'0','cost':'-9'}})
    p.goto(url+'/product?id=partial')
    wait('#results .score')
    assert p.inner_text('#results .score b')=='5'
    click('#results summary')
    assert '填写正数售价' in p.inner_text('#results details')
    assert not errors,errors
    print('PASS')
 finally:
    print('errors',errors,p.url,p.inner_text('main')[:420])
    b.close()
