"""Database boundary. SQLite is the default; MySQL uses a fixed schema and bound parameters."""
import os
import sqlite3
import threading
from decimal import Decimal
from pathlib import Path

MODE=os.environ.get('EP_DB','sqlite')
if MODE not in ('sqlite','mysql'):
    raise RuntimeError('EP_DB must be mysql or sqlite')
MYSQL=MODE=='mysql'
_ready=False
_lock=threading.Lock()


class Row(tuple):
    """Named and positional access, matching the storage and CSV consumers."""
    def __new__(cls, fields, values):
        row=super().__new__(cls,(int(v) if isinstance(v,Decimal) and v==int(v)
                                 else float(v) if isinstance(v,Decimal) else v for v in values))
        row.fields=fields
        return row

    def keys(self):
        return self.fields

    def __getitem__(self, key):
        return super().__getitem__(self.fields.index(key) if isinstance(key,str) else key)


class Result:
    def __init__(self, cur):
        self.rowcount=cur.rowcount
        self.lastrowid=cur.lastrowid
        self.fields=tuple(d[0] for d in cur.description or ())
        self.rows=iter(cur.fetchall() if cur.description else ())

    def __iter__(self):
        return (Row(self.fields,row) for row in self.rows)

    def fetchone(self):
        return next(iter(self),None)

    def fetchall(self):
        return list(self)


def statement(sql):
    # Only internal SQL templates reach this function. Parameters are bound afterwards.
    return (sql.replace('INSERT OR REPLACE INTO','REPLACE INTO')
            .replace('INSERT OR IGNORE INTO','INSERT IGNORE INTO')
            .replace("a.title||' '||a.sku||' '||p.title","concat(a.title,' ',a.sku,' ',p.title)")
            .replace("datetime(m.created/1000,'unixepoch','localtime')","FROM_UNIXTIME(m.created/1000)")
            .replace("date(j.created/1000,'unixepoch','localtime')","CAST(DATE(FROM_UNIXTIME(j.created/1000)) AS CHAR)")
            .replace('?', '%s'))


class Connection:
    def __init__(self):
        import pymysql
        global _ready
        self.raw=pymysql.connect(host=os.environ.get('EP_MYSQL_HOST','mysql'),
            port=int(os.environ.get('EP_MYSQL_PORT','3306')),user=os.environ.get('EP_MYSQL_USER','ep'),
            password=os.environ['EP_MYSQL_PASSWORD'],database=os.environ.get('EP_MYSQL_DB','ecompilot'),
            charset='utf8mb4',collation='utf8mb4_bin',connect_timeout=5,read_timeout=90,write_timeout=90,
            autocommit=False)
        self.pending=[]
        try:
            with self.raw.cursor() as cur:
                cur.execute('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
                cur.execute('SET time_zone=%s',(os.environ.get('EP_TIMEZONE','+08:00'),))
                if not _ready:
                    with _lock:
                        if not _ready:
                            schema=Path(__file__).with_name('mysql.sql').read_text('utf8')
                            for part in schema.split(';'):
                                if part.strip():
                                    cur.execute(part)
                            self.raw.commit()
                            _ready=True
        except Exception:
            self.raw.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,exc,*_):
        callbacks,self.pending=self.pending,[]
        if exc is not None:
            self.raw.rollback()
        else:
            self.raw.commit()
            for callback in callbacks:
                callback()

    def close(self):
        self.raw.close()

    def executescript(self,sql):
        # SQLite DDL is supplied by individual modules. All MySQL DDL is in mysql.sql.
        if not sql.strip().upper().startswith('CREATE TABLE'):
            raise ValueError('Unexpected schema script')

    def execute(self,sql,params=()):
        import pymysql
        if sql.startswith('CREATE TABLE IF NOT EXISTS vault('):
            return None
        if sql=='BEGIN IMMEDIATE':
            self.raw.begin()
            sql='SELECT id FROM write_guard WHERE id=1 FOR UPDATE'
        if sql.startswith('UPDATE stages AS dest SET (status,ins,outs)'):
            sql="""UPDATE stages dest JOIN stages src ON src.job=? AND src.idx=dest.idx AND src.node=dest.node
                   SET dest.status=src.status,dest.ins=src.ins,dest.outs=src.outs
                   WHERE dest.job=? AND EXISTS(SELECT 1 FROM reused r WHERE r.job=? AND r.idx=dest.idx AND r.node=dest.node)"""
        with self.raw.cursor() as cur:
            try:
                cur.execute(statement(sql),tuple(params))
            except pymysql.IntegrityError as exc:
                raise sqlite3.IntegrityError('Integrity constraint failed') from exc
            return Result(cur)

    def executemany(self,sql,rows):
        with self.raw.cursor() as cur:
            cur.executemany(statement(sql),list(rows))
            return Result(cur)

    def backup(self,dest):
        """Export a portable business DB, never account or session tables."""
        import storage,jobs,operations,agent_runtime,live,automation
        dest.executescript(storage.DDL+jobs.DDL+operations.DDL+agent_runtime.DDL+live.DDL+automation.DDL+
                           'CREATE TABLE IF NOT EXISTS vault(id TEXT PRIMARY KEY,name TEXT UNIQUE,site TEXT,secret BLOB);')
        self.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        self.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT')
        for table, in dest.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            order=' ORDER BY rowid' if table in ('stages','jobs','case_pairs') else ''
            rows=self.execute('SELECT * FROM '+table+order)
            dest.executemany('INSERT INTO '+table+' VALUES('+','.join('?' for _ in rows.fields)+')',rows)
        dest.commit()
