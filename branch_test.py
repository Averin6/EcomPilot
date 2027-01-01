from app import *
import browser_fixture
import threading
from patchright.sync_api import sync_playwright
work=R/'.test-work'
work.mkdir(exist_ok=True)
received=[]
class Local(BaseHTTPRequestHandler):
 def do_POST(self):
    assert self.path=='/v1/chat/completions'
    body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    received.append(body)
    self.send_response(200);self.end_headers()
    self.wfile.write(json.dumps({'choices':[{'message':{'content':'LOCAL TEST '+body['messages'][-1]['content']}}]}).encode())
srv=ThreadingHTTPServer(('127.0.0.1',0),Local)
threading.Thread(target=srv.serve_forever,daemon=True).start()
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='msedge',headless=True)
 p=browser.new_page(viewport={'width':1500,'height':900})
 p.set_default_timeout(6000)
 errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.on('dialog',lambda x:x.accept())
 p.goto(browser_fixture.isolated(p))
 click=p.click
 def pt(s):
    r=p.locator(s).bounding_box();return (r['x']+r['width']/2,r['y']+r['height']/2)
 def drag(a,b):
    p.mouse.move(*pt(a));p.mouse.down();p.mouse.move(*pt(b),steps=16);p.mouse.up()
 def block(i):return '.block:nth-child('+str(i)+')'
 def wire(i,j,port=''):drag(block(i)+' .out'+port,block(j)+' .in')
 def edit(i,values):
    click(block(i))
    for k,v in values.items():
        sel='[data-opt='+k+']'
        if k in ['mode','dest','op','field']:p.select_option(sel,v)
        else:p.fill(sel,v)
    click('#commit');click('#closePanel');click('#fit')
 def run():
    click('#runGraph');p.wait_for_selector('#commit')
    print(p.inner_text('#feedback'))
    return json.loads(p.input_value('#jsonData'))
 try:
    p.wait_for_selector('#name');click('aside button:has-text("模型设置")')
    p.fill('#url','http://127.0.0.1:'+str(srv.server_port)+'/v1');p.fill('#lm','test-only')
    click('#launchGraph');click('#emptyGraph')
    for k,x,y in [(12,175,360),(13,520,200),(13,520,510),(14,910,200),(14,910,510),(10,1190,360)]:
        p.locator('[data-type="'+str(k)+'"]').drag_to(p.locator('#space'),target_position={'x':x,'y':y})
    click('#fit')
    wire(1,2,'.yes');wire(1,3,'.no');wire(2,4);wire(3,5);wire(4,6);wire(5,6)
    print(p.inner_text('#graphCount'));assert '6 条' in p.inner_text('#graphCount')
    edit(2,{'template':'HIGH {{name}} R$ {{price}}'});edit(3,{'template':'LOW {{name}}'})
    edit(4,{'mode':'api','system':'test system','dest':'copy'})
    v=run();print(v.get('aiText'));assert v['copy']=='LOCAL TEST HIGH Patinete Elétrico 500W R$ 2199'
    assert len(received)==1 and received[0]['messages'][0]['content']=='test system' and received[0]['model']=='test-only'
    click('#closePanel');click('#fit');p.screenshot(path=work/'route.png')
    edit(1,{'value':'3000'})
    v=run();print(v.get('aiText'));assert 'LOW' in v['aiText'] and '离线模拟' in v['aiText'] and 'copy' not in v and len(received)==1
    click('#closePanel');click('#fit');click(block(1));p.screenshot(path=work/'condition.png')
    p.reload();p.wait_for_selector('#name');click('#launchGraph')
    v=run();assert 'LOW' in v['aiText']
    click('#closePanel');click('#fit')
    edit(3,{'template':'{{unknown}}'});run();assert 'unknown' in p.inner_text('#feedback')
    click('#closePanel');click('#sampleBranch');v=run()
    assert '规格' in v['copy'] and v['branch']=='yes'
    click('#closePanel');click('#fit');p.screenshot(path=work/'preset.png')
    edit(1,{'value':'3000'});v=run();assert '场景' in v['copy'] and v['branch']=='no'
    print('PRESET OK')
    print('IF, PROMPT, AI, MERGE, RELOAD AND VALIDATION OK')
 finally:
    print(errors,p.inner_text('#feedback'));p.screenshot(path=work/'route-end.png');browser.close();srv.shutdown()
 assert not errors
