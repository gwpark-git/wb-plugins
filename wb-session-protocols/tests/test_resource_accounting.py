"""Accounting boundaries with a real, independent sqlite index and appended rollout."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'accounting'))
import wb_usage as usage

PARENT = '00000000-0000-0000-0000-000000000001'
CHILD = '00000000-0000-0000-0000-000000000002'
GRAND = '00000000-0000-0000-0000-000000000003'
AT = '2026-12-10T12:00:00Z'


class Accounting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runtime = self.root/'native'
        (self.runtime/'sessions').mkdir(parents=True)
        self.db = sqlite3.connect(self.runtime/'state_5.sqlite')
        self.addCleanup(self.db.close)
        self.db.executescript('create table threads(id,rollout_path,cwd,cli_version);'
                              'create table thread_spawn_edges(child_thread_id,parent_thread_id);')
        self.args = argparse.Namespace(workspace=self.root,runtime=self.runtime,policy=None,bindings=None,
                   thread=None,turn=None,profile=None,retirement=None,descendants=False,
                   since=None,until=None,as_of=None,detail=True,studio_db=None)

    def put(self, thread, kind, payload):
        with self.path(thread).open('ab') as f:
            f.write(json.dumps(dict(timestamp=AT,type=kind,payload=payload)).encode()+b'\n')

    def path(self, t):
        return self.runtime/'sessions'/('rollout-date-'+t+'.jsonl')

    def register(self, t, parent=None):
        self.db.execute('insert into threads values(?,?,?,?)',(t,str(self.path(t)),str(self.root),'v1'))
        if parent:
            self.db.execute('insert into thread_spawn_edges values(?,?)',(t,parent))
        self.db.commit()
        self.put(t,'session_meta',dict(id=t,cwd=str(self.root),cli_version='v2',base_instructions={'text':'hidden'}))
        self.put(t,'turn_context',dict(turn_id=t,model='m',effort='high'))

    def call(self, t, response, value=20, owner=None, cumulative=None):
        u=dict(input_tokens=value,cached_input_tokens=5,output_tokens=4,reasoning_output_tokens=2,total_tokens=value+4)
        self.put(t,'token_usage_record',dict(thread_id=owner or t,turn_id=t,response_id=response,usage=u,
                model='model',thread_token_usage=cumulative or u))
        return u

    def test_exact_join_and_subsets(self):
        self.register(PARENT)
        self.put(PARENT,'response_item',dict(type='message',role='user',content=[{'text':'# AGENTS.md instructions secret'}]))
        u=self.call(PARENT,'a')
        for percent in (18,18,19):
            self.put(PARENT,'event_msg',dict(type='token_count',info={'last_token_usage':u,'model_context_window':100},
               rate_limits={'limit_id':'codex','primary':{'used_percent':percent,'window_minutes':300,'resets_at':123}}))
        self.put(PARENT,'compacted',{'message':'private reasoning placeholder'})
        self.call(PARENT,'b',30,cumulative=dict(input_tokens=50,cached_input_tokens=10,output_tokens=8,reasoning_output_tokens=4,total_tokens=58))
        self.call(PARENT,'b',30)
        self.call(PARENT,'foreign',owner=CHILD)
        result=usage.report(self.args)
        self.assertEqual((50,8,4,58,40),tuple(result['measured'][k] for k in ('input_tokens','output_tokens','reasoning_output_tokens','total_tokens','uncached_input_tokens')))
        self.assertEqual([18,19],[w['percent'] for w in result['allowance']])
        self.assertEqual((2,.2,10,1),(result['allowance'][0]['observations'],result['calls'][0]['input_window_fraction'],
            result['calls'][1]['input_delta'],result['phase']['after_compaction']['calls']))
        self.assertEqual(result['turns'][0]['usage']['total_tokens'],58)
        self.assertEqual(result['turns'][0]['workspace_guidance_possible_byte_exposures'],len('# AGENTS.md instructions secret'))
        self.assertNotIn('secret',json.dumps(result))
        self.assertIsNone(result['occupancy'])
        self.assertEqual(result['coverage']['diagnostics']['foreign_usage'],1)
        self.assertEqual(result['coverage']['diagnostics']['repeated_response'],1)

    def test_missing_and_recovery(self):
        self.register(PARENT)
        self.put(PARENT,'token_usage_record',dict(thread_id=PARENT,turn_id=PARENT,response_id='a',usage={'input_tokens':2}))
        self.put(PARENT,'event_msg',dict(type='token_count',info={'last_token_usage':{'input_tokens':9},'model_context_window':999}))
        path=self.path(PARENT)
        partial=b'{"type":"unknown"'
        with path.open('ab') as f:f.write(partial)
        first=usage.report(self.args)
        self.assertIsNone(first['measured']['cached_input_tokens'])
        self.assertIsNone(first['calls'][0]['window'])
        self.assertEqual(first['coverage']['diagnostics']['partial_tail'],1)
        with path.open('ab') as f:f.write(b'}\n')
        self.call(PARENT,'b')
        again=usage.report(self.args)
        self.assertEqual(again['measured']['calls'],2)
        self.assertEqual(again['measured']['cached_input_tokens_missing_calls'],1)

    def test_ownership_retirement_and_dates(self):
        for t,parent in [(PARENT,None),(CHILD,PARENT),(GRAND,CHILD)]:
            self.register(t,parent)
            self.call(t,'identical_local_id')
        self.args.thread=PARENT
        self.args.descendants=True
        r=usage.report(self.args)
        self.assertEqual((1,3),(r['exclusive_roots']['calls'],r['measured']['calls']))
        self.args.descendants=False
        self.args.thread=GRAND
        self.assertEqual(usage.report(self.args)['measured']['calls'],1)
        self.args.thread=None
        self.args.bindings=self.root/'owner.json'
        self.args.bindings.write_text(json.dumps({'bindings':{PARENT:{'profile':'p'}},'managed_sessions_v1':{
            'p':{'threads':{CHILD:{'parent':{'thread':PARENT},'activation':1,'state':'RETIRED','retirement':'r'}},
                 'operations':{'r':{'recognition':{'turn':PARENT}}}}}}))
        self.args.retirement='r'
        r=usage.report(self.args)
        self.assertEqual((1,1),(r['instance']['direct']['calls'],r['instance']['main_turn']['calls']))
        self.assertEqual(r['measured']['calls'],2)
        self.args.until='2026-12-09'
        self.assertEqual(usage.report(self.args)['measured']['calls'],0)

    def test_studio_retained_rows_stay_separate(self):
        self.register(PARENT)
        self.call(PARENT,'matched')
        dbpath = self.root/'studio.sqlite'
        with sqlite3.connect(dbpath) as db:
            db.execute('create table native_checkpoints(source_key text,payload text)')
            rows = [dict(response_id=k,turn_id=PARENT,usage_at=AT,input_tokens=20,cached_input_tokens=5,
                         output_tokens=4) for k in ('matched','only')]
            payload = dict(thread=PARENT, identity_verified=True, context_usage=dict(schema_version=1,calls=rows))
            db.execute('insert into native_checkpoints values(?,?)',('source',json.dumps(payload)))
        self.args.studio_db = dbpath
        result = usage.report(self.args)
        self.assertEqual(1,result['measured']['calls'])
        self.assertEqual((1,1),(result['studio']['disposition']['matched'],result['studio']['retained_only']['calls']))
        self.assertIsNone(result['studio']['retained_only']['reasoning_output_tokens'])

    def test_conflicting_repeat_and_cutoff(self):
        self.register(PARENT)
        self.call(PARENT,'a')
        self.call(PARENT,'a',31)
        self.call(PARENT,'b')
        with self.path(PARENT).open('ab') as stream:
            later = dict(timestamp='2026-12-11T00:00:00Z',type='response_item',
                         payload=dict(type='function_call',name='future'))
            stream.write(json.dumps(later).encode()+b'\n')
        self.args.as_of = usage.stamp(AT)
        result = usage.report(self.args)
        self.assertEqual(result['measured']['calls'],1)
        self.assertEqual(result['activity'].get('tool_calls',0),0)
        self.assertEqual(result['coverage']['diagnostics']['quarantined_responses'],1)

    def test_task_membership_cost_and_missing_turn(self):
        self.register(PARENT)
        self.call(PARENT,'r')
        self.args.task=self.root/'task.json'
        self.args.task.write_text(json.dumps({'schema':'wb.accounting-task.v1','turns':[
            {'thread':PARENT,'turn':PARENT,'component':'recovery','stage':'initialization'},
            {'thread':CHILD,'turn':'unobserved'}]}))
        task=usage.report(self.args)['task']
        self.assertEqual((2,1,1),(task['declared_turns'],task['observed_turns'],task['component']['recovery']['calls']))

    def test_api_journal_scope_and_missing_fields(self):
        self.args.api=True
        self.args.view='api'
        self.args.bindings=self.root/'owner.json'
        self.args.bindings.write_text(json.dumps({'runtime_sessions':{CHILD:{'runtime':'openai-responses',
            'profile':'study','work_dir':CHILD}}}))
        folder=self.root/CHILD
        folder.mkdir()
        entries=[dict(kind='session_bound',session=CHILD,profile='study'),dict(kind='model_started'),
                 dict(kind='model_finished',response_id='r',usage={'input':12,'output':3,'total':15})]
        (folder/'events.jsonl').write_text(''.join(json.dumps(dict(row,at=AT))+'\n' for row in entries))
        totals=usage.report(self.args)['api']['usage']
        self.assertEqual((1,15,None),(totals['calls'],totals['total_tokens'],totals['cached_input_tokens']))

    def test_source_boundary(self):
        self.register(PARENT)
        self.call(PARENT,'a')
        outside=self.root/'other'
        self.path(PARENT).rename(outside)
        self.path(PARENT).symlink_to(outside)
        r=usage.report(self.args)
        self.assertEqual(r['coverage']['diagnostics']['unreadable_sources'],1)
        self.assertIsNone(r['measured']['input_tokens'])
        self.args.policy=self.root/'scope.json'
        self.args.policy.write_text('{"scope":"account"}')
        with self.assertRaises(ValueError):
            usage.report(self.args)
        self.assertIsNone(usage.counts({'input_tokens':1,'cached_input_tokens':2}))


if __name__ == '__main__':
    unittest.main()
