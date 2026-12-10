import json
import time
from arduino.app_utils import Bridge

def rpc(method, *args):
    return Bridge.call(method, *args, timeout=2)

def status():
    return tuple(map(int, rpc("dp_status").split(",")))

def emit(*args):
    print(json.dumps(args, separators=(",", ":")), flush=True)

def apply(seq, state, value=0, label="", frame=""):
    assert rpc("dp_apply",seq,state,value,label,frame) == seq
    st = status()
    assert st[:3] == (1,seq,state), st
    return st, rpc("dp_frame")

states = ["idle","thinking","progress","decision","focus","done","custom","offline"]
for i,name in enumerate(states):
    s, f = apply(i+1,i,42 if i in (2,4) else 0,"CHECK" if i==3 else "",("01234567"*13) if i==6 else "")
    assert len(f) == 104 and set(f) <= set("01234567")
    emit("state",name,s,f)
for i,state in ((20,0),(21,1),(22,3)):
    _, baseline=apply(i,state,label="CHECK" if state==3 else "")
    changes=set()
    for _ in range(22 if state==0 else 5):
        time.sleep(.175)
        rpc("dp_ping")
        changes.add(rpc("dp_frame"))
    assert any(f!=baseline for f in changes)
    emit("animation",states[state],len(changes))
s,empty=apply(30,2,0)
s,full=apply(31,2,100)
assert full.count("7")==22 and not empty.count("7")
emit("progress_extremes",empty.count("7"),full.count("7"))

def coords(points):
    output = ["0"] * 104
    for x,y,v in points:
        output[13*y+x] = str(v)
    return "".join(output)
f = coords([(0,0,7),(1,0,7),(2,0,7),(3,0,7),(0,1,7),(0,2,7),(12,0,3),(0,7,5),(1,7,5),(12,7,1)])
s,got=apply(40,6,frame=f)
assert got==f
emit("asymmetric",s,[got[i:i+13] for i in range(0,104,13)])
f="".join(str(x%8) for y in range(8) for x in range(13))
s,got=apply(41,6,frame=f)
assert got==f
emit("grayscale",s,[got[i:i+13] for i in range(0,104,13)])
assert rpc("dp_apply",42,6,0,"","9"*104)==-1
assert status()[:3]==(1,41,6)
before, _=apply(50,1)
t=time.monotonic()
while time.monotonic()-t<5.0:
    time.sleep(.10)
    after=status()
    if after[2]==7:
        break
assert after[2]==7 and after[4]==before[4]+1, (before,after)
emit("watchdog",round((time.monotonic()-t)*1000,1),before,after,max(map(int,rpc("dp_frame"))))
assert rpc("dp_ping")==50
assert status()[2]==7
s, _=apply(51,0)
emit("recovered",s)

