from app import *
import browser_fixture
from patchright.sync_api import sync_playwright
import threading, workflow_http
from PIL import Image
work=R/'.test-work'
work.mkdir(exist_ok=True)
work.mkdir(exist_ok=True)
received=[]
class Local(BaseHTTPRequestHandler):
 def reply(self,obj):
    self.send_response(200);self.end_headers();self.wfile.write(json.dumps(obj).encode())
 def do_GET(self):
    if self.path=='/missing':return self.send_error(404)
    assert self.path.startswith('/query?name=Patinete%20El') and self.headers['Authorization']=='Bearer test-secret'
    self.reply({'result':[{'brief':'Independent mock'}]})
 def do_POST(self):
    assert self.path=='/v1/images/generations'
    data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    assert data['model']=='mock-paint' and data['prompt']=='Independent mock' and data['size']=='1024x1024'
    received.append(data)
    self.reply(workflow_http.demo(data))
srv=ThreadingHTTPServer(('127.0.0.1',0),Local)
threading.Thread(target=srv.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(srv.server_port)
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='msedge',headless=True)
 p=browser.new_page(viewport={'width':1520,'height':940})
 p.set_default_timeout(8000)
 errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.on('dialog',lambda x:x.accept())
 p.goto(browser_fixture.isolated(p))
 click=p.click
 def pt(s):
    r=p.locator(s).bounding_box();return (r['x']+r['width']/2,r['y']+r['height']/2)
 def drag(a,b):
    p.mouse.move(*pt(a));p.mouse.down();p.mouse.move(*pt(b),steps=16);p.mouse.up()
 def download(sel,path):
    with p.expect_download(timeout=18000) as dl:click(sel)
    dl.value.save_as(path)
 def edit(values):
    for k,v in values.items():
        sel='[data-opt='+k+']'
        if k in ['method','service','size','amount']:p.select_option(sel,v)
        else:p.fill(sel,v)
 def save():
    click('#commit');click('#closePanel');click('#fit')
 try:
    p.wait_for_selector('#name');click('#launchGraph');click('#manageTemplates');click('#webPreset');click('#manageTemplates');p.fill('#tplName','HTTP 与图片批处理演示');click('#saveTpl');download('#myTemplates button:nth-of-type(4)',work/'http-image-template.json');click('#closeMgr')
    click('[data-node=web0]');p.set_input_files('#productFile',work/'products.csv')
    p.wait_for_selector('.itemDetail:nth-child(3)');click('#batchAll');p.wait_for_selector('#bundle',timeout=25000)
    print(p.inner_text('#batchMsg'))
    assert '已处理 3' in p.inner_text('#batchMsg'),p.inner_text('#itemList')
    first=p.locator('.itemDetail').first;first.locator('summary').first.click()
    first.locator('summary:has-text("商品图预览")').click()
    assert first.locator('img').count()==1
    download('#bundle',work/'http-image-batch.zip')
    with zipfile.ZipFile(work/'http-image-batch.zip') as z:
        assert z.testzip()==None
        ims=[]
        for idx,row in enumerate(csv.DictReader((work/'products.csv').open(encoding='utf-8-sig')),1):
            prefix=f"{idx:04}_"+row['sku']
            steps=json.loads(z.read(prefix+'/result.json'))['steps']
            assert steps[1]['data']['httpStatus']=='200' and row['name'] in steps[1]['data']['httpValue']
            with zipfile.ZipFile(io.BytesIO(z.read(prefix+'/materials-1.zip'))) as inner:
                assert inner.testzip()==None
                assert row['name'] in inner.read('copy.txt').decode() and inner.read('pricing.txt') and inner.read('storyboard.txt') and inner.read('captions.srt')
                assert '1024' in inner.read('qa.txt').decode()
                assert row['sku'] in inner.read('image-prompt.txt').decode()
                pic=inner.read('images/1.png');im=Image.open(io.BytesIO(pic));assert im.size==(1024,1024);im.verify();ims.append(pic)
        assert len(set(ims))==3
    print('THREE PRODUCTS OK')
    click('#closePanel');click('#fit');p.screenshot(path=work/'http-workflow.png');click('#leave')
    click('aside button:has-text("模型设置")');p.fill('#url',url+'/v1');p.fill('#im','mock-paint')
    click('#launchGraph');click('#emptyGraph')
    for k,x in [(16,160),(13,480),(17,800),(9,1110)]:
        p.locator('[data-type="'+str(k)+'"]').drag_to(p.locator('#space'),target_position={'x':x,'y':350})
    click('#fit')
    a,b,c,e=['.block:nth-child('+str(i)+')' for i in range(1,5)]
    for i,j in [(a,b),(b,c),(c,e)]:drag(i+' .out',j+' .in')
    click(a);edit({'method':'GET','endpoint':url+'/missing','path':'result.0.brief'});save()
    click('#runGraph');p.wait_for_selector('#commit');print(p.inner_text('#feedback'));assert '404' in p.inner_text('#feedback')
    edit({'endpoint':url+'/query?name={{name}}'});p.fill('#nodeToken','test-secret');save()
    click(b);edit({'template':'{{httpValue}}'});save()
    click(c);edit({'service':'api','size':'1024x1024','amount':'2'});save()
    click('#runGraph');p.wait_for_selector('#getArchive',timeout=18000)
    assert len(received)==2
    download('#getArchive',work/'http-two.zip')
    with zipfile.ZipFile(work/'http-two.zip') as z:assert 'images/2.png' in z.namelist()
    click('#closePanel');click('#fit');click(c);click('#tabOut');assert p.locator('#generatedPics img').count()==2
    p.screenshot(path=work/'image-node.png')
    click('#closePanel');click(a);p.screenshot(path=work/'httpNode.png')
    click('#closePanel');click('#fit');p.screenshot(path=work/'http-single.png');click('#leave');download('#backup',work/'no-token.json')
    assert 'test-secret' not in (work/'no-token.json').read_text(encoding='utf8')
    print('GET API IMAGE AND NO TOKEN IN BACKUP OK')
 finally:
    print(errors,p.inner_text('#feedback'));p.screenshot(path=work/'http-end.png');browser.close();srv.shutdown()
 assert not errors

