"""Integration checks for an empty, disposable MySQL schema and temporary Redis."""
import os, time, socket, sqlite3, base64
from contextlib import closing
from pathlib import Path
import app, jobs, storage, product_view, vault
from backend import broker, database
from backend.identity import initialized

if not database.MYSQL or not os.environ['EP_MYSQL_DB'].startswith('ep_test_'):
    raise SystemExit('Use a dedicated, empty EP_MYSQL_DB named ep_test_*')
if initialized():
    raise SystemExit('Refusing an existing workspace')
with closing(storage.connect()) as c:
    assert c.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]==0

assert broker.status()=='online'
queue=jobs.get(app.run)
client=broker.client()
with queue.lock:
    with closing(storage.connect()) as c,c:
        jid=queue.enqueue(c,product_view.request('A'))
        assert client.zscore(broker.QUEUE,jid) is None
    assert client.zscore(broker.QUEUE,jid) is not None
    print('publish on commit OK')
    try:
        with closing(storage.connect()) as c,c:
            undone=queue.enqueue(c,product_view.request('B'))
            raise ValueError('test rollback')
    except ValueError:
        pass
    assert client.zscore(broker.QUEUE,undone) is None
    print('rollback OK')

def wait(jid):
    for _ in range(150):
        time.sleep(.25)
        record=next(x for x in queue.api({'op':'list'}) if x['id']==jid)
        if record['ended']:
            assert record['status']=='需复核',record['status']
            return
    raise AssertionError('queue timeout')

wait(jid)
assert client.zscore(broker.QUEUE,jid) is None
entry=storage.api(dict(op='migrate',doc=product_view.example()))
asset=storage.api(dict(op='library',project=product_view.PID,q='商品原图'))['rows'][0]
thumb=storage.api(dict(op='file',id=asset['id'],thumb=True))
key=broker.PREFIX+'thumbnail:v1:'+product_view.ART['a']
assert client.get(key)==thumb.encode() and client.ttl(key)>0
assert broker.thumbnail(product_view.ART['a'],lambda:None)==thumb.encode()
print('cache hit + TTL OK')

# Simulate connection refusal using an unused local socket, without touching the Redis service.
with socket.socket() as s:
    s.bind(('127.0.0.1',0))
    port=os.environ.get('EP_REDIS_PORT','6379')
    os.environ['EP_REDIS_PORT']=str(s.getsockname()[1])
    broker.client.cache_clear()
    assert broker.status()=='fallback'
    wait(queue.api(product_view.request('B')))
    print('Redis unreachable, SQL dispatch OK')
    os.environ['EP_REDIS_PORT']=port
    broker.client.cache_clear()
time.sleep(5.1)
assert broker.status()=='online'
print('Redis recovered')
raw=storage.api({'op':'backup'})
with closing(sqlite3.connect(':memory:')) as db:
    db.deserialize(base64.b64decode(raw))
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert db.execute('select count(*) from jobs').fetchone()[0]==2
    assert db.execute("select count(*) from sqlite_master where name in ('sessions','accounts')").fetchone()[0]==0
print('SQLite export OK')
assert vault.protect(vault.protect(b'example'),True)==b'example'
print('PASS')
