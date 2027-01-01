"""Identity store is separate from exportable project data."""
import os
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
import uuid
from collections import deque
from contextlib import closing, contextmanager

import jwt
import storage
from . import database

ROLES = {'admin': '管理员', 'operator': '运营', 'viewer': '只读'}
COOKIE = 'ep_session_compose' if os.environ.get('EP_CONTAINER')=='1' else 'ep_session'
ISSUER = 'ecompilot-local'
AUDIENCE = 'ecompilot-workspace'
LIFETIME = 8 * 3600
# Restarts invalidate outstanding sessions. No signing key in backups or source.
_KEY = secrets.token_bytes(32)
_limit_lock = threading.Lock()
_attempts = deque()
_hash_slots = threading.BoundedSemaphore(2)
DDL = """
CREATE TABLE IF NOT EXISTS audit_events(
 id INTEGER PRIMARY KEY,stamp INTEGER,trace TEXT UNIQUE,actor TEXT,role TEXT,action TEXT,
 target TEXT,method TEXT,status INTEGER,elapsed INTEGER);
CREATE INDEX IF NOT EXISTS audit_actor ON audit_events(actor,id);
CREATE TABLE IF NOT EXISTS accounts(
 id TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE NOT NULL,
 role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
 salt BLOB NOT NULL, verifier BLOB NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
 jti TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES accounts(id), expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_uid ON sessions(uid);
"""


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@contextmanager
def db():
    if database.MYSQL:
        with closing(database.Connection()) as c,c:
            yield c
        return
    storage.ROOT.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(storage.ROOT / 'identity.sqlite3', timeout=10)) as c, c:
        c.row_factory = sqlite3.Row
        c.executescript(DDL)
        yield c


def initialized():
    with db() as c:
        return bool(c.execute('SELECT 1 FROM accounts LIMIT 1').fetchone())


def public(row):
    return {k:row[k] for k in ('id','username','role','created')} | {'active':bool(row['active'])}


def accounts():
    with db() as c:
        return [public(x) for x in c.execute('SELECT * FROM accounts ORDER BY rowid')]


def validate_password(password):
    if not isinstance(password,str) or not 12 <= len(password) <= 128 or not password.strip():
        raise Problem(422,'密码需为 12–128 个字符')


def derive(password,salt):
    with _hash_slots:
        return hashlib.scrypt(password.encode(),salt=salt,n=2**17,r=8,p=1,
                              maxmem=192*1024*1024,dklen=32)


def create(data,first=False):
    role='admin' if first else data.get('role')
    name=data.get('username')
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{3,40}',name):
        raise Problem(422,'用户名需为 3–40 位字母、数字、点、横线或下划线')
    if not isinstance(role,str) or role not in ROLES:
        raise Problem(422,'请选择有效角色')
    password=data.get('password')
    validate_password(password)
    uid,salt=uuid.uuid4().hex,secrets.token_bytes(16)
    with db() as c:
        if first and c.execute('SELECT 1 FROM accounts LIMIT 1').fetchone():
            raise Problem(409,'管理员已初始化，请登录')
        verifier=derive(password,salt)
        c.execute('BEGIN IMMEDIATE')
        if first and c.execute('SELECT 1 FROM accounts LIMIT 1').fetchone():
            raise Problem(409,'管理员已初始化，请登录')
        try:
            c.execute('INSERT INTO accounts VALUES(?,?,?,1,?,?,?)',
                      (uid,name,role,salt,verifier,int(time.time())))
        except sqlite3.IntegrityError:
            raise Problem(409,'用户名已存在') from None
        return public(c.execute('SELECT * FROM accounts WHERE id=?',(uid,)).fetchone())


