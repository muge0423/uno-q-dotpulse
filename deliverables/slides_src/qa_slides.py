# -*- coding: utf-8 -*-
import argparse, base64, io, json, os, re, subprocess, time, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw
from websocket import create_connection

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]; E=ROOT/'evidence'/'slides'; E.mkdir(parents=True,exist_ok=True)
parser=argparse.ArgumentParser();parser.add_argument('--draft',action='store_true');a=parser.parse_args()
src=E/'draft.html' if a.draft else ROOT/'deliverables'/'專題簡報.html'
imgdir=E/('draft_render' if a.draft else 'final_render');imgdir.mkdir(exist_ok=True)
profile=E/'browser_profile';profile.mkdir(exist_ok=True)
adir=profile/'DevToolsActivePort'
if adir.exists(): adir.unlink()
chrome=Path(os.environ['PROGRAMFILES'])/'Google'/'Chrome'/'Application'/'chrome.exe'
if not chrome.exists():chrome=Path(os.environ['PROGRAMFILES(X86)'])/'Microsoft'/'Edge'/'Application'/'msedge.exe'
cmd=[str(chrome),'--headless=new','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--disable-gpu','--disable-crash-reporter','--disable-extensions','--no-first-run','--disable-background-networking','--disable-component-update','--user-data-dir='+str(profile),'about:blank']
proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)
sock=None
try:
    for t in range(100):
        if adir.exists() and adir.stat().st_size>1:break
        time.sleep(.075)
    port=int(adir.read_text().splitlines()[0]); tabs=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list')); sock=create_connection(tabs[0]['webSocketDebuggerUrl'],timeout=12,suppress_origin=True)
    seq=0
    def c(method,params=None):
        global seq
        seq+=1; i=seq;sock.send(json.dumps({'id':i,'method':method,'params':params or {}}))
        while True:
            r=json.loads(sock.recv())
            if r.get('id')==i:
                if 'error'in r: raise RuntimeError(r)
                return r.get('result',{})
    def ev(expr):return c('Runtime.evaluate',{'expression':expr,'returnByValue':True,'awaitPromise':True})['result'].get('value')
    c('Page.enable');c('Emulation.setDeviceMetricsOverride',{'width':1440,'height':858,'deviceScaleFactor':1,'mobile':False})
    c('Page.navigate',{'url':src.as_uri()})
    for i in range(100):
        if ev('typeof window.showSlide')=='function':break
        time.sleep(.05)
    ev('Promise.all([document.fonts.ready,...[...document.images].map(i=>i.decode().catch(()=>null))]).then(()=>true)')
    num=ev('document.querySelectorAll(".slide").length')
    inspect=r"""(()=>{const s=document.querySelector('.slide.active'),sc=s.getBoundingClientRect(),r=e=>{let t=e.getBoundingClientRect();return [t.x,t.y,t.right,t.bottom]},errors=[];
    const doc=document.createTreeWalker(s,NodeFilter.SHOW_TEXT),leaves=[];
    while(doc.nextNode()){const n=doc.currentNode;if(!n.textContent.trim()||n.parentElement.closest('svg'))continue;const rr=document.createRange();rr.selectNodeContents(n);for(const a of rr.getClientRects()){if(a.width<2||a.height<2)continue;if(a.left<sc.left-.5||a.top<sc.top-.5||a.right>sc.right+.5||a.bottom>sc.bottom+.5)errors.push('outside: '+n.textContent.trim().slice(0,28));leaves.push([n.parentElement,n.textContent.slice(0,24),a]);}}
    for(let i=0;i<leaves.length;i++) for(let j=i+1;j<leaves.length;j++){const [p,t,r]=leaves[i],[q,u,v]=leaves[j];if(p===q||p.contains(q)||q.contains(p))continue;let x=Math.min(r.right,v.right)-Math.max(r.left,v.left),y=Math.min(r.bottom,v.bottom)-Math.max(r.top,v.top);if(x>2&&y>4)errors.push('overlap: '+t+' / '+u);}
    const f=s.querySelector('footer').getBoundingClientRect();for(const el of s.querySelectorAll('.body img,.body svg,.body table,.body .note,.body .item,.body .step,.body .codepanel'))if(el.getBoundingClientRect().bottom>f.top-3)errors.push('footer collision '+el.className);
    for(const i of s.querySelectorAll('img'))if(!i.complete||!i.naturalWidth)errors.push('image not loaded');
    for(const i of s.querySelectorAll('.head,.item,.step,.tbl td,.compare td,.shotgrid aside,.coverdesc'))if(i.scrollWidth>i.clientWidth+1)errors.push('horizontal overflow: '+i.className);
    return {heading:s.getAttribute('aria-label'),bounds:[sc.width,sc.height],images:[...s.querySelectorAll('img')].map(i=>[i.naturalWidth,i.naturalHeight]),errors:[...new Set(errors)]}})()"""
    results=[]
    for i in range(num):
        ev(f'window.showSlide({i})'); row=ev(inspect)
        im=base64.b64decode(c('Page.captureScreenshot',{'format':'png','clip':{'x':0,'y':0,'width':1440,'height':810,'scale':1}})['data'])
        (imgdir/f'{i+1:02}.png').write_bytes(im);results.append(row)
    # Verify actual print media layout and render a QA-only PDF.
    pd=c('Page.printToPDF',{'printBackground':True,'preferCSSPageSize':True})
    pdf=base64.b64decode(pd['data']);(imgdir/'print-test.pdf').write_bytes(pdf);pages=len(re.findall(rb'/Type\s*/Page\b',pdf))
    srows=[]
    for k in range(0,num,4):
        contact=Image.new('RGB',(1440,810),(255,255,255))
        for slot in range(min(4,num-k)):
            im=Image.open(imgdir/f'{k+slot+1:02}.png').convert('RGB');im.thumbnail((720,405),Image.Resampling.LANCZOS);contact.paste(im,((slot%2)*720,(slot//2)*405))
        contact.save(imgdir/f'contact-{k//4+1}.jpg',quality=91)
    report={'viewport':'1440x810','rendered':num,'print_pages':pages,'slides':results,'self_contained':ev('[...document.scripts,...document.images,...document.querySelectorAll("link")].every(x=>!x.src||x.src.startsWith("data:"))')}
    (imgdir/'layout.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True))
finally:
    if sock:sock.close()
    proc.terminate();proc.wait(timeout=10)
