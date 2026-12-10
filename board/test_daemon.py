"""Hardware-independent regression tests. The root performs separate, real board acceptance."""
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
import unoq_avatar_daemon as d

class MCU:
    """Driver double only. No photo, hardware or timing assertions are inferred from this."""
    def __init__(self):
        self.seq=0; self.state=7; self.count=0; self.trip=0; self.down=False; self.inputs=[]
    def call(self,name,*p):
        if self.down: raise ConnectionError("fake link removed")
        if name=="dp_apply":
            self.seq,self.state,value,label,frame=p
            self.count+=1; self.inputs.append(p)
            return self.seq
        if name=="dp_frame": return self.inputs[-1][-1] if self.state==6 else "0"*104
        if name=="dp_ping": return self.seq
        if name=="dp_status": return f"1,{self.seq},{self.state},{self.count},{self.trip}"
        raise ValueError(name)

class Case(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(dir=Path(__file__).resolve().parent)
        root=Path(self.tmp.name)
        for ch in ("red","green","blue"):
            p=root/ch
            p.mkdir(); (p/"brightness").write_text("0"); (p/"max_brightness").write_text("1")
        self.rgb=d.RGB(root); self.rgb.paths=[root/ch for ch in ("red","green","blue")]; self.path=str(root/"data.db")
        self.store=d.Store(self.path); self.mcu=MCU(); self.desk=d.Desk(self.store,self.mcu,self.rgb)
        self.server=d.ThreadingHTTPServer(("127.0.0.1",0),d.Handler); self.server.desk=self.desk
        self.server.timeout=.1
        self.t=threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":.01}); self.t.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.t.join(2); self.store.db.close(); self.tmp.cleanup()

    def rq(self,method,path,body=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        try:
            data=json.dumps(body,ensure_ascii=False).encode("utf8") if body is not None else None
            conn.request(method,path,data,{"Content-Type":"application/json"} if data else {})
            resp=conn.getresponse(); return resp.status,json.loads(resp.read())
        finally: conn.close()

    def test_state_cycle(self):
        a="7"+"0"*103; b="0"*102+"42"
        self.assertEqual(self.rq("PUT","/v1/animations/a",{"frames":[a,b],"frame_ms":150})[0],200)
        self.assertEqual(self.rq("GET","/v1/animations/a")[1]["frames"],[a,b])
        for i,name in enumerate(d.STATES):
            extra={"progress":{"value":53},"decision":{"message":"測試","label":"GO"},
                   "focus":{"duration_s":15},"custom":{"animation_id":"a"}}.get(name,{})
            code,res=self.rq("POST","/v1/state",{"state":name,**extra})
            self.assertEqual(code,200,res)
            self.assertEqual((res["applied"],res["mcu"]["state"],res["mcu"]["seq"]),(True,name,res["seq"]))
            self.assertTrue(res["rgb"]["ok"])
            self.assertEqual(self.mcu.inputs[-1][1],i)
            if i==6:
                self.assertEqual(self.mcu.inputs[-1][-1],a)
                self.desk.next_frame=time.monotonic()-.01; self.desk.tick()
                self.assertEqual(self.mcu.inputs[-1][-1],b)
        self.assertTrue(self.rq("GET","/v1/status")[1]["connected"])
        self.assertGreater(len(self.rq("GET","/v1/events")[1]["events"]),8)

    def test_link_failure_and_autorecover(self):
        self.mcu.down=True
        code,res=self.rq("POST","/v1/state",{"state":"progress","value":60})
        self.assertEqual(code,503); self.assertFalse(res["applied"])
        self.assertEqual(self.rq("GET","/v1/status")[1]["rgb"]["state"],"offline")
        self.mcu.down=False; self.desk.retry=0; self.desk.tick()
        self.assertEqual((self.desk.status()["recoveries"],self.desk.status()["mcu"]["state"]),(1,"progress"))
        self.mcu.state=7; self.mcu.trip+=1
        self.desk.heartbeat=0; self.desk.tick()
        self.assertFalse(self.desk.connected)
        self.desk.retry=0; self.desk.tick()
        self.assertEqual(self.mcu.state,2)
        self.assertEqual(self.desk.status()["recoveries"],2)

    def test_db_reopen_focus_and_library(self):
        self.rq("PUT","/v1/animations/zzz",{"frames":["5"*104]})
        self.rq("POST","/v1/state",{"state":"decision","message":"保留資料"})
        self.rq("POST","/v1/state",{"state":"focus","duration_s":80})
        self.store.db.close(); self.store=d.Store(self.path); self.desk=d.Desk(self.store,self.mcu,self.rgb)
        self.server.desk=self.desk; self.desk.tick()
        self.assertEqual(self.rq("GET","/v1/animations/zzz")[1]["frames"],["5"*104])
        self.assertIn("保留資料",json.dumps(self.rq("GET","/v1/events"),ensure_ascii=False))
        self.assertGreater(self.desk.remaining(),70)
        self.desk.deadline=time.monotonic()-.01; self.desk.tick()
        self.assertEqual(self.desk.status()["mcu"]["state"],"done")

    def test_live_frame_and_unavailable(self):
        pattern="01234567"*13
        self.rq("PUT","/v1/animations/diag",{"frames":[pattern]})
        ack=self.rq("POST","/v1/state",{"state":"custom","animation_id":"diag"})[1]
        status,read=self.rq("GET","/v1/frame")
        self.assertEqual((status,read["seq"],read["frame"],read["state"]),(200,ack["seq"],pattern,"custom"))
        self.mcu.down=True
        self.assertEqual(self.rq("GET","/v1/frame")[0],503)

    def test_cards_and_ack_after_link_recovery(self):
        self.mcu.down=True
        status,r=self.rq("POST","/v1/decisions",{"title":"Use file?","message":"file.pdf","label":"FILE"})
        self.assertEqual((status,r["applied"],r["persisted"]),(503,False,True))
        i=r["decision"]["id"]; base=f"/v1/decisions/{i}"
        self.assertIsNone(r["decision"]["ack_seq"])
        self.mcu.down=False; self.desk.retry=0; self.desk.tick()
        cards=self.rq("GET","/v1/decisions")[1]
        self.assertEqual((cards["pending_count"],cards["deferred_count"]),(1,0))
        self.assertEqual(cards["decisions"][0]["ack_seq"],self.mcu.seq)
        status,a=self.rq("POST",base+"/defer",{})
        self.assertEqual((status,a["decision"]["status"]),(200,"deferred"))
        cards=self.rq("GET","/v1/decisions")[1]
        self.assertEqual((cards["pending_count"],cards["deferred_count"]),(0,1))
        self.store.db.close(); self.store=d.Store(self.path); self.desk=d.Desk(self.store,self.mcu,self.rgb)
        self.server.desk=self.desk; self.desk.tick()
        self.assertEqual(self.rq("GET","/v1/decisions")[1]["decisions"][0]["status"],"deferred")
        status,a=self.rq("POST",base+"/approve",{})
        self.assertEqual((status,a["decision"]["status"],a["decision"]["ack_seq"],a["mcu"]["state"]),
                         (200,"approved",a["seq"],"done"))
        self.assertEqual(self.rq("POST",base+"/reject",{})[0],409)
        i2=self.rq("POST","/v1/decisions",{"title":"Test","message":""})[1]["decision"]["id"]
        self.assertEqual(self.rq("POST",f"/v1/decisions/{i2}/reject",{})[1]["decision"]["status"],"rejected")
        self.assertEqual(self.rq("POST","/v1/decisions/999999/reject",{})[0],404)

    def test_invalid_requests_preserve_state(self):
        self.rq("POST","/v1/state",{"state":"idle"})
        for v in (-1,101,True,0.4):
            self.assertEqual(self.rq("POST","/v1/state",{"state":"progress","value":v})[0],400)
        self.assertEqual(self.rq("POST","/v1/state",{"state":"custom","animation_id":"missing"})[0],404)
        self.assertEqual(self.rq("PUT","/v1/animations/x",{"frames":["8"*104]})[0],400)
        self.assertEqual(self.desk.status()["desired"],{"state":"idle"})
        self.assertEqual(self.rq("GET","/v1/animations/../x")[0],404)

if __name__=="__main__": unittest.main()
