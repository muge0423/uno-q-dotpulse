"""DotPulse CLI: POST one tool to the authorized Windows loopback gateway."""
import argparse,http.client,json,sys,time
from pathlib import Path
TOOLS=('start_task','update_task','get_tasks','start_survey','record_reply','extend_survey','confirm_reply')
def call(name,body,port=8770):
    if name not in TOOLS or not isinstance(body,dict): raise ValueError('invalid tool or JSON object')
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=15); started=time.perf_counter()
    try:
        payload=json.dumps(body,ensure_ascii=False,allow_nan=False).encode('utf8')
        c.request('POST','/api/tool/'+name,body=payload,headers={'Content-Type':'application/json'})
        r=c.getresponse(); out=json.loads(r.read()); out['http_status']=r.status
        out['windows_tool_ms']=round((time.perf_counter()-started)*1000,3)
        return out
    finally: c.close()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('tool',choices=TOOLS);p.add_argument('json_args',nargs='?')
    p.add_argument('--args-file',type=Path); p.add_argument('--stdin',action='store_true');p.add_argument('--port',type=int,default=8770);args=p.parse_args()
    if sum((args.json_args is not None,args.args_file is not None,args.stdin))>1: p.error('choose one argument source')
    try:
        raw=(args.args_file.read_text(encoding='utf-8-sig') if args.args_file else sys.stdin.buffer.read().decode('utf-8-sig') if args.stdin else args.json_args or '{}')
        out=call(args.tool,json.loads(raw),args.port)
    except (OSError,ValueError,http.client.HTTPException) as e: out={'ok':False,'error':str(e)}
    # ASCII escapes keep JSON valid for legacy CP950/Windows PowerShell pipelines.
    print(json.dumps(out,ensure_ascii=True,allow_nan=False,separators=(',',':')))
    return 0 if out.get('ok') else 1
if __name__=='__main__': raise SystemExit(main())
