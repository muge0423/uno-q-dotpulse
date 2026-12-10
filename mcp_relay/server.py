"""Minimal baseline Model Context Protocol JSON-RPC over UTF-8 newline-delimited stdio. No third-party packages."""
import json,sys
from dotpulse_cli import call,TOOLS
def obj(props,required=()):
    return {'type':'object','properties':props,'required':list(required),'additionalProperties':False}
text={'type':'string'}
schemas={
'set_avatar_state':obj({'state':{'type':'string','enum':['idle','thinking','progress','decision','focus','done','custom','offline']},'value':{'type':'integer','minimum':0,'maximum':100},'duration_s':{'type':'integer','minimum':1},'animation_id':text,'label':text,'message':text},['state']),
'update_progress':obj({'value':{'type':'integer','minimum':0,'maximum':100}},['value']),
'push_decision':obj({'title':text,'message':text,'label':text},['title','message']),
'get_desk_status':obj({})}
desc=['Set avatar and RGB state. Pass duration_s for focus; animation_id for custom.', 'Update progress and return the MCU sequence.', 'Create a persistent decision card and alert the physical desk.', 'Read actual MCU frame, focus, health and decisions before interrupting.']
VER=('2024-11-05','2025-03-26','2025-06-18','2025-11-25')
def dispatch(r):
    if not isinstance(r,dict) or r.get('jsonrpc')!='2.0': return {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid Request'}}
    if 'id' not in r: return None
    rid=r['id']; m=r.get('method'); p=r.get('params',{})
    def err(code,msg):return {'jsonrpc':'2.0','id':rid,'error':{'code':code,'message':msg}}
    if not isinstance(p,dict):return err(-32602,'Invalid params')
    if m=='initialize':
        ver=p.get('protocolVersion'); ret={'protocolVersion':ver if ver in VER else VER[-1],'capabilities':{'tools':{'listChanged':False}},'serverInfo':{'name':'dotpulse-local','version':'1.0.0'}}
    elif m=='ping': ret={}
    elif m=='tools/list': ret={'tools':[{'name':n,'description':d,'inputSchema':schemas[n]} for n,d in zip(TOOLS,desc)]}
    elif m=='tools/call':
        n=p.get('name'); a=p.get('arguments',{})
        if n not in TOOLS or not isinstance(a,dict): return err(-32602,'Invalid tool or arguments')
        try: out=call(n,a)
        except Exception as ex: out={'ok':False,'error':str(ex)[:300]}
        ret={'content':[{'type':'text','text':json.dumps(out,ensure_ascii=False,allow_nan=False,separators=(',',':'))}],'isError':not out.get('ok',False)}
    else: return err(-32601,'Method not found')
    return {'jsonrpc':'2.0','id':rid,'result':ret}
if __name__=='__main__':
    for raw in sys.stdin.buffer:
        try: reply=dispatch(json.loads(raw.decode('utf8')))
        except Exception: reply={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        if reply is not None:
            sys.stdout.buffer.write((json.dumps(reply,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf8'));sys.stdout.buffer.flush()
