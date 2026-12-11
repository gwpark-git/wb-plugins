"""Regression oracles for the frozen view, scope and receipt identity."""
from contextlib import closing, redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sqlite3
import unittest

import test_resource_accounting as fixtures
from test_resource_accounting import PARENT, CHILD, AT
import wb_monitor as monitor


class Workflow(unittest.TestCase):
    setUp = fixtures.Accounting.setUp
    path = fixtures.Accounting.path
    put = fixtures.Accounting.put
    register = fixtures.Accounting.register
    call = fixtures.Accounting.call

    def cli(self, *args):
        buf=io.StringIO()
        with redirect_stdout(buf),redirect_stderr(io.StringIO()):
            monitor.main([*map(str,args),'--workspace',str(self.root),'--runtime',str(self.runtime)])
        return json.loads(buf.getvalue())

    def seed(self):
        for t in (PARENT,CHILD):
            self.register(t,PARENT if t==CHILD else None)
            self.put(t,'response_item',dict(type='function_call',name='example',call_id='c',arguments='PRIVATE_PAYLOAD'))
            self.call(t,'one')
            self.put(t,'response_item',dict(type='function_call_output',call_id='c',output='PRIVATE_PAYLOAD'))
            self.call(t,'two')

    def test_observation_leaves_runtime_untouched(self):
        from unittest.mock import patch
        self.seed()
        before={t:self.path(t).read_bytes() for t in (PARENT,CHILD)}
        ledger=self.db.execute('select * from threads order by id').fetchall()
        with patch('socket.socket',side_effect=AssertionError('unexpected network')), \
             patch('subprocess.Popen',side_effect=AssertionError('unexpected process')):
            snap=self.cli('snapshot')
            self.assertEqual(self.cli('inspect',snap['snapshot'])['result']['measured']['calls'],4)
        self.assertEqual(before,{t:self.path(t).read_bytes() for t in (PARENT,CHILD)})
        self.assertEqual(ledger,self.db.execute('select * from threads order by id').fetchall())

    def test_graph_replay_dedup_partial_and_incremental(self):
        self.seed()
        self.put(CHILD,'token_usage_record',dict(thread_id=CHILD,turn_id=CHILD,response_id='two',
            usage={'input_tokens':20,'cached_input_tokens':5,'output_tokens':4,'reasoning_output_tokens':2,'total_tokens':24}))
        a=self.cli('snapshot'); aid=a['snapshot']
        self.assertNotIn(b'PRIVATE_PAYLOAD',Path(a['path']).read_bytes())
        self.assertEqual(self.cli('inspect',aid)['result']['tool_pairs'],2)
        self.assertEqual(self.cli('inspect',aid,'--view','audit')['result']['responses_after_matched_return'],2)
        self.assertEqual(self.cli('snapshot','--replay',aid)['snapshot'],aid)
        with self.path(CHILD).open('ab') as f:f.write(b'{"pending"')
        b=self.cli('snapshot','--baseline',aid)
        self.assertEqual(b['reused_threads'],1)
        self.assertEqual(self.cli('inspect',b['snapshot'],'--view','coverage')['result']['diagnostics']['partial_tail'],1)
        with self.path(CHILD).open('ab') as f:f.write(b':true}\n')
        self.call(CHILD,'three')
        c=self.cli('snapshot','--baseline',b['snapshot'])
        self.assertEqual(c['snapshot'],self.cli('snapshot')['snapshot'])
        self.assertEqual(self.cli('audit-delta',aid,c['snapshot'])['added']['calls'],1)
        self.assertEqual(self.cli('snapshot','--replay',aid)['snapshot'],aid)
        self.path(CHILD).write_bytes(self.path(CHILD).read_bytes().replace(b'PRIVATE_PAYLOAD',b'ALTERED_PAYLOAD'))
        with self.assertRaises(SystemExit): self.cli('snapshot','--replay',aid)

    def test_effect_scope_schema_and_revocation(self):
        self.seed()
        base={'kind':'integration','id':'effect1','owner':'receiver','at':AT,'thread':PARENT,'turn':PARENT,
              'status':'recognized','config_id':'active1'}
        paths=[]
        for i in range(2):
            path=self.root/f'receipt{i}.json'
            path.write_text(json.dumps({'schema':'wb.monitor-evidence.v1','events':[base]}))
            paths.extend(['--evidence',str(path)])
        snap=self.cli('snapshot','--thread',PARENT,*paths)
        with closing(sqlite3.connect(Path(snap['path']).as_uri()+'?mode=ro',uri=True)) as db:
            self.assertEqual(db.execute("select count(*) from node where kind='integration'").fetchone()[0],1)
            self.assertEqual(db.execute("select count(*) from edge where relation='observes'").fetchone()[0],2)
        path.write_text(json.dumps({'schema':'wb.monitor-evidence.v1','events':[dict(base,status='rejected')]}))
        with self.assertRaises(SystemExit):self.cli('snapshot',*paths)
        with self.assertRaises(SystemExit):self.cli('map','--thread',CHILD,*paths)
        path.write_text('{"schema":"unsupported","events":[]}')
        with self.assertRaises(SystemExit):self.cli('snapshot','--evidence',path)
        self.db.execute('delete from threads where id=?',(PARENT,));self.db.commit()
        with self.assertRaises(SystemExit):self.cli('inspect',snap['snapshot'])

    def test_request_stage_and_assignment_owner_exports(self):
        self.seed()
        rid='R-'+'a'*20
        directory=self.root/rid
        directory.mkdir()
        record=directory/'record.json'
        record.write_text(json.dumps({'schema':'wb.user-request-record.v1','id':rid,
            'source':{'thread_id':PARENT,'timestamp':AT},'original':{'sha256':None}}))
        metadata={'scope_id':rid,'thread':PARENT,'turn':PARENT,'operation':'check'}
        event={'at':AT,'seq':1,'previous_sha256':None,'record_sha256':monitor.hash_file(record),
               'status':'verified','evidence':[{'kind':'other','locator':'wb.request-observation.v1',
                                                'description':monitor.encode(metadata)}]}
        event['event_sha256']=monitor.digest(monitor.encode(event).encode())
        history=directory/'history.jsonl'
        history.write_text(json.dumps(event)+'\n')
        owner=self.root/'owner.json'
        owner.write_text(json.dumps({'schema':'wb.monitor-evidence.v1','events':[
            {'kind':'assignment','owner':'agent-profiles','id':'P-Test.1.1','at':AT,'recipient':'/root/reviewer'}]}))
        snap=self.cli('snapshot','--request',record,'--evidence',owner)
        overlay=self.cli('inspect',snap['snapshot'],'--view','workflow')['result']
        self.assertEqual([x['details']['operation'] for x in overlay if x['kind']=='stage'],['check'])
        self.assertEqual(sum(x['kind']=='assignment' for x in overlay),1)
        history.write_text(history.read_text().replace('verified','rejected'))
        with self.assertRaises(SystemExit):
            self.cli('snapshot','--request',record)

    def test_symlink_refusal_and_failed_publication(self):
        self.seed()
        self.cli('snapshot')
        before=list((self.root/'.codex/usage-snapshots').glob('*.sqlite'))
        path=self.root/'owner.json'
        path.symlink_to(self.path(PARENT))
        with self.assertRaises(SystemExit):self.cli('snapshot','--evidence',path)
        self.assertEqual(before,list((self.root/'.codex/usage-snapshots').glob('*.sqlite')))


if __name__=='__main__':
    unittest.main()
