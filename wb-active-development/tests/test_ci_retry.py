"""Unchanged candidate retry admission with synthetic native provenance only."""
import copy,json,os,unittest
from pathlib import Path
from unittest.mock import patch
import test_controls as fixtures
from ad_common import Refusal,digest,inventory,load,read,write
from ad_ci_retry import prepare_ci_retry,retry_ci
import ad_run as run

class CIRetry(unittest.TestCase):
    result=fixtures.Controls.result
    def setUp(self):
        fixtures.Controls.setUp(self)
        self.base=Path(self.config['workspace']);store=self.base/'agents';store.mkdir()
        self.config.update(agent_store=str(store),parent_thread='parent',profile='selected',roles={r:r for r in ['manager','qa','development','ci']},profile_selection=dict(parent_thread='parent',profile='selected',confirmation='original user selection',confirmed_at_utc='2026-01-01',source_locator='bindings.json:parent'))
        (self.base/'.codex').mkdir();write(self.base/'.codex/session-protocols.json',dict(bindings='bindings.json'))
        self.bindings=dict(bindings={'parent':dict(profile='selected',confirmation='original user selection',confirmed_at_utc='2026-01-01'),'continuation':dict(profile='selected',confirmation='actual user transition',confirmed_at_utc='2026-01-02')})
        write(self.base/'bindings.json',self.bindings)
        self.request='requests/R-recover/record.json';self.record_path=self.base/self.request;self.record_path.parent.mkdir(parents=True)
        raw='Resume this same project and its current stage.\n';write(self.record_path.parent/'original.txt',raw)
        self.record=dict(schema='wb.user-request-record.v1',id='R-recover',historical=False,captured_at='2026-01-02',source=dict(role='user',kind='runtime_supplied_user_message',thread_id='continuation',key='actual-live-source',locator='runtime role:user'),original=dict(state='exact',path='requests/R-recover/original.txt',bytes=len(raw.encode()),sha256=digest(raw.encode())))
        write(self.record_path,self.record)
        self.actors={r:self.actor(r) for r in ['manager','qa','development','ci']}
        self.state.update(manager=self.actors['manager'],id='isolated-test',requested='pause',status='paused')
        self.task.update(stage='new',source_versions=self.state['expected_sources'])
        self.outcomes=[];self.contexts=[];self.folders=[]
        self.add_step('qa','finding',['observed test defect'],1)
        (self.project/'src/product.py').write_text('VALUE = 2\n')
        self.add_step('development','implemented',['fixed actual defect'],2,source_before=self.outcomes[-1]['source_after'])
        self.add_step('ci','failed',['Harness failed; no new product defect established'],3)
        self.current=inventory(self.config);self.state['expected_sources']=self.current
        self.stale_id='check-'+'f'*32
        self.stale_folder=self.folders[-1]/'checks'/self.stale_id;self.stale_folder.mkdir()
        self.state['active_checks']={self.stale_id:dict(step_id=self.outcomes[-1]['id'],process=dict(pid=99999999,start_ticks='1',boot_id='previous-boot',argv_sha256='a'*64))}
        self.save_state();self.report=self.directory/'scratch/report.json'
        self.repin()

    def actor(self,role):
        folder=Path(self.config['agent_store'])/role/'instances/000001';folder.mkdir(parents=True)
        write(folder/'snapshot.json',dict(name=role,persona=dict(purpose='synthetic test')))
        return dict(name=role,id=1,caller='isolated-test' if role=='manager' else 'manager-thread',thread_id=role+'-thread',bound=True,bootstrapped=True,instance_path=str(folder),snapshot_path=str(folder/'snapshot.json'),snapshot_sha256=digest(read(folder/'snapshot.json')))

    def add_step(self,role,status,findings,index,source_before=None):
        ident='step-'+str(index);folder=self.directory/'steps'/ident;(folder/'checks').mkdir(parents=True);(folder/'work').mkdir();(folder/'scratch').mkdir()
        before=source_before or inventory(self.config)
        step=dict(id=ident,task_id=self.task['id'],role=role,actor=self.actors[role],source_before=before,process=None,start_utc='2026-01-01T00:00:0'+str(index*2))
        context=dict(run_dir=str(self.directory),step_id=ident,task=copy.deepcopy(self.task),role=role,parent_manager_thread='manager-thread',source_versions=before,project=self.config['project'],protected_paths=self.config['protected_paths'],authority_reference=self.config['authorization_source'])
        check='check-'+str(index)*32;p=folder/'checks'/check;p.mkdir()
        for stream in ['stdout','stderr']:write(p/(stream+'.log'),'')
        current=inventory(self.config)
        write(p/'receipt.json',dict(id=check,step_id=ident,task_id=self.task['id'],role=role,native_thread_id=self.actors[role]['thread_id'],process=None,exit_code=1 if role in ['qa','ci'] else 0,expected_exit=0,matched_expected_exit=role=='development',interrupted=None,sources_before=current,sources_after=current,stdout_sha256=digest(b''),stderr_sha256=digest(b'')))
        result=self.result(status,[check],findings);result['evidence']=[str(folder/'scratch/report.org')];write(folder/'scratch/report.org','Synthetic owned evidence\n')
        write(folder/'step.json',step);write(folder/'context.json',context);write(folder/'work/final.txt',result)
        write(folder/'work/receipt.json',dict(phase='work',thread_id=self.actors[role]['thread_id'],turn_completed=True,exit_code=0,process_reaped=True,process=None,events=[dict(type='thread.started',thread_id=self.actors[role]['thread_id']),dict(type='turn.completed')]))
        self.task,outcome=run.admit_result(self.directory,self.config,self.task,step,result,current);outcome['end_utc']='2026-01-01T00:00:0'+str(index*2+1)
        write(folder/'outcome.json',outcome);self.outcomes.append(outcome);self.contexts.append(context);self.folders.append(folder)

    def save_state(self):
        write(self.directory/'config.json',self.config);write(self.directory/'run.json',self.state);write(self.directory/'tasks'/(self.task['id']+'.json'),self.task)

    def lifecycle(self,config,action,name,*args):
        self.assertEqual(action,'status')
        a=self.actors[name];return dict(instances=[dict(id=a['id'],caller=a['caller'],runtime_agent=a['thread_id'],state='PARKED' if name=='manager' else 'DONE')])

    def patches(self):
        from contextlib import ExitStack
        stack=ExitStack();stack.enter_context(patch.dict(os.environ,CODEX_THREAD_ID='continuation'));stack.enter_context(patch('ad_ci_retry.dependency_check'));stack.enter_context(patch('ad_ci_retry.agent',side_effect=self.lifecycle));return stack

    def repin(self):
        with self.patches():self.prepared=prepare_ci_retry(self.directory,self.task['id'],self.request,'Inspected harness failure; retry exact unchanged candidate','Fresh CI then original QA; no acceptance')
        write(self.report,self.prepared)

    def retry(self):
        with self.patches():return retry_ci(self.directory,self.task['id'],self.report)

    def refusal(self,pattern=None):
        before=read(self.directory/'tasks'/(self.task['id']+'.json'));state_before=read(self.directory/'run.json')
        with self.assertRaisesRegex((Refusal,OSError),pattern or '.*'):self.retry()
        self.assertEqual(read(self.directory/'tasks'/(self.task['id']+'.json')),before);self.assertEqual(read(self.directory/'run.json'),state_before)
        self.assertFalse((self.folders[-1]/'ci-retry.json').exists())

    def edit(self,path,changes):
        value=load(path);value.update(changes);write(path,value)

    def test_success_changes_only_stage_and_creates_receipts_preserving_all_originals(self):
        originals={p:read(p) for p in self.directory.rglob('*') if p.is_file() and p.name not in {'record.lock','worker.lock'}}
        result=self.retry();self.assertEqual(result['stage'],'implemented')
        path=self.directory/'tasks'/(self.task['id']+'.json');expected={**self.task,'stage':'implemented'};self.assertEqual(load(path),expected)
        for p,raw in originals.items():
            if p!=path:self.assertEqual(read(p),raw)
        self.assertEqual(list(self.stale_folder.iterdir()),[])
        self.assertEqual(load(self.directory/'run.json')['active_checks'],self.state['active_checks'])
        self.assertEqual(load(result['receipt'])['report'],self.prepared)
        with self.assertRaises(Refusal):self.retry()

    def test_prepare_has_no_admission_or_native_side_effect(self):
        self.assertEqual(load(self.directory/'tasks'/(self.task['id']+'.json')),self.task)
        self.assertFalse((self.folders[-1]/'ci-retry.json').exists())
        self.assertFalse(list(self.folders[-1].glob('ci-retry-attempt-*')))

    def test_foreign_actual_thread_refuses(self):
        with self.patches(),patch.dict(os.environ,CODEX_THREAD_ID='foreign'):
            with self.assertRaisesRegex(Refusal,'actual CODEX_THREAD_ID'):retry_ci(self.directory,self.task['id'],self.report)

    def test_foreign_profile_and_original_lineage_refuse(self):
        for who,key,value in [('continuation','profile','foreign'),('parent','confirmation','forged selection')]:
            b=copy.deepcopy(self.bindings);b['bindings'][who][key]=value;write(self.base/'bindings.json',b);self.refusal('Profile|lineage')

    def test_missing_foreign_nonuser_historical_and_changed_request_refuse(self):
        for changes in [dict(historical=True),dict(source={**self.record['source'],'thread_id':'foreign'}),dict(source={**self.record['source'],'role':'assistant'}),dict(source={**self.record['source'],'kind':'copied_summary'}),dict(original={**self.record['original'],'state':'summary'})]:
            write(self.record_path,{**self.record,**changes});self.refusal('provenance|exact original')
        write(self.record_path,self.record);write(self.record_path.parent/'original.txt','changed');self.refusal('original/hash')
        self.record_path.unlink();self.refusal()

    def test_live_worker_manager_role_or_check_refuses(self):
        with self.patches(),patch('ad_ci_retry.alive',return_value=True):
            with self.assertRaisesRegex(Refusal,'quiescence'):retry_ci(self.directory,self.task['id'],self.report)
        self.state['active_steps']={'step-other':dict(process=None)};self.save_state();self.refusal('quiescence')

    def test_source_drift_and_bad_flags_refuse(self):
        (self.project/'src/product.py').write_text('VALUE = 3\n');self.refusal('candidate/source')
        (self.project/'src/product.py').write_text('VALUE = 2\n')
        for key,value in [('implemented',False),('integrated',True),('automated_verified',True),('workflow_verified',True),('researcher_accepted',True),('stage','integrated')]:
            write(self.directory/'tasks'/(self.task['id']+'.json'),{**self.task,key:value});self.refusal('ci-failed')

    def test_wrong_dev_ci_or_latest_pass_refuses(self):
        for key in ['development_step','failed_ci_step']:
            write(self.report,{**self.prepared,key:'step-older'});self.refusal('exact latest')
        write(self.report,self.prepared)
        self.edit(self.folders[-1]/'outcome.json',dict(result=self.result('passed')));self.refusal('exact latest')

    def test_stale_or_reordered_evidence_refuses(self):
        path=self.folders[-1]/'context.json';c=load(path)
        for changes in [dict(parent_manager_thread='foreign'),dict(task={**c['task'],'steps':[]}),dict(source_versions={'foreign':'source'})]:
            write(path,{**c,**changes});self.refusal('provenance')
        write(path,c);self.edit(self.folders[-1]/'step.json',dict(start_utc='2025'));self.refusal('time provenance')

    def test_foreign_actor_lifecycle_and_native_receipt_refuse(self):
        with self.patches(),patch('ad_ci_retry.agent',return_value=dict(instances=[])):
            with self.assertRaisesRegex(Refusal,'lifecycle'):retry_ci(self.directory,self.task['id'],self.report)
        p=self.folders[-1]/'work/receipt.json';native=load(p)
        for changes in [dict(thread_id='foreign'),dict(exit_code=True),dict(process_reaped=False),dict(events=list(reversed(native['events'])))]:
            write(p,{**native,**changes});self.refusal('native|Native')

    def test_interrupted_and_legacy_negative_exits_are_not_ci_failures(self):
        path=next((self.folders[-1]/'checks').glob('*/receipt.json'))
        receipt=load(path)
        for marker,code in [('signal',-15),(None,-15),('stop',-15),('timeout',1),('stop',0)]:
            with self.subTest(marker=marker,code=code):
                write(path,{**receipt,'exit_code':code,'interrupted':marker})
                with self.assertRaisesRegex(Refusal,'Interrupted CI'):
                    self.repin()
                self.refusal('Interrupted CI')
        write(path,{**receipt,'exit_code':1,'interrupted':'signal'})
        self.refusal('Malformed')
        write(path,receipt)
        self.repin()
        self.assertEqual('implemented',self.retry()['stage'])

    def test_uncited_failure_cannot_justify_retry(self):
        path=next((self.folders[-1]/'checks').glob('*/receipt.json'))
        receipt=load(path)
        other='check-'+'a'*32
        folder=path.parent.parent/other
        folder.mkdir()
        for stream in ('stdout','stderr'):
            write(folder/(stream+'.log'),'')
        write(folder/'receipt.json',{**receipt,'id':other})
        write(path,{**receipt,'exit_code':0,'matched_expected_exit':True})
        with self.assertRaisesRegex(Refusal,'Honest failed CI'):
            self.repin()
        self.refusal('Honest failed CI')

    def test_malformed_and_forged_check_refuses(self):
        p=next((self.folders[-1]/'checks').glob('*/receipt.json'));r=load(p)
        for changes in [dict(exit_code=True),dict(expected_exit=True),dict(matched_expected_exit=1),dict(matched_expected_exit=True),dict(native_thread_id='foreign'),dict(sources_after={'old':'edition'})]:
            write(p,{**r,**changes});self.refusal('receipt|evidence')
        write(p,r);write(p.parent/'stdout.log','tampered');self.refusal('output hash')

    def test_unaccounted_stale_folder_refuses(self):
        write(self.stale_folder/'partial.log','retained partial');self.refusal('empty stale')

    def test_unreported_original_edit_refuses(self):
        write(self.folders[-1]/'scratch/report.org','edited after review');self.refusal('original CI retry evidence pins')

    def test_report_path_exclusion_symlink_and_escape_refuse(self):
        with self.patches():
            with self.assertRaisesRegex(Refusal,'outside'):retry_ci(self.directory,self.task['id'],self.base/'elsewhere.json')
        link=self.directory/'scratch/link.json';link.symlink_to(self.report)
        with self.patches():
            with self.assertRaisesRegex(Refusal,'Symlink'):retry_ci(self.directory,self.task['id'],link)
        self.config['exclusions']=[str(self.record_path.parent)];write(self.directory/'config.json',self.config);self.refusal('Excluded')

    def test_late_dependency_source_or_evidence_drift_retains_partial_attempt(self):
        original=read(self.directory/'tasks'/(self.task['id']+'.json'))
        for mode in ['dependency','source','evidence']:
            calls=[]
            def late(config):
                calls.append(1)
                if len(calls)==2:
                    if mode=='dependency':raise Refusal('late dependency changed')
                    if mode=='source':(self.project/'src/product.py').write_text('VALUE = 3\n')
                    else:write(self.folders[-1]/'scratch/report.org','late edit')
            with self.patches(),patch('ad_ci_retry.dependency_check',side_effect=late):
                with self.assertRaisesRegex(Refusal,'late dependency|Late source'):retry_ci(self.directory,self.task['id'],self.report)
            self.assertEqual(read(self.directory/'tasks'/(self.task['id']+'.json')),original)
            self.assertFalse((self.folders[-1]/'ci-retry.json').exists());self.assertTrue(list(self.folders[-1].glob('ci-retry-attempt-*')))
            (self.project/'src/product.py').write_text('VALUE = 2\n');write(self.folders[-1]/'scratch/report.org','Synthetic owned evidence\n')

    def test_create_only_marker_prevents_repeated_admission(self):
        write(self.folders[-1]/'ci-retry.json',dict(retained='prior partial admission'),exclusive=True);self.refusal_marker()

    def refusal_marker(self):
        before=read(self.directory/'tasks'/(self.task['id']+'.json'))
        with self.assertRaisesRegex(Refusal,'Repeated/conflicting'):self.retry()
        self.assertEqual(read(self.directory/'tasks'/(self.task['id']+'.json')),before)

if __name__=='__main__':unittest.main()
