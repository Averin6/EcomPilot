from app import *
import browser_fixture
from patchright.sync_api import sync_playwright
work=R/'.test-work'
work.mkdir(exist_ok=True)
work.mkdir(exist_ok=True)
source=work/'products.csv'
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 p=b.new_page(viewport={'width':1540,'height':960})
 p.set_default_timeout(9000)
 errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.on('dialog',lambda x:x.accept('多商品上架与质检') if x.type=='prompt' else x.accept())
 p.goto(browser_fixture.isolated(p))
 click=p.click
 def wait(t):p.wait_for_selector(t,timeout=45000)
 def download(sel,path):
    with p.expect_download(timeout=18000) as dl:click(sel)
    dl.value.save_as(path)
 def menu():click('#manageTemplates')
 def openloop():click('[data-node=b15]')
 def run(sel):click(sel);wait('#batchAll');print(p.inner_text('#batchMsg'))
 try:
    wait('#name');click('#launchGraph');menu();click('#batchPreset')
    menu();p.fill('#tplName','Batch v1');click('#saveTpl')
    click('#myTemplates button:has-text("重命名")');click('#myTemplates button:has-text("更新")')
    download('#myTemplates button:has-text("导出")',work/'batch-template.json')
    click('#myTemplates button:has-text("删除")')
    p.set_input_files('#tplFile',work/'batch-template.json')
    wait('#myTemplates button');p.screenshot(path=work/'templates.png')
    click('#myTemplates button:has-text("应用")');openloop()
    bad=source.read_text(encoding='utf-8-sig').replace(',129,48',',oops,48')
    p.set_input_files('#productFile',{'name':'test.csv','mimeType':'text/csv','buffer':bad.encode()})
    wait('.itemDetail:nth-child(3)')
    run('#batchAll')
    assert '失败 1' in p.inner_text('#batchMsg')
    download('#bundle',work/'partial.zip')
    second=p.locator('.itemDetail').nth(1);second.locator('summary').first.click()
    second.locator('[data-column=price]').fill('129')
    second.locator('.editRow').click()
    run('#retry')
    assert '已处理 3' in p.inner_text('#batchMsg')
    p.reload();wait('#name');click('#launchGraph');openloop();assert '已处理 3' in p.inner_text('#batchMsg')
    download('#bundle',work/'repaired.zip')
    with zipfile.ZipFile(work/'partial.zip') as a,zipfile.ZipFile(work/'repaired.zip') as z:
        names=[x for x in a.namelist() if x.endswith('.zip')]
        assert len(names)==2 and all(a.read(x)==z.read(x) for x in names)
    print('RETRY AND PERSISTENCE OK')
    p.set_input_files('#productFile',source);p.wait_for_function("document.getElementById('batchMsg').textContent.includes('待处理 3')")
    run('#batchAll')
    click('#fit')
    p.screenshot(path=work/'batch.png')
    download('#bundle',work/'batch-results.zip')
    with zipfile.ZipFile(work/'batch-results.zip') as z:
        assert z.testzip()==None
        print(z.read('summary.csv').decode('utf-8-sig'))
        rows=list(csv.DictReader(io.StringIO(source.read_text(encoding='utf-8-sig'))))
        assert len(z.namelist())==7
        for i,r in enumerate(rows,1):
            prefix=f"{i:04}_"+r['sku']
            with zipfile.ZipFile(io.BytesIO(z.read(prefix+'/materials-1.zip'))) as inner:
                m=json.loads(inner.read('manifest.json'))
                assert m['sources']['sku']==r['sku'] and m['name']==r['name'] and m['price']==r['price']
                assert inner.testzip()==None and r['name'] in inner.read('copy.txt').decode() and inner.read('qa.txt') and inner.read('captions.srt')
                assert all(o['name'] not in inner.read('copy.txt').decode() for o in rows if o!=r)
    menu();click('#pricePreset');click('[data-node=p0]');run('#batchAll')
    download('#bundle',work/'prices.zip')
    with zipfile.ZipFile(work/'prices.zip') as z:
        for i,r in enumerate(rows,1):
            prefix=f"{i:04}_"+r['sku']
            with zipfile.ZipFile(io.BytesIO(z.read(prefix+'/materials-1.zip'))) as inner:
                text=inner.read('copy.txt').decode()
                print(text)
                assert ('规格方案' if i==1 else '场景方案') in text and r['sku'] in text and all(o['sku'] not in text for o in rows if o!=r)
    click('#leave');click('#new');click('#launchGraph');menu();click('#myTemplates button:has-text("应用")');openloop()
    assert '0 件' in p.inner_text('#batchMsg')
    assert not errors;print('BATCH OK')
 finally:
    print(errors,p.inner_text('#feedback'));p.screenshot(path=work/'batch-end.png');b.close()
