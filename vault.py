"""Windows user-bound credentials. Only metadata leaves the server."""
import ctypes as ct,uuid,re,json,os
from urllib.parse import urlsplit
from contextlib import closing
import storage

class Blob(ct.Structure):
    _fields_=[('size',ct.c_uint32),('ptr',ct.c_void_p)]

def protect(raw,unseal=False):
    if os.name!='nt' or os.environ.get('EP_CONTAINER')=='1':
        from cryptography.fernet import Fernet,InvalidToken
        key=os.environ.get('EP_VAULT_KEY')
        if not key:
            raise ValueError('请先配置 EP_VAULT_KEY')
        try:
            cipher=Fernet(key.encode())
            return cipher.decrypt(raw) if unseal else cipher.encrypt(raw)
        except (ValueError,InvalidToken):
            raise ValueError('凭证密钥或凭证格式不匹配') from None
    buf=ct.create_string_buffer(raw)
    src=Blob(len(raw),ct.addressof(buf));dst=Blob()
    lib=ct.windll.crypt32
    fn=lib.CryptUnprotectData if unseal else lib.CryptProtectData
    if not fn(ct.byref(src),None,None,None,None,1,ct.byref(dst)):
        raise ValueError('Windows 凭证保护失败，请使用原 Windows 账户')
    try:return ct.string_at(dst.ptr,dst.size)
    finally:ct.windll.kernel32.LocalFree(ct.c_void_p(dst.ptr))

def origin(url):
    u=urlsplit(url)
    if (not u.hostname or u.username is not None or re.search(r'[\s\\]',url)
        or not (u.scheme=='https' or u.scheme=='http' and u.hostname in ('localhost','127.0.0.1'))):
        raise ValueError('请使用 HTTPS 或本机 HTTP 地址')
    return (u.scheme,u.hostname,u.port or (443 if u.scheme=='https' else 80))

def api(c,d):
    c.execute('CREATE TABLE IF NOT EXISTS vault(id TEXT PRIMARY KEY,name TEXT UNIQUE,site TEXT,secret BLOB)')
    if d['op']=='vault_list':return [dict(x) for x in c.execute('SELECT id,name,site FROM vault ORDER BY name')]
    if d['op']=='vault_remove':
        c.execute('DELETE FROM vault WHERE id=?',(d['id'],));return True
    if d['op']!='vault_save':raise ValueError('操作无效')
    url=d['site'];origin(url)
    if urlsplit(url).path not in ('','/') or urlsplit(url).query or urlsplit(url).fragment:raise ValueError('只填源地址，如 https://example.com')
    key=d['secret'].strip();name=d['name'].strip()
    if not name or not re.fullmatch(r'[!-~]{1,8192}',key):raise ValueError('请填写名称和有效的令牌')
    blob=protect(key.encode())
    if d.get('id'):
        if not c.execute('UPDATE vault SET name=?,secret=? WHERE id=? AND site=?',(name,blob,d['id'],url)).rowcount:raise ValueError('凭证不存在或源地址变化')
    else:c.execute('INSERT INTO vault VALUES(?,?,?,?)',(uuid.uuid4().hex,name,url,blob))
    return True

def invoke(d,w,run):
    field='token' if d['step']==17 else 'key'
    ref=d.get(field)
    if not isinstance(ref,dict):return run(d,w)
    if d['step'] not in (3,4,5,9,14,17,18,19,20):raise ValueError('不支持凭证')
    with closing(storage.connect()) as c:
        r=c.execute('SELECT site,secret FROM vault WHERE id=?',(ref['vault'],)).fetchone()
    if not r or origin(d['url'])!=origin(r['site']):raise ValueError('凭证已删除或目标源地址不匹配')
    secret=protect(r['secret'],True).decode()
    data={**d,field:secret,'_protected':True}
    try:out=run(data,w)
    except Exception as e:
        if secret in str(e):raise ValueError('服务返回敏感信息，已隐藏') from None
        raise
    if isinstance(out,str):return out.replace(secret,'[隐藏]')
    if isinstance(out,dict) and 'text' in out:out['text']=out['text'].replace(secret,'[隐藏]')
    if isinstance(out,list):return [x.replace(secret,'[隐藏]') if isinstance(x,str) else x for x in out]
    return out
