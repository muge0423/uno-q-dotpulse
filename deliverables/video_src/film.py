"""Record a board-backed dashboard take, plus its evidence ledger. Run only when UNO Q is reserved."""
import argparse,base64,datetime,json,os,pathlib,re,sys,time,urllib.error,urllib.request
from cdp_capture import Browser,MEDIA,ORIGIN,WORK
p=argparse.ArgumentParser()
p.add_argument("--hardware-approved",action="store_true")
p.add_argument("--inspect",action="store_true")
a=p.parse_args()
def req(tool,payload):
    rq=urllib.request.Request(ORIGIN+"/api/tool/"+tool,data=json.dumps(payload,ensure_ascii=False).encode("utf-8"),headers={"Content-Type":"application/json"},method="POST")
    with urllib.request.urlopen(rq,timeout=8) as r:return json.load(r)
def save_json(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding="utf-8")
def ctl(js):
    return browser.js(js)
def screen(name):browser.png(name)
def pixels(coords):
    browser.show("#pixel-board")
    xs=ctl("(()=>{let r=document.querySelector('#pixel-board').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})();")
    for c,r in coords:browser.pointer(xs[0]+(c+.5)*xs[2]/13,xs[1]+(r+.5)*xs[3]/8)
def click(sel):browser.click(sel)
def navigate(name):
    click("#nav-"+name)
    ctl("window.scrollTo({top:0,behavior:'instant'});true")
def submit_card():
    out=req("push_decision",{"title":cardtitle,"message":"示範：同意把剛剛畫的兩幀動畫列為課堂展示。","label":"SAVE?"})
    logs["card_push"]=out
    if out.get("ok") is not True:raise RuntimeError("card push rejected: "+str(out))
def approve():
    # Never act on an unrelated card, even if event list changes during filming.
    target=ctl("(()=>{const list=[...document.querySelectorAll('#decision-list button[data-action=approve]')];return list.findIndex(btn=>{let e=btn.parentElement;while(e&&e.id!='decision-list'){if(e.textContent.includes("+json.dumps(cardtitle)+"))return true;e=e.parentElement}return false})})()")
    if target is None or target<0:raise RuntimeError("own decision not located")
    ctl("document.querySelectorAll('#decision-list button[data-action=approve]')["+str(target)+"].setAttribute('data-film-card','yes');true")
    click('[data-film-card="yes"]')
def live_check():
    v=req("get_desk_status",{})
    logs.setdefault("readbacks",[]).append(v)
    return v
def root_hero():ctl("window.scrollTo({top:0,behavior:'instant'});true")
def editor_shot():
    root_hero(); screen("editor.png")
def decision_shot():
    root_hero();screen("decisions.png")
def stage_shot(name):root_hero();screen(name)
def color7():click('#palette button[data-color="7"]')
def editor_start():
    navigate("editor");browser.value("#animation-name","dotpulse-film");browser.value("#frame-ms",250)
def show_bench():
    browser.show("#bench-stats");screen("benchmark.png")
def persist_ui():
    logs["demo_text"]=ctl("document.querySelector('#demo-result').innerText")
    logs["benchmark_text"]=ctl("document.querySelector('#benchmark-result').innerText")
    logs["benchmark_metrics"]=ctl("document.querySelector('#bench-stats').innerText")
    # Capture reported job results via real local read-only fetch, if available.
    paths=list(browser.guard.result().get("requests",{}))
    for path in paths:
        if not path.startswith("GET /api/jobs/"):continue
        url=ORIGIN+path.split(" ",1)[1]
        try:
            with urllib.request.urlopen(url,timeout=4) as r:logs.setdefault("jobs",[]).append(json.load(r))
        except Exception as e: logs.setdefault("job_errors",[]).append(str(e))
def capture_bytes():
    return base64.b64decode(browser.cmd("Page.captureScreenshot",format="jpeg",quality=86,fromSurface=True,captureBeyondViewport=False)["data"])
