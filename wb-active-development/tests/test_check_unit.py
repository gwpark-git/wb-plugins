"""Real, disposable specialist step exercising the ordinary CLI and owner receipts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

import test_controls


class CheckUnit(unittest.TestCase):
    def setUp(self):
        fixture = test_controls.Controls()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.run_dir = fixture.directory
        self.step = self.run_dir/'steps/step-qa'
        self.step.mkdir()
        (self.step/'checks').mkdir()
        self.plan = self.step/'plan.json'
        fixture.state['active_steps'] = {'step-qa': {}}
        (self.run_dir/'run.json').write_text(json.dumps(fixture.state))
        (self.step/'step.json').write_text(json.dumps({
            'id':'step-qa','task_id':'task-000001','actor':{'thread_id':'test-specialist'},'role':'qa'}))
        self.base = [sys.executable,'-B',str(test_controls.SCRIPTS/'active_development.py')]
        self.env = dict(os.environ, CODEX_THREAD_ID='test-specialist')

    def args(self, command):
        args = self.base+[command,'--run',str(self.run_dir),'--step','step-qa','--operation','fixture']
        return args+['--plan',str(self.plan)] if command=='check-unit' else args

    def execute(self, command='check-unit'):
        raw = subprocess.check_output(self.args(command),env=self.env,timeout=12)
        return json.loads(raw)

    def set_plan(self, *items, timeout=5):
        self.plan.write_text(json.dumps({'timeout_seconds':timeout,'items':items}))

    def item(self, name, statement, **kwargs):
        return dict(id=name, argv=[sys.executable,'-c',statement], **kwargs)

    def test_partial_results_first_error_replay_and_receiver(self):
        self.set_plan(self.item('good','print(1)'), self.item('settings','import sys; sys.exit("missing settings")'),
                      self.item('blocked','print(3)', requires=['settings']),self.item('independent','print(4)'))
        result=self.execute()
        self.assertEqual(['passed','failed','skipped','passed'],[r['status'] for r in result['items']])
        receipt=self.step/result['items'][1]['receipt']
        self.assertIn('missing settings',receipt.with_name('stderr.log').read_text())
        self.assertEqual('settings',result['first_error'])
        self.assertEqual(result,self.execute('unit-result'))
        self.assertEqual(result,self.execute())
        self.assertEqual(3,len(list((self.step/'checks').iterdir())))
        self.set_plan(self.item('different','print(1)'))
        self.assertNotEqual(0,subprocess.run(self.args('check-unit'),env=self.env,capture_output=True).returncode)
        self.assertNotEqual(0,subprocess.run(self.args('unit-result'),env=dict(self.env,CODEX_THREAD_ID='other'),capture_output=True).returncode)

    def test_timeout_and_concurrent_same_operation(self):
        self.set_plan(self.item('slow','import time; time.sleep(8)'),timeout=1)
        with subprocess.Popen(self.args('check-unit'),env=self.env,stdout=subprocess.PIPE) as first:
            path=self.step/'check-units/fixture/result.json'
            for _ in range(100):
                if path.exists():break
                time.sleep(.015)
            self.assertIn(self.execute()['status'],('running','failed'))
            out,_=first.communicate(timeout=10)
        result=json.loads(out)
        self.assertEqual('timeout',result['items'][0]['interrupted'])
        self.assertEqual(1,len(list((self.step/'checks').iterdir())))

    def test_stopped_owner_does_not_launch(self):
        self.set_plan(self.item('held','print(1)'))
        p=self.run_dir/'run.json'
        state=json.loads(p.read_bytes())
        state['requested']='stop'
        p.write_text(json.dumps(state))
        result=self.execute()
        self.assertEqual('skipped',result['items'][0]['status'])
        self.assertFalse(list((self.step/'checks').iterdir()))

    def test_interrupted_result_recovers_existing_receipt_without_execution(self):
        self.set_plan(self.item('done','print(1)'))
        result=self.execute()
        path=self.step/'check-units/fixture/result.json'
        row=result['items'][0]
        row.update(status='running')
        result['status']='running'
        path.write_text(json.dumps(result))
        recovered=self.execute('unit-result')
        self.assertEqual(('interrupted','passed'),(recovered['status'],recovered['items'][0]['status']))
        self.assertEqual(recovered,self.execute())
        self.assertEqual(1,len(list((self.step/'checks').iterdir())))
