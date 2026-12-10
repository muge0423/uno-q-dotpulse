# -*- coding: utf-8 -*-
"""Assemble the offline slide deck from local project evidence. Run with Python 3."""
import base64, html, json, math, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
E=ROOT/'evidence'
DRAFT='--draft' in sys.argv
def e(x): return html.escape(str(x))
raw=[json.loads(s) for s in (E/'mcu-hardware.jsonl').read_text(encoding='utf-8-sig').splitlines() if s.strip()]
frames={s[1]:s[3] for s in raw if s[0]=='state'}
orient=json.loads((E/'orientation.json').read_text(encoding='utf-8-sig'))['orientation_frame']
sd=HERE/'slide-values.json'
vals=json.loads(sd.read_text(encoding='utf-8-sig')) if sd.exists() else {}
def v(k,default='待測'):
    if not DRAFT and k not in vals: raise KeyError(k)
    return vals.get(k,default)
def grid(f):
    space=18
    palette=['#2b494a','#52776e','#699586','#85b1a0','#9ac6b0','#b2d7bb','#c7e6c6','#e9f3cf']
    dots=''.join(f'<circle cx="{(i%13)*space+12}" cy="{(i//13)*space+12}" r="6.3" fill="{palette[int(x)]}"/>' for i,x in enumerate(f))
    return f'<svg viewBox="0 0 240 150" role="img" aria-label="八行十三列的板端灰階幀回讀">{dots}</svg>'
def shot(name,alt):
    f=E/'media'/name
    if f.exists(): return '<div class="shot"><img alt="'+e(alt)+'" src="data:image/png;base64,'+base64.b64encode(f.read_bytes()).decode()+'"></div>'
    if not DRAFT: raise FileNotFoundError(f)
    return '<div class="shot shotstub">實機擷取待嵌入</div>'
def item(title,body):return '<div class="item"><h3>'+title+'</h3><p>'+body+'</p></div>'
def step(index,title,body):return '<div class="step"><b>'+index+'</b><div><h3>'+title+'</h3><p>'+body+'</p></div></div>'
def note(s):return '<div class="note">'+s+'</div>'
def row(a,b,c):return '<tr><td>'+a+'</td><td>'+b+'</td><td>'+c+'</td></tr>'
slides=[]
def slide(head,sub,body,seg,src,extra=''):
    n=len(slides)+1
    top=f'<div class="top"><span class="word">DOTPULSE</span><span class="kicker">{seg}</span></div>'
    foot=f'<footer class="foot"><span>{src}</span><span>{n:02d} / 12</span></footer>'
    if n==1: s='<section class="slide active cover" aria-label="封面">'+top+body+foot+'</section>'
    else: s=f'<section class="slide {extra}" aria-label="{e(head)}">'+top+f'<header class="head"><h2>{head}</h2><p class="sub">{sub}</p></header><div class="body">'+body+'</div>'+foot+'</section>'
    slides.append(s)
