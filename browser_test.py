from app import *
import browser_fixture
import threading
from patchright.sync_api import sync_playwright
work=R/'.test-work'
work.mkdir(exist_ok=True)

with zipfile.ZipFile('../demo.zip') as z:(work/'photo.jpg').write_bytes(z.read('images/1.jpg'))
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True,timeout=18000)
 p=b.new_page(viewport={'width':1400,'height':960})
 p.set_default_timeout(12000)
 p.on('pageerror',lambda e:print('ERROR',e))
 p.on('dialog',lambda x:x.accept())
 p.goto(browser_fixture.isolated(p))
 try:
    p.click('#new')
    p.click('#next');assert '请填写' in p.inner_text('#notice')
    for k,v in [('name','Patinete Elétrico 500W'),('spec','Potência:500W'),('cost','935'),('price','2199')]:p.fill('#'+k,v)
    for n in [1,6,7]:
        f=next(agent(n).rglob({1:'sample_patinete_eletrico.csv',6:'sample-ad-report.csv',7:'sample-reviews.csv'}[n]))
        p.set_input_files('#f'+str(n),f);p.get_by_text(f.name,exact=True).wait_for()
    p.set_input_files('#photo',work/'photo.jpg');p.wait_for_selector('#body img')
    p.click('#next');p.get_by_text('确认策略并继续 →').wait_for()
    print(p.inner_text('#body')[:170])
    p.click('#flow button:nth-child(2)');p.wait_for_selector('.bars');p.screenshot(path=work/'market.png')
    p.click('#next');p.wait_for_selector('#next:enabled');print(p.inner_text('#notice'),p.inner_text('#body')[:500])
    p.click('#post button:first-child');p.wait_for_selector('#body .metric');p.screenshot(path=work/'ads.png')
    p.click('#post button:last-child');p.wait_for_selector('#body progress')
    p.click('nav button:nth-child(5)');assert p.locator('#body img').count()==9
    p.screenshot(path=work/'gallery.png',full_page=True);p.click('#body img');p.click('dialog img')
    p.click('nav button:nth-child(4)');p.fill('#editor',p.input_value('#editor')+'\nTeste local.')
    p.click('#next');p.wait_for_selector('#next:enabled')
    p.reload();p.get_by_text('查看导出 →').wait_for();p.click('#next')
    with p.expect_download() as dl:p.click('#download')
    dl.value.save_as(work/'web-test.zip')
    with zipfile.ZipFile(work/'web-test.zip') as z:
        assert z.testzip()==None and len(z.namelist())==20 and b'Teste local.' in z.read('copy.txt')
        print(z.namelist())
    p.click('nav button:nth-child(1)');p.fill('#price','2100');p.click('main button:has-text("导出中心")');p.click('#download');print(p.inner_text('#notice'));assert '请先确认' in p.inner_text('#notice')
    p.click('#new')
    for k,v in [('name','Bolsa'),('spec','Cor:Azul'),('cost','35'),('price','99')]:p.fill('#'+k,v)
    p.click('#next');p.get_by_text('确认策略并继续 →').wait_for()
    p.click('#next');p.wait_for_selector('#next:enabled')
    assert '已跳过' in p.inner_text('#post')
    p.reload();p.get_by_text('查看导出 →').wait_for()
    p.click('main > details summary');p.click('#restore')
    p.get_by_text('继续未完成步骤',exact=False).wait_for()
    print('RESTORE OK')
    with p.expect_download() as dl:p.click('#backup')
    dl.value.save_as(work/'backup.json')
    p.set_input_files('#importer',work/'backup.json')
    p.get_by_text('已导入副本',exact=False).wait_for()
    print('IMPORT OK')
 finally:
    print(p.inner_text('body')[:400]);p.screenshot(path=work/'end.png');b.close()


