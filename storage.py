"""Project store, optimistic writes and append-only local asset library."""
import sqlite3, json, zlib, base64, hashlib, time, io, zipfile, pathlib
from contextlib import closing
from PIL import Image
ROOT=pathlib.Path(__file__).resolve().parent/'data'
from backend import database, broker
DDL="""
    CREATE TABLE IF NOT EXISTS docs(kind TEXT, id TEXT, title TEXT, version INTEGER, stamp INTEGER, body BLOB,PRIMARY KEY(kind,id));
    CREATE TABLE IF NOT EXISTS files(digest TEXT PRIMARY KEY,ext TEXT,body BLOB);
    CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY,project TEXT,sku TEXT,kind TEXT,title TEXT,digest TEXT,stamp INTEGER,fav INTEGER DEFAULT 0,UNIQUE(project,sku,kind,digest));
    CREATE INDEX IF NOT EXISTS project_assets ON assets(project,stamp);
    """
def connect():
    if database.MYSQL:return database.Connection()
    ROOT.mkdir(exist_ok=True)
    c=sqlite3.connect(ROOT/'ecompilot.sqlite3',timeout=20)
    c.row_factory=sqlite3.Row
    c.execute('pragma journal_mode=WAL')
    c.executescript(DDL)
    return c
def store(c,project,sku,kind,title,raw,ext):
    sig=hashlib.sha256(raw).hexdigest()
    c.execute('INSERT OR IGNORE INTO files VALUES(?,?,?)',(sig,ext,raw))
    cur=c.execute('INSERT OR IGNORE INTO assets(project,sku,kind,title,digest,stamp) VALUES(?,?,?,?,?,?)',(project,sku,kind,title,sig,int(time.time()*1000)))
    return cur.rowcount
def capture(c,p):
    project=p['id']
    def binary(v,sku,kind,title,ext=''):
        if not v or not isinstance(v,str):return
        try:b=base64.b64decode(v,validate=True)
        except ValueError:return
        if not ext:
            ext='png' if b.startswith(b'\x89PNG') else 'jpg' if b.startswith(b'\xff\xd8') else 'webp' if b[8:12]==b'WEBP' else ''
        if ext and store(c,project,sku,kind,title,b,ext) and ext=='zip':
            try:
                with zipfile.ZipFile(io.BytesIO(b)) as z:
                    if sum(info.file_size for info in z.infolist())>100_000_000:return
                    for info in z.infolist():
                        if info.filename.startswith('images/') and info.file_size<=20_000_000:
                            binary(base64.b64encode(z.read(info)).decode(),sku,'image',info.filename.split('/')[-1])
            except (RuntimeError,ValueError,zipfile.BadZipFile,OSError):pass
    def content(obj,sku,title):
        if not isinstance(obj,dict):return
        for f,label in [('copy','商品文案'),('voice','视频配音稿'),('board','分镜'),('prompts','九图提示词'),('imagePrompt','图片提示词'),('qa','质检报告')]:
            text=obj.get(f)
            if isinstance(text,str) and text.strip():store(c,project,sku,'text',title+' · '+label,text.encode(),'txt')
    def pics(seq,sku,title):
        for i,v in enumerate(seq or []):binary(v,sku,'image',title+' '+str(i+1))
    binary(p.get('photo'),'','original','商品原图')
    pics(p.get('pics'),'','商品图');content(p,'','工作台')
    graph=p.get('workflow') or {}
    if not any(n.get('k') in (15,19) for n in graph.get('nodes',[])):
        for n in graph.get('nodes',[]):
            title=n.get('title','画布')
            pics(n.get('images'),'',title);content(n.get('output'),'',title)
            binary(n.get('archive'),'','package',title,'zip')
    for item in p.get('loopItems',[]):
        sku=item['row']['sku']
        binary(item.get('photo'),sku,'original','商品原图')
        for step in item.get('steps',[]):
            pics(step.get('pics'),sku,step['title']);content(step.get('data'),sku,step['title'])
        for file in item.get('files',[]):binary(file,sku,'package','上架素材包','zip')
