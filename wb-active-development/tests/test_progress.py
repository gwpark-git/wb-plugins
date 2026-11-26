"""Public fresh config/start route with inert helper/launch boundaries only."""
import copy,json,os,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ad_run as run
from ad_common import Refusal,digest,encoded,inventory,load,progress_mode,read,write
from ad_native import qualify_terminal

class FreshProgress(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.project=self.base/'project';(self.project/'src').mkdir(parents=True)
        (self.project/'src/product.py').write_text('INPUT = 1\n')
        (self.base/'.codex').mkdir();write(self.base/'.codex/session-protocols.json',{'bindings':'bindings.json','excluded_paths':[]})
        write(self.base/'bindings.json',{'bindings':{'parent':{'profile':'fixture','confirmation':'explicit fixture','confirmed_at_utc':'2026-11-23T12:00:00+00:00'}}})
        self.authority=self.base/'authority.org';self.authority.write_text('Explicit synthetic software progress authority. No native execution.\n')
        for name in ('agent.py','session.py','codex'): (self.base/name).write_text('# inert fixture dependency\n')
        (self.base/'profiles').mkdir()
        self.raw=dict(schema='wb.active-development.config.v1',workspace=str(self.base),project='project',
                      parent_thread='parent',profile='fixture',agent_store='profiles',agent_helper=str(self.base/'agent.py'),
                      session_helper=str(self.base/'session.py'),codex=str(self.base/'codex'),write_paths=['src'],
                      protected_paths=[],policy_paths=['authority.org'],authorization_source='Exact owned fixture authority',
                      objective='Finite synthetic storage validation',max_run_seconds=1,native_turn_seconds=1,check_seconds=1,
                      execution_policy={'mode':'progress','authority':{'path':'authority.org','sha256':digest(read(self.authority))}})
        self.path=self.base/'input.json';self.launches=[];self.count=0
    def normalized(self,raw=None):
        write(self.path,raw or self.raw)
        with patch.object(run.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='fixture-native-version')):
            return run.config_input(self.path)
    def begin(self,raw=None):
        config=self.normalized(raw)
        def allocate(config,role,caller,task):
            self.count+=1;instance=self.base/'profiles'/('instance'+str(self.count));instance.mkdir()
            return dict(instance_path=str(instance),name='P-ActiveManager',id=self.count,caller=caller,
                        thread_id='manager',bound=True,bootstrapped=True)
        def launch(directory):
            current=run.get_config(directory)
            if current.get('execution_policy',{}).get('mode')=='progress':
                self.assertTrue(progress_mode(current))
                receipt=load(current['execution_policy']['authority_receipt'],4_000_000)
                self.assertEqual(receipt['new_config'],current);self.assertEqual(receipt['run_id'],load(directory/'run.json')['id'])
            self.launches.append(directory)
        with patch.object(run,'initialize'),patch.object(run,'dependency_check'),patch.object(run,'allocate',side_effect=allocate),patch.object(run,'launch_worker',side_effect=launch):
            run.start(config)
        return self.launches[-1]
    def test_fresh_public_start_owns_receipt_before_launch(self):
        directory=self.begin();config=run.get_config(directory);receipt=load(directory/'progress-authority.json',4_000_000)
        self.assertEqual(receipt['schema'],'wb.active-development.progress-start.v1')
        self.assertEqual(receipt['config_sha256'],digest(encoded(config)))
        self.assertEqual(receipt['initial_sources'],inventory(config))
        self.assertNotIn('original_config_backup',receipt)
        second=self.begin();self.assertNotEqual(second,directory)
        self.assertNotEqual(load(second/'run.json')['id'],load(directory/'run.json')['id'])
    def test_removed_or_fixed_policy_cannot_escape_fresh_origin(self):
        for policy in ('remove',None,{}, {'mode':'fixed'}):
            with self.subTest(policy=policy):
                directory=self.begin();config=load(directory/'config.json')
                if policy=='remove':config.pop('execution_policy')
                else:config['execution_policy']=policy
                config['objective']='Changed objective must still refuse'
                write(directory/'config.json',config)
                with self.assertRaisesRegex(Refusal,'removed or downgraded'):run.get_config(directory)
    def test_origin_and_canonical_receipt_guards_are_independent(self):
        for kind in ('origin-removed','origin-path','origin-run','origin-hash','receipt-changed','receipt-missing','all-selectors-removed'):
            with self.subTest(kind=kind):
                directory=self.begin();state=load(directory/'run.json');receipt=directory/'progress-authority.json'
                if kind in ('origin-removed','all-selectors-removed'):state.pop('origin')
                elif kind=='origin-path':state['origin']['receipt_path']=str(directory/'borrowed.json')
                elif kind=='origin-run':state['origin']['run_id']='another-run'
                elif kind=='origin-hash':state['origin']['receipt_sha256']='0'*64
                elif kind=='receipt-changed':
                    value=load(receipt,4_000_000);value['created_at']='tampered';write(receipt,value)
                write(directory/'run.json',state)
                if kind=='all-selectors-removed':
                    config=load(directory/'config.json');config.pop('execution_policy');config.pop('progress_authority')
                    write(directory/'config.json',config)  # Canonical receipt still reveals the fresh origin.
                if kind=='receipt-missing':
                    original=run.read
                    def missing(path,*args,**kwargs):
                        if Path(path)==receipt:raise FileNotFoundError('Synthetic missing receipt, original preserved')
                        return original(path,*args,**kwargs)
                    with patch.object(run,'read',side_effect=missing),self.assertRaisesRegex(Refusal,'missing or unreadable'):run.get_config(directory)
                else:
                    with self.assertRaises(Refusal):run.get_config(directory)
    def test_genuine_fixed_and_legacy_recovery_receipts_remain_compatible(self):
        raw=copy.deepcopy(self.raw);raw.pop('execution_policy');directory=self.begin(raw)
        config=run.get_config(directory);state=load(directory/'run.json')
        self.assertNotIn('origin',state);self.assertFalse(progress_mode(config))
        # Synthetic genuine existing-run C receipt shape, not any old GUI file.
        backup=directory/'scratch/fixed-config-before.json';write(backup,config)
        policy={'mode':'progress','estimates':'advisory','elapsed_termination':False,'no_output_is_stall':False}
        receipt=directory/'scratch/legacy-progress-policy.json'
        config['execution_policy']={**policy,'authority_receipt':str(receipt),'run_id':state['id']}
        write(receipt,{'schema':'wb.active-development.progress-policy.v1','run_id':state['id'],
                       'policy':policy,'new_config':config,'original_config_backup':str(backup),
                       'original_config_sha256':digest(read(backup))})
        write(directory/'config.json',config)
        self.assertTrue(progress_mode(run.get_config(directory)))
    def test_changed_authority_and_borrowed_raw_receipt_refuse(self):
        self.authority.write_text('changed authority')
        with self.assertRaisesRegex(Refusal,'authority hash'):self.normalized()
        raw=copy.deepcopy(self.raw);raw['execution_policy']={'mode':'progress','authority_receipt':'old-receipt','run_id':'old'}
        with self.assertRaisesRegex(Refusal,'Fresh progress'):self.normalized(raw)
        self.assertFalse(self.launches)
    def test_config_run_initial_source_and_current_authority_tampering_refuse(self):
        for kind in ('config','run','initial-source','authority','controller','run-directory'):
            with self.subTest(kind=kind):
                directory=self.begin();config=load(directory/'config.json')
                if kind=='config':config['objective']='changed';write(directory/'config.json',config)
                elif kind=='run':state=load(directory/'run.json');state['id']='old';write(directory/'run.json',state)
                elif kind=='initial-source':write(directory/'scratch/initial-sources.json',{'forged':'source'})
                elif kind=='authority':
                    original=read(self.authority);self.authority.write_text('changed current authority')
                else:
                    receipt=load(directory/'progress-authority.json',4_000_000)
                    if kind=='controller':
                        name=next(iter(config['runtime_pins']));config['runtime_pins'][name]='0'*64
                        receipt['new_config']=config;receipt['config_sha256']=digest(encoded(config));write(directory/'config.json',config)
                    else:receipt['run_dir']=str(self.base)
                    write(directory/'progress-authority.json',receipt)
                with self.assertRaises(Refusal):run.get_config(directory)
                if kind=='authority':self.authority.write_bytes(original)
    def test_progress_past_deadline_preserves_scope_stop_pause_and_fixed_default(self):
        directory=self.begin();config=run.get_config(directory);state=load(directory/'run.json');state['deadline_unix']=-1
        with patch.object(run,'dependency_check'):
            self.assertEqual(run.check_scope(state,config),inventory(config))
            for request in ('stop','pause'):
                with self.assertRaisesRegex(Refusal,'control boundary'):run.check_scope({**state,'requested':request},config)
            (self.project/'src/product.py').write_text('INPUT = 2\n')
            with self.assertRaisesRegex(Refusal,'changed outside'):run.check_scope(state,config)
        raw=copy.deepcopy(self.raw);raw.pop('execution_policy');fixed=self.begin(raw)
        self.assertFalse((fixed/'progress-authority.json').exists());config=run.get_config(fixed)
        self.assertFalse(progress_mode(config));state=load(fixed/'run.json');state['deadline_unix']=-1
        with patch.object(run,'dependency_check'),self.assertRaisesRegex(Refusal,'time exhausted'):run.check_scope(state,config)
    def test_manager_tick_ignores_elapsed_but_obeys_pause_and_stop(self):
        directory=self.begin();state=load(directory/'run.json');state['deadline_unix']=-1;write(directory/'run.json',state)
        calls=[]
        class InertNative:
            def __init__(inner,config,actor,folder,*callbacks):inner.tick=callbacks[-1]
            def phase(inner,*args,**kwargs):
                inner.tick();calls.append('past-deadline productive tick')
                run.mutate(directory,lambda s:s.update(requested='pause'))
                inner.tick()
        with patch.object(run,'Native',InertNative),patch.object(run,'memory',return_value={'state':'PARKED'}):
            result=run.manager_worker(directory)
        self.assertEqual(result['status'],'paused');self.assertEqual(calls,['past-deadline productive tick'])
        state=load(directory/'run.json');state.update(requested='stop');write(directory/'run.json',state)
        with patch.object(run,'Native',side_effect=AssertionError('Stop ignored')),patch.object(run,'memory',return_value={'state':'DONE'}):
            self.assertEqual(run.manager_worker(directory)['status'],'stopped')
    def test_progress_check_is_not_elapsed_terminated_but_stop_interrupts(self):
        for stop in (False,True):
            with self.subTest(stop=stop):
                directory=self.begin();config=run.get_config(directory);folder=directory/'steps/step-fixture';folder.mkdir()
                actor={'thread_id':'specialist'};write(folder/'step.json',{'id':'step-fixture','actor':actor,'task_id':'task-fixture','role':'ci'})
                request=folder/'argv.json';write(request,{'argv':[sys.executable,'-c','pass'],'cwd':str(self.project)})
                state=load(directory/'run.json');state.update(deadline_unix=-1,active_steps={'step-fixture':{'actor':actor,'role':'ci','task_id':'task-fixture','process':None}});write(directory/'run.json',state)
                class InertProcess:
                    pid=999999;returncode=None
                    def __init__(inner,*args,**kwargs):inner.calls=0
                    def communicate(inner,timeout):
                        inner.calls+=1
                        if inner.calls==1:
                            if stop:run.mutate(directory,lambda s:s.update(requested='stop'))
                            raise subprocess.TimeoutExpired('inert',timeout)
                        inner.returncode=0;return b'ok',b''
                    def poll(inner):return inner.returncode
                with patch.dict(os.environ,CODEX_THREAD_ID='specialist'),patch.object(run.subprocess,'Popen',InertProcess),patch.object(run,'process_identity',return_value={'pid':999999}),patch.object(run,'terminate_owned') as terminate:
                    result=run.check_command(directory,'step-fixture',request)
                self.assertEqual(result['interrupted'],'stop' if stop else None)
                self.assertEqual(terminate.called,stop)
    def test_native_terminal_keeps_diagnostics_but_refuses_failed_or_late_events(self):
        native={'thread_id':'fixture','turn_completed':True,'exit_code':0,'process_reaped':True,'process':None,
                'events':[{'type':'thread.started','thread_id':'fixture'},{'type':'turn.started'},{'type':'error'},{'type':'turn.completed'}]}
        self.assertEqual(qualify_terminal(native,'fixture')['classification'],'completed-with-diagnostics')
        for event in ('error','turn.failed','turn.completed'):
            bad=copy.deepcopy(native);bad['events'].append({'type':event})
            with self.assertRaises(Refusal):qualify_terminal(bad,'fixture')
