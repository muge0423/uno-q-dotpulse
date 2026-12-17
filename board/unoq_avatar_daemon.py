"""DotPulse v3: five-state UNO Q bridge. All commands are local."""
import argparse
from task_queue import TaskQueue, Conflict
import contextlib
import json
import multiprocessing as mp
from pathlib import Path
import re
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAMES = ("idle", "thinking", "decision", "done", "error")
FRAME = re.compile(r"[0-7]{104}\Z")
MAX_BODY = 1024
COLORS = {
    'idle': ((0,0,1), 3.0, .25), 'thinking': ((1,0,1), .8, .4),
    'decision': ((1,1,0), .5, .25), 'done': ((0,1,0), 0, 0),
    'error': ((1,0,0), 0, 0),
}

def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

def parse_status(raw):
    if isinstance(raw, bytes):
        raw=raw.decode("ascii")
    if not isinstance(raw,str) or not re.fullmatch(r"3(?:,\d{1,10}){5}",raw):
        raise ValueError("invalid dp_status")
    _,seq,state,number,count,trips = map(int,raw.split(","))
    if seq > 2147483647 or not 0<=state<len(NAMES) or not 0<=number<=99:
        raise ValueError("invalid MCU state")
    return {"seq":seq,"state":NAMES[state],"number":number,"frame_counter":count,"watchdog_trips":trips}

def _bridge_worker(conn):
    # Only an isolated project child imports the vendor library. Some releases can block
    # during their initial connect before the call's timeout begins.
    try:
        from arduino.app_utils import Bridge
        while True:
            name,args=conn.recv()
            try:
                conn.send((True,Bridge.call(name,*args,timeout=.9)))
            except Exception as ex:
                conn.send((False,f"{type(ex).__name__}: {ex}"[:320]))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as ex:
        with contextlib.suppress(Exception):
            conn.send((False,f"{type(ex).__name__}: {ex}"[:320]))
    finally:
        conn.close()

class ArduinoBridge:
    def __init__(self):
        self.ctx=mp.get_context("spawn")
        self.proc=self.conn=None

    def call(self,name,*args):
        fresh=self.proc is None or not self.proc.is_alive()
        if fresh:
            self.close()
            self.conn,other=self.ctx.Pipe()
            self.proc=self.ctx.Process(target=_bridge_worker,args=(other,),daemon=True)
            self.proc.start()
            other.close()
        try:
            self.conn.send((name,args))
            if not self.conn.poll(5.0 if fresh else 1.6):
                raise TimeoutError(f"{name}: helper deadline exceeded")
            ok,result=self.conn.recv()
        except Exception:
            self.close()
            raise
        if not ok:
            raise ConnectionError(result)
        return result

    def close(self):
        if self.conn:
            self.conn.close()
            self.conn=None
        if self.proc:
            self.proc.join(.1)
            if self.proc.is_alive():
                self.proc.terminate()
                self.proc.join(.5)
            if self.proc.is_alive():
                self.proc.kill()
                self.proc.join(.5)
            self.proc=None

class RGB:
    def __init__(self,root):
        self.paths=[]; self.root=Path(root)
        for ch in ("red","green","blue"):
            candidates=[self.root/f"unoq:user-{ch}1", self.root/f"{ch}:user"]
            self.paths.append(next((p for p in candidates if (p/"brightness").exists()),candidates[0]))
        self.last=None
        self.sample={"ok":False,"error":"not sampled","readback":None}

    def show(self,state,elapsed):
        col,period,on=COLORS[state]
        bits=col if not period or (elapsed % period)<on else (0,0,0)
        try:
            maxima=[int((p/"max_brightness").read_text().strip()) for p in self.paths]
            if any(m<1 for m in maxima):
                raise ValueError("invalid max_brightness")
            desired=[int(b)*m for b,m in zip(bits,maxima)]
            current=[int((p/"brightness").read_text().strip()) for p in self.paths]
            for p,c,d in zip(self.paths,current,desired):
                if c!=d:
                    (p/"brightness").write_text(str(d)+"\n",encoding="ascii")
            observed=[int((p/"brightness").read_text().strip()) for p in self.paths]
            self.sample={"state":state,"max_brightness":maxima,"command":desired,"readback":observed,"ok":desired==observed}
        except (OSError,ValueError) as ex:
            self.sample={"state":state,"ok":False,"error":str(ex)[:240],"readback":None}
        return self.sample

