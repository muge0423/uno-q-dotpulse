"""DotPulse Windows gateway: loopback HTTP, one ADB USB serial, no Internet."""
from __future__ import annotations
import argparse, atexit, contextlib, http.client, json, mimetypes, os, re, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

STATIC=Path(__file__).absolute().parent/'static'
BOARD_SERIAL='737798171'
BOARD_PORT=8769
MAX_BODY=1024
STATES=('idle','thinking','decision','done','error')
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
            if time.monotonic()-self.last_retry<.5: raise OSError('waiting for USB reconnection')
            self.last_retry=time.monotonic()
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

class Desk:
    def __init__(self,board):
        self.board=board

    def status(self):
        d=self.board.call('GET','/v1/status')
        if d.get('version')!=3:
            raise Problem(503,'Please update the DotPulse board service')
        if not (d.get('connected') and d.get('frame_state') in STATES
                and isinstance(d.get('frame'),str) and re.fullmatch('[0-7]{104}',d['frame'])
                and type(d.get('seq')) is int):
            d.update(ok=False,connected=False,seq=None,frame=None,frame_state=None,frame_number=None)
        return d

    def tool(self,name,body):
        if name=='get_tasks':
            if body: raise Problem(400,'No arguments expected')
            return self.status()
        if name=='start_task':
            if set(body)!={'name'} or not isinstance(body['name'],str) or not 1<=len(body['name'].strip())<=60:
                raise Problem(400,'Expected a task name (1 to 60 characters)')
        elif name=='start_survey':
            if (set(body)-{'name'}!={'code','target_count','duration_seconds'} or
                    ('name' in body and (not isinstance(body['name'],str) or not body['name'].isprintable()
                     or not 1<=len(body['name'].strip())<=60)) or
                    not isinstance(body['code'],str) or not re.fullmatch('[A-Z][A-Z0-9-]{1,15}',body['code']) or
                    type(body['target_count']) is not int or not 1<=body['target_count']<=99 or
                    type(body['duration_seconds']) is not int or not 1<=body['duration_seconds']<=2592000):
                raise Problem(400,'Expected task code, optional name, reply count and duration in seconds')
        elif name in ('record_reply','extend_survey','confirm_reply'):
            def valid_id(key):
                return isinstance(body.get(key),str) and re.fullmatch('[0-9a-f]{32}',body[key])
            if not valid_id('task_id'):
                raise Problem(400,'Expected task_id')
            if name=='record_reply':
                if set(body)!={'task_id','slot'} or type(body['slot']) is not int or not 1<=body['slot']<=99:
                    raise Problem(400,'Expected a valid reply slot')
            else:
                field='action' if name=='confirm_reply' else 'duration_seconds'
                if (set(body)!={'task_id','decision_id','owner_confirmed',field} or
                        not valid_id('decision_id') or body['owner_confirmed'] is not True):
                    raise Problem(400,'Require explicit owner confirmation and current decision_id')
                if field=='action' and body[field] not in ('ack','process','cancel'):
                    raise Problem(400,'Expected ack, process or cancel')
                if field=='duration_seconds' and (type(body[field]) is not int or not 1<=body[field]<=2592000):
                    raise Problem(400,'Invalid extension duration')
        elif name=='update_task':
            if (set(body)!={'task_id','state'} or body['state'] not in STATES or
                    not isinstance(body['task_id'],str) or not re.fullmatch('[0-9a-f]{32}',body['task_id'])):
                raise Problem(400,'Use the original unique task_id and a valid state')
        else:
            raise Problem(404,'Unknown tool')
        return self.board.call('POST','/v1/'+name,body)

class Web(BaseHTTPRequestHandler):
    server_version='DotPulse/3'
    def setup(self):
        super().setup(); self.connection.settimeout(7)
    def log_message(self,*args): pass
    def send_data(self,status,b,ctype,static=False):
        self.send_response(status); self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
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
        if method=='GET' and path=='/api/health': return {'ok':True,'service':'DotPulse','version':3}
        if method=='GET' and path=='/api/status': return desk.status()
        if method=='POST' and path.startswith('/api/tool/'): return desk.tool(path[10:],data)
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
    board=Board(args.adb or os.getenv('DOTPULSE_ADB'),os.getenv('DOTPULSE_SERIAL') or BOARD_SERIAL)
    atexit.register(board.drop)
    server=Server(('127.0.0.1',args.port),Web);server.desk=Desk(board)
    print(f'DotPulse http://127.0.0.1:{server.server_port} | USB {board.serial}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); board.drop()
if __name__=='__main__': main()
