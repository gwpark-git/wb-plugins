"""Independent partial readmission, using a genuine installed lifecycle helper."""
import copy,importlib.util,json,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
import test_controls as fixtures
from ad_common import Refusal,digest,inventory,load,read,write
from ad_native import agent
from ad_recovery import readmit_verification
import ad_run as run

COLLECTION = Path(__file__).resolve().parents[2]
HELPER = Path(os.environ.get("WB_AGENT_PROFILES_HELPER", COLLECTION / "wb-agent-profiles/scripts/agent_profiles.py"))
ORIGINAL_ADMISSION = Path(os.environ["WB_LEGACY_ADMISSION_HELPER"]) if os.environ.get("WB_LEGACY_ADMISSION_HELPER") else None

@unittest.skipUnless(HELPER.is_file(),'genuine existing helper not available; no automatic installation')
class Readmission(unittest.TestCase):
    def setUp(self):
        fixtures.Controls.setUp(self)
        self.config.update(profile_selection={'parent_thread':'parent'},roles={'ci':'P-test-ci','qa':'P-test-qa'},agent_store=str(self.directory/'actors'),agent_helper=str(HELPER))
        write(self.directory/'config.json',self.config)
        self.state.update(requested='pause',status='paused');write(self.directory/'run.json',self.state)
        # Genuine helper Store creates only this test's isolated local store.
        spec=importlib.util.spec_from_file_location('readmission_lifecycle',HELPER);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        store=module.Store(Path(self.config['agent_store']),create=True)
        self.addCleanup(store.close)
        self.task.update(stage='verification-failed',implemented=True,integrated=True,automated_verified=True,source_versions=self.state['expected_sources'],steps=['step-ci','step-partial'])
        self.actors={}
        for role in ['ci','qa']:
            name='P-test-'+role;store.create(name,{'purpose':'Synthetic readmission only'})
            instance=store.invoke(name,'manager','synthetic assignment',runtime_agent=role+'-actor');path=Path(instance['instance_path'])
            store.note(name,instance['id'],'manager','Completed isolated synthetic outcome',['synthetic native receipt']);store.set_state(name,instance['id'],'manager','DONE')
            self.actors[role]=dict(name=name,id=instance['id'],caller='manager',thread_id=role+'-actor',bound=True,bootstrapped=True,instance_path=str(path),snapshot_path=str(path/'snapshot.json'),snapshot_sha256=digest(read(path/'snapshot.json')))
        self.task['qa_actor']=self.actors['qa'];write(self.directory/'tasks/task-000001.json',self.task)
        self.outcomes={}
        for ident,role,status in [('step-ci','ci','passed'),('step-partial','verify','partial')]:
            actor=self.actors['ci' if role=='ci' else 'qa'];folder=self.directory/'steps'/ident
            (folder/'work').mkdir(parents=True);(folder/'checks').mkdir();(folder/'scratch').mkdir()
            evidence=folder/'scratch/REPORT.org';write(evidence,'Original '+status+' report')
            check='check-'+('a' if role=='ci' else 'b')*32;p=folder/'checks'/check;p.mkdir()
            for stream in ['stdout','stderr']:write(p/(stream+'.log'),'')
            write(p/'receipt.json',dict(id=check,step_id=ident,task_id=self.task['id'],role=role,native_thread_id=actor['thread_id'],sources_before=self.state['expected_sources'],sources_after=self.state['expected_sources'],exit_code=0,expected_exit=0,matched_expected_exit=True,interrupted=None,stdout_sha256=digest(b''),stderr_sha256=digest(b'')))
            result=dict(status=status,summary='Synthetic '+status,evidence=[str(evidence)],checks=[check],findings=[],next_action='Independent acceptance remains open')
            step=dict(id=ident,task_id=self.task['id'],role=role,actor=actor,status='work',process=None,source_before=self.state['expected_sources'])
            write(folder/'step.json',step);write(folder/'work/final.txt',result)
            write(folder/'context.json',dict(step_id=ident,role=role,parent_manager_thread='manager',source_versions=self.state['expected_sources'],task={'id':self.task['id']}))
            write(folder/'work/receipt.json',dict(phase='work',thread_id=actor['thread_id'],turn_completed=True,exit_code=0,process_reaped=True,events=[{'type':'thread.started','thread_id':actor['thread_id']},{'type':'turn.started'},{'type':'turn.completed'}]))
            outcome={**step,'status':'recorded','result':result,'source_after':self.state['expected_sources'],'changed_files':[]};write(folder/'outcome.json',outcome);self.outcomes[ident]=outcome
        self.report=self.directory/'scratch/readmit.json';self.repin()

    def repin(self):
        paths=[self.directory/'config.json',self.directory/'run.json',self.directory/'tasks/task-000001.json']
        for ident in self.task['steps']:
            folder=self.directory/'steps'/ident;paths.append(folder/'outcome.json')
            if ident in ['step-ci','step-partial']:
                paths.extend(folder/p for p in ['step.json','context.json','work/receipt.json','work/final.txt','scratch/REPORT.org'])
                actor=self.actors['ci' if ident=='step-ci' else 'qa'];paths.append(Path(actor['snapshot_path']))
                for child in (folder/'checks').iterdir():paths.extend(child/p for p in ['receipt.json','stdout.log','stderr.log'])
        pins={str(p.relative_to(self.directory)):digest(read(p)) for p in paths}
        write(self.report,dict(schema='wb.active-development.verification-readmission.v1',source_versions=inventory(self.config),reason='Supplemental independent evidence available; preserve original PARTIAL',next_action='Independent verify must execute again',original_sha256=pins))

    def invoke(self):
        with patch.dict(os.environ,CODEX_THREAD_ID='parent'),patch('ad_recovery.dependency_check'):
            return readmit_verification(self.directory,self.task['id'],self.report)

    @unittest.skipUnless(ORIGINAL_ADMISSION is not None and ORIGINAL_ADMISSION.is_file(), 'historical 0.1.2 admission helper is unavailable')
    def test_original_installed_refusal_then_readmission_reopens_existing_delegate(self):
        spec=importlib.util.spec_from_file_location('original_admission',ORIGINAL_ADMISSION);original=importlib.util.module_from_spec(spec);spec.loader.exec_module(original)
        state=load(self.directory/'run.json');state['requested']='run';write(self.directory/'run.json',state)
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(original,'dependency_check'):
            with self.assertRaisesRegex(Refusal,'stage does not permit'):original.role_delegate(self.directory,self.task['id'],'verify',self.instruction)
        state['requested']='pause';write(self.directory/'run.json',state);self.repin()
        raw={p:read(p) for p in self.directory.glob('steps/*/outcome.json')};actor_status=agent(self.config,'status','P-test-qa')
        result=self.invoke();self.assertEqual(result['stage'],'integrated')
        task=load(self.directory/'tasks/task-000001.json');self.assertFalse(task['workflow_verified']);self.assertFalse(task['researcher_accepted'])
        for p,data in raw.items():self.assertEqual(read(p),data)
        self.assertEqual(agent(self.config,'status','P-test-qa'),actor_status)
        state['requested']='run';write(self.directory/'run.json',state)
        class EnteredExistingNative(Exception):pass
        class FakeNative:
            def __init__(self,*args):pass
            def phase(self,*args):raise EnteredExistingNative('Existing original verify admission reached native boundary')
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(original,'dependency_check'),patch.object(original,'agent'),patch.object(original,'memory'),patch.object(original,'Native',FakeNative):
            with self.assertRaises(EnteredExistingNative):original.role_delegate(self.directory,self.task['id'],'verify',self.instruction)
        # No native/provider invocation occurred; original installed gate was exercised.

    def test_refuses_stale_source_without_writes(self):
        before=read(self.directory/'tasks/task-000001.json');(self.project/'src/product.py').write_text('VALUE=3\n')
        with self.assertRaisesRegex(Refusal,'source edition'):self.invoke()
        self.assertEqual(read(self.directory/'tasks/task-000001.json'),before)

    def test_refuses_failed_not_partial_missing_ci_and_wrong_task(self):
        p=self.directory/'steps/step-partial/outcome.json';o=copy.deepcopy(self.outcomes['step-partial']);o['result']['status']='failed';write(p,o);self.repin()
        with self.assertRaisesRegex(Refusal,'PARTIAL'):self.invoke()
        write(p,self.outcomes['step-partial']);p=self.directory/'steps/step-ci/outcome.json';o=copy.deepcopy(self.outcomes['step-ci']);o['result']['status']='failed';write(p,o);self.repin()
        with self.assertRaisesRegex(Refusal,'successful CI'):self.invoke()
        write(p,self.outcomes['step-ci']);task={**self.task,'steps':['step-partial']};write(self.directory/'tasks/task-000001.json',task);self.repin()
        with self.assertRaisesRegex(Refusal,'successful CI'):self.invoke()
        task={**self.task,'id':'foreign'};write(self.directory/'tasks/task-000001.json',task);self.repin()
        with self.assertRaisesRegex(Refusal,'integrated task'):self.invoke()

    def test_wrong_caller_unaccounted_jobs_repeat_and_evidence_change_refuse(self):
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'):
            with self.assertRaisesRegex(Refusal,'actual configured parent'):readmit_verification(self.directory,self.task['id'],self.report)
        state=load(self.directory/'run.json');state['active_steps']={'unknown':{}};write(self.directory/'run.json',state)
        with self.assertRaisesRegex(Refusal,'quiescence'):self.invoke()
        state['active_steps']={};write(self.directory/'run.json',state);self.repin()
        p=self.directory/'steps/step-partial/scratch/REPORT.org';write(p,'Changed original report')
        with self.assertRaisesRegex(Refusal,'evidence pins'):self.invoke()
        self.repin();self.invoke()
        with self.assertRaisesRegex(Refusal,'integrated task'):self.invoke()

    def test_late_source_race_during_genuine_helper_status_refuses(self):
        original_agent=agent
        def changed(config,*args):
            result=original_agent(config,*args);(self.project/'src/product.py').write_text('VALUE=99\n');return result
        before=read(self.directory/'tasks/task-000001.json')
        with patch('ad_recovery.agent',side_effect=changed):
            with self.assertRaisesRegex(Refusal,'Late source/evidence'):self.invoke()
        self.assertEqual(read(self.directory/'tasks/task-000001.json'),before)
        self.assertFalse((self.directory/'steps/step-partial/verification-readmission.json').exists())

    def test_failed_foreign_missing_receipts_and_actor_identity_refuse(self):
        path=next((self.directory/'steps/step-ci/checks').glob('*/receipt.json'));receipt=load(path)
        write(path,{**receipt,'exit_code':1,'matched_expected_exit':False});self.repin()
        with self.assertRaisesRegex(Refusal,'actual successful checks'):self.invoke()
        write(path,{**receipt,'task_id':'foreign'});self.repin()
        with self.assertRaisesRegex(Refusal,'Foreign check'):self.invoke()
        write(path,receipt);self.repin()
        original_agent=agent
        def foreign_actor(config,*args):
            result=original_agent(config,*args)
            result['instances'][0]['runtime_agent']='foreign'
            return result
        with patch('ad_recovery.agent',side_effect=foreign_actor):
            with self.assertRaisesRegex(Refusal,'lifecycle identity'):self.invoke()
        with patch('ad_recovery.alive',return_value=True):
            with self.assertRaisesRegex(Refusal,'quiescence'):self.invoke()
        p=self.directory/'steps/step-ci/work/final.txt';final=load(p);final['checks']=['check-'+'f'*32];write(p,final)
        outcome=copy.deepcopy(self.outcomes['step-ci']);outcome['result']=final;write(p.parent.parent/'outcome.json',outcome);self.repin()
        with self.assertRaisesRegex(Refusal,'Missing actual'):self.invoke()

    def test_existing_marker_refuses_conflicting_stage_restore(self):
        self.invoke()
        write(self.directory/'tasks/task-000001.json',self.task);self.repin()
        with self.assertRaisesRegex(Refusal,'Repeated/conflicting'):self.invoke()

    def test_current_manager_retry_uses_same_gates_without_parent_or_quiescence(self):
        state=load(self.directory/'run.json');state.update(requested='run',status='active');write(self.directory/'run.json',state)
        class EnteredNative(Exception):pass
        class FakeNative:
            def __init__(self,*args):pass
            def phase(self,*args):raise EnteredNative('No actual model call')
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(run,'dependency_check'),patch.object(run,'agent'),patch.object(run,'memory'),patch.object(run,'Native',FakeNative):
            with self.assertRaises(EnteredNative):run.role_delegate(self.directory,self.task['id'],'verify',self.instruction)
        task=load(self.directory/'tasks/task-000001.json');self.assertEqual(task['stage'],'integrated');self.assertFalse(task['workflow_verified']);self.assertFalse(task['researcher_accepted'])
        receipt=load(self.directory/'steps/step-partial/verification-readmission.json');self.assertEqual(receipt['admission_mode'],'actual-manager-retry');self.assertEqual(receipt['operator_thread'],'manager')
        self.assertEqual(load(self.directory/'steps/step-partial/outcome.json')['result']['status'],'partial')

    def test_current_manager_cannot_retry_real_failed_verification(self):
        state=load(self.directory/'run.json');state.update(requested='run',status='active');write(self.directory/'run.json',state)
        p=self.directory/'steps/step-partial/outcome.json';o=copy.deepcopy(self.outcomes['step-partial']);o['result']['status']='failed';write(p,o)
        before=read(self.directory/'tasks/task-000001.json')
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(run,'dependency_check'):
            with self.assertRaisesRegex(Refusal,'PARTIAL'):run.role_delegate(self.directory,self.task['id'],'verify',self.instruction)
        self.assertEqual(read(self.directory/'tasks/task-000001.json'),before)

    def test_exhausted_budget_and_invalid_instruction_refuse_without_any_admission_write(self):
        state=load(self.directory/'run.json');state.update(requested='run',status='active',delegations=self.config['max_delegations']);write(self.directory/'run.json',state)
        task_path=self.directory/'tasks/task-000001.json';marker=self.directory/'steps/step-partial/verification-readmission.json'
        before=read(task_path);run_before=read(self.directory/'run.json')
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(run,'dependency_check'):
            with self.assertRaisesRegex(Refusal,'Delegation budget exhausted'):run.role_delegate(self.directory,self.task['id'],'verify',self.instruction)
        self.assertEqual(read(task_path),before);self.assertEqual(read(self.directory/'run.json'),run_before);self.assertFalse(marker.exists())
        state['delegations']=0;write(self.directory/'run.json',state);run_before=read(self.directory/'run.json');self.instruction.write_text('   ')
        with patch.dict(os.environ,CODEX_THREAD_ID='manager'),patch.object(run,'dependency_check'):
            with self.assertRaisesRegex(Refusal,'Specific assignment instruction'):run.role_delegate(self.directory,self.task['id'],'verify',self.instruction)
        self.assertEqual(read(task_path),before);self.assertEqual(read(self.directory/'run.json'),run_before);self.assertFalse(marker.exists())

    def test_partial_requires_complete_typed_consistent_execution_receipts(self):
        path=next((self.directory/'steps/step-partial/checks').glob('*/receipt.json'));original=load(path)
        variants=[]
        for key in ['exit_code','expected_exit','matched_expected_exit','interrupted']:
            v=dict(original);del v[key];variants.append(v)
        for edits in [{'exit_code':False},{'expected_exit':True},{'matched_expected_exit':1},{'interrupted':False},{'matched_expected_exit':False},{'exit_code':1,'matched_expected_exit':True}]:variants.append({**original,**edits})
        task_path=self.directory/'tasks/task-000001.json';before=read(task_path)
        for receipt in variants:
            write(path,receipt);self.repin()
            with self.subTest(receipt=receipt):
                with self.assertRaisesRegex(Refusal,'execution receipt|contradicts actual execution'):self.invoke()
                self.assertEqual(read(task_path),before);self.assertFalse((self.directory/'steps/step-partial/verification-readmission.json').exists())
        # Honest failed product/harness execution remains partial evidence, never a pass.
        write(path,{**original,'exit_code':1,'matched_expected_exit':False});self.repin();self.invoke()
        self.assertFalse(load(task_path)['workflow_verified']);self.assertFalse(load(task_path)['researcher_accepted'])
        self.assertEqual(load(path)['exit_code'],1)
