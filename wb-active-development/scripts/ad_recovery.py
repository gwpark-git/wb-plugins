"""Explicit owner recovery of completed handoffs and independent verify admission.

Original native/check evidence remains immutable. No runtime launch or new edit.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import contextlib,json,os,re,time
from pathlib import Path
from ad_common import Refusal,alive,checked,digest,inventory,load,locked,now,read,safe_name,write
from ad_native import agent,dependency_check,memory,snapshot_text,qualify_terminal

CHECK=re.compile(r'(check-[0-9a-f]{32})(?::\s+[^\r\n]+)?')

def recovery_boundary(state,config):
    """Shared explicit parent ownership, quiescence and pinned dependencies."""
    operator=os.environ.get('CODEX_THREAD_ID')
    if not operator or operator!=config['profile_selection']['parent_thread']:
        raise Refusal('Recovery belongs to the actual configured parent Thread; never impersonate Manager')
    jobs=[state.get('worker'),state.get('manager_process')]
    if state.get('active_steps') or state.get('active_checks') or any(alive(p) for p in jobs):
        raise Refusal('Handoff recovery requires observed quiescence and no active assignments/checks')
    if state['requested'] not in {'pause','run'} or state['status'] not in {'paused','interrupted','bounded','blocked'}:
        raise Refusal('Recovery requires a retained resumable control state')
    dependency_check(config)
    return operator

# Use ordinary result admission on retained evidence at an explicit quiescent recovery boundary.
def recover_handoff(directory,step_id,report_path):
    # Import lazily: this owner reuses normal admission without a circular import.
    from ad_run import root_record,get_config,admit_result
    directory,_=root_record(directory);safe_name(step_id)
    with locked(directory,'worker.lock',blocking=False),locked(directory):
        _,state=root_record(directory);config=get_config(directory)
        operator=recovery_boundary(state,config)
        report=load(checked(report_path,config['exclusions'],directory/'scratch'),262144)
        if set(report)!={'schema','source_versions','reason','next_action','original_sha256'} or report['schema']!='wb.active-development.handoff-recovery.v1':
            raise Refusal('Recovery report accepts source/hash pins and operator reason/continuation only')
        if any(not isinstance(report[k],str) or not report[k].strip() or len(report[k])>4000 for k in ['reason','next_action']):
            raise Refusal('Bounded substantive recovery reason and continuation required')
        folder=checked(directory/'steps'/step_id,config['exclusions'],directory)
        if (folder/'outcome.json').exists() or (folder/'recovery.json').exists():raise Refusal('Duplicate/stale handoff recovery refused')
        step=load(checked(folder/'step.json',config['exclusions'],directory))
        interrupted=load(checked(folder/'interrupted.json',config['exclusions'],directory))
        native=load(checked(folder/'work/receipt.json',config['exclusions'],directory))
        context=load(checked(folder/'context.json',config['exclusions'],directory))
        final_raw=read(checked(folder/'work/final.txt',config['exclusions'],directory),262144)
        result=json.loads(final_raw);actor=step['actor'];task_id=safe_name(step['task_id'])
        task_path=directory/'tasks'/(task_id+'.json');task=load(checked(task_path,config['exclusions'],directory))
        if step['id']!=step_id or step['role']!='development' or interrupted.get('error')!='Refusal: Invalid stable record name' or interrupted.get('status')!='interrupted':
            raise Refusal('Only a completed Development outcome refused for check-label metadata is recoverable')
        for key in ['id','task_id','role','actor','source_before']:
            if interrupted.get(key)!=step.get(key):raise Refusal('Interrupted assignment provenance mismatch')
        if task_id not in state['tasks'] or task!=context.get('task') or task['id']!=task_id or task['stage'] not in {'finding','ci-failed','verification-failed'} or step_id in task['steps']:
            raise Refusal('Task/stage changed since the original assignment')
        if context.get('step_id')!=step_id or context.get('role')!='development' or context.get('source_versions')!=step['source_before'] or step['source_before']!=state['expected_sources']:
            raise Refusal('Assignment/source baseline no longer matches run')
        if context.get('parent_manager_thread')!=state['manager']['thread_id'] or actor.get('caller')!=state['manager']['thread_id'] or actor.get('name')!=config['roles']['development'] or not actor.get('bound') or not actor.get('bootstrapped'):
            raise Refusal('Actual assigned actor/Manager identity mismatch')
        checked(actor['snapshot_path'],config['exclusions'],config['agent_store'])
        snapshot_text(actor)
        if native.get('phase')!='work' or alive(step.get('process')):raise Refusal('Native receipt does not prove completed actual actor')
        try:qualify_terminal(native,actor['thread_id'])
        except Refusal as exc:raise Refusal('Native receipt terminal refusal: '+str(exc)) from exc
        required={'status','summary','evidence','checks','findings','next_action'}
        if not isinstance(result,dict) or set(result)!=required or result['status']!='implemented':raise Refusal('Recovery cannot edit native status/evidence or confer acceptance')
        for key,limit in [('summary',8000),('next_action',4000)]:
            if not isinstance(result[key],str) or len(result[key])>limit:raise Refusal('Invalid native result field')
        for key in ['evidence','checks','findings']:
            if not isinstance(result[key],list) or len(result[key])>30 or any(not isinstance(v,str) for v in result[key]):raise Refusal('Invalid native result array')
        normalized=[]
        for label in result['checks']:
            match=CHECK.fullmatch(label)
            if not match:raise Refusal('Malformed/path check ID is not recoverable')
            normalized.append(match.group(1))
        if normalized==result['checks'] or len(set(normalized))!=len(normalized):raise Refusal('Recovery requires unique annotated check labels')
        current=inventory(config)
        if current!=report['source_versions']:raise Refusal('Recovery source edition changed/unmatched')
        # Pin every check, including intermediate failures not named in final prose.
        paths=[directory/'config.json',directory/'run.json',task_path,folder/'step.json',folder/'interrupted.json',folder/'context.json',folder/'work/receipt.json',folder/'work/final.txt',Path(actor['snapshot_path'])]
        receipts={}
        for child in sorted(checked(folder/'checks',config['exclusions'],directory).iterdir()):
            checked(child,config['exclusions'],directory)
            if not re.fullmatch(r'check-[0-9a-f]{32}',child.name):raise Refusal('Malformed check receipt directory')
            path=checked(child/'receipt.json',config['exclusions'],directory);receipt=load(path)
            if any(receipt.get(k)!=v for k,v in {'id':child.name,'step_id':step_id,'task_id':task_id,'role':'development','native_thread_id':actor['thread_id']}.items()):raise Refusal('Check receipt foreign to actual assignment')
            if alive(receipt.get('process')):raise Refusal('Check job remains running')
            if type(receipt.get('exit_code')) is not int or type(receipt.get('expected_exit')) is not int or type(receipt.get('matched_expected_exit')) is not bool or not isinstance(receipt.get('sources_before'),dict) or not isinstance(receipt.get('sources_after'),dict):raise Refusal('Malformed check execution/source receipt')
            for name in ['stdout','stderr']:
                output=checked(child/(name+'.log'),config['exclusions'],directory)
                if digest(read(output,4_000_000))!=receipt.get(name+'_sha256'):raise Refusal('Check output hash mismatch')
                paths.append(output)
            paths.append(path);receipts[child.name]=receipt
        if any(c not in receipts for c in normalized):raise Refusal('Missing original check receipt')
        if not any(r.get('sources_before')==current and r.get('sources_after')==current and r.get('matched_expected_exit') is True and r.get('exit_code')==0 and r.get('expected_exit')==0 and not r.get('interrupted') for c,r in receipts.items() if c in normalized):
            raise Refusal('At least one actual successful final-current-source check is required')
        pins={str(p.relative_to(directory)) if p.is_relative_to(directory) else str(p):digest(read(p,4_000_000)) for p in paths}
        if report['original_sha256']!=pins:raise Refusal('Original evidence/source hashes changed or incomplete')
        normalized_result={**result,'checks':normalized}
        task,outcome=admit_result(directory,config,task,step,normalized_result,current)
        recovery={'schema':report['schema'],'observed_at':now(),'operator_thread':operator,'actual_actor':actor,'report':report,'original_checks':result['checks'],'normalized_checks':normalized,'all_check_ids':sorted(receipts),'does_not_grant_verification':True}
        # A parked interrupted actor cannot receive memory until its real owner
        # resumes it. Check the genuine helper before admitting any projection.
        rows=agent(config,'status',actor['name']).get('instances',[])
        lifecycle=next((r for r in rows if r.get('id')==actor['id']),None)
        if not lifecycle or lifecycle.get('caller')!=actor['caller'] or lifecycle.get('runtime_agent')!=actor['thread_id'] or lifecycle.get('state') not in {'ACTIVE','IDLE','PARKED'}:
            raise Refusal('Original lifecycle actor/caller/runtime/state mismatch')
        expected_instance=Path(config['agent_store'])/actor['name']/'instances'/str(actor['id']).zfill(6)
        if Path(actor['instance_path'])!=expected_instance or Path(actor['snapshot_path'])!=expected_instance/'snapshot.json':
            raise Refusal('Original lifecycle instance/snapshot path mismatch')
        attempt=folder/('recovery-attempt-'+str(time.time_ns())+'.json')
        write(attempt,{**recovery,'phase':'validated-awaiting-lifecycle-and-admission'},exclusive=True)
        resumed=agent(config,'resume',actor['name'],'--id',str(actor['id']),'--caller',actor['caller'])
        if any(resumed.get(k)!=v for k,v in {'id':actor['id'],'caller':actor['caller'],'runtime_agent':actor['thread_id'],'state':'ACTIVE'}.items()):
            raise Refusal('Original actor lifecycle resume mismatch; admission not committed')
        completion=memory(config,actor,'Validated metadata-only recovery of completed native Development for '+task_id+'; original failures retained. Admission prepared, canonical task/source commit follows; no integration/verification/acceptance.',attempt,'DONE')
        if completion.get('state')!='DONE':raise Refusal('Lifecycle completion incomplete; admission not committed')
        lifecycle_receipt=folder/('recovery-lifecycle-'+str(time.time_ns())+'.json')
        write(lifecycle_receipt,{'observed_at':now(),'prepared_attempt':str(attempt),'actual_actor':actor,'completion':completion},exclusive=True)
        # Lifecycle subprocesses take time; validate again at the last admission
        # boundary. A late change retains attempt/DONE proof, never stale pins.
        if inventory(config)!=current:
            raise Refusal('Late source drift after lifecycle completion; admission absent; inspect retained attempt and actual actor state')
        if any(digest(read(checked(p,config['exclusions']),4_000_000))!=pinned for p,pinned in ((directory/name if not Path(name).is_absolute() else Path(name),value) for name,value in pins.items())):
            raise Refusal('Late original evidence drift after lifecycle completion; admission absent; inspect retained attempt and actual actor state')
        recovery.update(lifecycle_completion=completion,prepared_attempt=str(attempt),lifecycle_receipt=str(lifecycle_receipt))
        outcome['recovery_receipt']=str(folder/'recovery.json')
        write(folder/'recovery.json',recovery,exclusive=True)
        write(folder/'outcome.json',outcome,exclusive=True);write(task_path,task)
        state.update(expected_sources=current,next_action=report['next_action'],updated_at=now())
        write(directory/'run.json',state)
        return outcome


def readmit_verification(directory,task_id,report_path):
    """Explicit quiescent parent route for retained older runtime editions."""
    return _readmit_verification(directory,task_id,report_path,False)

def retry_partial_verification(directory,task_id):
    """Current actual Manager may retry an honest partial via the same gates."""
    return _readmit_verification(directory,task_id,None,True)

# Requalify retained verification evidence and check role, lineage and phase before admitting a retry.
def _readmit_verification(directory,task_id,report_path,manager_retry):
    from ad_run import root_record,get_config,admit_result,assert_manager,check_scope
    directory,_=root_record(directory);safe_name(task_id)
    with (contextlib.nullcontext() if manager_retry else locked(directory,'worker.lock',blocking=False)),locked(directory):
        _,state=root_record(directory);config=get_config(directory)
        if manager_retry:
            assert_manager(state);check_scope(state,config)
            if state['delegations']>=config['max_delegations']:raise Refusal('Delegation budget exhausted')
            if state.get('active_steps') or state.get('active_checks'):raise Refusal('Manager retry requires no active specialist/check assignment')
            operator=state['manager']['thread_id']
            report={'schema':'wb.active-development.verification-readmission.v1','source_versions':state['expected_sources'],'reason':'Actual assigned Manager requests fresh independent verification after honest partial; all original results retained.','next_action':'Execute fresh independent verify; no acceptance inferred.','original_sha256':{}}
        else:
            operator=recovery_boundary(state,config)
            report=load(checked(report_path,config['exclusions'],directory/'scratch'),262144)
        if set(report)!={'schema','source_versions','reason','next_action','original_sha256'} or report['schema']!='wb.active-development.verification-readmission.v1':
            raise Refusal('Readmission report accepts exact source/hash pins and reason/continuation only')
        if any(not isinstance(report[k],str) or not report[k].strip() or len(report[k])>4000 for k in ['reason','next_action']):raise Refusal('Substantive bounded readmission reason and continuation required')
        task_path=checked(directory/'tasks'/(task_id+'.json'),config['exclusions'],directory);task=load(task_path)
        if task_id not in state['tasks'] or task.get('id')!=task_id or task.get('stage')!='verification-failed' or any(task.get(k) is not True for k in ['implemented','integrated','automated_verified']) or any(task.get(k) is not False for k in ['workflow_verified','researcher_accepted']):
            raise Refusal('Readmission requires an unchanged integrated task with verification/acceptance false')
        current=inventory(config)
        if current!=report['source_versions'] or current!=state['expected_sources'] or current!=task.get('source_versions'):raise Refusal('Readmission source edition changed/unmatched')
        paths=[directory/'config.json',directory/'run.json',task_path];outcomes=[]
        for ident in task['steps']:
            safe_name(ident);path=checked(directory/'steps'/ident/'outcome.json',config['exclusions'],directory)
            outcome=load(path);paths.append(path)
            if outcome.get('id')!=ident or outcome.get('task_id')!=task_id or outcome.get('status')!='recorded':raise Refusal('Task outcome identity mismatch')
            outcomes.append(outcome)
        if not outcomes or outcomes[-1].get('role')!='verify' or outcomes[-1].get('result',{}).get('status')!='partial' or outcomes[-1]['result'].get('findings')!=[]:
            raise Refusal('Only latest independent PARTIAL without new findings permits readmission')
        partial=outcomes[-1];ci=next((o for o in reversed(outcomes[:-1]) if o.get('role')=='ci'),None)
        if not ci or ci.get('result',{}).get('status')!='passed':raise Refusal('Matching successful CI is required')
        ci_index=outcomes.index(ci)
        if any(o.get('role')!='verify' for o in outcomes[ci_index+1:]):raise Refusal('Task changed since successful CI')
        if partial['actor']!=task.get('qa_actor'):raise Refusal('Independent verification actor differs from assigned QA')
        developers={o['actor']['thread_id'] for o in outcomes if o.get('role')=='development'}
        if partial['actor'].get('thread_id') in developers:raise Refusal('Developer cannot independently verify its implementation')
        marker=directory/'steps'/partial['id']/'verification-readmission.json'
        if marker.exists():raise Refusal('Repeated/conflicting verification readmission refused')
        for outcome,role in [(ci,'ci'),(partial,'verify')]:
            folder=checked(directory/'steps'/outcome['id'],config['exclusions'],directory);actor=outcome['actor']
            step=load(checked(folder/'step.json',config['exclusions'],directory));native=load(checked(folder/'work/receipt.json',config['exclusions'],directory));final=load(checked(folder/'work/final.txt',config['exclusions'],directory))
            context=load(checked(folder/'context.json',config['exclusions'],directory))
            if any(step.get(k)!=outcome.get(k) for k in ['id','task_id','role','actor','source_before']) or outcome['source_before']!=current or outcome.get('source_after')!=current or outcome.get('changed_files')!=[] or final!=outcome['result']:
                raise Refusal('Recorded CI/partial source or native result changed')
            if context.get('step_id')!=outcome['id'] or context.get('role')!=role or context.get('parent_manager_thread')!=state['manager']['thread_id'] or context.get('source_versions')!=current or context.get('task',{}).get('id')!=task_id:
                raise Refusal('Original assignment/task/caller context mismatch')
            mapped='qa' if role=='verify' else role
            expected_instance=Path(config['agent_store'])/actor['name']/'instances'/str(actor['id']).zfill(6)
            if actor.get('name')!=config['roles'][mapped] or actor.get('caller')!=state['manager']['thread_id'] or not actor.get('bound') or not actor.get('bootstrapped') or Path(actor['instance_path'])!=expected_instance or Path(actor['snapshot_path'])!=expected_instance/'snapshot.json':raise Refusal('Assigned native actor/caller identity mismatch')
            checked(actor['snapshot_path'],config['exclusions'],config['agent_store']);snapshot_text(actor)
            if native.get('phase')!='work' or alive(step.get('process')):raise Refusal('Incomplete native CI/partial lifecycle')
            qualify_terminal(native,actor['thread_id'])
            rows=agent(config,'status',actor['name']).get('instances',[]);row=next((r for r in rows if r.get('id')==actor['id']),{})
            if any(row.get(k)!=v for k,v in {'caller':actor['caller'],'runtime_agent':actor['thread_id'],'state':'DONE'}.items()):raise Refusal('Original actor lifecycle identity/state mismatch')
            paths.extend([folder/'step.json',folder/'context.json',folder/'work/receipt.json',folder/'work/final.txt',Path(actor['snapshot_path'])])
            for evidence in final.get('evidence',[]):
                if not isinstance(evidence,str):raise Refusal('Invalid original evidence locator')
                paths.append(checked(Path(evidence) if Path(evidence).is_absolute() else folder/evidence,config['exclusions'],folder))
            receipts={}
            for child in sorted(checked(folder/'checks',config['exclusions'],directory).iterdir()):
                checked(child,config['exclusions'],directory)
                if not re.fullmatch(r'check-[0-9a-f]{32}',child.name):raise Refusal('Malformed check ID')
                receipt_path=checked(child/'receipt.json',config['exclusions'],directory);r=load(receipt_path)
                if any(r.get(k)!=v for k,v in {'id':child.name,'step_id':outcome['id'],'task_id':task_id,'role':role,'native_thread_id':actor['thread_id']}.items()):raise Refusal('Foreign check receipt')
                if alive(r.get('process')) or r.get('sources_before')!=current or r.get('sources_after')!=current:raise Refusal('Running/stale check receipt')
                if any(k not in r for k in ['exit_code','expected_exit','matched_expected_exit','interrupted']) or type(r['exit_code']) is not int or type(r['expected_exit']) is not int or type(r['matched_expected_exit']) is not bool or not (r['interrupted'] is None or type(r['interrupted']) is str and r['interrupted'] in {'stop','timeout'}):
                    raise Refusal('Malformed actual check execution receipt')
                if r['matched_expected_exit'] is not (r['interrupted'] is None and r['exit_code']==r['expected_exit']):
                    raise Refusal('Check matched expectation contradicts actual execution')
                for stream in ['stdout','stderr']:
                    output=checked(child/(stream+'.log'),config['exclusions'],directory)
                    if digest(read(output,4_000_000))!=r.get(stream+'_sha256'):raise Refusal('Changed check output evidence')
                    paths.append(output)
                paths.append(receipt_path);receipts[child.name]=r
            if not final.get('checks') or any(c not in receipts for c in final['checks']):raise Refusal('Missing actual CI/partial receipts')
            # Shared normal gates retain CI failure and independent role semantics.
            admit_result(directory,config,{**task,'steps':list(task['steps'])},step,final,current)
            if role=='ci' and any(r.get('matched_expected_exit') is not True or type(r.get('exit_code')) is not int or r['exit_code']!=0 or type(r.get('expected_exit')) is not int or r['expected_exit']!=0 or r.get('interrupted') for c,r in receipts.items() if c in final['checks']):raise Refusal('CI has no genuine passing current checks')
        pins={str(p.relative_to(directory)) if p.is_relative_to(directory) else str(p):digest(read(p,4_000_000)) for p in paths}
        if manager_retry:report['original_sha256']=pins
        if report['original_sha256']!=pins:raise Refusal('Changed/incomplete original readmission evidence pins')
        if inventory(config)!=current or any(digest(read(checked(directory/name if not Path(name).is_absolute() else Path(name),config['exclusions']),4_000_000))!=value for name,value in pins.items()):raise Refusal('Late source/evidence drift before readmission')
        receipt={'schema':report['schema'],'observed_at':now(),'operator_thread':operator,'admission_mode':'actual-manager-retry' if manager_retry else 'quiescent-parent-recovery','task_id':task_id,'prior_stage':task['stage'],'partial_step':partial['id'],'ci_step':ci['id'],'report':report,'does_not_grant_verification':True}
        write(marker,receipt,exclusive=True)
        task.update(stage='integrated',verification_readmission=str(marker));write(task_path,task)
        return {'receipt':str(marker),'task_id':task_id,'stage':'integrated','workflow_verified':False,'researcher_accepted':False}