slide('','','<div class="coverlayout"><div><p class="super">Arduino UNO Q 期末專題</p><h1>DotPulse</h1><h2>ChatGPT Dot 的實體桌面分身</h2><p class="coverdesc">工作進度留在桌邊，<br>需要你決定時，再看螢幕。</p></div><figure class="hero-frame">'+grid(frames['idle'])+'<figcaption>待機表情：依 STM32 實際回傳的 104 個像素繪製，非燈板實拍。</figcaption></figure></div>','2026.12','嵌入式系統期末展示　／　Arduino UNO Q × Windows')
slide('什麼時候，才值得切回聊天視窗？','把「正在工作」跟「正在等我」分開，桌上的燈面就能回答這個問題。','<div class="two"><div>'+step('01','掃一眼桌面','思考動畫在動，表示工作仍在進行；進度條告訴你已經走了多遠。')+step('02','只處理需要決定的事','看到驚嘆號，再打開本機收件匣讀完整內容，選核准、駁回或延後。')+step('03','回到自己的工作','專注期間，Dot 查得到剩餘時間及暫緩打擾旗標；倒數結束，燈面轉成勾號。')+'</div><div><div class="orient">'+grid(frames['decision'])+'<div><h3>需要你決定</h3><p>驚嘆號留在左側，短標籤在右側捲動。</p></div></div><div style="height:19px"></div><div class="orient">'+grid(frames['done'])+'<div><h3>已經完成</h3><p>工作或倒數結束，勾號配上綠色常亮。</p></div></div></div></div>','01　使用情境','圖形來源：實機 MCU 畫格回讀，未使用攝影機。')
slide('一條 USB 線怎麼把表情送到燈板？','Windows 負責互動。UNO Q 上的 Linux 保存意圖，STM32 決定每一幀怎麼畫。','<div class="flow"><div><strong>Dot／控制台</strong><small>Windows</small></div><em>→</em><div><strong>本機 HTTP</strong><small>127.0.0.1:8770</small></div><em>→</em><div><strong>USB 轉送</strong><small>ADB</small></div><em>→</em><div><strong>Linux MPU</strong><small>daemon / SQLite</small></div><em>→</em><div><strong>STM32 MCU</strong><small>Bridge RPC</small></div></div><div class="roles"><article><h3>Linux MPU：狀態與記憶</h3><p>保存決策卡、自訂多幀和事件；更新 RGB，並透過板上既有的 Arduino Router 呼叫韌體。</p>'+note('Windows 不直接控制燈腳，也不需要公開伺服器。')+'</article><article><h3>STM32：畫面與保護</h3><p>接收 104 個灰階像素或內建狀態，提交矩陣幀後回傳序號。心跳逾時，自行顯示低亮待機表情。</p>'+note('用同一序號比對命令與板端回執，避免把「已送出」誤當「已套用」。')+'</article></div>','02　系統架構','實際協定：docs/protocol.md　／　目前不使用公網端點或雲端中繼。')
names=[('idle','待機','藍燈短閃'),('thinking','思考','紫燈閃爍'),('progress','進度','青燈常亮'),('decision','決策','黃燈快閃'),('focus','專注','藍燈常亮'),('done','完成','綠燈常亮'),('custom','自訂','白燈間歇'),('offline','離線','紅燈短閃')]
states=''.join('<article class="state">'+grid(frames[k])+'<div><strong>'+n+'</strong><small>'+k+'</small><p>'+c+'</p></div></article>' for k,n,c in names)
slide('八種狀態，用圖形和節奏區分','矩陣負責表情；RGB 負責提醒。即使兩個狀態都用藍燈，也能靠閃爍或常亮辨認。','<div class="stategrid">'+states+'</div><div class="legendnote">'+note('<b>矩陣：</b>8 列 × 13 欄，每點 0–7。左上亮 L 等四角特徵經板前目視確認，相符，不需翻轉。')+note('<b>RGB：</b>實測每色 max_brightness 都是 1。軟體切換配色與節奏，不假設每色可以連續調光。')+'</div>','03　燈面與狀態','圖形取自 MCU 畫格回讀；RGB 節奏由 Linux 控制，服務暫停時只有 MCU 的離線保護會獨立運作。')
def capturepage(head,sub,filename,caption,side,seg):
    slide(head,sub,'<div class="shotgrid"><figure>'+shot(filename,caption)+'<figcaption>'+caption+'</figcaption></figure><aside class="sidebar">'+side+'</aside></div>',seg,{'dashboard.png':'Windows 本機擷取　／　監視器矩陣預覽取自實際 MCU 幀緩衝。','editor.png':'Windows 本機擷取　／　編輯格是使用者繪製的畫格，不是燈板照片。','decisions.png':'Windows 本機擷取　／　驗收卡片為測試資料，儲存與回讀經實機。'}[filename])