class Desk:
    def __init__(self,bridge,rgb,db=":memory:"):
        self.tasks=TaskQueue(db)
        self.number=0
        self.current_id=None
        self.bridge,self.rgb=bridge,rgb
        self.lock=threading.RLock()
        self.desired="idle"
        self.seq=0
        self.connected=False
        self.confirmed=None
        self.error="not yet applied"
        self.heartbeat=self.retry=self.last_rgb=self.rgb_epoch=0.
        self.rgb_state=None

    def colors(self,force=False):
        now=time.monotonic()
        if not force and now-self.last_rgb<.08: return
        self.last_rgb=now
        name=self.desired if self.connected else "error"
        if name!=self.rgb_state:
            self.rgb_epoch=now
            self.rgb_state=name
        self.rgb.show(name,now-self.rgb_epoch)

    def failed(self,err):
        self.connected=False
        self.tasks.until=None
        self.confirmed=None
        self.error=f"{type(err).__name__}: {err}"[:320]
        self.retry=time.monotonic()+.45
        self.colors(True)

    def apply(self):
        self.seq=self.seq%2147483647+1
        try:
            ack=self.bridge.call("dp_apply",self.seq,NAMES.index(self.desired),self.number)
            if type(ack) is not int or ack!=self.seq:
                raise ValueError(f"apply seq mismatch: {ack}")
            st=parse_status(self.bridge.call("dp_status"))
            if st["seq"]!=self.seq or st["state"]!=self.desired or st["number"]!=self.number:
                raise ValueError("status does not match applied state")
            self.confirmed=st
            self.tasks.confirmed(time.monotonic())
            self.connected=True
            self.error=None
            self.heartbeat=time.monotonic()+.65
            self.colors(True)
            return {"ok":True,"applied":True,"seq":self.seq,"mcu":st,"rgb":self.rgb.sample}
        except Exception as exc:
            self.failed(exc)
            return {"ok":False,"applied":False,"error":self.error,"desired_retained":True}

    def schedule(self,force=False):
        now=time.monotonic()
        selected=self.tasks.choose(now)
        changed=selected!=(self.current_id,self.desired,self.number)
        self.current_id,self.desired,self.number=selected
        if changed or (not self.connected and (force or now>=self.retry)):
            self.apply()

    def command(self,action,body):
        if not isinstance(body,dict):
            raise ValueError("expected a JSON object")
        with self.lock:
            now=time.time()
            if self.tasks.expire_surveys(now):
                self.schedule()
            extra={}
            if action=='record_reply':
                key, extra['counted']=self.tasks.record_reply(body,now)
            else:
                key={'start_task':self.tasks.start,'update_task':self.tasks.update,
                     'start_survey':self.tasks.start_survey,'extend_survey':self.tasks.extend_survey,
                     'confirm_reply':self.tasks.confirm_reply}[action](body)
            self.schedule(True)
            row=self.tasks.public(self.tasks.lookup(key))
            visible=self.connected and self.current_id==key
            return {"ok":True,"accepted":True,**row,**extra,"displayed":visible,
                    "connected":self.connected,"seq":self.seq if visible else None,
                    "last_error":self.error}

    def frame(self):
        # Read-only: neither RPC refreshes the MCU lease. Never invent a frame from desired.
        with self.lock:
            try:
                for _ in range(2):
                    a=parse_status(self.bridge.call("dp_status"))
                    f=self.bridge.call("dp_frame")
                    if isinstance(f,bytes): f=f.decode("ascii")
                    b=parse_status(self.bridge.call("dp_status"))
                    if not isinstance(f,str) or not FRAME.fullmatch(f):
                        raise ValueError("MCU framebuffer malformed")
                    if (a["seq"],a["state"],a["number"])==(b["seq"],b["state"],b["number"])==(self.seq,self.desired,self.number):
                        return {"ok":True,"source":"mcu_driver_buffer","seq":a["seq"],"state":a["state"],"number":a["number"],
                                "frame":f,"frame_counter_before":a["frame_counter"],"frame_counter_after":b["frame_counter"]}
                raise RuntimeError("MCU state changed during readback")
            except Exception as ex:
                return {"ok":False,"frame":None,"error":f"{type(ex).__name__}: {ex}"[:320]}

    def tick(self):
        with self.lock:
            now=time.monotonic()
            if self.connected and now>=self.heartbeat:
                try:
                    prev=parse_status(self.bridge.call("dp_status"))
                    ack=self.bridge.call("dp_ping")
                    if ack!=self.seq or prev["seq"]!=self.seq or prev["state"]!=self.desired or prev["number"]!=self.number:
                        raise ValueError("MCU out of sync")
                    self.confirmed=prev
                except Exception as exc:
                    self.failed(exc)
                self.heartbeat=time.monotonic()+.65
            if self.tasks.expire_surveys() or not self.connected or (self.tasks.until is not None and now>=self.tasks.until):
                self.schedule()
            self.colors()

    def status(self):
        # Hold the same lock across task selection and the real MCU frame readback.
        with self.lock:
            frame=self.frame() if self.connected else {}
            live=bool(frame.get("ok"))
            return {"version":3,"connected":live,"ok":live,
                    "mcu":self.confirmed if live else None,"last_error":frame.get("error",self.error),
                    "rgb":self.rgb.sample,"seq":frame.get("seq"),"frame":frame.get("frame"),
                    "frame_state":frame.get("state"),"frame_number":frame.get("number"),
                    "reply_confirmation":True,"board_time":time.time(),**self.tasks.snapshot()}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,obj):
        data=compact(obj).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(data))); self.send_header("Cache-Control","no-store")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError,ConnectionResetError): self.wfile.write(data)

    def dispatch(self):
        # Loopback only; reject browser-originated cross-site mutations and DNS rebinding.
        if not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::\d{1,5})?",self.headers.get("Host","").lower()):
            return self.reply(403,{"error":"loopback Host required"})
        try:
            m=self.command; path=self.path
            if m!="GET":
                if self.headers.get("Origin") or self.headers.get("Transfer-Encoding"):
                    return self.reply(403,{"error":"no cross-origin or chunked requests"})
                if self.headers.get_content_type()!="application/json":
                    return self.reply(415,{"error":"application/json required"})
                size=int(self.headers.get("Content-Length","0"))
                if not 1<=size<=MAX_BODY: return self.reply(413,{"error":"invalid body size"})
                body=json.loads(self.rfile.read(size))
            desk=self.server.desk
            if m=="GET" and path=="/v1/status": return self.reply(200,desk.status())
            if m=="GET" and path=="/v1/frame":
                res=desk.frame(); return self.reply(200 if res["ok"] else 503,res)
            if m=="POST" and path in ("/v1/start_task","/v1/update_task","/v1/start_survey",
                                       "/v1/record_reply","/v1/extend_survey","/v1/confirm_reply"):
                return self.reply(200,desk.command(path.split("/")[-1],body))
            return self.reply(404,{"error":"not found"})
        except Conflict as ex: self.reply(409,{"error":str(ex)})
        except KeyError as ex: self.reply(404,{"error":str(ex)})
        except (ValueError,UnicodeError,TypeError,RecursionError) as ex: self.reply(400,{"error":str(ex)[:160]})
        except Exception as ex: self.reply(500,{"error":f"{type(ex).__name__}: {ex}"[:240]})
    do_GET=do_POST=dispatch
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",default="/data/dotpulse.sqlite3")
    parser.add_argument("--port",type=int,default=8769)
    parser.add_argument("--led-root",default="/sys/class/leds")
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    server.timeout=.2
    bridge=ArduinoBridge(); desk=Desk(bridge,RGB(args.led_root),args.db); server.desk=desk
    stop=threading.Event()
    for sig in [signal.SIGINT,signal.SIGTERM]:
        signal.signal(sig,lambda *_: stop.set())

    def ticks():
        while not stop.is_set():
            try: desk.tick()
            except Exception as ex: print(f"tick: {type(ex).__name__}: {ex}",flush=True)
            stop.wait(.025)

    th=threading.Thread(target=ticks,name="dotpulse-tick",daemon=True); th.start()
    print(f"DotPulse v3 listening on 127.0.0.1:{server.server_port}",flush=True)
    try:
        while not stop.is_set(): server.handle_request()
    finally:
        stop.set(); server.server_close(); th.join(8)
        with desk.lock:
            desk.tasks.db.close(); bridge.close(); desk.rgb.show("idle",.8)

if __name__=="__main__":
    main()
