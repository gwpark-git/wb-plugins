"""Completed synthetic native receipts; no provider or actual consumer writes."""
import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch
import test_controls as fixtures
from ad_common import Refusal,digest,inventory,load,read,write
from ad_recovery import recover_handoff
import ad_run as run

class HandoffRecovery(unittest.TestCase):
    result=fixtures.Controls.result
    def setUp(self):
        fixtures.Controls.setUp(self)
        self.config.update(agent_store=str(self.directory),profile_selection={'parent_thread':'parent'},roles={'development':'test'})
        write(self.directory/'config.json',self.config)
        self.state.update(requested='pause',status='paused')
        write(self.directory/'run.json',self.state)
        self.step_id='step-recover'
        self.folder=self.directory/'steps'/self.step_id
        (self.folder/'work').mkdir(parents=True);(self.folder/'checks').mkdir()
        instance=self.directory/'test/instances/000001';instance.mkdir(parents=True)
        snap=instance/'snapshot.json';write(snap,{'name':'test','persona':{'purpose':'synthetic'}})
        self.actor=dict(instance_path=str(instance),name='test',id=1,caller='manager',thread_id='development-actor',bound=True,bootstrapped=True,snapshot_path=str(snap),snapshot_sha256=digest(read(snap)))
        self.step=dict(id=self.step_id,task_id=self.task['id'],role='development',actor=self.actor,status='work',source_before=self.state['expected_sources'],process=None)
        write(self.folder/'step.json',self.step)
        write(self.folder/'interrupted.json',{**self.step,'status':'interrupted','error':'Refusal: Invalid stable record name'})
        write(self.folder/'context.json',dict(task=self.task,step_id=self.step_id,role='development',source_versions=self.state['expected_sources'],parent_manager_thread='manager'))
        write(self.folder/'work/receipt.json',dict(phase='work',thread_id=self.actor['thread_id'],turn_completed=True,exit_code=0,process_reaped=True,events=[{'type':'thread.started','thread_id':self.actor['thread_id']},{'type':'turn.started'},{'type':'turn.completed'}]))
        (self.project/'src/product.py').write_text('VALUE = 2\n')
        self.current=inventory(self.config)
        self.failed='check-'+'a'*32;self.passed='check-'+'b'*32
        self.check(self.failed,False,self.state['expected_sources'])
        self.check(self.passed,True,self.current)
        self.original=self.result('implemented',[self.failed+': baseline failed.',self.passed+': final passed.'])
        write(self.folder/'work/final.txt',self.original)
        self.report=self.directory/'scratch/recovery.json'
        self.repin()

    def check(self,ident,success,sources):
        p=self.folder/'checks'/ident;p.mkdir(exist_ok=True)
        for name in ['stdout','stderr']:write(p/(name+'.log'),'')
        write(p/'receipt.json',dict(id=ident,step_id=self.step_id,task_id=self.task['id'],role='development',native_thread_id=self.actor['thread_id'],exit_code=0 if success else 1,expected_exit=0,matched_expected_exit=success,interrupted=None,sources_before=sources,sources_after=sources,stdout_sha256=digest(b''),stderr_sha256=digest(b'')))

    def repin(self,extra=None):
        paths=[self.directory/'config.json',self.directory/'run.json',self.directory/'tasks'/ (self.task['id']+'.json')]
        paths += [self.folder/p for p in ['step.json','interrupted.json','context.json','work/receipt.json','work/final.txt']]
        paths += [Path(self.actor['snapshot_path'])]
        for p in sorted((self.folder/'checks').iterdir()):paths += [p/n for n in ['stdout.log','stderr.log','receipt.json']]
        pins={str(p.relative_to(self.directory)):digest(read(p)) for p in paths}
        report=dict(schema='wb.active-development.handoff-recovery.v1',source_versions=inventory(self.config),reason='Inspected completed native output; labels only',next_action='CI must independently verify',original_sha256=pins)
        if extra:report.update(extra)
        write(self.report,report)

    def lifecycle(self,config,action,name,*args):
        row={'id':1,'caller':'manager','runtime_agent':'development-actor','state':'PARKED' if action=='status' else 'ACTIVE'}
        return {'instances':[row]} if action=='status' else row

    def recover(self):
        with patch.dict(os.environ,CODEX_THREAD_ID='parent'),patch('ad_recovery.dependency_check'),patch('ad_recovery.memory',return_value={'state':'DONE'}) as memory,patch('ad_recovery.agent',side_effect=self.lifecycle):
            result=recover_handoff(self.directory,self.step_id,self.report)
            self.assertEqual(memory.call_args.args[-1],'DONE')
            return result

    def test_completed_annotation_recovery_preserves_originals_failures_and_old_tasks(self):
        originals={p:read(p) for p in [self.folder/'work/final.txt',self.folder/'work/receipt.json',self.folder/'interrupted.json',self.folder/'step.json',self.folder/'checks'/self.failed/'receipt.json']}
        old=self.directory/'tasks/task-older.json';write(old,dict(stage='verified',source_versions=self.state['expected_sources']))
        state=load(self.directory/'run.json');state['tasks'].append('task-older');write(self.directory/'run.json',state);old_raw=read(old);self.repin()
        # Demonstrate the prior strict gate fails on the exact same result.
        with self.assertRaisesRegex(Refusal,'Invalid stable record name'):
            run.admit_result(self.directory,self.config,copy.deepcopy(self.task),self.step,self.original,self.current)
        result=self.recover()
        self.assertEqual(result['result']['checks'],[self.failed,self.passed])
        self.assertEqual({**result['result'],'checks':self.original['checks']},self.original)
        self.assertEqual(read(old),old_raw)
        for p,raw in originals.items():self.assertEqual(read(p),raw)
        task=load(self.directory/'tasks'/ (self.task['id']+'.json'))
        self.assertEqual(task['stage'],'implemented')
        for flag in ['integrated','automated_verified','workflow_verified','researcher_accepted']:self.assertFalse(task[flag])
        self.assertFalse(load(self.folder/'checks'/self.failed/'receipt.json')['matched_expected_exit'])
        self.assertEqual(load(self.directory/'run.json')['expected_sources'],self.current)
        with self.assertRaisesRegex(Refusal,'Duplicate/stale'):self.recover()

    def test_refuse_running_jobs(self):
        with patch('ad_recovery.alive',return_value=True):
            with self.assertRaisesRegex(Refusal,'quiescence'):self.recover()

    def test_refuse_changed_or_unmatched_source(self):
        (self.project/'src/product.py').write_text('VALUE=3\n')
        with self.assertRaisesRegex(Refusal,'source edition'):self.recover()
        self.repin()
        with self.assertRaisesRegex(Refusal,'final-current'):self.recover()

    def test_refuse_malformed_path_ids_and_status_acceptance_edits(self):
        for checks in [['../escape: prose'],['check-'+ 'b'*32 +'/receipt.json: prose'],[self.passed+' prose']]:
            write(self.folder/'work/final.txt',{**self.original,'checks':checks});self.repin()
            with self.assertRaisesRegex(Refusal,'Malformed/path'):self.recover()
        for edits in [{'status':'passed'},{'researcher_accepted':True},{'evidence':{'forged':'passed'}}]:
            write(self.folder/'work/final.txt',{**self.original,**edits});self.repin()
            with self.assertRaises(Refusal):self.recover()
        write(self.folder/'work/final.txt',self.original);self.repin({'status':'passed'})
        with self.assertRaisesRegex(Refusal,'source/hash pins'):self.recover()

    def test_refuse_foreign_missing_and_failed_current_receipts(self):
        path=self.folder/'checks'/self.passed/'receipt.json';receipt=load(path)
        write(path,{**receipt,'native_thread_id':'foreign'});self.repin()
        with self.assertRaisesRegex(Refusal,'foreign'):self.recover()
        write(path,{**receipt,'matched_expected_exit':False,'exit_code':1});self.repin()
        with self.assertRaisesRegex(Refusal,'final-current'):self.recover()
        write(path,receipt);write(self.folder/'work/final.txt',{**self.original,'checks':self.original['checks']+['check-'+ 'c'*32+': missing']});self.repin()
        with self.assertRaisesRegex(Refusal,'Missing original'):self.recover()

    def test_refuse_protected_delta_stage_native_or_operator_mismatch(self):
        (self.project/'src/protected/oracle.py').write_text('EXPECTED=0\n');self.current=inventory(self.config);self.check(self.passed,True,self.current);self.repin()
        with self.assertRaisesRegex(Refusal,'outside its assigned'):self.recover()
        (self.project/'src/protected/oracle.py').write_text('EXPECTED = 2\n');self.repin()
        task_path=self.directory/'tasks'/ (self.task['id']+'.json');write(task_path,{**self.task,'stage':'integrated'});self.repin()
        with self.assertRaisesRegex(Refusal,'Task/stage'):self.recover()
        write(task_path,self.task);receipt=load(self.folder/'work/receipt.json');write(self.folder/'work/receipt.json',{**receipt,'turn_completed':False});self.repin()
        with self.assertRaisesRegex(Refusal,'Native receipt'):self.recover()
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'):
            with self.assertRaisesRegex(Refusal,'actual configured parent'):recover_handoff(self.directory,self.step_id,self.report)

    def test_refuse_changed_hashes_and_unreported_foreign_receipt(self):
        write(self.folder/'work/final.txt',{**self.original,'summary':'mutated after review'})
        with self.assertRaisesRegex(Refusal,'hashes changed'):self.recover()
        self.repin();self.check('check-'+'d'*32,True,self.current)
        path=self.folder/'checks'/('check-'+'d'*32)/'receipt.json';r=load(path);write(path,{**r,'task_id':'foreign'});self.repin()
        with self.assertRaisesRegex(Refusal,'foreign'):self.recover()

    def test_recovery_refuses_ci_verify_and_common_gate_cannot_promote_failed_checks(self):
        for role in ['ci','verify']:
            write(self.folder/'step.json',{**self.step,'role':role})
            write(self.folder/'interrupted.json',{**self.step,'role':role,'status':'interrupted','error':'Refusal: Invalid stable record name'})
            self.repin()
            with self.assertRaisesRegex(Refusal,'Only a completed Development'):self.recover()
        self.check(self.failed,False,self.current)
        for role in ['ci','verify']:
            step={**self.step,'role':role,'source_before':self.current}
            with self.assertRaisesRegex(Refusal,'actual successful checks'):
                run.admit_result(self.directory,self.config,copy.deepcopy(self.task),step,self.result('passed',[self.failed]),self.current)

    def test_lifecycle_failure_does_not_admit_or_block_retry(self):
        before=read(self.directory/'run.json');task_before=read(self.directory/'tasks'/ (self.task['id']+'.json'))
        with patch.dict(os.environ,CODEX_THREAD_ID='parent'),patch('ad_recovery.dependency_check'),patch('ad_recovery.agent',side_effect=self.lifecycle),patch('ad_recovery.memory',side_effect=Refusal('helper failed')):
            with self.assertRaisesRegex(Refusal,'helper failed'):recover_handoff(self.directory,self.step_id,self.report)
        self.assertEqual(read(self.directory/'run.json'),before)
        self.assertEqual(read(self.directory/'tasks'/ (self.task['id']+'.json')),task_before)
        self.assertFalse((self.folder/'outcome.json').exists())
        self.assertFalse((self.folder/'recovery.json').exists())
        self.assertTrue(list(self.folder.glob('recovery-attempt-*.json')))
        self.recover()

    def test_late_helper_boundary_mutation_refuses_before_canonical_admission(self):
        before=read(self.directory/'run.json');task_path=self.directory/'tasks'/ (self.task['id']+'.json');task_before=read(task_path)
        def mutate_after_completion(*args):
            (self.project/'src/product.py').write_text('VALUE = 3\n')
            return {'state':'DONE'}
        with patch.dict(os.environ,CODEX_THREAD_ID='parent'),patch('ad_recovery.dependency_check'),patch('ad_recovery.agent',side_effect=self.lifecycle),patch('ad_recovery.memory',side_effect=mutate_after_completion):
            with self.assertRaisesRegex(Refusal,'Late source drift'):recover_handoff(self.directory,self.step_id,self.report)
        lifecycle_receipts=list(self.folder.glob('recovery-lifecycle-*.json'))
        self.assertEqual(len(lifecycle_receipts),1)
        self.assertEqual(load(lifecycle_receipts[0])['completion']['state'],'DONE')
        self.assertEqual(read(self.directory/'run.json'),before)
        self.assertEqual(read(task_path),task_before)
        self.assertFalse((self.folder/'outcome.json').exists())
        self.assertFalse((self.folder/'recovery.json').exists())
        self.assertTrue(list(self.folder.glob('recovery-attempt-*.json')))

    def test_late_helper_boundary_evidence_mutation_refuses_before_canonical_admission(self):
        def mutate_after_completion(*args):
            write(self.folder/'work/final.txt',{**self.original,'summary':'late mutation'})
            return {'state':'DONE'}
        with patch.dict(os.environ,CODEX_THREAD_ID='parent'),patch('ad_recovery.dependency_check'),patch('ad_recovery.agent',side_effect=self.lifecycle),patch('ad_recovery.memory',side_effect=mutate_after_completion):
            with self.assertRaisesRegex(Refusal,'Late original evidence drift'):recover_handoff(self.directory,self.step_id,self.report)
        self.assertFalse((self.folder/'outcome.json').exists())
        self.assertFalse((self.folder/'recovery.json').exists())
