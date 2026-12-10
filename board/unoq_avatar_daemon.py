"""DotPulse board daemon (protocol v1): loopback HTTP, SQLite, RGB, Arduino Bridge."""
import argparse
import contextlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import re
import signal
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATES = ("idle", "thinking", "progress", "decision", "focus", "done", "custom", "offline")
NAME = re.compile(r"[a-zA-Z0-9_-]{1,48}\Z")
FRAME = re.compile(r"[0-7]{104}\Z")
MAX_BODY, MAX_FRAMES, MAX_LIBRARY, MAX_EVENTS = 32768, 128, 128, 2048
COLORS = {
    # (R,G,B) normalizedbits, period seconds, on seconds. max_brightness is probed.
    "idle": ((0,0,1), 3.0, .25), "thinking": ((1,0,1), .8, .4),
    "progress": ((0,1,1), 0, 0), "decision": ((1,1,0), .5, .25),
    "focus": ((0,0,1), 0, 0), "done": ((0,1,0), 0, 0),
    "custom": ((1,1,1), 1.5, 1.0), "offline": ((1,0,0), 2, .2),
}

def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

def number(body,key,lo,hi):
    val = body.get(key)
    if type(val) is not int or not lo <= val <= hi:
        raise ValueError(f"{key} must be integer {lo}..{hi}")
    return val

def parse_status(raw):
    if isinstance(raw, bytes):
        raw=raw.decode("ascii")
    if not isinstance(raw,str) or not re.fullmatch(r"1(?:,\d{1,10}){4}",raw):
        raise ValueError("invalid dp_status")
    _,seq,state,count,trips = map(int,raw.split(","))
    if seq > 2147483647 or not 0<=state<len(STATES):
        raise ValueError("invalid MCU state")
    return {"seq":seq,"state":STATES[state],"frame_counter":count,"watchdog_trips":trips}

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

class Conflict(Exception): pass

