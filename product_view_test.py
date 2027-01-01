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
 def submit(name,count=4):
    click('#enqueue');p.wait_for_timeout(350);print('queue',p.inner_text('#feedback'));p.fill('#taskTitle',name);p.select_option('#parallelism',str(count));click('#submitJob')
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
    click('a[href="/product?case=bag"]')
    for variant in 'AB':
        click('#run'+variant)
        p.wait_for_selector('#runA:enabled',timeout=45000)
        print(p.inner_text('#note'),errors,p.inner_text('#error'))
        wait('#meta0 button')
        with p.expect_download() as out:click('#meta0 button')
        path=work/('case-'+variant+'.zip')
        out.value.save_as(path)
        with zipfile.ZipFile(path) as z:
            with zipfile.ZipFile(io.BytesIO(z.read('0001_BOL-12-GR/materials-1.zip'))) as package:
                assert package.read('images/1.jpg')==Path('cases/bag-'+variant.lower()+'.jpg').read_bytes()
                assert ('Zíper' if variant=='A' else 'Trabalho') in package.read('copy.txt').decode()
                assert package.read('qa.txt') and package.read('pricing.txt') and package.read('captions.srt')
    print(p.inner_text('#results')[:550])
    assert p.locator('#strip button').count()==2
    assert p.locator('.pair img').count()==2
    click('#strip button:last-child');click('#hero');click('#zoom img')
    click('#fav');p.wait_for_timeout(800)
    p.evaluate('window.scrollTo(0,0)')
    p.screenshot(path=work/'product-detail.png')
    p.locator('#compare').evaluate('e=>e.scrollIntoView()')
    p.screenshot(path=work/'product-compare.png')
    p.select_option('#side0',index=1)
    wait('text=当前为同一次执行，请再运行或选择另一版。')
    p.goto(url+'/products');click('button:text-is("详情")');wait('#meta0 button')
    assert not errors,errors
    print('PASS')
 finally:
    print(errors,p.locator('main').inner_text()[:350])
    b.close()


