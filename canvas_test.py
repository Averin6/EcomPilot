from app import *
import browser_fixture
from patchright.sync_api import sync_playwright
import threading
work=R/'.test-work'
work.mkdir(exist_ok=True)

with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 p=b.new_page(viewport={'width':1440,'height':930})
 p.set_default_timeout(9000)
 p.on('pageerror',lambda e:print('ERROR',e))
 p.on('dialog',lambda x:x.accept())
 p.goto(browser_fixture.isolated(p))
 click=p.click
 def drag(a,b):
    p.mouse.move(*a);p.mouse.down();p.mouse.move(*b,steps=15);p.mouse.up()
 def pt(s):
    r=p.locator(s).bounding_box();return (r['x']+r['width']/2,r['y']+r['height']/2)
 def edit(k,v):
    if not p.is_visible('#jsonData'):click('#mode')
    data=json.loads(p.input_value('#jsonData'));data[k]=v;p.fill('#jsonData',json.dumps(data));click('#commit')
 try:
    p.wait_for_selector('#name')
    click('#launchGraph');p.screenshot(path=work/'canvas.png')
    click('#runGraph');p.wait_for_selector('#getArchive',timeout=25000)
    with p.expect_download() as dl:click('#getArchive')
    dl.value.save_as(work/'flow.zip')
    with zipfile.ZipFile(work/'flow.zip') as z:assert z.read('copy.txt') and z.read('qa.txt') and z.read('ads.txt')
    print('DEFAULT OK')
    click('#closePanel');click('#emptyGraph')
    for k,x in [(0,375),(3,700),(10,1040)]:p.locator('[data-type="'+str(k)+'"]').drag_to(p.locator('#space'),target_position={'x':x-170,'y':280})
    print(p.inner_text('#graphCount'))
    a,b1,c=['.block:nth-child('+str(j)+')' for j in (1,2,3)]
    x,y=pt(a);drag((x,y),(x+33,y+64));assert pt(a)[1]>y+40
    drag(pt(a+' .out'),pt(b1+' .in'));drag(pt(b1+' .out'),pt(c+' .in'));assert '2 条' in p.inner_text('#graphCount')
    drag(pt(c+' .out'),pt(a+' .in'));assert '循环' in p.inner_text('#feedback')
    click(a);p.fill('[data-key=name]','Produto de teste');click('#commit');click('#tabOut');edit('spec','Cor: Azul');click('#closePanel')
    click('#runGraph');p.wait_for_selector('#commit')
    out=json.loads(p.input_value('#jsonData'));print(out['copy']);assert 'Produto de teste' in out['copy'] and 'Cor: Azul' in out['copy']
    click('#closePanel');p.reload();p.wait_for_selector('#name');click('#launchGraph')
    assert '2 条' in p.inner_text('#graphCount')
    click(b1);click('#tabOut');edit('copy','Nova descrição');click('#closePanel');click(c);click('#runOne');p.wait_for_selector('#commit')
    assert 'Nova descrição' in p.input_value('#jsonData')
    click('#closePanel');click('#fit')
    r=p.locator('.hit').first.bounding_box();p.mouse.click(r['x']+r['width']/2,r['y']+r['height']/2)
    click('#removeEdge');assert '1 条' in p.inner_text('#graphCount')
    click('#undoGraph');assert '2 条' in p.inner_text('#graphCount')
    click(c);click('#mapping summary');p.select_option('#fromField',label='商品文案 ('+p.locator(b1).get_attribute('data-node')+') · copy');p.select_option('#toField','voice');click('#bindField')
    click('#runOne');p.wait_for_selector('#commit')
    assert json.loads(p.input_value('#jsonData'))['voice']=='Nova descrição'
    print('CUSTOM AND MAPPING OK')
    click('#closePanel');click('#resetGraph');click('#runGraph');p.wait_for_selector('#getArchive',timeout=25000);click('#closePanel');click('#fit')
    p.screenshot(path=work/'executed.png')
    click('[data-node=n3]');click('#tabOut');p.screenshot(path=work/'inspector.png')
 finally:
    print(p.inner_text('#feedback'));p.screenshot(path=work/'canvasEnd.png');b.close()


