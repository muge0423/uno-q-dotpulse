"""Offline v3 firmware double, queue, concurrent completions and SQLite recovery."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sqlite3
from unittest.mock import Mock, patch
import unoq_avatar_daemon as d
from task_queue import TaskQueue, Conflict


class Bridge:
    seq=state=number=0
    down=False
    def call(self,name,*args):
        if self.down: raise ConnectionError('offline')
        if name=='dp_apply':
            self.seq,self.state,self.number=args
            return self.seq
        if name=='dp_ping': return self.seq
        if name=='dp_status': return f'3,{self.seq},{self.state},{self.number},11,0'
        if name=='dp_frame': return '0'*104
        raise ValueError(name)


class Tests(unittest.TestCase):
    def setUp(self):
        self.link=Bridge()
        self.d=d.Desk(self.link,Mock(sample={}))
        self.q=self.d.tasks
        self.addCleanup(self.q.db.close)
        self.d.tick()

    def start(self,name):
        return self.d.command('start_task',{'name':name})['task_id']

    def set(self,k,s):
        return self.d.command('update_task',{'task_id':k,'state':s})

    def expire(self):
        self.q.until=0
        self.d.tick()

    def survey(self,code='A17'):
        return self.d.command('start_survey',dict(code=code,target_count=2,duration_seconds=120))['task_id']

    def reply(self,key,slot):
        return self.d.command('record_reply',dict(task_id=key,slot=slot))

    def approval(self,key):
        return dict(task_id=key,decision_id=self.q.lookup(key)['decision_id'],owner_confirmed=True)

    def confirm(self,key,action):
        return self.d.command('confirm_reply',dict(**self.approval(key),action=action))

    def test_name_and_code(self):
        body=dict(code='M17',target_count=1,duration_seconds=120)
        for bad in (' ',None,'bad\nname','x'*61):
            with self.assertRaises(ValueError):
                self.d.command('start_survey',dict(**body,name=bad))
        r=self.d.command('start_survey',dict(**body,name='測試通知'))
        self.assertEqual((r['name'],r['code']),('測試通知','M17'))
        with self.assertRaises(Conflict):
            self.d.command('start_survey',body)
        self.set(r['task_id'],'idle')
        self.assertEqual(self.d.command('start_survey',body)['name'],'回覆追蹤 M17')

    def test_owner_decision_required(self):
        key=self.survey()
        with self.assertRaises(Conflict): self.confirm(key,'ack')
        self.reply(key,1)
        r=self.reply(key,2)
        self.assertTrue(r['requires_confirmation'])
        for state in ('thinking','done','idle','error'):
            with self.assertRaises(Conflict): self.set(key,state)
        for bad in (False,1,None,'true'):
            body=self.approval(key)
            body.update(owner_confirmed=bad,action='ack')
            with self.assertRaises(ValueError):self.d.command('confirm_reply',body)
        self.expire()
        self.assertEqual(self.d.desired,'decision')
        self.assertIsNone(self.q.lookup(key)['confirmed_at'])
        r=self.confirm(key,'ack')
        self.assertEqual((r['state'],r['decision_action'],r['requires_confirmation']),('done','ack',False))
        self.assertIsNotNone(r['confirmed_at'])
        with self.assertRaises(Conflict): self.confirm(key,'ack')
        self.assertEqual(self.q.snapshot()['queue'],[key])
        self.expire()
        self.assertEqual(self.d.desired,'idle')

    def test_cancel_and_wrong_decision(self):
        a,b=self.survey(),self.survey('B17')
        for k in (a,b):
            self.reply(k,1)
            self.reply(k,2)
        body=self.approval(a)
        body.update(task_id=b,action='cancel')
        with self.assertRaises(Conflict):self.d.command('confirm_reply',body)
        self.assertFalse(self.confirm(a,'cancel')['active'])
        self.assertEqual(self.d.current_id,b)
        self.assertEqual(self.q.snapshot()['queue'],[])

    def test_legacy_db(self):
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/'legacy.db'
            q=TaskQueue(db)
            normal=q.start(dict(name='原有任務 M17'))
            k=q.start(dict(name='自動名稱 M17'))
            q.update(dict(task_id=k,state='decision'))
            with q.db:
                q.db.execute('DROP TABLE surveys')
                q.db.execute('CREATE TABLE surveys(task_id TEXT PRIMARY KEY, target_count INTEGER, deadline REAL, slots TEXT, reason TEXT)')
                q.db.execute("INSERT INTO surveys VALUES(?,1,1500,'[1]','full')",(k,))
            q.db.close()
            q=TaskQueue(db)
            self.assertEqual(q.lookup(normal)['name'],'原有任務 M17')
            r=q.public(q.lookup(k))
            self.assertEqual((r['name'],r['received'],r['reason']),('回覆追蹤 M17',1,'full'))
            token=r['decision_id']
            self.assertTrue(token)
            q.db.close()
            q=TaskQueue(db)
            self.assertEqual(q.lookup(k)['decision_id'],token)
            q.db.close()

    def test_full(self):
        key=self.survey()
        with self.assertRaises(Conflict): self.survey()
        for bad in [True,0,3,'a@b.com']:
            with self.assertRaises(ValueError): self.reply(key,bad)
        for state in ['decision','done']:
            with self.assertRaises(Conflict): self.set(key,state)
        with ThreadPoolExecutor(5) as pool:
            results=list(pool.map(lambda i:self.reply(key,i),[1]*10))
        self.assertEqual(sum(r['counted'] for r in results),1)
        self.assertEqual(results[-1]['missing'],[2])
        r=self.reply(key,2)
        self.assertEqual((r['received'],r['reason'],self.d.desired),(2,'full','decision'))
        self.assertFalse(self.reply(key,2)['counted'])
        with self.assertRaises(Conflict): self.set(key,'done')
        self.confirm(key,'process')
        self.set(key,'done')
        self.expire()
        self.assertEqual(self.d.desired,'idle')

    def test_deadline(self):
        with patch('time.time',return_value=1000):
            key=self.survey()
            self.reply(key,2)
        with patch('time.time',return_value=1120):
            self.d.tick()
            self.assertEqual(self.d.desired,'decision')
            self.assertEqual(self.q.lookup(key)['reason'],'deadline')
            with self.assertRaises(Conflict): self.reply(key,1)
            old=self.approval(key)
            r=self.d.command('extend_survey',dict(**old,duration_seconds=60))
            self.assertEqual((r['deadline'],r['missing'],r['state']),(1180,[1],'thinking'))
            self.assertEqual(self.reply(key,1)['reason'],'full')
            with self.assertRaises(Conflict):
                self.d.command('confirm_reply',dict(**old,action='ack'))
            self.assertEqual(self.d.desired,'decision')

    def test_boundary_and_priority(self):
        key=self.survey()
        other=self.survey('B22')
        self.set(other,'error')
        with patch('time.time',return_value=self.q.lookup(key)['deadline']):
            with self.assertRaises(Conflict): self.reply(key,1)
            self.assertEqual(self.d.desired,'error')
            self.set(other,'idle')
            self.assertEqual(self.d.desired,'decision')
            self.confirm(key,'process')
            self.d.tick()
            self.assertEqual(self.d.desired,'thinking')

    def test_survey_restarts(self):
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/'q.db'
            q=TaskQueue(db)
            k=q.start_survey(dict(code='A17',target_count=2,duration_seconds=100))
            q.record_reply(dict(task_id=k,slot=1),d.time.time())
            deadline=q.next_deadline
            q.db.close()
            with patch('time.time',return_value=deadline+1):
                q=TaskQueue(db)
                self.assertEqual(q.choose(0),(k,'decision',0))
                self.assertEqual(q.public(q.lookup(k))['missing'],[2])
                q.db.close()

    def test_single_and_rotation(self):
        a=self.start('a')
        self.assertEqual(self.d.status()['frame_number'],0)
        b=self.start('b')
        self.assertEqual(self.d.status()['frame_number'],1)
        self.expire()
        self.assertEqual(self.d.status()['frame_number'],2)
        self.expire()
        self.assertEqual(self.d.current_id,a)
        self.set(b,'decision')
        self.assertEqual(self.d.current_id,b)
        self.set(a,'error')
        self.assertEqual(self.d.current_id,a)
        self.set(a,'idle')
        self.assertEqual(self.d.current_id,b)
        self.assertFalse(self.q.lookup(a)['active'])

    def test_fifo_and_resume(self):
        a,b,c=[self.start(x) for x in 'abc']
        self.set(b,'done')
        self.set(c,'done')
        self.set(b,'done')
        self.assertEqual(self.q.snapshot()['queue'],[b,c])
        self.set(a,'decision')
        self.expire()
        self.assertEqual(self.d.current_id,a)
        self.set(a,'done')
        for k in (b,c,a):
            self.assertEqual(self.d.current_id,k)
            self.expire()
        self.assertEqual(self.d.desired,'idle')
        with self.assertRaises(Conflict): self.set(a,'thinking')

    def test_concurrent(self):
        with ThreadPoolExecutor(10) as pool:
            keys=list(pool.map(self.start,map(str,range(20))))
            results=list(pool.map(lambda k:self.set(k,'done'),keys))
        self.assertEqual(len(set(keys)),20)
        self.assertEqual(len({x['number'] for x in results}),20)
        order=[r['task_id'] for r in sorted(results,key=lambda r:r['finish_order'])]
        self.assertEqual(order,self.q.snapshot()['queue'])

    def test_resume_after_disconnect(self):
        k=self.start('t')
        self.link.down=True
        r=self.set(k,'done')
        self.assertFalse(r['displayed'])
        self.assertIsNone(self.q.until)
        self.assertIsNone(self.d.status()['frame'])
        self.link.down=False
        self.d.retry=0
        self.d.tick()
        self.assertTrue(self.d.connected)
        self.assertIsNotNone(self.q.until)
        self.assertEqual(self.d.status()['frame_state'],'done')

    def test_restart(self):
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/'q.db'
            q=TaskQueue(db)
            k=q.start({'name':'one'})
            q.update({'task_id':k,'state':'done'})
            q.db.close()
            q=TaskQueue(db)
            self.assertEqual(q.choose(0),(k,'done',0))
            q.db.close()

    def test_limit_and_stale_id(self):
        keys=[self.start(str(i)) for i in range(99)]
        with self.assertRaises(Conflict): self.start('full')
        self.set(keys[0],'idle')
        new=self.start('new')
        self.assertEqual(self.q.lookup(new)['number'],1)
        with self.assertRaises(KeyError): self.set(keys[0],'done')
        with self.assertRaises(KeyError): self.set('01','done')
        with self.assertRaises(ValueError): self.start('  ')

if __name__=='__main__': unittest.main()
