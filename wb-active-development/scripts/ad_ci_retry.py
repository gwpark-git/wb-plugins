"""Explicit unchanged-candidate CI retry; retains failed native/check evidence.

Source-only recovery owner. No native launch, lifecycle mutation or pin update.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import copy,os,re,time
from pathlib import Path
from ad_common import Refusal,alive,below,checked,digest,inventory,load,locked,now,read,relative,safe_name,write
from ad_native import agent,dependency_check,snapshot_text

SCHEMA='wb.active-development.ci-retry.v1'
CHECK=re.compile(r'check-[0-9a-f]{32}')

# Bind a historical actor receipt to its named invocation, role and allowed lifecycle state.
def _actor(config,actor,role,caller,states,paths):
    if type(actor.get('id')) is not int or actor['id']<1:raise Refusal('Invalid original actor identity')
    instance=Path(config['agent_store'])/config['roles'][role]/'instances'/str(actor['id']).zfill(6)
    if actor.get('name')!=config['roles'][role] or actor.get('caller')!=caller or not actor.get('thread_id') or actor.get('bound') is not True or actor.get('bootstrapped') is not True or actor.get('instance_path')!=str(instance) or actor.get('snapshot_path')!=str(instance/'snapshot.json'):
        raise Refusal('Original actor/caller/native/snapshot identity mismatch')
    path=checked(actor['snapshot_path'],config['exclusions'],config['agent_store']);snapshot_text(actor);paths.append(path)
    if load(path,262144).get('name')!=actor['name']:raise Refusal('Original snapshot name mismatch')
    row=next((r for r in agent(config,'status',actor['name']).get('instances',[]) if r.get('id')==actor['id']),{})
    if row.get('caller')!=caller or row.get('runtime_agent')!=actor['thread_id'] or row.get('state') not in states:raise Refusal('Original actor lifecycle identity/state mismatch')

# Require an idle recovery boundary before inspecting prior partial CI evidence.
def _boundary(state,config):
    jobs=[state.get('worker'),state.get('manager_process'),*(v.get('process') for v in state.get('active_steps',{}).values()),*(v.get('process') for v in state.get('active_checks',{}).values())]
    if any(alive(p) for p in jobs) or state.get('active_steps'):raise Refusal('CI retry requires observed quiescence; no active role assignment')
    if state.get('requested') not in {'pause','run'} or state.get('status') not in {'paused','interrupted','bounded','blocked'}:raise Refusal('CI retry requires a retained resumable state')
    dependency_check(config)

# Tie the operator and recovered evidence to the recorded native Thread and assignment lineage.
def _lineage(config,report,paths):
    operator=os.environ.get('CODEX_THREAD_ID')
    if not operator or report['operator_thread']!=operator:raise Refusal('Recovery operator must be the actual CODEX_THREAD_ID')
    root=Path(config['workspace']);ex=config['exclusions'];selection=config['profile_selection']
    scpath=checked(root/'.codex/session-protocols.json',ex,root);sc=load(scpath)
    bindings_path=checked(root/relative(sc['bindings']),ex,root);bindings=load(bindings_path).get('bindings',{})
    parent=selection['parent_thread'];original=bindings.get(parent,{});current=bindings.get(operator,{})
    if config.get('parent_thread')!=parent or config.get('profile')!=selection['profile'] or original.get('profile')!=selection['profile'] or original.get('confirmation')!=selection['confirmation'] or original.get('confirmed_at_utc')!=selection.get('confirmed_at_utc') or selection.get('source_locator')!=sc['bindings']+':'+parent:
        raise Refusal('Original confirmed Profile lineage changed')
    if current.get('profile')!=selection['profile'] or not current.get('confirmation') or not current.get('confirmed_at_utc'):raise Refusal('Actual continuation Thread lacks the same confirmed Profile')
    record_path=checked(root/relative(report['recovery_request']),ex,root);record=load(record_path)
    source=record.get('source',{});original_record=record.get('original',{})
    if record_path.name!='record.json' or record_path.parent.name!=record.get('id') or record.get('schema')!='wb.user-request-record.v1' or record.get('historical') is not False or source.get('role')!='user' or source.get('kind')!='runtime_supplied_user_message' or source.get('thread_id')!=operator or not source.get('key') or not source.get('locator') or not record.get('captured_at'):
        raise Refusal('Missing/foreign immutable role:user recovery-request provenance')
    if original_record.get('state')!='exact' or original_record.get('path')!='requests/'+record['id']+'/original.txt':raise Refusal('Recovery request must retain its exact original')
    raw_path=checked(record_path.parent/'original.txt',ex,root);raw=read(raw_path,262144)
    if not raw.strip() or original_record.get('sha256')!=digest(raw) or type(original_record.get('bytes')) is not int or original_record['bytes']!=len(raw):raise Refusal('Recovery-request original/hash mismatch')
    paths.extend([scpath,bindings_path,record_path,raw_path])
    return operator

# Recheck retained native output before deriving the fresh CI retry pins.
def _native(folder,step,config,paths):
    ex=config['exclusions'];native_path=checked(folder/'work/receipt.json',ex,folder);final_path=checked(folder/'work/final.txt',ex,folder)
    native=load(native_path);final=load(final_path,262144);actor=step['actor']
    if native.get('phase')!='work' or native.get('thread_id')!=actor['thread_id'] or native.get('turn_completed') is not True or type(native.get('exit_code')) is not int or native['exit_code']!=0 or native.get('process_reaped') is not True or native.get('error') or alive(native.get('process')) or alive(step.get('process')):raise Refusal('Incomplete/deadline-interrupted native outcome')
    events=native.get('events',[]);kinds=[e.get('type') for e in events]
    if kinds.count('thread.started')!=1 or kinds.count('turn.completed')!=1 or kinds.index('thread.started')>kinds.index('turn.completed') or any(e.get('thread_id')!=actor['thread_id'] for e in events if e.get('type')=='thread.started') or any(k in {'error','turn.failed'} for k in kinds):raise Refusal('Native lifecycle provenance incomplete or reordered')
    required={'status','summary','evidence','checks','findings','next_action'}
    if not isinstance(final,dict) or set(final)!=required:raise Refusal('Invalid original native result')
    for key,limit in [('summary',8000),('next_action',4000)]:
        if not isinstance(final[key],str) or len(final[key])>limit:raise Refusal('Invalid original native result text')
    for key in ['evidence','checks','findings']:
        if not isinstance(final[key],list) or len(final[key])>30 or any(not isinstance(v,str) for v in final[key]):raise Refusal('Invalid original native result array')
    paths.extend([native_path,final_path])
    for ref in final['evidence']:
        path=Path(ref)
        if not path.is_absolute():
            workspace_path=Path(config['workspace'])/relative(ref)
            path=workspace_path if below(workspace_path,folder) else folder/relative(ref)
        paths.append(checked(path,ex,folder))
    return final

def _inspect(directory,task_id,report):
    from ad_run import root_record,get_config,admit_result
    directory,state=root_record(directory);config=get_config(directory);ex=config['exclusions'];safe_name(task_id)
    _boundary(state,config)
    task_path=checked(directory/'tasks'/(str(relative(task_id))+'.json'),ex,directory/'tasks');task=load(task_path)
    if task_id not in state['tasks'] or task.get('id')!=task_id or task.get('stage')!='ci-failed' or task.get('implemented') is not True or any(task.get(k) is not False for k in ['integrated','automated_verified','workflow_verified','researcher_accepted']):raise Refusal('Retry requires ci-failed, implemented true and all downstream flags false')
    fields={'schema','operator_thread','run_id','task_id','development_step','failed_ci_step','source_versions','recovery_request','reason','next_action','original_sha256'}
    if set(report)!=fields or report['schema']!=SCHEMA or report['run_id']!=state['id'] or report['task_id']!=task_id:raise Refusal('Exact versioned run/task CI retry report required')
    for key in ['reason','next_action']:
        if not isinstance(report[key],str) or not report[key].strip() or len(report[key])>4000:raise Refusal('Substantive bounded recovery reason/continuation required')
    paths=[checked(directory/n,ex,directory) for n in ['config.json','run.json']]+[task_path]
    operator=_lineage(config,report,paths)
    _actor(config,state['manager'],'manager',state['id'],{'PARKED','IDLE','DONE'},paths)
    current=inventory(config)
    if current!=report['source_versions'] or current!=state['expected_sources'] or current!=task.get('source_versions'):raise Refusal('Unchanged current candidate/source edition required')
    identifiers=task.get('steps',[])
    if len(identifiers)<2 or len(identifiers)>100 or len(set(identifiers))!=len(identifiers):raise Refusal('Missing/duplicate ordered task evidence')
    outcomes=[];contexts=[];steps=[]
    for index,ident in enumerate(identifiers):
        if not re.fullmatch(r'step-[A-Za-z0-9_.-]{1,94}',ident):raise Refusal('Invalid task step path')
        folder=checked(directory/'steps'/ident,ex,directory);p=[checked(folder/n,ex,folder) for n in ['outcome.json','step.json','context.json']]
        outcome,step,context=map(load,p);paths.extend(p)
        if any(outcome.get(k)!=step.get(k) for k in ['id','task_id','role','actor','source_before']) or outcome.get('id')!=ident or outcome.get('task_id')!=task_id or outcome.get('status')!='recorded' or context.get('step_id')!=ident or context.get('role')!=step.get('role') or context.get('parent_manager_thread')!=state['manager']['thread_id'] or context.get('source_versions')!=step.get('source_before') or context.get('task',{}).get('id')!=task_id or context['task'].get('steps')!=identifiers[:index]:raise Refusal('Stale/reordered task assignment provenance')
        if context['task'].get('source_versions')!=step.get('source_before') or not isinstance(step.get('start_utc'),str) or not isinstance(outcome.get('end_utc'),str) or step['start_utc']>=outcome['end_utc']:raise Refusal('Stale task source/time provenance')
        if index and (step.get('source_before')!=outcomes[-1].get('source_after') or step.get('start_utc','')<outcomes[-1].get('end_utc','')):raise Refusal('Reordered/stale task source or time provenance')
        if alive(step.get('process')):raise Refusal('Original role job remains live')
        outcomes.append(outcome);contexts.append(context);steps.append(step)
    dev,ci=outcomes[-2:]
    if outcomes[0].get('role')!='qa' or outcomes[0].get('result',{}).get('status')!='finding' or task.get('qa_actor')!=outcomes[0].get('actor'):raise Refusal('Original independent QA finding/actor lineage required')
    _actor(config,task['qa_actor'],'qa',state['manager']['thread_id'],{'DONE','IDLE','PARKED'},paths)
    if dev.get('role')!='development' or dev.get('result',{}).get('status')!='implemented' or ci.get('role')!='ci' or ci.get('result',{}).get('status')!='failed' or dev['id']!=report['development_step'] or ci['id']!=report['failed_ci_step']:raise Refusal('Retry requires the exact latest implemented Development then failed CI')
    if ci['actor'].get('thread_id') in {dev['actor'].get('thread_id'),state['manager']['thread_id'],task['qa_actor'].get('thread_id')}:raise Refusal('CI actor must be independent of Development/Manager/QA')
    marker=checked(directory/'steps'/ci['id']/'ci-retry.json',ex,directory)
    if marker.exists():raise Refusal('Repeated/conflicting CI retry refused')
    stale={}
    for ident,value in state.get('active_checks',{}).items():
        if not CHECK.fullmatch(ident) or value.get('step_id')!=ci['id'] or not isinstance(value.get('process'),dict) or set(value['process'])!={'pid','start_ticks','boot_id','argv_sha256'} or type(value['process']['pid']) is not int or value['process']['pid']<2 or any(not isinstance(value['process'][k],str) or not value['process'][k] for k in ['start_ticks','boot_id','argv_sha256']):raise Refusal('Unaccounted stale check identity')
        folder=checked(marker.parent/'checks'/ident,ex,directory)
        if not folder.is_dir() or list(folder.iterdir()):raise Refusal('Only accounted dead empty stale checks may be retained')
        stale[ident]=value
    for index,outcome in enumerate([dev,ci],len(outcomes)-2):
        role=outcome['role'];folder=directory/'steps'/outcome['id'];step=steps[index];context=contexts[index]
        _actor(config,outcome['actor'],role,state['manager']['thread_id'],{'DONE'},paths)
        if outcome.get('source_after')!=current or role=='ci' and (outcome.get('source_before')!=current or outcome.get('changed_files')!=[]):raise Refusal('Latest Development/CI candidate mismatch')
        if context.get('run_dir')!=str(directory) or context.get('project')!=config['project'] or context.get('authority_reference')!=config['authorization_source'] or context.get('protected_paths')!=config['protected_paths']:raise Refusal('Original source/authority context mismatch')
        final=_native(folder,step,config,paths)
        if final!=outcome['result']:raise Refusal('Original native/outcome result mismatch')
        receipts={}
        for child in sorted(checked(folder/'checks',ex,directory).iterdir()):
            checked(child,ex,directory)
            if not CHECK.fullmatch(child.name):raise Refusal('Invalid check evidence path')
            if child.name in stale:continue
            path=checked(child/'receipt.json',ex,directory);r=load(path)
            if any(r.get(k)!=v for k,v in {'id':child.name,'step_id':outcome['id'],'task_id':task_id,'role':role,'native_thread_id':outcome['actor']['thread_id']}.items()):raise Refusal('Foreign check evidence')
            reason=r.get('interrupted')
            if (alive(r.get('process')) or type(r.get('exit_code')) is not int
                    or type(r.get('expected_exit')) is not int or type(r.get('matched_expected_exit')) is not bool
                    or 'interrupted' not in r or reason not in (None,'stop','timeout','signal')
                    or (reason=='signal' and r['exit_code']>=0)
                    or r['matched_expected_exit'] is not (reason is None and r['exit_code']==r['expected_exit'])):
                raise Refusal('Malformed/live/contradictory check execution receipt')
            if role=='ci' and (r.get('sources_before')!=current or r.get('sources_after')!=current):raise Refusal('Stale failed CI source evidence')
            if not isinstance(r.get('sources_before'),dict) or not isinstance(r.get('sources_after'),dict):raise Refusal('Missing check source evidence')
            for stream in ['stdout','stderr']:
                output=checked(child/(stream+'.log'),ex,directory)
                if digest(read(output,4_000_000))!=r.get(stream+'_sha256'):raise Refusal('Changed check output hash')
                paths.append(output)
            paths.append(path);receipts[child.name]=r
        if not final['checks'] or len(set(final['checks']))!=len(final['checks']) or any(c not in receipts for c in final['checks']):raise Refusal('Missing actual completed Development/CI check evidence')
        if role=='ci':
            cited=[receipts[c] for c in final['checks']]
            # Older receipts can have an unlabelled signal exit.
            if any(r['interrupted'] is not None or r['exit_code']<0 for r in cited):
                raise Refusal('Interrupted CI check needs separate recovery review')
            if not any(r['exit_code']>0 and r['expected_exit']==0 and r['matched_expected_exit'] is False for r in cited):
                raise Refusal('Honest failed CI check evidence required')
        replay,recorded=admit_result(directory,config,copy.deepcopy(context['task']),step,final,current)
        expected=contexts[index+1]['task'] if role=='development' else task
        if replay!=expected or recorded['changed_files']!=outcome.get('changed_files'):raise Refusal('Task flags/source delta disagree with original admission')
    pins={str(p.relative_to(directory)) if below(p,directory) else str(p):digest(read(p,4_000_000)) for p in paths}
    return directory,state,config,task_path,task,marker,operator,stale,pins

def prepare_ci_retry(directory,task_id,request_record,reason,next_action):
    """Read-only full guard check; return derivable pins, never a recovery write."""
    from ad_run import root_record,get_config
    directory,state=root_record(directory);config=get_config(directory);safe_name(task_id)
    task=load(checked(directory/'tasks'/(str(relative(task_id))+'.json'),config['exclusions'],directory/'tasks'))
    ids=task.get('steps',[])
    if len(ids)<2:raise Refusal('Missing latest Development/CI pair')
    report=dict(schema=SCHEMA,operator_thread=os.environ.get('CODEX_THREAD_ID'),run_id=state['id'],task_id=task_id,development_step=ids[-2],failed_ci_step=ids[-1],source_versions=state['expected_sources'],recovery_request=request_record,reason=reason,next_action=next_action,original_sha256={})
    with locked(directory,'worker.lock',blocking=False),locked(directory):
        *_,pins=_inspect(directory,task_id,report)
        report['original_sha256']=pins
    return report

# Revalidate the selected report at the explicit retry boundary.
def retry_ci(directory,task_id,report_path):
    from ad_run import root_record,get_config
    directory,_=root_record(directory);config=get_config(directory)
    with locked(directory,'worker.lock',blocking=False),locked(directory):
        report=load(checked(report_path,config['exclusions'],directory/'scratch'),262144)
        directory,state,config,task_path,task,marker,operator,stale,pins=_inspect(directory,task_id,report)
        if report['original_sha256']!=pins:raise Refusal('Changed/incomplete original CI retry evidence pins')
        attempt=checked(marker.parent/('ci-retry-attempt-'+str(time.time_ns())+'.json'),config['exclusions'],directory)
        receipt=dict(schema=SCHEMA,observed_at=now(),operator_thread=operator,original_parent_thread=config['profile_selection']['parent_thread'],task_id=task_id,prior_stage='ci-failed',new_stage='implemented',retained_stale_checks=stale,report=report,does_not_grant_verification=True)
        write(attempt,{**receipt,'phase':'validated-before-commit'},exclusive=True)
        # Re-read dependencies, liveness, exact evidence and empty stale folders
        # at the last boundary. Partial attempts remain honest after refusal.
        _boundary(state,config)
        if inventory(config)!=report['source_versions'] or any(digest(read(checked(directory/name if not Path(name).is_absolute() else Path(name),config['exclusions']),4_000_000))!=value for name,value in pins.items()) or any(list(checked(marker.parent/'checks'/ident,config['exclusions'],directory).iterdir()) for ident in stale):raise Refusal('Late source/evidence/stale-check drift before CI retry commit')
        write(marker,{**receipt,'prepared_attempt':str(attempt)},exclusive=True)
        task['stage']='implemented';write(task_path,task)
        return {'receipt':str(marker),'task_id':task_id,'stage':'implemented','implemented':True,'integrated':False,'automated_verified':False,'workflow_verified':False,'researcher_accepted':False,'next_action':report['next_action']}
