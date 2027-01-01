import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import time

import app
import storage
from backend import audit, identity, resources, database
from backend.http import Handler


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.assertFalse(database.MYSQL, 'Run these tests against temporary SQLite only')
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=patch.object(storage,'ROOT',Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)

    def test_cursor_and_redaction(self):
        for i in range(25):
            ctx=SimpleNamespace(trace=f'{i:032x}',started=time.monotonic(),command='POST',
                                user={'username':'alice','role':'viewer','password':'private'},
                                action='修改商品',target='private')
            audit.record(ctx,403)
        first=audit.page({'actor':'alice','state':'denied'})
        second=audit.page({'before':first['next']})
        self.assertEqual((len(first['rows']),len(second['rows'])),(20,5))
        self.assertEqual(len({r['id'] for r in first['rows']+second['rows']}),25)
        self.assertNotIn('private',json.dumps(first))
        self.assertFalse(audit.page({'state':'ok'})['rows'])
        self.assertEqual(len(audit.page({'trace':ctx.trace})['rows']),1)

    def test_error_boundary(self):
        for problem,status in [(ValueError('private'),422),(RuntimeError('private'),500),
                               (identity.Problem(409,'版本过期'),409)]:
            handler=object.__new__(Handler)
            with patch.object(handler,'route',side_effect=problem),patch.object(handler,'reply') as send,patch('logging.error'):
                handler.handle_request()
                code,raw=send.call_args.args
                result=json.loads(raw)
                self.assertEqual((code,result['status']),(status,status))
                self.assertEqual(result['request_id'],handler.trace)
                self.assertNotIn('private',str(result))
                self.assertEqual(result['code'],audit.CODES[code])

    def test_contract(self):
        routes=resources.contract()['paths']
        self.assertEqual(routes['/audit']['get']['x-roles'],['admin'])
        self.assertEqual(sum(map(len,routes.values())),len(resources.ROUTES))
        for methods in routes.values():
            for op in methods.values():
                fields=op['responses']['default']['content']['application/json']['schema']['properties']
                self.assertTrue({'code','request_id','status','error'}<=fields.keys())

    def test_read_noise(self):
        ctx=SimpleNamespace(command='GET',action='常规查询')
        audit.record(ctx,200)
        self.assertEqual(audit.page({})['rows'],[])