capturepage('不用猜：直接看板子回了什麼','監視器把目前的矩陣、RGB 和連線健康放在一起，事件紀錄則保留狀態變化。','dashboard.png','實際控制台：Windows 透過 USB 讀取 UNO Q。',item('矩陣回讀','預覽顯示 MCU 剛提交的 104 個像素，能辨認動畫與自訂畫格。')+item('狀態序號','板端回執可和最近命令比對；失去連線時，不把舊幀寫成已更新。')+item('離線展示','已啟動的本機控制台不依賴公網，USB 與板端服務仍須正常。'),'04　控制台')
capturepage('畫兩幀，就能讓桌面表情動起來','表情不用重新編譯韌體。編輯器以 0 到 7 的灰階，直接對應燈板的每一點。','editor.png','實際編輯器：選灰階、逐幀繪製，設定每幀間隔。',item('先畫輪廓','在 8×13 格上點亮像素；用暗階修飾邊緣，保留小尺寸辨識度。')+item('再調時間','新增、刪除或切換畫格；這個範例用兩幀、250 ms 間隔預覽節奏。')+item('存回 UNO Q','表情庫寫入板上 SQLite；重啟服務後仍可選取同一組畫格。'),'05　像素編輯器')
capturepage('從桌上的驚嘆號，到一筆查得到的決定','Dot 推送卡片時，板子同步切到提醒狀態。完整文字留在收件匣，不擠進 13 欄燈面。','decisions.png','實際決策收件匣：處置結果保存在板上。',item('送出','push_decision 寫入標題與內容，取回卡片 ID 和 MCU 序號。')+item('回應','核准、駁回或延後都會更新卡片狀態；可依情境再處理。')+item('查回','實測讀回核准 #501、駁回 #503、延後 #505，卡片和畫格序號相符。'),'06　雙向決策')
def tools_table():
    ts=v('tools',[])
    body=''.join('<tr><td class="tool-name">'+e(rr['name'])+'</td><td>'+e(rr['action'])+'</td><td class="num">'+e(rr['seq'])+'</td><td class="num">'+e(rr['ms'])+'</td><td class="num">'+e(rr['dot'])+'</td></tr>' for rr in ts)
    if not ts: body='<tr><td colspan="5">實測資料待匯入</td></tr>'
    return '<table class="tbl"><thead><tr><th>Dot 實際呼叫</th><th>板端結果</th><th class="num">MCU 序號</th><th class="num">Windows（ms）</th><th class="num">Dot（ms）</th></tr></thead><tbody>'+body+'</tbody></table>'
slide('四個工具都有板端回執','本次由這個 Dot 透過已連線的 Windows 發出命令；下表保留本次測試的實際序號。',tools_table()+'<div class="tablefoot">'+note(e(v('tools_note','延遲量測邊界待最終證據確認。')))+'</div>','07　Dot 實機串接','查詢工具回讀目前序號，不會為查詢另造一筆畫面更新。')
def bars():
    w,wp,b,bp=[v(k,None) for k in ('win50','win95','bridge50','bridge95')]
    if any(x is None for x in (w,wp,b,bp)): return '<p class="lead">等待本輪量測紀錄</p>'
    maxv=max(w,wp,b,bp); anchor=max(20,int(math.ceil(maxv/10)*10))
    items='<div class="axis"><span>0 ms</span><span>'+str(anchor)+' ms</span></div>'
    for label,p50,p95 in [('Windows 本機至板端回執',w,wp),('板內 Bridge（包含於上列）',b,bp)]:
        items+='<p class="barlabel">'+label+'</p>'
        for tag,val in [('p50',p50),('p95',p95)]:
            items+=f'<div class="barrow"><span>{tag}</span><div class="track"><div class="bar {"alt" if tag=="p95" else ""}" style="width:{val/anchor*100:.2f}%"></div></div><strong>{val:.1f} ms</strong></div>'
    return items
