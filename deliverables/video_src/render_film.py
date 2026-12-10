"""Edit the actual captured browser frames, timestamp them, burn Traditional Chinese captions."""
import bisect, datetime, json, pathlib, subprocess
from PIL import Image,ImageDraw,ImageFont
from cdp_capture import ROOT,MEDIA,WORK
DEL=ROOT/"deliverables"
log=json.loads((MEDIA/"real-capture.json").read_text(encoding="utf-8"))
jobs=log.get("jobs",[])
bench=next((x.get("result",{}) for x in jobs if (x.get("result") or {}).get("n")==40),{})
demo=next((x.get("result",{}) for x in jobs if (x.get("result") or {}).get("completed")), {})
def ff(x):return str(round(x,1)) if isinstance(x,(float,int)) else "—"
stats=(f"錄影這輪 {bench['successes']}/{bench['n']} 成功：中位數 {ff(bench.get('p50_ms'))} ms，p95 為 {ff(bench.get('p95_ms'))} ms。" if bench else "畫面列出本次成功數、中位數、p95，以及板內 Bridge 耗時。")
# start,end,chapter,burned/SRT narration,optional direction in script
scenes=[
(0,6,"01  桌面的第二個畫面","工作交給 Dot 後，還要切回聊天室，才知道該不該打斷手上的事。","控制台啟動；全片為這次 USB 實機連線的瀏覽器畫面。"),
(6,11,"01  桌面的第二個畫面","DotPulse 把狀態送到桌上的 UNO Q。畫面顯示的是板端回讀。","指向右側 MCU 回執序號與連線健康。"),
(11,18,"02  一道指令的路線","進度改為 68%。Windows 透過 USB 發送，STM32 回報新畫面。","按送出後切回監視器；不是實拍燈面。"),
(18,23,"03  畫自己的表情","這塊矩陣有 8 列、13 欄。每格可設 0 到 7，共八階亮度。","從左側開啟像素編輯器。"),
(23,30,"03  畫自己的表情","先在第一幀畫幾筆，複製成第二幀，再改變表情。","實際在 canvas 上畫圖，點複製。"),
(30,37,"03  畫自己的表情","兩幀每 250 毫秒輪替。預覽後按儲存，動畫就寫進板端 SQLite。","選擇第二幀、預覽並按儲存同步。"),
(37,41,"03  畫自己的表情","回到監視器，畫面會隨 MCU 的幀資料更新。","監視器同時呈現 RGB 回讀與狀態。"),
(41,47,"04  實機特寫預留","此處預留 UNO Q 燈面特寫；目前看到的是幀資料，不是燈板實拍。","建議插入實機 UNO Q 燈板特寫鏡頭：00:41–00:47，近拍矩陣自訂動畫與板載 RGB；無素材就保留現有回讀畫面，不用模擬畫面替代。"),
(47,54,"05  決策來回","示範工具推來一張決策卡。桌上分身提醒，完整問題留在收件匣。","本次透過同一台 Windows 的本地工具介面建立教學用卡片。"),
(54,60,"05  決策來回","按核准後，回覆留在板上。Dot 再查狀態，就能讀到決定。","只操作本次示範新增的卡片；查回狀態保存於 evidence/media。"),
(60,67,"06  專注時不打擾","把倒數設為八秒，縮短示範。倒數期間，Dot 可查到暫緩打擾旗標。","點開始專注；正式使用可改用 25 分鐘。"),
(67,74,"06  專注時不打擾","剩餘時間由板端回報；倒數結束，分身自動切到完成。","倒數在板端進行，不依賴頁面計時。"),
(74,81,"07  不用外網的完整演練","按一次 Demo，控制台依序送出待機、思考與任務進度。","瀏覽器已阻擋所有非 localhost 請求。"),
(81,89,"07  不用外網的完整演練","後半段接著進入決策、專注與完成。只有 USB，這條路也能走完。","即時查看實際 MCU 回讀；不使用外部服務或網站。"),
(89,96,"07  不用外網的完整演練","回到展示面板查看完成回報。這次驗證的是命令有抵達板子。","Demo job 的分步紀錄來自實際後端。"),
(96,104,"08  看回執，不猜延遲","連續發送 40 次進度更新，記下成功率、回執時間與板內耗時。","按 N=40 測試；畫面使用本次重跑數據。"),
(104,110,"08  看回執，不猜延遲",stats,"看本機 p50、p95。p95 表示 95% 樣本不超過的延遲。"),
(110,113,"08  看回執，不猜延遲","這是應用回執時間，不是 LED 實際發光時間。","以結果頁收尾；可從控制台匯出 JSON。")]
def stamp(sec,fmt):
    return ("00:%02d:%02d,000"%(sec//60,sec%60)) if fmt=="srt" else ("%02d:%02d"%(sec//60,sec%60))
(DEL/"專題示範字幕.srt").write_text("\n\n".join(f"{i+1}\n{stamp(a,'srt')} --> {stamp(b,'srt')}\n{line}" for i,(a,b,c,line,d) in enumerate(scenes))+"\n",encoding="utf-8-sig")
scr=["# DotPulse｜介紹影片分鏡與旁白稿","","成片 1 分 53 秒；繁中硬字幕，另附 SRT。本片無音軌，不啟用鏡頭或麥克風。旁白供現場講解或日後後製。","**可替換實拍段：00:41–00:47｜建議插入實機 UNO Q 燈板特寫鏡頭。** 這版保留即時電子回讀並加上明確標示，未將它當作實拍。","","| 時間 | 章節／操作 | 旁白 | 拍攝與剪輯說明 |","|---|---|---|---|"]
for a,b,c,line,d in scenes:scr.append(f"| {stamp(a,'short')}–{stamp(b,'short')} | {c} | {line} | {d} |")
scr+=["","## 拍攝紀錄","Windows 上的獨立 Chrome 瀏覽器讀取 127.0.0.1:8770；透過 CDP 取得真實頁面 frame，依實際時間戳取樣成片。封面欄與字幕是剪輯層，無替換監視器資料。真實操作、HTTP 稽核、測速 job 及畫面時戳見 evidence/media/real-capture.json。"]
(DEL/"介紹影片腳本.md").write_text("\n".join(scr)+"\n",encoding="utf-8")
WW,HH=1440,810; FPS=12
def font(fname,n):return ImageFont.truetype("C:/Windows/Fonts/"+fname,n)
zh=font("msjhbd.ttc",25); small=font("msjh.ttc",16); smallb=font("msjhbd.ttc",16); mono=font("consola.ttf",17)
def overlay(i):
    a,b,chapter,txt,d=scenes[i]
    im=Image.new("RGB",(WW,HH),"#102c2f")
    q=ImageDraw.Draw(im)
    q.rounded_rectangle((16,7,125,35),radius=7,fill="#abeb98")
    q.text((70,20),"DotPulse",font=smallb,anchor="mm",fill="#143436")
    q.text((148,20),"UNO Q    /    實機控制台操作錄影",font=small,anchor="lm",fill="#effbe2")
    q.text((WW-20,20),"127.0.0.1:8770  /  USB",font=mono,anchor="rm",fill="#c1d9cc")
    q.rounded_rectangle((16,742,276,789),radius=8,fill="#214a4a")
    q.text((28,765),chapter,font=smallb,anchor="lm",fill="#c0ef9c")
    txtfont=zh
    if q.textlength(txt,font=txtfont)>1120:
        txtfont=font("msjhbd.ttc",22)
    if q.textlength(txt,font=txtfont)>1120:raise RuntimeError("subtitle too wide: "+txt)
    q.text((297,765),txt,font=txtfont,anchor="lm",fill="#ffffff")
    return im
overlays=[overlay(i) for i in range(len(scenes))]
starts=[s[0] for s in scenes]
times=[f[0] for f in log["frames"]]; fnames=[f[1] for f in log["frames"]]
take=WORK/log["take"]; path=DEL/"專題示範影片.mp4"
cmd=["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{WW}x{HH}","-r",str(FPS),"-i","pipe:0","-an","-c:v","libx264","-threads","3","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-movflags","+faststart",str(path)]
proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,cwd=WORK)
last_file=None; last_header=None; frame=None
for n in range(113*FPS):
    t=n/FPS; i=min(len(scenes)-1,bisect.bisect_right(starts,t)-1)
    j=max(0,bisect.bisect_right(times,t)-1)
    if last_file!=j or last_header!=i:
        src=Image.open(take/fnames[j]).convert("RGB")
        if src.size!=(1408,688):src=src.resize((1408,688),Image.Resampling.LANCZOS)
        im=overlays[i].copy();im.paste(src,(16,43))
        if i==7:
            q=ImageDraw.Draw(im);q.rounded_rectangle((39,66,511,116),radius=10,fill="#13383a",outline="#b8f68f",width=2)
            q.text((54,89),"實拍插入點  /  畫面目前為 MCU 電子回讀",font=smallb,anchor="lm",fill="#ecffe5")
        frame=im.tobytes();last_file=j;last_header=i
    proc.stdin.write(frame)
proc.stdin.close()
if proc.wait()!=0:raise RuntimeError("FFmpeg encode failed")
print(str(path),path.stat().st_size)