def api(d):
    op=d['op'];kind=d.get('kind','projects')
    if kind not in ('projects','previous'):raise ValueError('未知数据集')
    with closing(connect()) as c,c:
        if op=='catalog':
            rows=[]
            for r in c.execute("SELECT * FROM docs WHERE kind='projects' ORDER BY stamp DESC"):
                p=json.loads(zlib.decompress(r['body']))
                row={k:p.get(k,'') for k in ('name','sku','price','cost','fee','spec','demo','archived')}
                row.update(id=r['id'],version=r['version'],stamp=r['stamp'],photo=bool(p.get('photo')),count=len(p.get('loopItems') or []))
                rows.append(row)
            return rows
        if op=='list':return [dict(r) for r in c.execute("SELECT id,title AS name,version FROM docs WHERE kind='projects' ORDER BY stamp DESC")]
        if op=='get':
            row=c.execute('SELECT body,version FROM docs WHERE kind=? AND id=?',(kind,d['id'])).fetchone()
            if row:return {'doc':json.loads(zlib.decompress(row['body'])),'version':row['version']}
            return None
        if op in ('put','migrate'):
            p=d['doc'];pid=p['id']
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT version FROM docs WHERE kind=? AND id=?',(kind,pid)).fetchone()
            old=row[0] if row else 0
            if op=='migrate' and old:return old
            if kind=='projects' and old!=d.get('version',0):raise ValueError('另一窗口已更新此项目。请先下载当前页面备份，刷新后再继续。')
            if d.get('unique_sku') and kind=='projects':
                for other in c.execute("SELECT body FROM docs WHERE kind='projects' AND id!=?",(pid,)):
                    existing=json.loads(zlib.decompress(other[0]))
                    if not existing.get('loopItems') and str(existing.get('sku','')).strip().casefold()==p['sku'].casefold():
                        raise ValueError('该 SKU 已存在，请检查归档或修改编号')
            blob=zlib.compress(json.dumps(p,ensure_ascii=False,separators=(',',':')).encode(),1)
            c.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)',(kind,pid,p.get('name',''),old+1,int(time.time()*1000),blob))
            if kind=='projects':capture(c,p)
            return old+1
        if op=='library':
            cond=[];args=[]
            for key,col in [('project','a.project'),('type','a.kind')]:
                if d.get(key):cond.append(col+'=?');args.append(d[key])
            if d.get('fav'):cond.append('fav=1')
            if d.get('q'):
                cond.append("instr(lower(a.title||' '||a.sku||' '||p.title),lower(?))>0");args.append(d['q'])
            sql=" FROM assets a JOIN docs p ON p.id=a.project AND p.kind='projects' JOIN files f ON f.digest=a.digest WHERE "+(' AND '.join(cond) or '1')
            rows=c.execute('SELECT a.id,a.title,a.project,a.sku,a.kind,a.stamp,a.fav,p.title AS product,f.ext,length(f.body) AS bytes'+sql+' ORDER BY a.id DESC LIMIT 24 OFFSET ?',args+[max(0,int(d.get('offset',0)))])
            return {'rows':[dict(r) for r in rows],'count':c.execute('SELECT count(*)'+sql,args).fetchone()[0]}
        if op=='file':
            r=c.execute('SELECT f.body,f.ext,f.digest FROM assets a JOIN files f USING(digest) WHERE a.id=?',(d['id'],)).fetchone()
            if not r:raise ValueError('素材不存在')
            def render():
                with Image.open(io.BytesIO(r['body'])) as im:
                    im.thumbnail((480,310))
                    out=io.BytesIO()
                    im.convert('RGB').save(out,'JPEG',quality=82)
                    return base64.b64encode(out.getvalue())
            if d.get('thumb') and r['ext'] in ('jpg','png','webp'):
                return broker.thumbnail(r['digest'],render).decode()
            return base64.b64encode(r['body']).decode()
        if op=='favorite':
            c.execute('UPDATE assets SET fav=1-fav WHERE id=?',(d['id'],));return True
        if op=='upload':
            raw=base64.b64decode(d['data'],validate=True)
            if len(raw)>50_000_000:raise ValueError('文件超过 50 MB')
            ext=d['ext'].lower()
            if ext in ('mp4','webm'):
                if not (raw[4:8]==b'ftyp' if ext=='mp4' else raw.startswith(b'\x1aE\xdf\xa3')):raise ValueError('视频文件格式无效')
                typ='video'
            else:
                with Image.open(io.BytesIO(raw),formats=['JPEG','PNG','WEBP']) as im:
                    if im.width*im.height>16000000:raise ValueError('图片超过 1600 万像素')
                    ext=im.format.lower().replace('jpeg','jpg');im.verify()
                typ='image'
            store(c,d['project'],d.get('sku',''),typ,d['title'],raw,ext);return True
        if op=='backup':
            with closing(sqlite3.connect(':memory:')) as dest:
                c.backup(dest)
                return base64.b64encode(dest.serialize()).decode()
        raise ValueError('未知存储操作')