slide('一次進度更新，要多久才收到確認？','Windows 本機壓測固定從 8770 控制台路徑出發。以相同單位並列整段往返和板內通訊。','<div class="measure"><div class="chart"><h3>應用回執延遲（毫秒）</h3>'+bars()+'</div><aside class="metric-side"><h3>成功請求／總次數</h3><p class="bigval">'+e(v('bench_count','—'))+'</p>'+item('失敗率 0%｜怎麼讀 p95？','約 95% 的成功請求，在圖中 p95 的時間內取得回執。')+note('這是軟體回執，不代表人眼看到 LED 亮起所需的時間。')+'</aside></div>','08　延遲量測','樣本來自同一輪基準測試；板內耗時已包含在整體路徑，不可相加。')
slide('中斷時燈面變暗，恢復後接回原狀態','這裡分開看兩種證據：停止心跳的保護，以及多種表情連續運作時的連線與記憶體。','<div class="recover"><div><h3 class="lead">斷線與恢復</h3><div class="timing"><div class="captioned"><strong>'+e(v('wd','3.08 s'))+'</strong><span>心跳停止至低亮離線¹</span></div><div class="captioned"><strong>'+e(v('rc','0.50 s'))+'</strong><span>服務恢復至狀態回執</span></div></div>'+note(e(v('recovery_detail','M1／2 實測於專案容器暫停／恢復，Arduino Router 全程未重啟。')))+'</div><div><h3 class="lead">連續運作</h3>'+item(e(v('duration','實測時間待匯入')),e(v('soak','連線與多狀態實測中。')))+item('記憶體觀察',e(v('memory','待樣本記錄。')))+note(e(v('offline','離線 Demo 驗收待確認。')))+'</div></div>','09　穩定性驗收','¹ 心跳逾時為 M1/2 韌體實測；本輪 M3/4 再驗證離線亮度與復原。短時間樣本不代表長期絕無洩漏。')
slide('同一塊 UNO Q，兩種不同的工作','前一個專題把高像素量的上色交給 GPU；這次優先處理的是時間、狀態與確認。','<table class="compare"><thead><tr><th>比較面向</th><th>線稿上色工作台</th><th>DotPulse</th></tr></thead><tbody>'+row('輸入','區域編號、色票與線稿像素','狀態、決策、時間與灰階動畫')+row('板上主角','Linux 與 Adreno 702：用 EGL／OpenGL ES 按像素查色','Linux MPU 管理狀態，STM32 刷新 LED 矩陣')+row('成果','帶筆觸深淺與透明度的 PNG','實體表情、RGB、決策紀錄與回執')+row('驗證重點','輸出像素及 PNG 合成是否正確','板端畫格、序號、延遲及中斷復原')+'</tbody></table><div class="tablefoot">'+note('兩個專題都讓 Windows 負責操作；不同的是，這次使用者看到的結果主要在板子上。')+'</div>','10　技術對照','前作技術說明取自其專題簡報〈UNO Q 收到什麼、回傳什麼〉，僅唯讀參考。')
slide('帶上台之前：啟動方式與已知限制','展示用 Windows 與 UNO Q 即可。遠端 Dot 需要這台 Windows 可連線，本機 Demo 則可不開外網。','<div class="two"><div>'+item('播放 Demo','用專案啟動檔開啟控制台，依序展示待機、思考、進度、決策、專注與完成。')+'<div class="codepanel"><code>start_unoq_dot.cmd</code><code>http://127.0.0.1:8770</code></div>'+note('目前只走 USB 與本機回環位址。下一步可延長壓測時間，並以燈板實拍補充展示。')+'</div><div>'+item('燒錄教訓','舊腳本曾寫到開機動畫區尾端，原始內容未復原。之後只用核對分割區的專案腳本，寫入 0x08100000。')+item('能證明什麼？','已有人目視確認方向；同步與延遲則取自板端回讀。未量測光學亮度，控制台畫面也不是燈板實拍。')+note('不變更系統服務，不以公開端點代替本機橋接。')+'</div></div>','11　展示與界線','專案交付：程式碼、操作簡報、示範影片、繁中字幕與可重現的原始證據。')
js="""const pages=[...document.querySelectorAll('.slide')], total=pages.length;let n=0;function select(i){n=Math.max(0,Math.min(total-1,i));pages.forEach((p,k)=>p.classList.toggle('active',k===n));document.getElementById('pg').textContent=(n+1)+' / '+total;history.replaceState(null,'','#'+(n+1));}function size(){let v=document.querySelector('.viewport');document.documentElement.style.setProperty('--s',Math.min(v.clientWidth/1440,v.clientHeight/810));}window.addEventListener('resize',size);document.querySelector('#prev').onclick=()=>select(n-1);document.querySelector('#next').onclick=()=>select(n+1);document.querySelector('#print').onclick=()=>print();document.addEventListener('keydown',ev=>{if(['ArrowRight','PageDown',' '].includes(ev.key)) {ev.preventDefault();select(n+1);}if(['ArrowLeft','PageUp'].includes(ev.key)){ev.preventDefault();select(n-1);}if(ev.key==='Home')select(0);if(ev.key==='End')select(total-1)});size();select((Number(location.hash.slice(1))||1)-1);window.showSlide=select;"""
out='''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DotPulse｜ChatGPT Dot 的實體桌面分身</title><style>'''+(HERE/'style.css').read_text(encoding='utf-8')+'''</style></head><body><main class="viewport"><div class="canvas">'''+''.join(slides)+'''</div></main><nav aria-label="投影片控制"><button id="prev" type="button">上一頁</button><span id="pg"></span><button id="next" type="button">下一頁</button><button id="print" type="button">列印 PDF</button><span class="help">← → 翻頁　 Home / End 首末頁</span></nav><script>'''+js+'''</script></body></html>'''
dest=(E/'slides'/'draft.html') if DRAFT else (ROOT/'deliverables'/'專題簡報.html')
dest.parent.mkdir(parents=True,exist_ok=True); dest.write_text(out,encoding='utf-8');print(f'Wrote {len(slides)} slides; {dest.stat().st_size} bytes')