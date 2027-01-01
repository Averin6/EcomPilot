"""Redis is optional. SQL owns job state. Only committed job ids are published."""
import os
import time
from functools import lru_cache

HOST=os.environ.get('EP_REDIS_HOST')
PREFIX='ecompilot:'+os.environ.get('EP_MYSQL_DB','ecompilot')+':'
QUEUE=PREFIX+'ready'
_retry=0
_reconcile=0


@lru_cache(maxsize=1)
def client():
    import redis
    return redis.Redis(host=HOST,port=int(os.environ.get('EP_REDIS_PORT','6379')),
        password=os.environ.get('EP_REDIS_PASSWORD') or None,socket_connect_timeout=.4,
        socket_timeout=.5,retry=redis.retry.Retry(redis.backoff.NoBackoff(),0))


def call(fn):
    global _retry
    if not HOST or time.monotonic()<_retry:
        return None
    import redis
    try:
        return fn(client())
    except (redis.RedisError,OSError):
        _retry=time.monotonic()+5
        return None


def publish(c,jid):
    if HOST and hasattr(c,'pending'):
        order=c.execute('SELECT rowid FROM jobs WHERE id=?',(jid,)).fetchone()[0]
        c.pending.append(lambda:call(lambda r:r.zadd(QUEUE,{jid:order})))


def take(c):
    global _reconcile
    if HOST and hasattr(c,"pending"):
        if time.monotonic()>=_reconcile:
            waiting=c.execute("SELECT id,rowid FROM jobs WHERE status='排队中' ORDER BY rowid LIMIT 1000")
            ids={r['id']:r['rowid'] for r in waiting}
            if ids:
                call(lambda r:r.zadd(QUEUE,ids))
            _reconcile=time.monotonic()+15
        result=call(lambda r:r.zpopmin(QUEUE))
        if result:
            row=c.execute("SELECT id,snapshot,workers FROM jobs WHERE id=? AND status='排队中'",
                          (result[0][0].decode('ascii',errors='ignore'),)).fetchone()
            if row:
                return row
    # Also recovers a commit followed by a lost Redis notification.
    return c.execute("SELECT id,snapshot,workers FROM jobs WHERE status='排队中' ORDER BY created,rowid LIMIT 1").fetchone()


def thumbnail(digest,render):
    if not HOST:
        return render()
    key=PREFIX+'thumbnail:v1:'+digest
    cached=call(lambda r:r.get(key))
    if cached:
        return cached
    data=render()
    call(lambda r:r.setex(key,1800,data))
    return data


def status():
    if not HOST:
        return 'off'
    return 'online' if call(lambda r:r.ping()) else 'fallback'
