"""Page-scoped deterministic offline test. Only dashboard loopback and inline data are allowed."""
import collections,json,threading,urllib.parse
import websocket
class Guard:
    def __init__(self,url):
        self.ws=websocket.create_connection(url,suppress_origin=True,timeout=1)
        self.alive=True;self.totals=collections.Counter();self.denied=[];self.failures=[];self.jobs=[];self.lock=threading.RLock();self.urls={}
        self.seq=1;self.ws.send(json.dumps({"id":1,"method":"Fetch.enable","params":{"patterns":[{"urlPattern":"*","requestStage":"Request"}]}}))
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
    def send(self,method,params):
        self.seq+=1
        self.ws.send(json.dumps({"id":self.seq,"method":method,"params":params}))
    def loop(self):
        while self.alive:
            try:r=json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:continue
            except Exception:break
            if r.get("method")!="Fetch.requestPaused":continue
            d=r["params"]; url=d["request"]["url"]; path=urllib.parse.urlsplit(url)
            allowed=(path.scheme in ("data","about") or path.scheme=="http" and path.hostname=="127.0.0.1" and path.port==8770)
            with self.lock:
                self.totals[(d["request"]["method"]+" "+path.path) if allowed else "BLOCKED"]+=1
                if not allowed:self.denied.append(url[:300])
            try:
                if allowed:self.send("Fetch.continueRequest",{"requestId":d["requestId"]})
                else:self.send("Fetch.failRequest",{"requestId":d["requestId"],"errorReason":"BlockedByClient"})
            except Exception:break
    def result(self):
        with self.lock:return {"policy":"Page-scoped CDP Fetch deny except http://127.0.0.1:8770 and inline content; Chrome has no public DNS resolution. No adapter toggled.","allowed_requests":sum(self.totals.values())-len(self.denied),"denied_non_loopback":self.denied,"requests":dict(self.totals)}
    def close(self):
        self.alive=False
        try:self.ws.close()
        except Exception:pass

