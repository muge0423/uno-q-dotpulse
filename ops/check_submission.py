"""Check three real submission artifacts and report each result through DotPulse."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import hashlib
import json
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'mcp_relay'))
from dotpulse_cli import call

FILES = ('專題簡報.pdf', '報告講稿.md', 'DotPulse_source.zip')


def tool(tool_name, **args):
    reply = call(tool_name, args)
    if not reply.get('ok'):
        raise RuntimeError(reply.get('error') or reply.get('last_error') or 'UNO Q disconnected')
    return reply


def verify(path, expected):
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest != expected.get(path.name):
        raise ValueError('SHA-256 mismatch or missing checksum')
    if path.suffix == '.zip':
        with zipfile.ZipFile(path) as source:
            if source.testzip() or not {'DotPulse/pc/server.py','DotPulse/board/task_queue.py',
                    'DotPulse/firmware/dot_matrix_mcu/dot_matrix_mcu.ino'} <= set(source.namelist()):
                raise ValueError('Incomplete source archive')
    elif path.suffix == '.pdf':
        if not content.startswith(b'%PDF-') or b'%%EOF' not in content[-1024:]:
            raise ValueError('Missing PDF header or trailer')
    elif 'DotPulse' not in content.decode('utf-8'):
        raise ValueError('Unexpected speaker notes')
    return digest


def main():
    folder = ROOT / 'deliverables'
    expected = {}
    for line in (folder/'SHA256SUMS.txt').read_text('utf-8-sig').splitlines():
        checksum, filename = line.split(maxsplit=1)
        expected[filename] = checksum
    before = tool('get_tasks')
    if any(t['active'] for t in before['tasks']):
        raise RuntimeError('Other tasks are active. Check get_tasks before running this isolated check.')
    tasks = []
    try:
        for filename in FILES:
            tasks.append(tool('start_task',name='檢查 '+filename))
    except Exception:
        for task in tasks:
            try:
                tool('update_task',task_id=task['task_id'],state='idle')
            except Exception as exc:
                print(task['task_id'],exc,file=sys.stderr)
        raise
    checks = []
    with ThreadPoolExecutor(max_workers=3) as workers:
        pending = {workers.submit(verify,folder/f,expected):t for f,t in zip(FILES,tasks)}
        for future in as_completed(pending):
            task = pending[future]
            try:
                task['sha256'] = future.result()
                state = 'done'
            except Exception as exc:
                state = 'error'
                task['reason'] = str(exc)
            try:
                answer = tool('update_task',task_id=task['task_id'],state=state)
                checks.append({**answer,'sha256':task.get('sha256'),'reason':task.get('reason')})
            except Exception as exc:
                checks.append({'task_id':task['task_id'],'number':task['number'],'name':task['name'],
                               'state':'unconfirmed','reason':str(exc)})
    print(json.dumps({'checks':checks},ensure_ascii=False),flush=True)
    if any(t['state']!='done' for t in checks):
        return 1
    expected_order = [t['task_id'] for t in sorted(checks,key=lambda t:t['finish_order'])]
    seen = []
    frames = []
    deadline = time.monotonic()+20
    while time.monotonic()<deadline:
        result = tool('get_tasks')
        current = result['display_task_id']
        if result['frame_state']=='done' and current in expected_order and current not in seen:
            item = next(t for t in checks if t['task_id']==current)
            if result['frame_number']!=int(item['number']) or len(result['frame'])!=104:
                raise ValueError('Unexpected board readback')
            seen.append(current)
            frames.append({'number':item['number'],'seq':result['seq'],'frame':result['frame']})
        if not any(t['active'] for t in result['tasks'] if t['task_id'] in expected_order):
            break
        time.sleep(.25)
    success = (seen==expected_order and result['frame_state']=='idle' and not result['queue']
               and all(any(t['task_id']==key and t['state']=='done' and not t['active']
                           for t in result['tasks']) for key in expected_order))
    print(json.dumps({'queue_verified':success,'readbacks':frames,'final':result['frame_state']}))
    return 0 if success else 1


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print('Verification incomplete:',exc,file=sys.stderr)
        raise SystemExit(1)
