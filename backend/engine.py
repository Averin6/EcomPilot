"""Business step dispatch and material generation, independent of the HTTP adapter."""
import sys,json,subprocess,io,base64,urllib.request,zipfile,tempfile,csv,re
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def agent(n):return next((R/'Agents').glob(f'{n:02}_*'))
def model(d,p,image=False):
    url=d['url'].rstrip('/')
    if not url.startswith(('https://','http://localhost:','http://127.0.0.1:')):raise ValueError('需要 HTTPS 或本地模型')
    body=dict(model=d['im'],prompt=p,response_format='b64_json') if image else dict(model=d['lm'],messages=[dict(role='user',content=p)])
    if not image and d.get('system'):
        body['messages'].insert(0,dict(role='system',content=d['system']))
    req=urllib.request.Request(url+('/images/generations' if image else '/chat/completions'),json.dumps(body).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+d['key']})
    with (urllib.request.build_opener(NoRedirect).open if d.get('_protected') else urllib.request.urlopen)(req,timeout=d.get('_timeout',180)) as resp:r=json.load(resp)
    d['_response_usage']=r.get('usage')
    return r['data'][0]['b64_json'] if image else r['choices'][0]['message']['content']
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
def run(d,w):
    import vault
    return vault.invoke(d,w,metered)
def metered(d,w):
    import billing
    d.pop('_response_usage',None)
    return billing.record(d,execute_step,w)
