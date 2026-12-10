"""Offline gateway contract tests: no ADB or physical board access."""
import contextlib,http.client,importlib.util,json,sys,threading,time,unittest
from pathlib import Path
from unittest import mock
import server as srv

class Fake:
    def __init__(self): self.seq=1;self.state='idle';self.cards=[];self.expr={};self.connected=True;self.lock=threading.Lock()
    def call(self,m,p,b=None):
        with self.lock:
            if p=='/v1/status':return {'connected':self.connected,'mcu':{'state':self.state,'seq':self.seq},'desired':{'state':self.state},'rgb':{'readback':[1,0,0]},'focus_remaining_s':5 if self.state=='focus' else None,'seq':self.seq}
            if p=='/v1/events':return {'events':[]}
            if p=='/v1/frame':return {'seq':self.seq,'state':self.state,'frame':'0'*104}
            if p=='/v1/decisions' and m=='GET':return {'pending_count':sum(c['status']=='pending' for c in self.cards),'decisions':self.cards.copy()}
            if p.startswith('/v1/animations/'):
                if m=='PUT': self.expr[p]=b;return {'ok':True,'frames':len(b['frames'])}
                if p not in self.expr:raise srv.Problem(404,'no animation')
                return self.expr[p]
            self.seq+=1
            res={'ok':True,'seq':self.seq,'applied':True,'board_rpc_ms':4.125}
            if p=='/v1/decisions': 
                card={'id':str(len(self.cards)+1),'status':'pending',**b};self.cards.append(card);res['decision']=card;self.state='decision'
            elif p.startswith('/v1/decisions/'):
                card=self.cards[int(p.split('/')[3])-1];card['status']=p.rsplit('/',1)[1];res['decision']=card
            else:self.state=b['state']
            res['mcu']={'state':self.state,'seq':self.seq}
            return res

class GatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http=srv.Server(('127.0.0.1',0),srv.Web);cls.port=cls.http.server_port;cls.board=Fake()
        cls.http.desk=srv.Desk(cls.board,cls.port)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):cls.http.shutdown();cls.http.server_close();cls.thread.join(3)
    def req(self,m,p,data=None):return srv.localhost(self.port,m,p,data)
    def test_controls(self):
        self.assertTrue(self.req('GET','/api/health')['ok'])
        for t,body in [('set_avatar_state',{'state':'focus','duration_s':5}),('update_progress',{'value':66}),('push_decision',{'title':'t','message':'m'})]:
            self.assertTrue(self.req('POST','/api/tool/'+t,body)['applied'])
        snap=self.req('POST','/api/tool/get_desk_status',{})
        self.assertTrue(snap['ok']);self.assertEqual(len(snap['frame']),104);self.assertGreater(snap['pending_count'],0)
        c=snap['decisions'][0]['id']
        self.assertEqual(self.req('POST',f'/api/decision/{c}/approve',{})['decision']['status'],'approve')
        self.req('PUT','/api/animations/test',{'frames':['0'*104],'frame_ms':100})
        self.assertEqual(self.req('GET','/api/animations/test')['frames'],['0'*104])
        self.assertEqual(self.req('POST','/api/tool/set_avatar_state',{'state':'focus','duration_s':5})['mcu']['state'],'focus')
        self.assertTrue(self.req('GET','/api/status')['suppress_interruptions'])
        self.board.connected=False
        try:
            snap=self.req('GET','/api/status');self.assertFalse(snap['ok']);self.assertIsNone(snap['frame']);self.assertIsNone(snap['seq'])
        finally:self.board.connected=True
    def test_origin_and_schema(self):
        for host,origin in [('foreign.local','http://foreign.local'),(f'127.0.0.1:{self.port}','http://localhost:123')]:
            c=http.client.HTTPConnection('127.0.0.1',self.port);c.request('POST','/api/tool/update_progress','{"value":1}',{'Content-Type':'application/json','Host':host,'Origin':origin})
            self.assertEqual(c.getresponse().status,403);c.close()
        with self.assertRaises(srv.Problem) as err: self.req('POST','/api/tool/update_progress',{'value':True})
        self.assertEqual(err.exception.status,400)
        with self.assertRaises(srv.Problem):self.req('POST','/api/tool/update_progress',{'value':101})
        with self.assertRaises(srv.Problem):self.req('GET','/../board/unoq_avatar_daemon.py')
    def test_benchmark(self):
        ticket=self.req('POST','/api/benchmark',{})
        for _ in range(100):
            job=self.req('GET','/api/jobs/'+ticket['id'])
            if job['status'] in ('done','failed'):break
            time.sleep(.065)
        self.assertEqual(job['status'],'done'); self.assertEqual(job['result']['successes'],40)
        self.assertTrue(all(s['seq'] for s in job['result']['samples']));self.assertEqual(job['result']['bridge_p95_ms'],4.125)
    def test_no_implicit_retry(self):
        b=srv.Board('unused')
        with mock.patch.object(b,'getport',return_value=12345),mock.patch.object(b,'drop'),mock.patch.object(srv,'localhost',side_effect=OSError('lost')) as call:
            with self.assertRaises(srv.Problem):b.call('POST','/v1/decisions',{})
            self.assertEqual(call.call_count,1)
    def test_mcp_handshake(self):
        path=Path(__file__).resolve().parents[1]/'mcp_relay'
        sys.path.insert(0,str(path))
        try:
            spec=importlib.util.spec_from_file_location('dotpulse_stdio_mcp',path/'server.py')
            mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
            r=mod.dispatch({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26'}})
            self.assertEqual(r['result']['protocolVersion'],'2025-03-26')
            r=mod.dispatch({'jsonrpc':'2.0','id':2,'method':'tools/list'})
            self.assertEqual(len(r['result']['tools']),4)
            self.assertIsNone(mod.dispatch({'jsonrpc':'2.0','method':'notifications/initialized'}))
        finally:sys.path.remove(str(path))
if __name__=='__main__':unittest.main(verbosity=2)
