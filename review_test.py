"""Run against an isolated server and a real Edge browser."""
import os
from contextlib import closing
import app
import storage
from backend import database, identity
from browser_fixture import isolated
from patchright.sync_api import sync_playwright
from urllib.parse import urlsplit, parse_qs
import zipfile

if database.MYSQL:
    if not os.environ.get('EP_MYSQL_DB','').startswith('ep_test_'):
        raise SystemExit('Use a disposable ep_test_* database')
    with closing(storage.connect()) as db:
        if identity.initialized() or db.execute('SELECT 1 FROM jobs LIMIT 1').fetchone():
            raise SystemExit('Use an empty test database')

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    url=isolated(page)
    page.goto(url+'/showcase')
    page.click('#tour')
    page.wait_for_url('**/product?**',timeout=30000)
    job=parse_qs(urlsplit(page.url).query)['right'][0]
    page.goto(url+'/history#'+job)
    page.set_default_timeout(8000)
    def request(op,**kw):
        return page.request.post(url+'/',headers={'Origin':url},data=dict(step=24,op=op,id=job,**kw))
    stage=next(x for x in request('detail').json()['data'] if x['status']=='需复核')
    key=dict(idx=stage['idx'],node=stage['node'])
    assert request('review',**key,decision='accept',version=0,note='误操作').status==422
    page.click('#reviewOpen')
    page.wait_for_selector('#report:has-text("未通过")',state="attached")
    assert page.is_disabled('#acceptReview')
    page.click('#reject')
    page.wait_for_selector('#reviewError:not(:empty)')
    page.fill('#opinion','请更换白底主图')
    page.click('#reject')
    page.wait_for_selector('#revCopy:visible')
    page.fill('#revCopy',page.input_value('#revCopy')+'\nUso diario')
    page.click('#useWhite')
    page.wait_for_selector('#reviewHint:has-text("已预览")')
    page.fill('#opinion','已修改主图和文案')
    page.click('#recheck')
    page.wait_for_selector('#acceptReview:visible')
    assert '未通过' not in page.inner_text('#report')
    page.fill('#opinion','已核对商品信息')
    page.click('#acceptReview')
    page.wait_for_selector('#approvedZip:visible')
    page.reload()
    page.click('#reviewOpen')
    page.wait_for_selector('#approvedZip:visible')
    assert '复核通过' in page.inner_text('#jobs .chosen')
    assert page.locator('#reviewLog article').count()==3
    print(page.inner_text('#reviewLog'))
    with page.expect_download() as result:
        page.click('#approvedZip')
    with zipfile.ZipFile(result.value.path()) as z:
        assert 'Uso diario' in z.read('copy.txt').decode()
        assert '未通过' not in z.read('qa.txt').decode()
    assert request('review',**key,decision='reject',version=0,note='过期操作').status==409
    assert '未通过' in request('stage',**key).json()['data']['outputs']['qa']
    assert len(request('review',**key).json()['data']['log'])==3
    assert not errors,errors
    print('PASS')
    browser.close()
