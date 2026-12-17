"""Offline tests for the five-state gateway and Dot tool list."""
import importlib.util
import sys
from pathlib import Path
import threading
import unittest
from unittest import mock
import server as srv


class Fake:
    connected = True

    def call(self,method,path,body=None):
        if path=='/v1/status':
            return {'version':3,'connected':self.connected,'ok':self.connected,'seq':1,
                    'frame_state':'thinking','frame':'0'*104,'tasks':[]}
        if path in ('/v1/start_task','/v1/update_task','/v1/start_survey','/v1/record_reply','/v1/extend_survey','/v1/confirm_reply'):
            return {'accepted':True,'task_id':'a'*32}
        raise AssertionError(path)


class GatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = srv.Server(('127.0.0.1',0),srv.Web)
        cls.board = Fake()
        cls.http.desk = srv.Desk(cls.board)
        cls.thread = threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join(3)

    def req(self, path, body=None):
        return srv.localhost(self.http.server_port,'GET' if body is None else 'POST',path,body)

    def test_state_and_readback(self):
        self.assertEqual(self.req('/api/health')['version'],3)
        task=self.req('/api/tool/start_task',{'name':'one'})
        for state in srv.STATES:
            ack=self.req('/api/tool/update_task',{'state':state,'task_id':task['task_id']})
            snap=self.req('/api/tool/get_tasks',{})
            self.assertTrue(ack['accepted'] and snap['ok'])
            self.assertEqual(len(snap['frame']),104)
        self.board.connected=False
        try:
            self.assertIsNone(self.req('/api/status')['frame'])
        finally:
            self.board.connected=True

    def test_removed_routes_and_fields(self):
        for path in ('/api/demo','/api/benchmark','/api/tool/update_progress','/api/tool/push_decision',
                     '/api/animations/a','/api/decision/1/approve','/api/jobs/123456789abc'):
            with self.assertRaises(srv.Problem) as e: self.req(path,{})
            self.assertEqual(e.exception.status,404)
        for data in ({'state':'idle','extra':1},{'state':'custom'},{'state':'focus'},{'state':'progress'},{}):
            with self.assertRaises(srv.Problem) as e: self.req('/api/tool/update_task',data)
            self.assertEqual(e.exception.status,400)

    def test_no_implicit_retry(self):
        b=srv.Board('unused')
        with mock.patch.object(b,'getport',return_value=12345),mock.patch.object(b,'drop'),mock.patch.object(srv,'localhost',side_effect=OSError('lost')) as call:
            with self.assertRaises(srv.Problem): b.call('POST','/v1/update_task',{'state':'done'})
            self.assertEqual(call.call_count,1)

    def test_survey(self):
        start={'code':'A17','target_count':2,'duration_seconds':120}
        key=self.req('/api/tool/start_survey',start)['task_id']
        self.req('/api/tool/record_reply',{'task_id':key,'slot':1})
        confirm={'task_id':key,'decision_id':'b'*32,'owner_confirmed':True}
        self.req('/api/tool/extend_survey',{**confirm,'duration_seconds':120})
        self.req('/api/tool/confirm_reply',{**confirm,'action':'ack'})
        self.req('/api/tool/start_survey',{**start,'name':'一般通知'})
        for bad in ({'owner_confirmed':1},{'decision_id':'no'},{'action':'done'},{'extra':'x'}):
            with self.assertRaises(srv.Problem):
                self.req('/api/tool/confirm_reply',{**confirm,'action':'ack',**bad})
        for bad in ({'code':'me@example.com'},{'target_count':True},{'duration_seconds':0},{'email':'x'},{'name':'  '}):
            with self.assertRaises(srv.Problem):
                self.req('/api/tool/start_survey',{**start,**bad})

    def test_tools(self):
        path=Path(__file__).resolve().parents[1]/'mcp_relay'
        sys.path.insert(0,str(path))
        try:
            spec=importlib.util.spec_from_file_location('stdio_mcp',path/'server.py')
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            tools=mod.dispatch({'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']
            self.assertEqual([t['name'] for t in tools],['start_task','update_task','get_tasks','start_survey','record_reply','extend_survey','confirm_reply'])
            self.assertIn('name',tools[3]['inputSchema']['properties'])
            self.assertIn('owner_confirmed',tools[-1]['inputSchema']['required'])
            self.assertEqual(tuple(tools[1]['inputSchema']['properties']['state']['enum']),srv.STATES)
        finally:
            sys.path.pop(0)

if __name__=='__main__': unittest.main()