if not a.inspect and not a.hardware_approved:raise SystemExit("Missing --hardware-approved")
browser=Browser()
try:
    if a.inspect:
        print(ctl("document.title+' '+document.querySelectorAll('button').length+' '+document.body.innerText.slice(0,220)"))
        navigate("monitor"); time.sleep(.6); screen("dashboard.png")
        navigate("editor"); time.sleep(.3); screen("editor-baseline.png")
        raise SystemExit(0)
    logpath=MEDIA/"real-capture.json"
    take=WORK/("take-"+str(int(time.time())))
    take.mkdir(parents=True)
    logs={"take":take.name,"started":datetime.datetime.now(datetime.timezone.utc).isoformat(),"url":ORIGIN,"browser":"fresh Chrome headless CDP; actual loopback server, physical UNO Q over ADB USB","actions":[],"frames":[]}
    cardtitle="示範｜加入課堂展示 "+time.strftime("%H%M%S")
    actions=[
        (0,"監控頁",lambda:navigate("monitor")),
        (3,"思考狀態",lambda:click('button[data-state="thinking"]')),
        (4,"回到監視器",root_hero),
        (7,"實機監控截圖",lambda:stage_shot("dashboard.png")),
        (11,"設定 68% 進度",lambda:browser.value("#progress",68)),
        (12,"送出任務進度",lambda:click("#progress-send")),
        (13,"查看板端回讀",root_hero),
        (18,"切入像素編輯器",editor_start),
        (21,"選擇七階亮度",color7),
        (23,"在畫布畫入第一幀",lambda:pixels([(2,2),(3,2),(2,3),(3,3),(8,2),(9,2),(8,3),(9,3),(4,5),(5,6),(6,6),(7,6),(8,5)])),
        (27,"複製成第二幀",lambda:click("#copy-frame")),
        (29,"修改第二幀",lambda:pixels([(1,1),(10,1),(11,2)])),
        (31,"預覽多幀",lambda:click("#preview-animation")),
        (33,"編輯器截圖",editor_shot),
        (35,"儲存並同步板上 SQLite",lambda:click("#save-animation")),
        (38,"監看多幀實機回讀",lambda:navigate("monitor")),
        (47,"透過本地工具推送示範決策",submit_card),
        (48,"開啟收件匣",lambda:navigate("inbox")),
        (52,"待決卡截圖",decision_shot),
        (54,"核准本次示範卡",approve),
        (56,"Dot 查回決定",live_check),
        (60,"開啟專注計時",lambda:navigate("focus")),
        (62,"設定示範 8 秒",lambda:browser.value("#focus-duration",8)),
        (64,"開始計時",lambda:click("#focus-start")),
        (66,"讀取專注狀態",live_check),
        (74,"進入展示面板",lambda:navigate("lab")),
        (75,"一鍵完整展示",lambda:click("#demo-start")),
        (77,"觀察板端流程",lambda:navigate("monitor")),
        (89,"查看展示回報",lambda:navigate("lab")),
        (96,"啟動 N=40 量測",lambda:click("#benchmark-start")),
        (105,"查看量測統計",show_bench),
        (109,"紀錄實際工作結果",persist_ui),
    ]
    logs["card_title"]=cardtitle
    tick=time.perf_counter(); idx=0; frame_id=0
    while True:
        elapsed=time.perf_counter()-tick
        if elapsed>=113:break
        while idx<len(actions) and elapsed>=actions[idx][0]:
            _,name,func=actions[idx]; idx+=1
            try:
                func()
                logs["actions"].append([round(time.perf_counter()-tick,3),name,"ok"])
            except Exception as e:
                logs["actions"].append([round(time.perf_counter()-tick,3),name,"failed",str(e)])
                print(f"event {idx} failed: {e}",file=sys.stderr,flush=True)
        elapsed=time.perf_counter()-tick
        frame_id+=1; name="%05d.jpg"%frame_id
        (take/name).write_bytes(capture_bytes())
        logs["frames"].append([round(elapsed,3),name])
        if frame_id%40==0:save_json(logpath,logs)
        time.sleep(max(0,.17-(time.perf_counter()-tick-elapsed)))
    logs["elapsed"]=round(time.perf_counter()-tick,3)
    logs["offline"]=browser.guard.result()
    save_json(logpath,logs)
    print(json.dumps({"frames":len(logs["frames"]),"actions":logs["actions"],"offline_http":logs["offline"],"demo":logs.get("demo_text"),"bench":logs.get("benchmark_metrics")},ensure_ascii=True),flush=True)
finally:browser.close()