def update(actor,uid,data):
    if uid==actor['id']:
        raise Problem(409,'不可修改自己的角色或停用自己')
    if not data or set(data)-{'active','role'}:
        raise Problem(422,'仅支持修改角色或启用状态')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM accounts WHERE id=?',(uid,)).fetchone()
        if not row:
            raise Problem(404,'用户不存在')
        active=data.get('active',bool(row['active']))
        role=data.get('role',row['role'])
        if not isinstance(active,bool) or not isinstance(role,str) or role not in ROLES:
            raise Problem(422,'角色或状态无效')
        if row['role']=='admin' and row['active'] and (not active or role!='admin'):
            if not c.execute("SELECT 1 FROM accounts WHERE active AND role='admin' AND id!=?",(uid,)).fetchone():
                raise Problem(409,'必须保留一位启用的管理员')
        c.execute('UPDATE accounts SET role=?,active=? WHERE id=?',(role,active,uid))
        c.execute('DELETE FROM sessions WHERE uid=?',(uid,))
        return public(c.execute('SELECT * FROM accounts WHERE id=?',(uid,)).fetchone())


def verify(data):
    name,password=data.get('username'),data.get('password')
    if not isinstance(name,str) or not isinstance(password,str) or len(password)>128:
        raise Problem(422,'登录信息无效')
    with _limit_lock:
        now=time.monotonic()
        while _attempts and _attempts[0]<now-60:
            _attempts.popleft()
        if len(_attempts)>=12:
            raise Problem(429,'尝试次数过多，请稍后再试')
        _attempts.append(now)
    with db() as c:
        row=c.execute('SELECT * FROM accounts WHERE username=?',(name,)).fetchone()
    value=derive(password,row['salt'] if row else bytes(16))
    if not row or not hmac.compare_digest(row['verifier'],value) or not row['active']:
        raise Problem(401,'用户名或密码错误，或账号已停用')
    with _limit_lock:
        if now in _attempts:
            _attempts.remove(now)
    return row


def login(data):
    row=verify(data)
    now=int(time.time())
    claims=dict(sub=row['id'],jti=uuid.uuid4().hex,iat=now,exp=now+LIFETIME,iss=ISSUER,aud=AUDIENCE)
    with db() as c:
        c.execute('DELETE FROM sessions WHERE expires<=?',(now,))
        current=c.execute('SELECT * FROM accounts WHERE id=? AND active AND verifier=?',
                          (row['id'],row['verifier'])).fetchone()
        if not current:
            raise Problem(401,'账号状态变化，请重新登录')
        c.execute('INSERT INTO sessions VALUES(?,?,?)',(claims['jti'],claims['sub'],claims['exp']))
        return public(current),jwt.encode(claims,_KEY,algorithm='HS256')


def authenticate(token):
    denied=Problem(401,'请先登录或重新登录')
    if not token or len(token)>2048:
        raise denied
    try:
        claims=jwt.decode(token,_KEY,algorithms=['HS256'],issuer=ISSUER,audience=AUDIENCE,
                          options={'require':['sub','iss','aud','exp','iat','jti']})
    except jwt.InvalidTokenError:
        raise denied from None
    with db() as c:
        row=c.execute("""SELECT a.* FROM accounts a JOIN sessions s ON s.uid=a.id
            WHERE s.jti=? AND a.id=? AND a.active AND s.expires>?""",
            (claims['jti'],claims['sub'],int(time.time()))).fetchone()
        if not row:
            raise denied
        return public(row),claims['jti']


def logout(jti):
    with db() as c:
        c.execute('DELETE FROM sessions WHERE jti=?',(jti,))


def change_password(actor,data):
    password=data.get('password')
    validate_password(password)
    row=verify(dict(username=actor['username'],password=data.get('current')))
    if password==data.get('current'):
        raise Problem(422,'新密码不能与旧密码相同')
    salt=secrets.token_bytes(16)
    value=derive(password,salt)
    with db() as c:
        if not c.execute('UPDATE accounts SET salt=?,verifier=? WHERE id=? AND verifier=?',
                         (salt,value,actor['id'],row['verifier'])).rowcount:
            raise Problem(409,'密码已更新，请重新登录')
        c.execute('DELETE FROM sessions WHERE uid=?',(actor['id'],))