class Store:
    DECISION_COLUMNS = "id,title,message,label,status,created_at,updated_at,display_state,ack_seq,ack_unix_s"

    def __init__(self,path):
        self.db=sqlite3.connect(path,check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS decisions(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, message TEXT NOT NULL, label TEXT NOT NULL,
          status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','deferred')),
          created_at REAL NOT NULL, updated_at REAL NOT NULL, display_state TEXT NOT NULL,
          ack_seq INTEGER, ack_unix_s REAL);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS animations(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, utc REAL NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL);
        """)
        self.db.commit()

    def event(self,kind,data):
        self.db.execute("INSERT INTO events(utc,kind,payload) VALUES(?,?,?)",(time.time(),kind,compact(data)))
        self.db.execute("DELETE FROM events WHERE id <= (SELECT MAX(id)-? FROM events)",(MAX_EVENTS,))

    def get_card(self,ident):
        row=self.db.execute("SELECT "+self.DECISION_COLUMNS+" FROM decisions WHERE id=?",(ident,)).fetchone()
        if row is None: raise KeyError("decision not found")
        return dict(zip(self.DECISION_COLUMNS.split(","),row))

    def cards(self):
        cur=self.db.execute("SELECT "+self.DECISION_COLUMNS+" FROM decisions ORDER BY id DESC")
        cards=[dict(zip(self.DECISION_COLUMNS.split(","),row)) for row in cur]
        return {"decisions":cards,"pending_count":sum(c["status"]=="pending" for c in cards),
                "deferred_count":sum(c["status"]=="deferred" for c in cards)}

    def save(self,state,mutate=None):
        with self.db:
            if mutate:
                # Persist the decision and its intended display in one transaction.
                state["decision_id"]=mutate()
            self.db.execute("INSERT OR REPLACE INTO settings VALUES('desired',?)",(compact(state),))
            self.event("desired",state)

    def load(self):
        row=self.db.execute("SELECT value FROM settings WHERE key='desired'").fetchone()
        return json.loads(row[0]) if row else {"state":"idle"}

    def put(self,name,payload):
        if not NAME.fullmatch(name) or not isinstance(payload,dict):
            raise ValueError("invalid animation")
        frames=payload.get("frames")
        if not isinstance(frames,list) or not 1<=len(frames)<=MAX_FRAMES or not all(isinstance(f,str) and FRAME.fullmatch(f) for f in frames):
            raise ValueError(f"frames: 1..{MAX_FRAMES} frames of 104 digits 0..7")
        payload={"frames":frames,"frame_ms":number({"frame_ms":payload.get("frame_ms",150)},"frame_ms",100,60000)}
        if not self.db.execute("SELECT 1 FROM animations WHERE id=?",(name,)).fetchone() and self.db.execute("SELECT count(*) FROM animations").fetchone()[0]>=MAX_LIBRARY:
            raise ValueError("animation library full")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO animations VALUES(?,?)",(name,compact(payload)))
            self.event("animation_saved",{"id":name,"frames":len(frames)})
        return payload

    def get(self,name):
        if not NAME.fullmatch(name):
            raise ValueError("invalid animation id")
        row=self.db.execute("SELECT payload FROM animations WHERE id=?",(name,)).fetchone()
        if not row: raise KeyError("animation not found")
        return json.loads(row[0])

    def events(self,n):
        rows=self.db.execute("SELECT id,utc,kind,payload FROM events ORDER BY id DESC LIMIT ?",(n,))
        return [{"id":i,"unix_s":t,"kind":k,"detail":json.loads(p)} for i,t,k,p in rows]

class Desk:
    def __init__(self,store,bridge,rgb):
        self.store,self.bridge,self.rgb=store,bridge,rgb
        self.lock=threading.RLock()
        self.desired=store.load(); self.epoch=time.monotonic()
        self.deadline=0.; self.anim=None; self.next_frame=0.; self.index=0
        if self.desired["state"]=="focus":
            left=max(0,min(self.desired["duration_s"],self.desired["ends_unix_s"]-time.time()))
            self.deadline=self.epoch+left
        if self.desired["state"]=="custom":
            self.anim=store.get(self.desired["animation_id"])
        self.seq=0; self.connected=False; self.confirmed=None; self.error="not yet applied"
        self.recoveries=0; self.had_failure=False; self.heartbeat=0.; self.retry=0.; self.last_rgb=0.
        self.last_wire=None; self.last_ms=None; self.rgb_epoch=self.epoch; self.rgb_state=None

    def _event(self,k,v):
        with self.store.db: self.store.event(k,v)

    def normalize(self,p):
        if not isinstance(p,dict) or p.get("state") not in STATES: raise ValueError("unknown state")
        name=p["state"]; out={"state":name}
        if name=="progress": out["value"]=number(p,"value",0,100)
        elif name=="decision":
            label=p.get("label","WAIT"); message=p.get("message","")
            if not isinstance(label,str) or not isinstance(message,str) or len(label)>24 or len(message)>512:
                raise ValueError("decision label max 24 chars, message max 512")
            out.update(label="".join(ch for ch in label if 32<=ord(ch)<=126).strip() or "WAIT",message=message)
        elif name=="focus":
            duration=number(p,"duration_s",1,86400)
            out.update(duration_s=duration,ends_unix_s=time.time()+duration)
        elif name=="custom":
            ident=p.get("animation_id")
            if not isinstance(ident,str) or not NAME.fullmatch(ident): raise ValueError("invalid animation_id")
            self.store.get(ident)
            out["animation_id"]=ident
        return out

    def remaining(self):
        return max(0.,self.deadline-time.monotonic()) if self.desired["state"]=="focus" else None

    def _wire(self):
        d=self.desired; name=d["state"]
        value=d.get("value",0)
        if name=="focus":
            value=min(100,math.ceil(self.remaining()*100/d["duration_s"]))
        frame=self.anim["frames"][self.index] if name=="custom" else ""
        return STATES.index(name),value,d.get("label",""),frame

    def colors(self,force=False):
        now=time.monotonic()
        if not force and now-self.last_rgb<.08: return
        self.last_rgb=now
        name=self.desired["state"] if self.connected else "offline"
        if name!=self.rgb_state: self.rgb_epoch=now; self.rgb_state=name
        self.rgb.show(name,now-self.rgb_epoch)

    def failed(self,err):
        desc=f"{type(err).__name__}: {err}"[:320]
        if not self.had_failure or self.connected:
            self._event("bridge_down",{"error":desc})
        self.connected=False; self.had_failure=True; self.error=desc; self.retry=time.monotonic()+.45
        self.colors(True)

    def apply(self):
        wire=self._wire()
        self.seq=self.seq%2147483647+1
        started=time.perf_counter()
        try:
            ack=self.bridge.call("dp_apply",self.seq,*wire)
            if type(ack) is not int or ack!=self.seq: raise ValueError(f"apply seq mismatch: {ack}")
            st=parse_status(self.bridge.call("dp_status"))
            elapsed=(time.perf_counter()-started)*1000
            if st["seq"]!=self.seq or st["state"]!=self.desired["state"]:
                raise ValueError(f"status does not match applied state: {st}")
            if not self.connected:
                if self.had_failure: self.recoveries+=1
                self._event("bridge_up",{"seq":self.seq,"recovery":self.had_failure})
            self.confirmed=st; self.connected=True; self.error=None; self.last_ms=elapsed
            if "decision_id" in self.desired:
                with self.store.db:
                    self.store.db.execute("UPDATE decisions SET ack_seq=?,ack_unix_s=? WHERE id=?",
                                          (self.seq,time.time(),self.desired["decision_id"]))
            self.last_wire=wire; self.colors(True)
            return {"ok":True,"applied":True,"seq":self.seq,"board_rpc_ms":round(elapsed,3),"mcu":st,"rgb":self.rgb.sample}
        except Exception as e:
            self.failed(e)
            return {"ok":False,"applied":False,"seq":self.seq,"error":self.error,"desired_retained":True}

    def set(self,p,mutate=None):
        with self.lock:
            d=self.normalize(p)
            self.store.save(d,mutate)
            self.desired=d; self.epoch=time.monotonic(); self.index=0
            self.anim=self.store.get(d["animation_id"]) if d["state"]=="custom" else None
            if self.anim: self.next_frame=self.epoch+self.anim["frame_ms"]/1000
            self.deadline=self.epoch+d.get("duration_s",0)
            result=self.apply(); self.heartbeat=time.monotonic()+.65
            self._event("user_apply",{"state":d["state"],"seq":self.seq,"applied":result["applied"]})
            return result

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
                    if (a["seq"],a["state"])==(b["seq"],b["state"]):
                        return {"ok":True,"source":"mcu_driver_buffer","seq":a["seq"],"state":a["state"],
                                "frame":f,"frame_counter_before":a["frame_counter"],"frame_counter_after":b["frame_counter"]}
                raise RuntimeError("MCU state changed during readback")
            except Exception as ex:
                return {"ok":False,"frame":None,"error":f"{type(ex).__name__}: {ex}"[:320]}

    def push(self,p):
        with self.lock:
            if not isinstance(p,dict): raise ValueError("expected object")
            title=p.get("title"); msg=p.get("message")
            if not isinstance(title,str) or not title.strip() or len(title)>128 or not isinstance(msg,str) or len(msg)>512:
                raise ValueError("title: 1..128 chars; message: up to 512 chars")
            d=self.normalize({"state":"decision","label":p.get("label","WAIT"),"message":msg})
            db=self.store.db
            def mutate():
                if db.execute("SELECT COUNT(*) FROM decisions WHERE status IN ('pending','deferred')").fetchone()[0]>=128:
                    raise Conflict("decision inbox full")
                now=time.time()
                cur=db.execute("INSERT INTO decisions(title,message,label,status,created_at,updated_at,display_state) "
                               "VALUES(?,?,?,'pending',?,?,'decision')",(title.strip(),msg,d["label"],now,now))
                self.store.event("decision_pushed",{"id":cur.lastrowid})
                return cur.lastrowid
            res=self.set(d,mutate)
            return {**res,"decision":self.store.get_card(self.desired["decision_id"]),"persisted":True}

    def respond(self,ident,action):
        with self.lock:
            db=self.store.db
            target={"approve":"approved","reject":"rejected","defer":"deferred"}[action]
            display={"approve":"done","reject":"idle","defer":"idle"}[action]
            def mutate():
                old=self.store.get_card(ident)["status"]
                if old in ("approved","rejected") or old==target:
                    raise Conflict(f"decision already {old}")
                db.execute("UPDATE decisions SET status=?,updated_at=?,display_state=?,ack_seq=NULL,ack_unix_s=NULL WHERE id=?",
                           (target,time.time(),display,ident))
                self.store.event("decision_response",{"id":ident,"response":target})
                db.execute("DELETE FROM decisions WHERE id IN (SELECT id FROM decisions WHERE status "
                           "IN ('approved','rejected') ORDER BY updated_at DESC,id DESC LIMIT -1 OFFSET 256)")
                return ident
            res=self.set({"state":display},mutate)
            return {**res,"decision":self.store.get_card(ident),"persisted":True}

    def put(self,name,body):
        with self.lock:
            val=self.store.put(name,body)
            if self.desired.get("animation_id")==name:
                self.anim=val; self.index=0; self.next_frame=time.monotonic()+val["frame_ms"]/1000
                self.last_wire=None
            return {"ok":True,"id":name,"frames":len(val["frames"]),"frame_ms":val["frame_ms"]}

    def tick(self):
        with self.lock:
            now=time.monotonic()
            if self.desired["state"]=="focus" and self.remaining()<=0:
                self.set({"state":"done"}); return
            if self.anim and self.connected and now>=self.next_frame:
                self.index=(self.index+1)%len(self.anim["frames"])
                self.next_frame=now+self.anim["frame_ms"]/1000
            if self.connected and now>=self.heartbeat:
                try:
                    prev=parse_status(self.bridge.call("dp_status"))
                    ack=self.bridge.call("dp_ping")
                    if ack!=self.seq or prev["seq"]!=self.seq or prev["state"]!=self.desired["state"]:
                        raise ValueError(f"watchdog or out-of-sync MCU: {prev}")
                    self.confirmed=prev
                except Exception as e: self.failed(e)
                self.heartbeat=time.monotonic()+.65
            if (not self.connected and now>=self.retry) or (self.connected and self._wire()!=self.last_wire):
                self.apply()
            self.colors()

    def status(self):
        with self.lock:
            t=self.remaining()
            return {"version":1,"desired":self.desired,"connected":self.connected,"mcu":self.confirmed,
                    "last_error":self.error,"recoveries":self.recoveries,"seq":self.seq,"rgb":self.rgb.sample,
                    "focus_remaining_s":None if t is None else math.ceil(t),
                    "custom_frame_index":self.index if self.anim else None,
                    "last_board_rpc_ms":None if self.last_ms is None else round(self.last_ms,3)}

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
            if path=="/v1/decisions":
                if m=="GET":
                    with desk.lock: cards=desk.store.cards()
                    return self.reply(200,cards)
                if m=="POST":
                    res=desk.push(body); return self.reply(200 if res["applied"] else 503,res)
            decision=re.fullmatch(r"/v1/decisions/([1-9][0-9]{0,14})/(approve|reject|defer)",path)
            if m=="POST" and decision:
                if body!={}: raise ValueError("response accepts an empty JSON object")
                res=desk.respond(int(decision.group(1)),decision.group(2))
                return self.reply(200 if res["applied"] else 503,res)
            if m=="GET" and path=="/v1/events":
                with desk.lock: return self.reply(200,{"events":desk.store.events(50)})
            if m=="POST" and path=="/v1/state":
                res=desk.set(body); return self.reply(200 if res["applied"] else 503,res)
            match=re.fullmatch(r"/v1/animations/([a-zA-Z0-9_-]{1,48})",path)
            if match:
                name=match.group(1)
                if m=="PUT": return self.reply(200,desk.put(name,body))
                if m=="GET":
                    with desk.lock: return self.reply(200,desk.store.get(name))
            return self.reply(404,{"error":"not found"})
        except (ValueError,UnicodeError,TypeError,RecursionError) as ex: self.reply(400,{"error":str(ex)[:160]})
        except Conflict as ex: self.reply(409,{"error":str(ex)})
        except KeyError as ex: self.reply(404,{"error":str(ex)})
        except Exception as ex: self.reply(500,{"error":f"{type(ex).__name__}: {ex}"[:240]})
    do_GET=do_POST=do_PUT=dispatch
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",default=str(Path(__file__).resolve().with_name("dotpulse.sqlite3")))
    parser.add_argument("--port",type=int,default=8769)
    parser.add_argument("--led-root",default="/sys/class/leds")
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    server.timeout=.2
    bridge=ArduinoBridge(); db=Store(args.db); desk=Desk(db,bridge,RGB(args.led_root)); server.desk=desk
    stop=threading.Event()
    for sig in [signal.SIGINT,signal.SIGTERM]:
        signal.signal(sig,lambda *_: stop.set())

    def ticks():
        while not stop.is_set():
            try: desk.tick()
            except Exception as ex: print(f"tick: {type(ex).__name__}: {ex}",flush=True)
            stop.wait(.025)

    th=threading.Thread(target=ticks,name="dotpulse-tick",daemon=True); th.start()
    print(f"DotPulse v1 listening on 127.0.0.1:{server.server_port}; db={args.db}",flush=True)
    try:
        while not stop.is_set(): server.handle_request()
    finally:
        stop.set(); server.server_close(); th.join(8)
        with desk.lock:
            bridge.close(); desk.rgb.show("offline",.8); db.db.close()

if __name__=="__main__":
    main()
