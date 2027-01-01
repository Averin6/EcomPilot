from app import *
import browser_fixture
from patchright.sync_api import sync_playwright
import threading, workflow_http
from email.parser import BytesParser
from email.policy import default
work=R/'.test-work'
work.mkdir(exist_ok=True)
work.mkdir(exist_ok=True)
photos=[]
with zipfile.ZipFile('../demo.zip') as z:
 for i in range(1,4):photos.append(z.read(f'images/{i}.jpg'))
assert len(set(photos))==3
calls=[]
class Mock(BaseHTTPRequestHandler):
 def send(self,data):
    self.send_response(200);self.end_headers();self.wfile.write(json.dumps(data).encode())
 def do_GET(self):
    assert self.path=='/v1/models' and self.headers['Authorization']=='Bearer ephemeral-test'
    self.send({'data':[{'id':'edit-test'}]})
 def do_POST(self):
    assert self.path=='/v1/images/edits' and self.headers['Authorization']=='Bearer ephemeral-test'
    raw=self.rfile.read(int(self.headers['Content-Length']))
    parts=BytesParser(policy=default).parsebytes(('Content-Type: '+self.headers['Content-Type']+'\r\n\r\n').encode()+raw)
    data={part.get_param('name',header='content-disposition'):part.get_payload(decode=True) for part in parts.iter_parts()}
    assert data['model']==b'edit-test'
    calls.append(data)
    self.send(workflow_http.demo({'prompt':'Test reference '+str(len(calls))}))
srv=ThreadingHTTPServer(('127.0.0.1',0),Mock)
threading.Thread(target=srv.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(srv.server_port)+'/v1'
def photo(i):return {'name':str(i)+'.jpg','mimeType':'image/jpeg','buffer':photos[i]}
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='msedge',headless=True)
 p=browser.new_page(viewport={'width':1500,'height':1000});p.set_default_timeout(8000)
 errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.on('dialog',lambda x:x.accept())
 p.goto(browser_fixture.isolated(p))
 click=p.click
 def wait(s):p.wait_for_selector(s,timeout=22000)
 def download(s,path):
    with p.expect_download(timeout=15000) as dl:click(s)
    dl.value.save_as(path)
 def menu():click('aside button:has-text("模型设置")')
 def setapi(node):
    click(node);p.select_option('[data-opt=service]','api')
    profile=p.locator('#providerName')
    p.select_option('[data-opt=profile]',index=1)
    click('#commit');click('#closePanel');click('#fit')
 try:
    wait('#name');menu();click('#addModel');p.fill('#providerName','本机修图接口 · 测试');p.select_option('#providerKind','edit')
    p.fill('#providerUrl',url);p.fill('#providerKey','ephemeral-test');click('#testModels')
    p.wait_for_function("document.querySelector('#providerModel').value==='edit-test'")
    p.check('#asDefault');click('#saveModel')
    for kind,name in [('image','文生图 · 测试'),('text','文本 · 测试')]:
        click('#addModel');p.fill('#providerName',name);p.select_option('#providerKind',kind)
        p.fill('#providerUrl',url);p.fill('#providerModel',kind+'-test');click('#saveModel')
    p.reload();wait('#name');menu()
    assert p.locator('#profileRows .panel').count()==3 and '待输入密钥' in p.inner_text('#profileRows')
    assert p.input_value('#default-edit')
    click('#profileRows button:has-text("编辑")');assert p.input_value('#providerKey')==''
    p.fill('#providerKey','ephemeral-test');click('#saveModel')
    p.locator('#modelCenter').scroll_into_view_if_needed();p.locator('#modelCenter').screenshot(path=work/'model-center.png')
    click('nav button:first-child');p.set_input_files('#photo',photo(0));wait('#body img')
    click('#launchGraph');click('#manageTemplates');click('#editPreset')
    setapi('[data-node=edit]');click('#runGraph');wait('#getArchive')
    assert calls[0]['image']==photos[0]
    click('#closePanel');click('#fit');click('[data-node=edit]');wait('#referenceView img');click('#tabOut');wait('#generatedPics img')
    p.screenshot(path=work/'reference-node.png')
    click('#closePanel');click('#manageTemplates');click('#editBatch');setapi('[data-node=b4]')
    click('[data-node=b15]');click('#loadExample');wait('.itemDetail:nth-child(3)')
    def attach(i):
        el=p.locator('.itemDetail').nth(i);el.locator('summary').first.click();el.locator('input[type=file]').set_input_files(photo(i));el.locator('.editRow').click();wait('.itemDetail:nth-child(3)')
    attach(0);attach(2);click('#batchAll');wait('#batchAll');print(p.inner_text('#batchMsg'))
    assert '失败 1' in p.inner_text('#batchMsg') and len(calls)==3
    attach(1);click('#retry');wait('#batchAll');print(p.inner_text('#batchMsg'))
    assert [c['image'] for c in calls]==[photos[i] for i in [0,0,2,1]]
    assert '已处理 3' in p.inner_text('#batchMsg')
    download('#bundle',work/'reference-test.zip')
    with zipfile.ZipFile(work/'reference-test.zip') as z:
        assert z.testzip()==None and len(z.namelist())==7
        for f in z.namelist():
            if f.endswith('.zip'):
                with zipfile.ZipFile(io.BytesIO(z.read(f))) as zz:
                    m=json.loads(zz.read('manifest.json'))
                    assert m['name'] in zz.read('image-prompt.txt').decode()
                    assert zz.read('images/1.png').startswith(b'\x89PNG') and '1024' in zz.read('qa.txt').decode()
    click('#closePanel');click('#leave');download('#backup',work/'profilebackup.json')
    click('#launchGraph');click('#emptyGraph')
    for k,x in [(17,185),(18,600),(9,955)]:
        p.locator('[data-type="'+str(k)+'"]').drag_to(p.locator('#space'),target_position={'x':x,'y':300})
    click('#fit')
    def center(s):
        q=p.locator(s).bounding_box()
        return q['x']+q['width']/2,q['y']+q['height']/2
    a,c,e=['.block:nth-child('+str(i)+')' for i in (1,2,3)]
    for i,j in [(a,c),(c,e)]:
        p.mouse.move(*center(i+' .out'));p.mouse.down();p.mouse.move(*center(j+' .in'),steps=12);p.mouse.up()
    click(a);p.fill('[data-opt=template]','Test upstream image');click('#commit');click('#closePanel');click('#fit')
    click(c);p.select_option('[data-opt=reference]','upstream');p.select_option('[data-opt=service]','api')
    click('#commit');click('#closePanel');click('#fit');click('#runGraph');wait('#getArchive')
    assert len(calls)==5
    download('#getArchive',work/'final-edit.zip')
    click('#closePanel');click('#fit');click(a);click('#tabOut')
    download('#generatedPics a',work/'first-ref.png')
    assert (work/'first-ref.png').read_bytes()==calls[-1]['image']
    with zipfile.ZipFile(work/'final-edit.zip') as z:
        assert json.loads(z.read('manifest.json'))['images']==1
        assert z.read('images/1.png')!=calls[-1]['image']
    print('UPSTREAM IMAGE AND DEFAULT EDIT MODEL OK')
    assert b'ephemeral-test' not in (work/'profilebackup.json').read_bytes()
    assert not errors
    print('PROFILE RELOAD, MODEL DISCOVERY, SINGLE, LOOP, MISSING IMAGE, RETRY AND EXPORT OK')
 finally:
    print(errors,p.inner_text('#feedback'));p.screenshot(path=work/'edit-end.png');browser.close();srv.shutdown()
