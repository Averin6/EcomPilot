from app import *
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
import secrets
pwd=secrets.token_urlsafe(20)
api=url+'/api/v1'
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 errors=[]
 def tab():
    p=b.new_page(viewport={'width':1500,'height':950})
    p.set_default_timeout(12000)
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('dialog',lambda e:e.accept())
    return p
 def login(p,name,setup=False):
    p.goto(url+'/showcase')
    p.wait_for_selector('#go:enabled')
    if setup:
        p.fill('#again',pwd)
        p.screenshot(path=work/'first-login.png')
    p.fill('#name',name);p.fill('#pwd',pwd);p.click('#go')
    p.wait_for_selector('#metrics article')
 def add(name,role):
    p.click('#add');p.fill('#username',name);p.select_option('#role',role)
    p.fill('#password',pwd);p.fill('#repeat',pwd);p.click('#submit')
    p.wait_for_selector('.member:has-text("'+name+'")')
 p=tab()
 try:
    assert p.request.get(api+'/products').status==401
    login(p,'manager',True)
    print('setup ok')
    assert p.request.post(api+'/setup',headers={'Origin':url},data={'username':'test','password':pwd}).status==409
    p.click('#rail a[href="/account"]');add('merch','operator');add('review','viewer')
    p.screenshot(path=work/'permissions.png')
    print('members created')
    actions=p.request.get(api+'/openapi.json').json()['paths']
    print('routes',sum(len(v) for v in actions.values()))
    p.click('#rail a[href="/docs"]');p.wait_for_selector('details summary')
    p.fill('#search','/dashboard')
    p.click('#endpoints details:visible summary');p.click('#endpoints details:visible button')
    p.wait_for_selector('#endpoints details:visible pre:visible')
    p.screenshot(path=work/'api-docs.png')
    client=pw.request.new_context()
    token=client.post(api+'/tokens',data=dict(username='manager',password=pwd)).json()['data']['access_token']
    headers={'Authorization':'Bearer '+token}
    assert client.get(api+'/users',headers=headers).status==200
    assert client.delete(api+'/sessions/current',headers=headers).status==200
    assert client.get(api+'/me',headers=headers).status==401
    print('bearer + revocation ok')
    assert client.get(api+'/me',headers={'Authorization':'Bearer invalid'}).status==401
    assert p.request.post(api+'/jobs',data={},headers={'Origin':url}).status==422
    assert p.request.post(api+'/jobs',data={},headers={'Origin':'https://unrelated.invalid'}).status==403
    assert p.request.patch(api+'/users/'+p.request.get(api+'/me').json()['data']['id'],data={'active':False},headers={'Origin':url}).status==409
    m=tab();login(m,'merch')
    assert m.request.get(api+'/users').status==403
    assert m.request.post(url+'/',headers={'Origin':url},data={'step':21,'op':'backup'}).status==403
    m.click('#rail a[href="/products"]');m.click('#create')
    for k,v in dict(name='Mochila Verde',sku='QA-123',spec='Cor: Verde',price='120',cost='40').items():m.fill('#'+k,v)
    m.click('#save');m.wait_for_selector('#rows tr:has-text("QA-123")')
    prod=m.request.get(api+'/products').json()['data'][0]
    change=api+'/products/'+prod['id']
    assert m.request.patch(change,headers={'Origin':url},data=dict(price=123,version=1)).status==200
    assert m.request.patch(change,headers={'Origin':url},data=dict(price=125,version=1)).status==409
    print('product versioning ok')
    m.click('#rail a[href="/showcase"]');m.click('#tour')
    m.wait_for_selector('#versions .score b',timeout=60000)
    assert m.locator('#versions .score b').all_text_contents()==['90','75']
    with m.expect_download() as dl:m.click('#meta0 button')
    assert zipfile.ZipFile(dl.value.path()).testzip() is None
    print('operator demo + archive ok')
    v=tab();login(v,'review')
    assert not v.is_visible('#tour')
    assert v.request.post(api+'/demos',headers={'Origin':url},data={}).status==403
    assert v.request.patch(change,headers={'Origin':url},data=dict(price=999,version=2)).status==403
    v.click('#track a');v.wait_for_selector('#versions .score b')
    assert v.locator('#meta0 button').count()==0
    assert v.request.get(api+'/jobs/'+v.input_value('#side0')+'/archive').status==403
    print('read only ok')
    p.goto(url+'/account')
    member=p.locator('.member:has-text("review")')
    member.locator('select').select_option('operator');member.locator('.apply').click()
    p.wait_for_selector('#status:has-text("review")')
    assert v.request.get(api+'/me').status==401
    login(v,'review');assert v.is_visible('#tour')
    member.locator('.toggle').click()
    member.locator('.toggle:has-text("启用")').wait_for()
    assert v.request.get(api+'/me').status==401
    assert client.post(api+'/tokens',data=dict(username='review',password=pwd)).status==401
    print('role + disabled ok')
    m.goto(url+'/account');m.click('#change');m.fill('#old',pwd)
    m.fill('#password',pwd+'x');m.fill('#repeat',pwd+'x');m.click('#submit');m.wait_for_selector('#go')
    assert client.post(api+'/tokens',data=dict(username='merch',password=pwd)).status==401
    assert client.post(api+'/tokens',data=dict(username='merch',password=pwd+'x')).status==201
    denied=client.get(api+'/audit',headers={'Authorization':'Bearer '+client.post(api+'/tokens',data=dict(username='merch',password=pwd+'x')).json()['data']['access_token']})
    assert denied.status==403 and denied.json()['code']=='FORBIDDEN'
    trace=denied.json()['request_id']
    assert trace==denied.headers['x-request-id']
    p.click('#rail a[href="/audit"]')
    p.wait_for_selector('#records tr')
    p.screenshot(path=work/'audit.png')
    p.fill('#trace',trace);p.click('#filters button.primary')
    p.wait_for_function("document.querySelectorAll('#records tr').length===1")
    assert '403' in p.inner_text('#records')
    payload=p.request.get(api+'/audit?actor=merch').json()['data']['rows']
    assert pwd not in json.dumps(payload) and any(x['status']==202 for x in payload)
    print('audit + trace OK')
    p.goto(url+'/account')
    p.click('#signout');p.wait_for_selector('#go:enabled')
    p.screenshot(path=work/'login.png')
    assert p.request.get(api+'/me').status==401
    assert not errors,errors
    print('PASS')
 finally:
    print(errors,p.url,p.inner_text('body')[-240:]);b.close()