def execute_step(d,w):
    n=d['step']
    if n==26:
        import dashboard,jobs
        return dashboard.api(d,jobs.get(run))
    if n==25:
        import product_view,jobs
        return product_view.api(d,jobs.get(run))
    if n==24:
        import jobs
        return jobs.get(run).api(d)
    if n==21:
        import storage
        return storage.api(d)
    if n in (22,23):
        import excel_io
        return excel_io.read(d) if n==22 else excel_io.write(d)
    if n in (17,18,19,20):
        import workflow_http
        return {17:workflow_http.http_node,18:workflow_http.image_node,19:workflow_http.edit_node,20:workflow_http.profile_models}[n](d)
    if n in (15,16):
        import batch_io
        return batch_io.parse(d['text']) if n==15 else batch_io.pack(d['items'])
    if n==14:
        if not d.get('lm') or not d.get('prompt','').strip():raise ValueError('请填写模型名称和提示词')
        text=model(d,d['prompt'])
        if not isinstance(text,str) or not text.strip():raise ValueError('模型未返回文本')
        return text
    def call(file,*args,check=False):
        path=next((R/'Agents').glob('*/scripts/'+file+'.py'))
        a=subprocess.run([sys.executable,str(path),*map(str,args)],cwd=w,text=True,encoding='utf8',capture_output=True,timeout=60)
        if a.returncode and not(check and a.returncode==1 and a.stdout):raise ValueError(a.stderr or a.stdout)
        return ('需检查\n' if a.returncode else '')+a.stdout
    if n in [1,6,7]:
        f=w/'input.csv'
        if d.get('csv'):f.write_text(d['csv'],encoding='utf8')
        elif d['demo']:f=next(agent(n).rglob({1:'sample_patinete_eletrico.csv',6:'sample-ad-report.csv',7:'sample-reviews.csv'}[n]))
        else:return '未提供数据，已跳过'
        if n==1:
            call('shaduola_parser',f,'-o','clean.json')
            call('market_metrics','clean.json','-o','market','--config-fields','功率,承重')
            if d.get('structured'):return dict(report=(w/'market.md').read_text(encoding='utf8'),metrics=json.loads((w/'market.json').read_text(encoding='utf8')))
            return (w/'market.md').read_text(encoding='utf8')
        if n==6:return call('ad_metrics','diagnose','--file',f,'--price',d['price'],'--product-cost',d['cost'],'--commission',d['fee'],'--return',d.get('returns',2),'--tax',d.get('tax',0),'--target-acos',d.get('acos',25))
        return call('review_stats','--file',f)
    if n==2:return call('sku_pricing','calc','--platform','shopee_br','--cost',d['cost'],'--price',d['price'],'--commission',d['fee'],'--tax',d.get('tax',0),'--return',d.get('returns',2),'--ad',d.get('ad',5))
    name=d['name'];spec=d['spec']
    if n in [3,4,5]:
        if d['ai']:
            rule=(agent(n)/'SKILL.md').read_text(encoding='utf8')
            return model(d,rule+'\n只输出以下成品，不调用工具，不假设任何未提供参数。'+{3:'PT-BR 标题第一行，随后详情页和卖点',4:'9个商品图提示词，每行一个，无编号',5:'PT-BR 15秒配音稿，纯文本，每镜头一句'}[n]+'\n商品资料：'+name+'\n'+spec+'\n'+d.get('copy',''))
        if n==3:return name+'\n\nConfira as características do produto:\n'+spec+'\n\nConfira as especificações antes de comprar.'
        if n==4:return '\n'.join(name+' — '+x+'; preservar o produto, sem texto. '+spec.replace('\n',', ') for x in ['Fundo branco','Vista lateral','Em uso','Detalhes','Material','Dimensões','Transporte','Acabamento','Vista frontal'])
        return '\n'.join(['Conheça '+name+'.','Veja o produto de perto.','Observe cada detalhe do modelo.','Confira os dados na descrição.','Compare com o que você precisa.','Tire suas dúvidas antes de comprar.','Escolha a opção ideal para você.'])
    if n==8:
        with open(w/'spec.csv','w',encoding='utf8',newline='') as f:
            c=csv.writer(f);c.writerow(['参数','数值'])
            for s in spec.splitlines():c.writerow(s.replace('：',':').split(':',1) if ':' in s.replace('：',':') else ['spec',s])
        (w/'text.txt').write_text(d['copy']+'\n'+d['voice'],encoding='utf8')
        (w/'voice.txt').write_text(d['voice'],encoding='utf8')
        report=call('title_lint',d['copy'].splitlines()[0],'--platform','shopee',check=True)+call('spec_consistency','--spec','spec.csv','--text','text.txt',check=True)+call('video_timing','--script','voice.txt','--target',15,check=True)
        if d.get('pics'):
            (w/'main.png').write_bytes(base64.b64decode(d['pics'][0]))
            report+=call('check_main_image','main.png','--platform','shopee',check=True)
        else:report+='\n未上传主图，未执行图片校验'
        return report
    if n==9:
        from PIL import Image,ImageOps,ImageDraw,ImageFont
        if d.get('gen'):return model(d,d['prompt'],True)
        im=Image.open(io.BytesIO(base64.b64decode(d['photo']))).convert('RGB')
        pics=[]
        for i,label in enumerate(['',name,*spec.splitlines(),'Confira os detalhes','Veja o produto','Confira a descrição']+[name]*9):
            if i==9:break
            out=Image.new('RGB',(1080,1080),'white' if not i else ['#eef2ec','#f6f1eb','#edf3fa'][i%3])
            tile=ImageOps.contain(im,(980,980 if not i else 790))
            out.paste(tile,((1080-tile.width)//2,(1080-tile.height)//2+50*bool(i)))
            ImageDraw.Draw(out).text((540,80),label,anchor='mm',fill='#143d37',font=ImageFont.truetype('arial.ttf' if sys.platform=='win32' else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',min(48,1500//max(len(label),1))))
            b=io.BytesIO();out.save(b,'JPEG',quality=90);pics.append(base64.b64encode(b.getvalue()).decode())
        return pics
    if n==10:
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w',8) as z:
            for k in ['market','pricing','copy','prompts','voice','ads','reviews','qa']:z.writestr(k+'.txt',d.get(k,''))
            for i,p in enumerate(d['pics']):z.writestr(f'images/{i+1}.'+('jpg' if p.startswith('/9j') else 'png'),base64.b64decode(p))
            lines=[x.strip() for x in d['voice'].splitlines() if x.strip() and not x.startswith('#')]
            def stamp(ms):return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
            sub=[];t=0
            for i,line in enumerate(lines,1):
                end=t+400*len(line.split())
                sub.append(f'{i}\n{stamp(t)} --> {stamp(end)}\n{line}\n')
                t=end
            if d.get('imagePrompt'):
                z.writestr('image-prompt.txt',d['imagePrompt'])
            z.writestr('captions.srt','\n'.join(sub))
            z.writestr('storyboard.txt',d.get('board',''))
            z.writestr('manifest.json',json.dumps(dict(price=d.get("price"),sources=d.get("sources"),name=name,spec=spec,images=len(d['pics']),demo=d['demo'],status='draft'),ensure_ascii=False))
        return base64.b64encode(b.getvalue()).decode()
