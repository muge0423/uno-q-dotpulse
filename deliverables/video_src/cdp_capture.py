"""Isolated Chrome/CDP session for real local UI capture. No camera, mic or desktop capture."""
import base64, io, json, os, pathlib, socket, subprocess, threading, time, urllib.request
from PIL import Image
from network_guard import Guard
import websocket
ROOT=pathlib.Path(__file__).resolve().parents[2]
MEDIA=ROOT/"evidence"/"media"
WORK=MEDIA/"work"
ORIGIN="http://127.0.0.1:8770"
VIEW_W,VIEW_H=1408,688
def chrome_path():
    for path in (pathlib.Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe",pathlib.Path(os.environ.get("ProgramFiles(x86)",""))/"Microsoft/Edge/Application/msedge.exe"):
        if path.is_file():return str(path)
    raise RuntimeError("Chrome/Edge required")
class Browser:
    def __init__(self,start=ORIGIN, vw=VIEW_W, vh=VIEW_H):
        WORK.mkdir(parents=True,exist_ok=True)
        sub=WORK/("browser-%d-%d"%(os.getpid(),time.time_ns()))
        sub.mkdir()
        self.env=dict(os.environ,TEMP=str(sub),TMP=str(sub),PYTHONDONTWRITEBYTECODE="1")
        self.proc=subprocess.Popen([chrome_path(),"--headless=new","--disable-gpu","--mute-audio","--disable-extensions","--disable-sync","--no-first-run","--no-default-browser-check","--disable-crash-reporter","--disable-breakpad","--disable-background-networking","--disable-component-update","--disable-dev-shm-usage","--metrics-recording-only","--remote-debugging-port=0","--remote-debugging-address=127.0.0.1","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost","--user-data-dir="+str(sub),"about:blank"],cwd=WORK,env=self.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        self.guard=None; self.ws=None; self.seq=0; self.lock=threading.RLock()
        try:
            portfile=sub/"DevToolsActivePort"
            for _ in range(120):
                if portfile.exists():break
                if self.proc.poll() is not None:raise RuntimeError("Chrome exit "+str(self.proc.returncode))
                time.sleep(.1)
            port=int(portfile.read_text().splitlines()[0])
            targets=json.load(urllib.request.urlopen("http://127.0.0.1:%d/json/list"%port,timeout=3))
            target=next(x for x in targets if x["type"]=="page")
            self.ws=websocket.create_connection(target["webSocketDebuggerUrl"],suppress_origin=True,timeout=6)
            self.guard=Guard(target["webSocketDebuggerUrl"])
            self.cmd("Page.enable"); self.cmd("Runtime.enable")
            self.cmd("Emulation.setDeviceMetricsOverride",width=vw,height=vh,deviceScaleFactor=1,mobile=False)
            self.cmd("Page.navigate",url=start)
            for _ in range(60):
                if self.js("document.readyState=='complete'&&location.href==="+json.dumps(start if not start.endswith("8770") else start+"/")):break
                time.sleep(.15)
        except BaseException:
            self.close();raise
    def cmd(self,method,**kwargs):
        with self.lock:
            self.seq+=1; seq=self.seq
            self.ws.send(json.dumps({"id":seq,"method":method,"params":kwargs}))
            while True:
                r=json.loads(self.ws.recv())
                if r.get("id")!=seq:continue
                if "error" in r: raise RuntimeError(str(r["error"]))
                return r["result"]
    def js(self,s):
        r=self.cmd("Runtime.evaluate",expression=s,returnByValue=True,awaitPromise=True)
        if "exceptionDetails" in r: raise RuntimeError(str(r["exceptionDetails"])[:500])
        return r["result"].get("value")
    def show(self,selector):
        if not self.js("(()=>{let e=document.querySelector("+json.dumps(selector)+");if(!e)return false;e.scrollIntoView({block:'center',behavior:'instant'});return true})()"):raise LookupError(selector)
    def click(self,selector):
        self.show(selector)
        pos=self.js("(()=>{const r=document.querySelector("+json.dumps(selector)+").getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
        self.pointer(*pos)
    def pointer(self,x,y):
        for typ in ("mouseMoved","mousePressed","mouseReleased"):
            self.cmd("Input.dispatchMouseEvent",type=typ,x=x,y=y,button="left" if typ!="mouseMoved" else "none",clickCount=1 if typ!="mouseMoved" else 0)
    def value(self,selector,v):
        ok=self.js("(()=>{const e=document.querySelector("+json.dumps(selector)+");if(!e)return false;e.value="+json.dumps(str(v))+";e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        if not ok:raise LookupError(selector)
    def snap(self):
        r=self.cmd("Page.captureScreenshot",format="jpeg",quality=90,fromSurface=True,captureBeyondViewport=False)
        return Image.open(io.BytesIO(base64.b64decode(r["data"]))).convert("RGB")
    def png(self,name):
        r=self.cmd("Page.captureScreenshot",format="png",fromSurface=True,captureBeyondViewport=False)
        (MEDIA/name).write_bytes(base64.b64decode(r["data"]))
    def close(self):
        if self.guard:self.guard.close()
        if self.ws:
            try:self.cmd("Browser.close")
            except Exception:pass
        if getattr(self,"proc",None):
            try:self.proc.wait(3)
            except subprocess.TimeoutExpired:self.proc.terminate()

