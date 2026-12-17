"""One command per confirmed action. This program has no mailbox or send capability."""
import argparse
from datetime import datetime
import json
import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mcp_relay'))
from dotpulse_cli import call


def run(args):
    status = call('get_tasks', {})
    if not status.get('ok') or not status.get('reply_confirmation'):
        raise RuntimeError(status.get('error') or status.get('last_error') or 'Reply tracking unavailable, check board version')
    if abs(status['board_time'] - time.time()) > 10:
        raise RuntimeError('Check PC and UNO Q clock before continuing')
    if args.action == 'check':
        return dict(ok=True, connected=status['connected'], state=status['frame_state'],
                    active=[t for t in status['tasks'] if t['active'] and 'target_count' in t])
    if args.action == 'open':
        body = dict(code=args.code, target_count=args.count, duration_seconds=args.seconds)
        if args.name is not None:
            body['name'] = args.name
        return call('start_survey', body)
    key = args.task_id
    row = next((t for t in status['tasks'] if t['task_id']==key and 'target_count' in t), None)
    if not row:
        raise ValueError('Reply task not found. Use full task_id from open.')
    if args.action == 'show':
        return dict(ok=True, **row, displayed=status['display_task_id']==key,
                    frame_state=status['frame_state'], connected=status['connected'])
    if args.action == 'reply':
        return call('record_reply', dict(task_id=key, slot=args.slot))
    if args.action in ('ack','process','extend','dismiss'):
        decision = dict(task_id=key,decision_id=args.decision_id,owner_confirmed=args.owner_confirmed)
        if args.action=='extend':
            return call('extend_survey', dict(**decision,duration_seconds=args.seconds))
        return call('confirm_reply',dict(**decision,action='cancel' if args.action=='dismiss' else args.action))
    if row['requires_confirmation']:
        raise ValueError('Wait for an explicit owner decision. Use ack, process, extend or dismiss.')
    state = {'done':'done','cancel':'idle','error':'error'}[args.action]
    return call('update_task',dict(task_id=key,state=state))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action',required=True)
    sub.add_parser('check')
    start = sub.add_parser('open')
    start.add_argument('code')
    start.add_argument('count', type=int)
    start.add_argument('seconds', type=int)
    start.add_argument('--name', help='Optional non-sensitive display name')
    for name in ('show','reply','extend','ack','process','dismiss','done','cancel','error'):
        action = sub.add_parser(name)
        action.add_argument('task_id')
        if name == 'reply':
            action.add_argument('slot',type=int)
        if name == 'extend':
            action.add_argument('seconds',type=int)
        if name in ('ack','process','extend','dismiss'):
            action.add_argument('decision_id',help='Current pending decision_id returned by show')
            action.add_argument('--owner-confirmed',action='store_true',required=True,
                                help='Only after the owner explicitly responds to this decision in chat')
    args = p.parse_args()
    try:
        result = run(args)
        if result.get('deadline'):
            result['deadline_local'] = datetime.fromtimestamp(result['deadline']).astimezone().isoformat(timespec='seconds')
    except (OSError, RuntimeError, ValueError) as e:
        result = dict(ok=False,error=str(e))
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result.get('ok') and result.get('connected',True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
