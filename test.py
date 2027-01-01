from app import *
d=dict(name='Patinete Elétrico 500W',spec='Potência:500W',price=2199,cost=935,fee=14,demo=True,ai=False,pics=[])
for i,k in enumerate('market pricing copy prompts voice ads reviews qa'.split(),1):
    with tempfile.TemporaryDirectory() as t:
        d[k]=run(dict(d,step=i),Path(t))
        print(k,len(d[k]),d[k][:65])
from PIL import Image,ImageDraw
im=Image.new('RGB',(800,800),'white')
a=ImageDraw.Draw(im)
for x in (130,660):a.ellipse((x-65,590,x+65,720),outline='#152639',width=25)
a.line([(130,650),(220,610),(570,610),(660,650)],'#24685f',30)
a.line([(660,650),(530,105),(410,105)],'#152639',22)
a.text((230,420),'TEST / PLACEHOLDER',fill='red',font_size=24)
b=io.BytesIO();im.save(b,'PNG')
with tempfile.TemporaryDirectory() as t:
    d['pics']=run(dict(d,step=9,photo=base64.b64encode(b.getvalue())),Path(t))
    d['qa']=run(dict(d,step=8),Path(t))
    print(d['qa'][-350:])
    raw=base64.b64decode(run(dict(d,step=10),Path(t)))
    z=zipfile.ZipFile(io.BytesIO(raw));assert len(z.namelist())==20 and z.testzip()==None
    Path('../demo.zip').write_bytes(raw)

