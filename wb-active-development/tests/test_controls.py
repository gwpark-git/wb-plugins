"""Behavioral process/recovery and evidence gates; no model/provider calls.

Native outcomes are faked only for record-admission tests. Process tests launch
real owned subprocesses. Real AI coordination is a separate acceptance artifact.
Distributed under the accompanying MIT license.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import ad_run as run
from ad_common import Refusal, alive, checked, inventory, load, process_identity, terminate_owned, write


class Controls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.project = base / 'project'
        (self.project / 'src/protected').mkdir(parents=True)
        (self.project / 'src/protected/oracle.py').write_text('EXPECTED = 2\n')
        (self.project / 'src/product.py').write_text('VALUE = 1\n')
        self.directory = base / 'run'
        self.directory.mkdir()
        for name in ['scratch', 'tasks', 'steps']:
            (self.directory / name).mkdir()
        self.config = dict(project=str(self.project), workspace=str(base), exclusions=[],
                           protected_paths=['src/protected'], write_paths=['src'],
                           max_tasks=4, max_delegations=10, max_run_seconds=60,
                           check_seconds=5, check_executables=[sys.executable],
                           authorization_source='synthetic-test-only')
        self.state = dict(schema='wb.active-development.run.v1', id='isolated-test',
                          run_dir=str(self.directory), status='active', requested='run',
                          updated_at='fixture', manager={'thread_id': 'manager', 'name': 'test', 'id': 1, 'caller': 'owner'},
                          manager_process=None, worker=None, active_steps={}, active_checks={},
                          tasks=['task-000001'], next_task=2, delegations=0, continuations=0,
                          next_action='investigate', last_checkpoint=None,
                          expected_sources=inventory(self.config), deadline_unix=time.time()+60)
        self.task = dict(id='task-000001', title='test', objective='verify contract',
                         allowed_write_paths=['src'], stage='finding', steps=[], qa_actor=None,
                         implemented=False, integrated=False, automated_verified=False,
                         workflow_verified=False, researcher_accepted=False)
        write(self.directory/'config.json', self.config)
        write(self.directory/'run.json', self.state)
        write(self.directory/'tasks/task-000001.json', self.task)
        self.instruction = self.directory/'scratch/assignment.txt'
        self.instruction.write_text('Bounded synthetic gate scenario')

    def delegate(self, role, result, mutate_product=None, receipt_sources=None):
        actor = dict(name='test', id=1, caller='manager', thread_id=role+'-actor', bound=True)
        owner = self
        class FakeNative:
            def __init__(self, config, actor, folder, *args):
                self.folder = folder
            def phase(self, *args, **kwargs):
                if mutate_product:
                    mutate_product()
                if receipt_sources is not None:
                    folder = self.folder.parent/'checks/check-test'
                    folder.mkdir()
                    write(folder/'receipt.json', dict(step_id=self.folder.parent.name,
                          native_thread_id=actor['thread_id'], matched_expected_exit=True,
                          exit_code=0, sources_before=receipt_sources, sources_after=receipt_sources))
                return result
        with patch.dict(os.environ, CODEX_THREAD_ID='manager'), \
             patch.object(run, 'dependency_check'), patch.object(run, 'allocate', return_value=actor), \
             patch.object(run, 'Native', FakeNative), patch.object(run, 'memory', return_value={'state':'DONE'}):
            return run.role_delegate(self.directory, self.task['id'], role, self.instruction)

    def result(self, status, checks=None, findings=None):
        return dict(status=status, summary='test outcome', evidence=[], checks=checks or [],
                    findings=findings or [], next_action='continue')

    def test_protected_descendants_and_unexecuted_findings_refuse(self):
        with self.assertRaisesRegex(Refusal, 'outside its assigned'):
            self.delegate('development', self.result('implemented'),
                          lambda: (self.project/'src/protected/oracle.py').write_text('EXPECTED = 999\n'))
        # A fresh scenario verifies the independent finding evidence gate.
        self.state['expected_sources'] = inventory(self.config)
        write(self.directory/'run.json', self.state)
        self.task['stage'] = 'new'
        write(self.directory/'tasks/task-000001.json', self.task)
        with self.assertRaisesRegex(Refusal, 'executed reproduction'):
            self.delegate('qa', self.result('finding', findings=['unsupported allegation']))

    def test_stale_ci_receipt_refuses_and_current_receipt_admits(self):
        self.task['stage'] = 'implemented'
        write(self.directory/'tasks/task-000001.json', self.task)
        with self.assertRaisesRegex(Refusal, 'source version'):
            self.delegate('ci', self.result('passed', ['check-test']), receipt_sources={'old.py':'stale'})
        self.delegate('ci', self.result('passed', ['check-test']), receipt_sources=inventory(self.config))
        task = load(self.directory/'tasks/task-000001.json')
        self.assertTrue(task['integrated'])
        self.assertFalse(task['workflow_verified'])
        self.assertFalse(task['researcher_accepted'])

    def test_source_changed_during_check_is_not_current_evidence(self):
        self.task['stage']='implemented'
        write(self.directory/'tasks/task-000001.json', self.task)
        actor=dict(name='test',id=1,caller='manager',thread_id='ci-actor',bound=True)
        baseline=inventory(self.config)
        class FakeNative:
            def __init__(self, config, actor, folder, *args):self.folder=folder
            def phase(inner,*args,**kwargs):
                folder=inner.folder.parent/'checks/check-temporary-source';folder.mkdir()
                write(folder/'receipt.json',dict(step_id=inner.folder.parent.name,native_thread_id='ci-actor',
                      matched_expected_exit=True,exit_code=0,sources_before={'different.py':'changed'},sources_after=baseline))
                return self.result('passed',['check-temporary-source'])
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(run,'dependency_check'), \
             patch.object(run,'allocate',return_value=actor),patch.object(run,'Native',FakeNative), \
             patch.object(run,'memory',return_value={'state':'DONE'}):
            with self.assertRaisesRegex(Refusal,'before and after'):
                run.role_delegate(self.directory,self.task['id'],'ci',self.instruction)

    def test_new_development_invalidates_old_verification(self):
        self.task.update(stage='verification-failed', integrated=True, automated_verified=True)
        write(self.directory/'tasks/task-000001.json', self.task)
        self.delegate('development', self.result('implemented'),
                      lambda: (self.project/'src/product.py').write_text('VALUE = 2\n'))
        task = load(self.directory/'tasks/task-000001.json')
        self.assertTrue(task['implemented'])
        self.assertFalse(task['integrated'])
        self.assertFalse(task['automated_verified'])

    def test_failed_product_oracle_is_admitted_as_finding_not_verification(self):
        self.task['stage']='new'
        write(self.directory/'tasks/task-000001.json',self.task)
        actor=dict(name='test',id=1,caller='manager',thread_id='qa-actor',bound=True)
        owner=self;baseline=inventory(self.config)
        class FakeNative:
            def __init__(inner,config,actor,folder,*args):inner.folder=folder
            def phase(inner,*args,**kwargs):
                folder=inner.folder.parent/'checks/check-product-failure';folder.mkdir()
                write(folder/'receipt.json',dict(step_id=inner.folder.parent.name,native_thread_id='qa-actor',
                    matched_expected_exit=False,exit_code=1,expected_exit=0,sources_before=baseline,sources_after=baseline))
                return owner.result('finding',['check-product-failure'],['Independent expected 2; product returned 1; assertion failed without harness error'])
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(run,'dependency_check'), \
             patch.object(run,'allocate',return_value=actor),patch.object(run,'Native',FakeNative), \
             patch.object(run,'memory',return_value={'state':'IDLE'}):
            run.role_delegate(self.directory,self.task['id'],'qa',self.instruction)
        task=load(self.directory/'tasks/task-000001.json')
        self.assertEqual(task['stage'],'finding')
        self.assertFalse(task['automated_verified'])
        self.assertFalse(task['workflow_verified'])
        self.assertFalse(task['researcher_accepted'])

    def test_dead_worker_resume_and_source_reconciliation(self):
        self.assertEqual(run.status(self.directory)['status'], 'interrupted')
        with patch.object(run, 'agent'), patch.object(run, 'launch_worker'):
            run.control(self.directory, 'resume')
        self.assertEqual(load(self.directory/'run.json')['requested'], 'run')
        (self.project/'src/product.py').write_text('VALUE = 7\n')
        with patch.object(run, 'agent'), patch.object(run, 'launch_worker'):
            with self.assertRaisesRegex(Refusal, 'source mismatch'):
                run.control(self.directory, 'resume')
        report=self.directory/'scratch/review.json'
        write(report, dict(source_versions=inventory(self.config), reason='Inspected retained partial correction',
                           next_action='Reproduce and reverify partial product; no acceptance inferred'))
        run.reconcile(self.directory, report)
        current_task=load(self.directory/'tasks/task-000001.json')
        self.assertFalse(current_task['workflow_verified'])
        self.assertEqual(current_task['stage'],'verification-stale')
        (self.project/'src/protected/oracle.py').write_text('EXPECTED = 0\n')
        write(report, dict(source_versions=inventory(self.config), reason='cannot admit oracle change', next_action='hold'))
        with self.assertRaisesRegex(Refusal, 'exceeds'):
            run.reconcile(self.directory, report)

    def test_excluded_and_symlink_paths_refuse_before_data_use(self):
        excluded=Path(self.temp.name)/'excluded'
        with self.assertRaisesRegex(Refusal, 'Excluded'):
            checked(excluded/'not-created', [excluded])
        self.assertFalse(excluded.exists())
        link=Path(self.temp.name)/'link'
        link.symlink_to(self.project, target_is_directory=True)
        with self.assertRaisesRegex(Refusal, 'Symlink'):
            checked(link/'src/product.py')

    def test_stop_cancels_real_detached_check(self):
        step='step-process'
        folder=self.directory/'steps'/step
        (folder/'scratch').mkdir(parents=True)
        pid_file=folder/'scratch/pid.txt'
        marker=folder/'scratch/after-stop.txt'
        code=(f'import os,time;from pathlib import Path;Path({str(pid_file)!r}).write_text(str(os.getpid()));'
              f'time.sleep(1);Path({str(marker)!r}).write_text("unexpected")')
        write(folder/'argv.json', dict(argv=[sys.executable, '-B', '-c', code], cwd=str(folder/'scratch')))
        record=dict(id=step, task_id=self.task['id'], role='qa', actor={'thread_id':'specialist'}, process=None)
        write(folder/'step.json', record)
        self.state['active_steps']={step: record}
        write(self.directory/'run.json', self.state)
        driver=('import sys,os;from pathlib import Path;'
                f'sys.path.insert(0,{str(SCRIPTS)!r});import ad_run;'
                'os.environ["CODEX_THREAD_ID"]="specialist";'
                f'ad_run.check_command(Path({str(self.directory)!r}),{step!r},Path({str(folder/"argv.json")!r}))')
        process=subprocess.Popen([sys.executable, '-B', '-c', driver], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        identity=process_identity(process.pid)
        self.addCleanup(lambda: terminate_owned(identity))
        deadline=time.monotonic()+5
        while not pid_file.exists() and time.monotonic()<deadline:
            time.sleep(.02)
        self.assertTrue(pid_file.exists(), 'check must actually run before Stop')
        child=process_identity(int(pid_file.read_text()))
        self.addCleanup(lambda: terminate_owned(child))
        self.assertTrue(alive(child))
        run.control(self.directory, 'stop')
        process.communicate(timeout=5)
        self.assertFalse(alive(child), 'Stop must terminate the detached check')
        time.sleep(1.1)
        self.assertFalse(marker.exists(), 'No delayed write may occur after acknowledged Stop')
        receipts=list((folder/'checks').glob('*/receipt.json'))
        self.assertEqual(len(receipts), 1)
        self.assertFalse(load(receipts[0])['matched_expected_exit'])


if __name__ == '__main__':
    unittest.main()
