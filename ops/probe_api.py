import argparse
import json
import math
import statistics
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

p=argparse.ArgumentParser()
p.add_argument("port",type=int)
p.add_argument("stage",choices=["exercise","persist","status"])
a=p.parse_args()
base=f"http://127.0.0.1:{a.port}"
def request(path,data=None,method=None,timeout=6):
    body = json.dumps(data).encode() if data is not None else None
    with urlopen(Request(base+path, data=body, method=method, headers={"Content-Type":"application/json"}),timeout=timeout) as response:
        return json.load(response)
def emit(name,payload):
    print(json.dumps({"test":name,"result":payload},ensure_ascii=True,separators=(",",":")),flush=True)
def state(d):
    t=time.perf_counter()
    out=request("/v1/state",d)
    ms=(time.perf_counter()-t)*1000
    assert out["ok"] and out["applied"] and out["mcu"]["state"]==d["state"],(d,out)
    assert out["rgb"]["ok"],(d,out)
    return out,round(ms,3)
def wait_ready():
    start=time.perf_counter()
    while time.perf_counter()-start<20:
        try:
            r=request("/v1/status",timeout=2)
            if r["connected"]: return r, round((time.perf_counter()-start)*1000,3)
        except (OSError,HTTPError): pass
        time.sleep(.15)
    raise RuntimeError("Daemon / MCU not ready")
frames=["01234567"*13,"76543210"*13]
animation={"frames":frames,"frame_ms":180}
if a.stage=="status":
    emit("status",request("/v1/status"))
elif a.stage=="exercise":
    emit("ready",wait_ready())
    emit("store",request("/v1/animations/acceptance-pattern",animation,"PUT"))
    for d in ({"state":"idle"},{"state":"thinking"},{"state":"progress","value":42},{"state":"decision","label":"CHECK","message":"驗收問題"}, {"state":"focus","duration_s":2},{"state":"done"},{"state":"custom","animation_id":"acceptance-pattern"},{"state":"offline"}):
        r,t=state(d)
        emit(d["state"],{"r":r,"windows_ms":t})
        if d["state"]=="focus":
            time.sleep(2.3)
            f=request("/v1/status")
            assert f["mcu"]["state"]=="done",f
            emit("focus_expired",f)
        if d["state"]=="custom":
            time.sleep(.7)
            f=request("/v1/status")
            assert f["mcu"]["frame_counter"]>r["mcu"]["frame_counter"],f
            emit("custom_advanced",f)
    windows=[]; bridge=[]; failures=[]
    for n in range(40):
        try:
            r,t=state({"state":"progress","value":(n*11)%101})
            windows.append(t); bridge.append(r["board_rpc_ms"])
        except Exception as e:
            failures.append(str(e))
        time.sleep(.08)
    def summary(data):
        return {"p50":round(statistics.median(data),3),"p95":round(sorted(data)[math.ceil(len(data)*.95)-1],3),"min":min(data),"max":max(data)} if data else {}
    emit("benchmark",{"attempted":40,"success":len(windows),"errors":failures,"windows_http_usb_to_application_ack_ms":summary(windows),"board_rpc_apply_plus_status_ms":summary(bridge),"windows_raw_ms":windows,"board_raw_ms":bridge})
    assert len(windows)==40
    state({"state":"custom","animation_id":"acceptance-pattern"})
else:
    r,t=wait_ready()
    assert r["mcu"]["state"]=="custom" and r["desired"]["animation_id"]=="acceptance-pattern",r
    saved=request("/v1/animations/acceptance-pattern")
    assert saved["frames"]==frames and saved["frame_ms"]==180,saved
    events=request("/v1/events")
    emit("persist",{"ready_ms":t,"status":r,"animation":saved,"events":events})
