import argparse, json, os, pathlib, re, statistics, subprocess, time
from urllib.request import Request, build_opener, ProxyHandler
p=argparse.ArgumentParser()
p.add_argument("--server-pid", type=int, required=True)
p.add_argument("--duration", type=float, default=185)
p.add_argument("--output", type=pathlib.Path, required=True)
a=p.parse_args()
BASE="http://127.0.0.1:8770"
opener=build_opener(ProxyHandler({}))
def request(path, body=None, method=None):
    data=json.dumps(body).encode() if body is not None else None
    req=Request(BASE+path,data=data,method=method,headers={"Content-Type":"application/json"})
    with opener.open(req,timeout=6) as r: return json.load(r)
def tool(name,body):
    return request("/api/tool/"+name,body)
def status():
    j=request("/api/status")
    return (j.get("board") or j),j
def rss():
    adb=os.environ.get("DOTPULSE_ADB") or str(pathlib.Path(os.environ["LOCALAPPDATA"])/"Arduino15/packages/arduino/tools/adb/32.0.0/adb.exe")
    serial=os.environ.get("DOTPULSE_SERIAL","737798171")
    pc=subprocess.check_output(["powershell.exe","-NoProfile","-Command",f"(Get-Process -Id {a.server_pid}).WorkingSet64"],timeout=8,text=True).strip()
    board=subprocess.check_output([adb,"-s",serial,"shell","docker stats --no-stream --format '{{.MemUsage}}' dotpulse-avatar"],timeout=8,text=True).strip()
    return int(pc), board
work=[{"state":"idle"},{"state":"thinking"},{"state":"progress","value":37},{"state":"decision","label":"TEST","message":"stability check"},{"state":"focus","duration_s":4},{"state":"done"},{"state":"custom","animation_id":"acceptance-pattern"}]
a.output.parent.mkdir(parents=True,exist_ok=True)
start=time.perf_counter()
n=0; misses=0; actions=0; failures=0; memory=[]; initial=None; last=None; nextstep=0; nextmem=0
with a.output.open("w",encoding="utf-8") as log:
    def write(kind,**values):
        log.write(json.dumps({"type":kind,"elapsed_s":round(time.perf_counter()-start,3),**values},ensure_ascii=False)+"\n");log.flush()
    while time.perf_counter()-start<a.duration:
        t=time.perf_counter()-start
        if t>=nextstep:
            d=work[actions%len(work)];actions+=1
            try:
                rr=tool("set_avatar_state",d)
                if not rr.get("ok"): failures+=1
                write("action",request=d,result=rr)
            except Exception as e:
                failures+=1;write("action_failure",error=str(e))
            nextstep=t+5.5
        if t>=nextmem:
            try:
                pc,board=rss();memory.append({"elapsed_s":round(t,2),"windows_rss_bytes":pc,"board_container_rss":board});write("memory",**memory[-1])
            except Exception as e: write("memory_error",error=str(e))
            nextmem=t+30
        n+=1
        try:
            b,all=status()
            m=b.get("mcu") or all.get("mcu") or {}
            connected=b.get("connected",all.get("connected",False))
            if not connected or not m: misses+=1
            elif initial is None: initial=m.get("watchdog_trips")
            last=m.get("watchdog_trips")
            write("sample",connected=connected,seq=m.get("seq"),state=m.get("state"),watchdog_trips=last,frame_length=len(all.get("frame") or b.get("frame") or ""))
        except Exception as e:
            misses+=1;write("sample_failure",error=str(e))
        time.sleep(.78)
    summary={"duration_s":round(time.perf_counter()-start,3),"samples":n,"link_failures":misses,"state_actions":actions,"state_failures":failures,"watchdog_before":initial,"watchdog_after":last,"memory":memory}
    write("summary",**summary)
print(json.dumps(summary))
assert misses==0 and failures==0 and initial==last and len(memory)>=5, summary
