"""DotPulse Windows gateway: loopback HTTP, one ADB USB serial, no Internet."""
from __future__ import annotations
import argparse, atexit, contextlib, http.client, json, math, mimetypes, os, re, statistics, subprocess, threading, time, uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

STATIC=Path(__file__).absolute().parent/'static'
BOARD_SERIAL='737798171'
BOARD_PORT=8769
MAX_BODY=192*1024
ID=re.compile(r'^[A-Za-z0-9_-]{1,64}$')
def now(): return time.perf_counter()
def milli(t): return round((now()-t)*1000,3)
def dumps(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf8')
class Problem(Exception):
    def __init__(self,status,msg,extra=None):
        self.status=status; self.data={'ok':False,'error':str(msg)[:300]}
        if isinstance(extra,dict): self.data.update(extra); self.data['ok']=False
        super().__init__(str(msg))
def localhost(port,method,path,obj=None,timeout=5):
    con=http.client.HTTPConnection('127.0.0.1',port,timeout=timeout)
    payload=None if obj is None else dumps(obj)
    hdr={'Content-Type':'application/json'} if payload is not None else {}
    try:
        con.request(method,path,body=payload,headers=hdr)
        res=con.getresponse(); raw=res.read(2_000_001)
        if len(raw)>2_000_000: raise ValueError('response too large')
        data=json.loads(raw)
        if not isinstance(data,dict): raise ValueError('invalid response')
        if not 200<=res.status<300: raise Problem(res.status,data.get('error','request failed'),data)
        return data
    finally: con.close()
class Board:
    def __init__(self,adb=None,serial=BOARD_SERIAL):
        self.adb=adb or os.path.join(os.environ.get('LOCALAPPDATA',''),'Arduino15','packages','arduino','tools','adb','32.0.0','adb.exe')
        self.serial=serial; self.lock=threading.Lock(); self.port=None; self.last_retry=0
    def adb_cmd(self,*args):
        c=subprocess.run([self.adb,'-s',self.serial,*args],capture_output=True,text=True,
                         timeout=7,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if c.returncode: raise OSError((c.stderr or c.stdout).strip()[:240] or 'ADB command failed')
        return c.stdout.strip()
    def getport(self):
        with self.lock:
            if self.port: return self.port
            if now()-self.last_retry<.5: raise OSError('waiting for USB reconnection')
            self.last_retry=now()
            s=self.adb_cmd('forward','tcp:0',f'tcp:{BOARD_PORT}')
            if not s.isdecimal() or not 1<=int(s)<=65535: raise OSError('invalid ADB port')
            self.port=int(s); return self.port
    def drop(self,expected=None):
        with self.lock:
            old=self.port
            if old is None or (expected is not None and old!=expected): return
            self.port=None
            # Remove only a forwarding rule still owned by this serial & target.
            with contextlib.suppress(Exception):
                rows=[line.split() for line in self.adb_cmd('forward','--list').splitlines()]
                if [self.serial,'tcp:'+str(old),'tcp:'+str(BOARD_PORT)] in rows:
                    self.adb_cmd('forward','--remove','tcp:'+str(old))
    def call(self,method,path,body=None):
        port=None
        try:
            port=self.getport()
            return localhost(port,method,path,body)
        except Problem: raise
        except (OSError,ValueError,subprocess.SubprocessError,http.client.HTTPException) as ex:
            if port: self.drop(port)
            # Never retry a mutation silently (it might have reached the board).
            raise Problem(503,'USB/board request failed: '+str(ex),{'connected':False}) from ex

def qval(x,lo,hi,name):
    if type(x) is not int or not lo<=x<=hi: raise Problem(400,f'{name} must be integer {lo}..{hi}')
    return x
def keys(d,allowed,required=()):
    if not isinstance(d,dict) or set(d)-set(allowed) or not set(required)<=set(d):
        raise Problem(400,'unexpected or missing arguments')
def pct(a,k):
    if not a: return None
    return round(statistics.median(a) if k==50 else sorted(a)[math.ceil(k/100*len(a))-1],3)
class Desk:
    def __init__(self,board,port):
        self.board=board; self.port=port; self.jobs=OrderedDict(); self.lock=threading.Lock()
    def status(self):
        # Use actual MCU frame as freshness evidence. Do not manufacture animations locally.
        d=self.board.call('GET','/v1/status')
        cards=self.board.call('GET','/v1/decisions')
        events=self.board.call('GET','/v1/events')
        d.update(cards)
        frame={}
        if d.get('connected'):
            try: frame=self.board.call('GET','/v1/frame')
            except Problem as ex:
                d.update(connected=False,last_error=ex.data['error'])
        frm=frame.get('frame')
        if not isinstance(frm,str) or not re.fullmatch('[0-7]{104}',frm): frm=None
        if frm is None and d.get('connected'): d.update(connected=False,last_error='MCU frame unavailable')
        fresh=frame.get('seq') if frm is not None else None
        state=frame.get('state', (d.get('mcu') or {}).get('state'))
        d.update(ok=bool(d.get('connected') and frm is not None),recent_events=events.get('events',[]),
                 seq=fresh,frame=frm,frame_seq=fresh,frame_state=state,
                 board_rpc_ms=frame.get('board_rpc_ms'),suppress_interruptions=bool(d.get('connected') and state=='focus'))
        return d
    def tool(self,name,body):
        if name=='get_desk_status':
            keys(body,[]); return self.status()
        if name=='set_avatar_state':
            keys(body,['state','value','duration_s','label','message','animation_id'],['state'])
            if body['state'] not in ('idle','thinking','progress','decision','focus','done','custom','offline'):
                raise Problem(400,'invalid state')
            return self.board.call('POST','/v1/state',body)
        if name=='update_progress':
            keys(body,['value'],['value'])
            return self.board.call('POST','/v1/state',{'state':'progress','value':qval(body['value'],0,100,'value')})
        if name=='push_decision':
            keys(body,['title','message','label'],['title','message'])
            if not all(isinstance(body[k],str) and body[k].strip() for k in ('title','message')):
                raise Problem(400,'nonempty title and message required')
            return self.board.call('POST','/v1/decisions',body)
        raise Problem(404,'unknown tool')
    def update(self,j,**kwargs):
        with self.lock: self.jobs[j].update(kwargs)
    def job(self,j):
        with self.lock:
            if j not in self.jobs: raise Problem(404,'unknown job')
            return dict(self.jobs[j])
    def queue(self,kind):
        with self.lock:
            if any(v['status'] in ('queued','running') for v in self.jobs.values()):
                raise Problem(409,'another demo or benchmark is running')
            j=uuid.uuid4().hex[:12]
            self.jobs[j]={'ok':True,'id':j,'job_id':j,'kind':kind,'status':'queued','progress':0,'steps':[],'result':None,'error':None}
            while len(self.jobs)>25: self.jobs.popitem(last=False)
        th=threading.Thread(target=self.runjob,args=(j,kind),daemon=True); th.start()
        return self.job(j)
    def runjob(self,j,kind):
        self.update(j,status='running')
        try:
            if kind=='benchmark':
                samples=[]; w=[]; b=[]
                for i in range(40):
                    t=now()
                    try:
                        r=localhost(self.port,'POST','/api/tool/update_progress',{'value':round(i*100/39)},10)
                        ms=milli(t)
                        ok=bool(r.get('applied') and r.get('seq') and (r.get('mcu') or {}).get('seq')==r['seq'])
                        row={'i':i+1,'ok':ok,'seq':r.get('seq'),'ms':ms,'board_rpc_ms':r.get('board_rpc_ms')}
                        if ok:
                            w.append(ms)
                            if type(row['board_rpc_ms']) in (int,float): b.append(row['board_rpc_ms'])
                        else: row['error']='unconfirmed MCU sequence'
                    except Exception as e:
                        row={'i':i+1,'ok':False,'seq':None,'ms':milli(t),'board_rpc_ms':None,'error':str(e)[:220]}
                    samples.append(row); self.update(j,progress=round((i+1)*100/40)); time.sleep(.06)
                result=dict(n=40,successes=len(w),failures=40-len(w),failure_rate=(40-len(w))/40,
                     p50_ms=pct(w,50),p95_ms=pct(w,95),bridge_p50_ms=pct(b,50),bridge_p95_ms=pct(b,95),
                     samples=samples,metric='Windows loopback HTTP to confirmed MCU application acknowledgement, not optical')
            else:
                steps=[]; cardid=None
                def step(state,tool,args):
                    t=now(); r=self.tool(tool,args)
                    if not r.get('applied') or not r.get('seq'): raise RuntimeError(f'{state}: no confirmed MCU sequence')
                    steps.append({'state':state,'seq':r['seq'],'ms':milli(t)})
                    self.update(j,steps=steps.copy(),progress=min(99,round(len(steps)*100/8)))
                    return r
                step('idle','set_avatar_state',{'state':'idle'}); time.sleep(1.35)
                step('thinking','set_avatar_state',{'state':'thinking'}); time.sleep(1.85)
                for n in (25,68,100): step('progress','update_progress',{'value':n}); time.sleep(.65)
                r=step('decision','push_decision',{'title':'離線展示：開始專注？','message':'本次展示會自動核准此示範卡片。','label':'FOCUS?'})
                cardid=(r.get('decision') or {}).get('id')
                if cardid is None or not ID.fullmatch(str(cardid)): raise RuntimeError('demo card not returned')
                time.sleep(2.1)
                choice=self.board.call('POST',f'/v1/decisions/{cardid}/approve',{})
                if not choice.get('ok'): raise RuntimeError('demo approval not acknowledged')
                step('focus','set_avatar_state',{'state':'focus','duration_s':5})
                deadline=now()+9
                while now()<deadline:
                    time.sleep(.35); ss=self.board.call('GET','/v1/status'); m=ss.get('mcu') or {}
                    if ss.get('connected') and m.get('state')=='done':
                        steps.append({'state':'done','seq':m['seq'],'automatic':True});break
                else: raise RuntimeError('focus did not automatically complete')
                result={'steps':steps,'demo_card_id':cardid,'completed':True}; self.update(j,steps=steps)
            self.update(j,status='done',progress=100,result=result)
        except Exception as e: self.update(j,status='failed',error=str(e)[:350])
class Web(BaseHTTPRequestHandler):
    server_version='DotPulse/1'
    def setup(self):
        super().setup(); self.connection.settimeout(7)
    def log_message(self,*args): pass
    def send_data(self,status,b,ctype,static=False):
        self.send_response(status); self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError,ConnectionResetError): self.wfile.write(b)
    def route(self):
        method=self.command
        h=self.headers.get_all('Host') or []
        allowed=(f'localhost:{self.server.server_port}',f'127.0.0.1:{self.server.server_port}')
        if len(h)!=1 or h[0].lower() not in allowed: raise Problem(403,'loopback Host required')
        origins=self.headers.get_all('Origin') or []
        if origins and origins!=['http://'+h[0].lower()]: raise Problem(403,'same-origin request required')
        if self.headers.get('Sec-Fetch-Site','').lower()=='cross-site': raise Problem(403,'cross-site request denied')
        path=urlsplit(self.path).path
        if not self.path.startswith('/') or self.path.startswith('//'): raise Problem(400,'relative paths only')
        desk=self.server.desk
        data={}
        if method!='GET':
            if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length') or [])!=1:
                raise Problem(400,'single Content-Length required')
            if self.headers.get_content_type()!='application/json': raise Problem(415,'application/json required')
            try: n=int(self.headers.get('Content-Length',''))
            except ValueError: raise Problem(400,'invalid Content-Length')
            if not 1<=n<=MAX_BODY: raise Problem(413,'invalid body length')
            data=json.loads(self.rfile.read(n).decode('utf8'),parse_constant=lambda _: (_ for _ in ()).throw(ValueError('invalid number')))
            if not isinstance(data,dict): raise Problem(400,'JSON object required')
        if method=='GET' and path=='/api/health': return {'ok':True,'service':'DotPulse','version':1}
        if method=='GET' and path=='/api/status': return desk.status()
        if method=='POST' and path.startswith('/api/tool/'): return desk.tool(path[10:],data)
        m=re.fullmatch(r'/api/decision/([A-Za-z0-9_-]{1,64})/(approve|reject|defer)',path)
        if m and method=='POST':
            keys(data,[]); return desk.board.call('POST','/v1/decisions/%s/%s'%m.groups(),{})
        m=re.fullmatch(r'/api/animations/([A-Za-z0-9_-]{1,48})',path)
        if m and method in ('GET','PUT'): return desk.board.call(method,'/v1/animations/'+m.group(1),data if method=='PUT' else None)
        if method=='POST' and path in ('/api/demo','/api/benchmark'):
            keys(data,[]); return desk.queue(path.rsplit('/',1)[-1])
        m=re.fullmatch(r'/api/jobs/([a-f0-9]{12})',path)
        if method=='GET' and m: return desk.job(m.group(1))
        if method=='GET':
            name=path.removeprefix('/static/') if path.startswith('/static/') else path.removeprefix('/')
            name=name or 'index.html'
            if re.fullmatch(r'[A-Za-z0-9_-]+\.(?:html|css|js|svg|png|ico|woff2)',name):
                f=(STATIC/name).resolve()
                if f.parent==STATIC.resolve() and f.is_file():
                    self.send_data(200,f.read_bytes(),mimetypes.guess_type(name)[0] or 'application/octet-stream',True);return None
        raise Problem(404,'not found')
    def dispatch(self):
        try:
            obj=self.route()
            if obj is not None:
                # A disconnected status is an honest JSON snapshot for the UI/CLI; no hardware success is claimed.
                self.send_data(200,dumps(obj),'application/json; charset=utf-8')
        except Problem as e: self.send_data(e.status,dumps(e.data),'application/json; charset=utf-8')
        except (ValueError,TypeError,UnicodeError,RecursionError) as e: self.send_data(400,dumps({'ok':False,'error':str(e)[:180]}),'application/json; charset=utf-8')
        except Exception as e: self.send_data(500,dumps({'ok':False,'error':str(e)[:200]}),'application/json; charset=utf-8')
    do_POST=do_PUT=do_GET=dispatch
class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8770);p.add_argument('--adb');args=p.parse_args()
    board=Board(args.adb); atexit.register(board.drop)
    server=Server(('127.0.0.1',args.port),Web);server.desk=Desk(board,server.server_port)
    print(f'DotPulse http://127.0.0.1:{server.server_port} | USB {BOARD_SERIAL}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); board.drop()
if __name__=='__main__': main()
