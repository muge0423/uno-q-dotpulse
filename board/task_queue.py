"""Persistent task store and display scheduler. The daemon owns the lock."""
import json
import re
import sqlite3
import time
import uuid

SLICE = 3.0
PRIORITY = ('error', 'decision', 'done', 'thinking')


class Conflict(Exception):
    pass


class TaskQueue:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA foreign_keys=ON;
          CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT UNIQUE NOT NULL, number INTEGER NOT NULL UNIQUE,
            name TEXT NOT NULL, state TEXT NOT NULL, active INTEGER NOT NULL,
            numbered INTEGER NOT NULL, finish_order INTEGER, updated REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS counters(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
          INSERT OR IGNORE INTO counters VALUES('finished',0);
          CREATE TABLE IF NOT EXISTS surveys(
            task_id TEXT PRIMARY KEY REFERENCES tasks(task_id) ON DELETE CASCADE,
            target_count INTEGER NOT NULL, deadline REAL NOT NULL,
            slots TEXT NOT NULL DEFAULT '[]', reason TEXT);
        """)
        self.migrate_replies()
        self.current = None
        self.until = None
        self.last = {}
        self.refresh()
        self.expire_surveys()

    def migrate_replies(self):
        # Old builds stored the code at the end of an automatically generated name.
        # Never rewrite ordinary tasks or infer consent for historical completions.
        columns = {r['name'] for r in self.db.execute('PRAGMA table_info(surveys)')}
        if 'code' in columns:
            return
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for column in ('code TEXT','decision_id TEXT','confirmed_at REAL','decision_action TEXT'):
                self.db.execute('ALTER TABLE surveys ADD COLUMN '+column)
            old = self.db.execute('SELECT * FROM tasks JOIN surveys USING(task_id)').fetchall()
            for row in old:
                code = row['name'].rsplit(' ',1)[-1]
                if not re.fullmatch('[A-Z][A-Z0-9-]{1,15}',code):
                    raise ValueError('Unexpected legacy reply tracking code')
                key = row['task_id']
                pending = row['active'] and row['reason'] and row['state']!='done'
                self.db.execute('UPDATE surveys SET code=?,decision_id=? WHERE task_id=?',
                                (code,uuid.uuid4().hex if pending else None,key))
                self.db.execute('UPDATE tasks SET name=?,state=? WHERE task_id=?',
                                ('回覆追蹤 '+code,'decision' if pending else row['state'],key))

    def refresh(self):
        self.rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM tasks LEFT JOIN surveys USING(task_id) ORDER BY id")]
        self.active = [r for r in self.rows if r['active']]
        self.next_deadline = min((r['deadline'] for r in self.active
            if r['deadline'] and not r['reason'] and r['state']=='thinking'), default=float('inf'))

    def public(self, row):
        out = {**{k:row[k] for k in ('task_id','name','state','updated','finish_order')},
                'number':f"{row['number']:02}", 'active':bool(row['active'])}
        if row['target_count']:
            seen = set(json.loads(row['slots']))
            out.update(code=row['code'],received=len(seen), target_count=row['target_count'],
                       decision_id=row['decision_id'] if row['state']=='decision' else None,
                       requires_confirmation=row['state']=='decision',
                       confirmed_at=row['confirmed_at'],decision_action=row['decision_action'],
                       deadline=row['deadline'], reason=row['reason'],
                       missing=[i for i in range(1,row['target_count']+1) if i not in seen])
        return out

    def expire_surveys(self, now=None):
        now = time.time() if now is None else now
        if now < self.next_deadline:
            return False
        with self.db:
            for r in self.active:
                if r['deadline'] and not r['reason'] and r['state']=='thinking' and now>=r['deadline']:
                    self.db.execute("UPDATE surveys SET reason='deadline',decision_id=? WHERE task_id=?",
                                    (uuid.uuid4().hex,r['task_id']))
                    self.db.execute("UPDATE tasks SET state='decision',updated=? WHERE id=?",(now,r['id']))
        self.refresh()
        return True

    @staticmethod
    def duration(seconds):
        if type(seconds) is not int or not 1 <= seconds <= 2592000:
            raise ValueError('duration_seconds must be 1..2592000')
        return seconds

    def start_survey(self, body):
        if set(body)-{'name'} != {'code','target_count','duration_seconds'}:
            raise ValueError('expected code, target_count and duration_seconds')
        code, target = body['code'], body['target_count']
        if not isinstance(code,str) or not re.fullmatch('[A-Z][A-Z0-9-]{1,15}',code):
            raise ValueError('use a short uppercase task code, e.g. M17')
        if type(target) is not int or not 1 <= target <= 99:
            raise ValueError('target_count must be 1..99')
        name = body.get('name','回覆追蹤 '+code)
        if any(r['code']==code for r in self.active):
            raise Conflict('code already active, query get_tasks')
        return self.start({'name':name},(code,target,self.duration(body['duration_seconds'])))

    def record_reply(self, body, now):
        if set(body) != {'task_id','slot'}:
            raise ValueError('expected task_id and slot')
        key, slot = body['task_id'], body['slot']
        r = self.lookup(key)
        if not r['target_count'] or type(slot) is not int or not 1<=slot<=r['target_count']:
            raise ValueError('invalid survey or recipient slot')
        seen = json.loads(r['slots'])
        if slot in seen:
            return key, False
        if r['state']!='thinking' or r['reason'] or now>=r['deadline']:
            raise Conflict('collection closed, check get_tasks')
        seen.append(slot)
        full = len(seen)==r['target_count']
        with self.db:
            self.db.execute("UPDATE surveys SET slots=?,reason=?,decision_id=? WHERE task_id=?",
                            (json.dumps(seen),'full' if full else None,uuid.uuid4().hex if full else None,key))
            self.db.execute("UPDATE tasks SET state=?,updated=? WHERE task_id=?",
                            ('decision' if full else 'thinking',now,key))
        self.refresh()
        return key, True

    def pending_decision(self, body, field):
        if set(body) != {'task_id','decision_id','owner_confirmed',field} or body['owner_confirmed'] is not True:
            raise ValueError('require explicit owner confirmation and the current decision_id')
        r = self.lookup(body['task_id'])
        if (not r['active'] or r['state']!='decision' or not r['decision_id']
                or r['decision_id']!=body['decision_id']):
            raise Conflict('no matching pending decision, check get_tasks')
        return r

    def confirm_reply(self, body):
        r = self.pending_decision(body,'action')
        action = body['action']
        if action not in ('ack','process','cancel'):
            raise ValueError('expected ack, process or cancel')
        with self.db:
            self.db.execute("UPDATE surveys SET confirmed_at=?,decision_action=? WHERE task_id=?",
                            (time.time(),action,r['task_id']))
            self.transition(r,{'ack':'done','process':'thinking','cancel':'idle'}[action])
        self.refresh()
        return r['task_id']

    def extend_survey(self, body):
        r = self.pending_decision(body,'duration_seconds')
        if r['reason']!='deadline':
            raise Conflict('only a timed-out survey awaiting a decision can reopen')
        now = time.time()
        with self.db:
            self.db.execute("UPDATE surveys SET deadline=?,reason=NULL,decision_id=NULL WHERE task_id=?",
                            (now+self.duration(body['duration_seconds']),r['task_id']))
            self.db.execute("UPDATE tasks SET state='thinking',updated=? WHERE id=?",(now,r['id']))
        self.refresh()
        return r['task_id']

    def lookup(self, key):
        if not isinstance(key,str) or not key:
            raise ValueError("task_id must be the unique ID returned by start_task")
        for r in self.rows:
            if r['task_id'] == key:
                return r
        raise KeyError("unknown task_id")

    def start(self, body, survey=None):
        name = body.get('name')
        if (set(body) != {'name'} or not isinstance(name,str) or not 1 <= len(name.strip()) <= 60
                or not name.isprintable()):
            raise ValueError("name must contain 1 to 60 printable characters")
        if len(self.active) >= 99:
            raise Conflict("All 99 numbers are in use")
        key = uuid.uuid4().hex
        used = {r['number'] for r in self.rows}
        number = next((n for n in range(1,100) if n not in used),None)
        with self.db:
            if number is None:
                retired = min((r for r in self.rows if not r['active']),key=lambda r:r['updated'])
                number = retired['number']
                self.db.execute("DELETE FROM tasks WHERE id=?",(retired['id'],))
            if self.active:
                self.db.execute("UPDATE tasks SET numbered=1 WHERE active=1 AND numbered=0")
            self.db.execute("""INSERT INTO tasks(task_id,number,name,state,active,numbered,updated)
                VALUES(?,?,?,'thinking',1,?,?)""",(key,number,name.strip(),int(bool(self.active)),time.time()))
            if survey:
                code, target, seconds = survey
                self.db.execute("INSERT INTO surveys(task_id,code,target_count,deadline) VALUES(?,?,?,?)",
                                (key,code,target,time.time()+seconds))
        self.refresh()
        return key

    def update(self, body):
        if set(body) != {'task_id','state'} or body['state'] not in (*PRIORITY,'idle'):
            raise ValueError("expected task_id and a valid state")
        r = self.lookup(body['task_id'])
        state = body['state']
        if state == r['state'] or (not r['active'] and state=='idle'):
            return r['task_id']  # Retries cannot duplicate completion notices.
        if not r['active'] or r['state']=='done':
            raise Conflict("A finished task cannot change state")
        if r['target_count']:
            if r['state']=='decision':
                raise Conflict('Wait for owner confirmation, then use confirm_reply or extend_survey')
            if state=='decision':
                raise Conflict('UNO Q determines whether collection is closed')
            if state=='done' and (r['state']!='thinking' or r['decision_action']!='process'):
                raise Conflict('processing requires an explicit owner decision')
        with self.db:
            self.transition(r,state)
        self.refresh()
        return r['task_id']

    def transition(self,r,state):
        order = None
        if state=='done':
            self.db.execute("UPDATE counters SET value=value+1 WHERE key='finished'")
            order = self.db.execute("SELECT value FROM counters WHERE key='finished'").fetchone()[0]
        # Explicit acknowledgement retires an error without turning it into success.
        final = r['state'] if state=='idle' and r['state']=='error' else state
        self.db.execute("""UPDATE tasks SET state=?,active=?,finish_order=?,updated=? WHERE id=?""",
                        (final,int(state!='idle'),order,time.time(),r['id']))

    def pending(self):
        return sorted((r for r in self.active if r['state']=='done'),key=lambda r:r['finish_order'])

    def choose(self, now):
        # A notification retires only after a full acknowledged, uninterrupted slice.
        expired = self.until is not None and now >= self.until
        if self.current and expired and self.current[1]=='done':
            with self.db:
                self.db.execute("UPDATE tasks SET active=0 WHERE task_id=? AND state='done'",
                                (self.current[0],))
            self.refresh()
        for state in PRIORITY:
            group = [r for r in self.active if r['state']==state]
            if group:
                break
        else:
            self.current = self.until = None
            return None, 'idle', 0
        if state=='done':
            pick = min(group,key=lambda r:r['finish_order'])
        else:
            same = next((r for r in group if self.current and self.current[:2]==(r['task_id'],state)),None)
            if same and not expired:
                pick = same
            else:
                pick = next((r for r in group if r['id']>self.last.get(state,0)),group[0])
            self.last[state] = pick['id']
        selection = (pick['task_id'],state,pick['number'] if pick['numbered'] else 0)
        if selection != self.current:
            self.until = None
        elif expired:
            self.until = now + SLICE
        self.current = selection
        return selection

    def confirmed(self, now):
        if self.current and self.until is None:
            self.until = now + SLICE

    def snapshot(self):
        return {'tasks':[self.public(r) for r in self.rows],
                'queue':[r['task_id'] for r in self.pending()],
                'display_task_id':self.current[0] if self.current else None}

