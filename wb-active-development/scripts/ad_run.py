"""Run/task coordination over existing native agents and invocation records.

Manager reasoning and project work are performed by actual native agents.
This layer validates records, process/control boundaries and independent stages.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import copy,json,os,signal,subprocess,sys,time,uuid
from pathlib import Path
from ad_common import Refusal,alive,below,changed,checked,covers,digest,encoded,inventory,lexical,load,locked,now,process_identity,progress_mode,read,relative,safe_name,terminate_owned,write
from ad_native import Native,agent,allocate,bootstrap,dependency_check,memory,session,snapshot_text
from ad_resources import ROLE_CONTRACT,RESOURCE_GUIDANCE,policy

PACKAGE=Path(__file__).resolve().parents[1]
CLI=PACKAGE/'scripts/active_development.py'
ROLES={'manager':'P-ActiveManager','qa':'P-ContinuousQA','development':'P-ActiveDeveloper','ci':'P-ActiveCI'}
SCHEMA={'type':'object','additionalProperties':False,'required':['status','summary','evidence','checks','findings','next_action'],'properties':{
    'status':{'type':'string','enum':['finding','no-finding','implemented','passed','failed','blocked','paused','stopped','idle','bounded','partial']},
    'summary':{'type':'string','maxLength':8000},'evidence':{'type':'array','items':{'type':'string'},'maxItems':30},
    'checks':{'type':'array','items':{'type':'string','pattern':r'^check-[A-Za-z0-9][A-Za-z0-9_.-]{0,93}$'},'maxItems':30},'findings':{'type':'array','items':{'type':'string'},'maxItems':30},
    'next_action':{'type':'string','maxLength':4000}}}

# Validate explicit project, helper, role, and writable boundaries before constructing a run.
def policy_paths(raw):
    """Require the receiving operator to name its actual instruction sources."""
    names=raw.get('policy_paths')
    if not isinstance(names,list) or not names or not all(isinstance(n,str) and n.strip() for n in names):
        raise Refusal('Set policy_paths to the applicable local instruction files')
    for name in names:relative(name)
    return names


def config_input(path):
    raw=load(checked(path),262144)
    if raw.get('schema')!='wb.active-development.config.v1':raise Refusal('Explicit versioned configuration required')
    root=checked(raw['workspace']);ex=[str(lexical(root/p)) for p in raw.get('excluded_paths',[])]
    parent=raw['parent_thread'];profile=raw['profile']
    sc=load(checked(root/'.codex/session-protocols.json',ex,root))
    # Consumer exclusions cannot be removed by a per-project configuration.
    ex=sorted(set(ex)|{str(lexical(root/relative(p))) for p in sc.get('excluded_paths',[])}|{str(root/'external_references')})
    project_path=lexical(root/relative(raw['project']))
    if 'external_references' in project_path.parts:raise Refusal('Excluded project route')
    ex=sorted(set(ex)|{str(project_path/'external_references')})
    project=checked(project_path,ex,root)
    if not project.is_dir():raise Refusal('Declared project directory unavailable')
    bindings=load(checked(root/relative(sc['bindings']),ex,root))
    binding=bindings.get('bindings',{}).get(parent)
    if not binding or binding.get('profile')!=profile or not binding.get('confirmation'):raise Refusal('Genuine confirmed parent Profile selection required')
    config={**raw,'workspace':str(root),'project':str(project),'exclusions':ex,'roles':{**ROLES,**raw.get('roles',{})},
        'profile_selection':{'parent_thread':parent,'profile':profile,'confirmation':binding['confirmation'],'source_locator':sc['bindings']+':'+parent,'confirmed_at_utc':binding.get('confirmed_at_utc')}}
    for name in ['agent_helper','session_helper','codex']:
        config[name]=str(checked(raw[name],ex))
    config['agent_store']=str(checked(root/relative(raw['agent_store']),ex,root))
    config['runtime_package']=str(PACKAGE)
    config['runtime_pins']={p.relative_to(PACKAGE).as_posix():digest(read(checked(p,ex))) for p in sorted((PACKAGE/'scripts').glob('*.py'))}
    for name in ['agent_helper','session_helper']:config[name+'_sha256']=digest(read(config[name]))
    version=subprocess.run([config['codex'],'--version'],capture_output=True,text=True,timeout=10)
    if version.returncode:raise Refusal('Native CLI unavailable')
    config['codex_version']=version.stdout.strip()
    defaults={'max_run_seconds':1200,'native_turn_seconds':600,'bootstrap_seconds':90,'check_seconds':120,'max_tasks':4,'max_delegations':20,'max_continuations':2}
    for key,default in defaults.items():
        value=raw.get(key,default)
        if type(value)is not int or not 1<=value<=({'max_run_seconds':1800,'native_turn_seconds':1200,'bootstrap_seconds':180,'check_seconds':600,'max_tasks':100,'max_delegations':100,'max_continuations':5}[key]):raise Refusal('Invalid bounded execution setting: '+key)
        config[key]=value
    config['policy_paths']=policy_paths(raw)
    for name in config['policy_paths']:checked(root/relative(name),ex,root)
    config['protected_paths']=[relative(p).as_posix() for p in raw.get('protected_paths',[])]
    config['write_paths']=[relative(p).as_posix() for p in raw.get('write_paths',[])]
    for key in ['conversation_language','artifact_language']:
        value=raw.get(key,'English')
        if not isinstance(value,str) or not value.strip() or len(value)>80:raise Refusal('Bounded language setting required')
        config[key]=value
    if not config['write_paths']:raise Refusal('Explicit product write scope required')
    if not raw.get('authorization_source') or not raw.get('objective'):raise Refusal('Explicit objective and current authority reference required')
    selected=raw.get('execution_policy')
    if selected is not None and selected!={} and selected!={'mode':'fixed'}:
        if not isinstance(selected,dict) or set(selected)!={'mode','authority'} or selected.get('mode')!='progress':raise Refusal('Fresh progress needs explicit mode and current authority descriptor')
        authority=selected['authority']
        if not isinstance(authority,dict) or set(authority)!={'path','sha256'}:raise Refusal('Exact current authority path/hash required')
        authority_path=checked(root/relative(authority['path']),ex,root)
        raw_authority=read(authority_path,262144)
        if not raw_authority.strip() or digest(raw_authority)!=authority['sha256']:raise Refusal('Fresh current authority hash mismatch')
        config['execution_policy']={'mode':'progress','authority':{'path':str(authority_path),'sha256':authority['sha256']}}
    if 'resources' in raw:
        if not isinstance(raw['resources'],dict) or type(raw['resources'].get('enabled')) is not bool:raise Refusal('Explicit resource enabled boolean required')
        if raw['resources']['enabled']:
            from ad_storage import configure
            config['resources']=configure({**raw['resources'],**policy(raw['resources'])},project,ex)
            if set(config['roles'])!=set(ROLES):raise Refusal('Four explicit resource roles required')
    return config

def initialize(config):
    """Register templates through existing helper; never overwrite another master."""
    result={}
    for role,name in config['roles'].items():
        if role not in ROLES:raise Refusal('Unknown role mapping')
        template=load(PACKAGE/'assets/profiles'/f'{role}.json')
        try:
            status=agent(config,'status',name)
        except Refusal:
            status=agent(config,'create',name,'--persona-file',str(PACKAGE/'assets/profiles'/f'{role}.json'))
        master=load(checked(status['master_path'],config['exclusions'],config['agent_store']))
        if not master.get('persona',{}).get('purpose'):raise Refusal('Configured Profile is not usable')
        if master['persona'].get('role_id')!=role and not config.get('allow_custom_profiles',False):raise Refusal('Existing master has another role; choose explicit mapping/customization')
        if config.get('resources',{}).get('enabled') and (master['persona']!=template or master['persona'].get('resource_contract')!=ROLE_CONTRACT):raise Refusal('Resource role mismatch: select explicit specialty mapping with the reviewed current template; old immutable master was not updated')
        result[role]={'name':name,'master_version':status['master_version'],'master_path':status['master_path'],'template_matches':master['persona']==template}
    return result

# Read the run identity before local operations. Mutations serialize against that identity under the run lock.
def root_record(directory):
    directory=checked(directory);value=load(directory/'run.json')
    if value.get('schema')!='wb.active-development.run.v1' or value.get('run_dir')!=str(directory):raise Refusal('Run identity mismatch')
    return directory,value
def mutate(directory,fn):
    with locked(directory):
        _,state=root_record(directory);value=fn(state);state['updated_at']=now();write(Path(directory)/'run.json',state);return value if value is not None else state
# Reconcile the run's configuration and retained bindings with the runtime dependencies.
def get_config(directory):
    directory,state=root_record(directory)
    config=load(directory/'config.json')
    canonical=directory/'progress-authority.json';origin=state.get('origin')
    # A fresh run's origin is not selected by the mutable config policy. The
    # canonical receipt also prevents removing just the origin marker to escape.
    fresh=origin is not None or os.path.lexists(canonical) or 'progress_authority' in config
    if fresh:
        expected={'schema':'wb.active-development.run-origin.v1','mode':'progress',
                  'run_id':state['id'],'run_dir':str(directory),'receipt_path':str(canonical)}
        if (not isinstance(origin,dict) or set(origin)!=set(expected)|{'receipt_sha256'}
                or any(origin.get(k)!=v for k,v in expected.items())):
            raise Refusal('Fresh progress run origin missing or mismatched')
        try:raw=read(checked(canonical,config['exclusions'],directory),4_000_000)
        except OSError as exc:raise Refusal('Fresh progress own receipt missing or unreadable') from exc
        if digest(raw)!=origin.get('receipt_sha256'):raise Refusal('Fresh progress own receipt changed')
        policy=config.get('execution_policy')
        if (not isinstance(policy,dict) or policy.get('mode')!='progress'
                or policy.get('authority_receipt')!=str(canonical) or policy.get('run_id')!=state['id']):
            raise Refusal('Fresh progress origin forbids removed or downgraded policy')
        receipt=load(canonical,4_000_000)
        if receipt.get('schema')!='wb.active-development.progress-start.v1':raise Refusal('Fresh progress own receipt schema changed')
    if progress_mode(config):
        if config['execution_policy']['run_id']!=state['id']:raise Refusal('Progress policy belongs to another run')
        receipt=load(config['execution_policy']['authority_receipt'],4_000_000)
        if receipt.get('schema')=='wb.active-development.progress-start.v1' and receipt.get('run_dir')!=str(directory):raise Refusal('Fresh progress belongs to another run directory')
    return config

# Require the assigned Manager Thread and selected running state at Manager-controlled entry points.
def assert_manager(state):
    if not state['manager'].get('thread_id') or os.environ.get('CODEX_THREAD_ID')!=state['manager']['thread_id']:raise Refusal('This task operation belongs to the actual assigned native Manager')
def check_scope(state,config):
    dependency_check(config)
    if state['requested']!='run':raise Refusal('Run control boundary: '+state['requested'])
    if not progress_mode(config) and time.time()>=state['deadline_unix']:raise Refusal('Configured run time exhausted')
    current=inventory(config)
    if current!=state['expected_sources']:raise Refusal('Project changed outside the last admitted source edition; preserve changes and reconcile before continuing')
    return current
# Bind a fresh run to the selected parent Profile and prepare its native Manager and worker artifacts.
def start(config):
    config=copy.deepcopy(config)
    initialize(config);dependency_check(config)
    caller='active-development-run:'+uuid.uuid4().hex
    actor=allocate(config,'manager',caller,'Active development Manager: '+config['objective'])
    directory=Path(actor['instance_path'])/'active-development';directory.mkdir(mode=0o700)
    (directory/'tasks').mkdir();(directory/'steps').mkdir();(directory/'scratch').mkdir()
    if config.get('resources',{}).get('enabled'):config['resource_run_dir']=str(directory)
    initial=inventory(config)
    selected=config.get('execution_policy') or {}
    if selected.get('mode')=='progress':
        if set(selected)!={'mode','authority'}:raise Refusal('Fresh start cannot borrow an existing run progress receipt')
        authority=selected['authority']
        if digest(read(checked(authority['path'],config['exclusions'],config['workspace']),262144))!=authority['sha256']:raise Refusal('Fresh current authority changed before start')
        config['progress_authority']=copy.deepcopy(authority)
        policy={'mode':'progress','estimates':'advisory','elapsed_termination':False,'no_output_is_stall':False}
        receipt=directory/'progress-authority.json'
        config['execution_policy']={**policy,'authority_receipt':str(receipt),'run_id':caller}
        sources=directory/'scratch/initial-sources.json';write(sources,initial,exclusive=True)
        write(receipt,{'schema':'wb.active-development.progress-start.v1','created_at':now(),'run_id':caller,'run_dir':str(directory),
                       'policy':policy,'authority':authority,'new_config':config,'config_sha256':digest(encoded(config)),
                       'initial_sources_path':str(sources),'initial_sources_sha256':digest(read(sources,4_000_000)),
                       'initial_sources':initial,'does_not_grant_new_authority':True},exclusive=True)
    write(directory/'config.json',config,exclusive=True)
    state={'schema':'wb.active-development.run.v1','id':caller,'run_dir':str(directory),'created_at':now(),'updated_at':now(),
        'status':'starting','requested':'run','manager':actor,'manager_process':None,'worker':None,'active_steps':{},'active_checks':{},'tasks':[],
        'next_task':1,'delegations':0,'continuations':0,'expected_sources':initial,'last_checkpoint':None,'next_action':'Native bootstrap, then inspect the authorized project','deadline_unix':time.time()+config['max_run_seconds']}
    if selected.get('mode')=='progress':
        state['origin']={'schema':'wb.active-development.run-origin.v1','mode':'progress',
                         'run_id':caller,'run_dir':str(directory),'receipt_path':str(receipt),
                         'receipt_sha256':digest(read(receipt,4_000_000))}
    write(directory/'run.json',state,exclusive=True)
    check_scope(state,get_config(directory))  # Exact own receipt/current authority/source before launch.
    launch_worker(directory)
    return status(directory)
# Start the local worker in an owned process group with a fresh log and recorded process identity.
def launch_worker(directory):
    with (Path(directory)/('worker-'+str(time.time_ns())+'.log')).open('wb') as log:
        process=subprocess.Popen([sys.executable,'-B',str(CLI),'_worker','--run',str(directory)],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    identity=process_identity(process.pid)
    if not identity:raise Refusal('Worker process identity unavailable')
    mutate(directory,lambda s:s.update(worker=identity,status='starting'))
# Read recorded status and observed child identities separately. Commands update the requested control record.
def status(directory):
    directory,state=root_record(directory)
    result={k:state[k] for k in ['id','run_dir','status','requested','updated_at','manager','tasks','delegations','next_action','last_checkpoint']}
    result.update(worker_running=alive(state['worker']),native_manager_running=alive(state['manager_process']),active_roles={k:{'role':v['role'],'task_id':v['task_id'],'native_running':alive(v.get('process')),'thread_id':v['actor'].get('thread_id')} for k,v in state['active_steps'].items()})
    if state['status'] in ['starting','active','pausing','stopping'] and not result['worker_running']:result['status']='interrupted'
    result['assignment_state_is_not_native_liveness']=True
    config=get_config(directory);selected=progress_mode(config)
    if selected:result['execution_policy']={'mode':'progress','deadline_is_advisory':True,'authority_receipt':config['execution_policy']['authority_receipt']}
    result['active_checks']={k:{'pid':v['process']['pid'],'running':alive(v['process']),'step_id':v['step_id']} for k,v in state.get('active_checks',{}).items()}
    return result
def control(directory,action):
    directory,state=root_record(directory)
    if action=='resume':
        if alive(state['worker']):raise Refusal('Run already has an active worker; do not duplicate it')
        observed=status(directory)['status']
        if observed not in ['paused','interrupted','bounded','blocked']:raise Refusal('Resume requires a retained resumable state')
        if any(alive(s.get('process')) for s in [*state['active_steps'].values(),*state.get('active_checks',{}).values()]) or alive(state['manager_process']):raise Refusal('Owned jobs remain; stop or account for them before recovery')
        config=get_config(directory)
        if inventory(config)!=state['expected_sources']:raise Refusal('Recovery source mismatch; partial/user changes retained for explicit reconciliation')
        agent(config,'resume',state['manager']['name'],'--id',str(state['manager']['id']),'--caller',state['manager']['caller'])
        mutate(directory,lambda s:s.update(requested='run',status='starting',deadline_unix=time.time()+config['max_run_seconds'],manager_process=None,active_steps={},active_checks={},continuations=0))
        launch_worker(directory);return status(directory)
    if action not in ['pause','stop']:raise Refusal('Unknown control')
    requested='pause' if action=='pause' else 'stop'
    mutate(directory,lambda s:s.update(requested=requested,status='pausing' if action=='pause' else 'stopping',next_action='Reach safe quiescence and retain recovery'))
    if action=='stop':
        # Never signal another process just because a stale integer PID survived.
        for item in [*(v.get('process') for v in state.get('active_checks',{}).values()),*(v.get('process') for v in state['active_steps'].values()),state['manager_process']]:
            terminate_owned(item)
        if not alive(state['worker']):
            mutate(directory,lambda s:s.update(status='stopped',next_action='Stopped while coordinator was absent; inspect retained partial evidence before a new run'))
    return status(directory)

def reconcile(directory,report_path):
    """Explicitly admit inspected partial sources without granting verification.

    This is a local recovery operation under the existing target authorization,
    not a way to silently hide an external source change during active work.
    """
    directory,state=root_record(directory);config=get_config(directory)
    jobs=[state['worker'],state['manager_process'],*(s.get('process') for s in state['active_steps'].values()),*(s.get('process') for s in state.get('active_checks',{}).values())]
    if any(alive(p) for p in jobs):raise Refusal('Reconciliation requires observed quiescence')
    report=load(checked(report_path,config['exclusions'],directory/'scratch'),262144)
    current=inventory(config)
    if report.get('source_versions')!=current or not report.get('reason') or not report.get('next_action'):raise Refusal('Recovery report must identify the exact inspected source edition and continuation')
    delta=changed(state['expected_sources'],current)
    if any(covers(p,config['protected_paths']) or not covers(p,config['write_paths']) for p in delta):raise Refusal('Changed source exceeds the authorized recoverable product scope')
    receipt=directory/'scratch'/('reconciliation-'+str(time.time_ns())+'.json')
    invalidated=[]
    for ident in state['tasks']:
        path=directory/'tasks'/(ident+'.json');task=load(path)
        if delta and task.get('source_versions')!=current:
            invalidated.append({'id':ident,'prior_stage':task['stage'],'prior_source_versions':task.get('source_versions')})
            task.update(stage='verification-stale',implemented=False,integrated=False,automated_verified=False,workflow_verified=False,
                        researcher_accepted=False,verification_stale_reason='Source edition changed during explicitly reviewed recovery',recovery_source_versions=current)
            write(path,task)
    write(receipt,{'observed_at':now(),'prior_sources':state['expected_sources'],'report':report,'changed_files':delta,'invalidated_tasks':invalidated,'does_not_grant_verification':True},exclusive=True)
    mutate(directory,lambda s:s.update(expected_sources=current,status='interrupted',next_action=report['next_action'],reconciliation=str(receipt)))
    return {'receipt':str(receipt),'changed_files':delta,'status':status(directory)}
# Create an assignment only from the active Manager, using a current inventory and declared task constraints.
def task_create(directory,spec_path):
    directory,state=root_record(directory);config=get_config(directory);assert_manager(state);baseline=check_scope(state,config)
    spec=load(checked(spec_path,config['exclusions'],directory),65536)
    if not spec.get('title') or not spec.get('objective') or not spec.get('acceptance') or not spec.get('source_references'):raise Refusal('Task requires objective, acceptance and authoritative source references')
    paths=[relative(p).as_posix() for p in spec.get('allowed_write_paths',[])]
    for path in paths:
        if covers(path,config['protected_paths']) or not covers(path,config['write_paths']):raise Refusal('Task write scope exceeds configured authority')
    for ref in spec['source_references']:
        path=relative(ref['path']).as_posix()
        if baseline.get(path)!=ref.get('sha256'):raise Refusal('Task source reference is stale or unavailable')
    with locked(directory):
        _,state=root_record(directory)
        if len(state['tasks'])>=config['max_tasks']:raise Refusal('Configured task limit reached')
        ident='task-'+str(state['next_task']).zfill(6);state['next_task']+=1;state['tasks'].append(ident)
        task={**spec,'schema':'wb.active-development.task.v1','id':ident,'created_at':now(),'created_by':state['manager']['thread_id'],'stage':'new','allowed_write_paths':paths,'steps':[],
            'implemented':False,'integrated':False,'automated_verified':False,'workflow_verified':False,'researcher_accepted':False,'source_versions':baseline,'qa_actor':None}
        write(directory/'tasks'/(ident+'.json'),task,exclusive=True);write(directory/'run.json',state)
    return task
# Persist a bounded substantive Manager checkpoint for later recovery.
def checkpoint(directory,body):
    directory,state=root_record(directory);assert_manager(state)
    if not isinstance(body,str) or not body.strip() or len(body)>12000:raise Refusal('Bounded substantive checkpoint required')
    path=directory/'scratch'/('checkpoint-'+str(time.time_ns())+'.org');write(path,'#+title: Development continuation\n#+language: en\n\n'+body+'\n',exclusive=True)
    mutate(directory,lambda s:s.update(last_checkpoint=str(path),next_action=body[:1000]))
    return {'checkpoint':str(path),'source_versions':state['expected_sources']}

# Run the approved argv from the permitted assignment context and retain the observed result.
def check_command(directory,step_id,argv_path,expected_exit=0):
    return run_check(directory, step_id, argv_path, expected_exit, 'check-'+uuid.uuid4().hex)

def run_check(directory, step_id, request, expected_exit, ident, unit_deadline=None):
    directory,state=root_record(directory);config=get_config(directory);safe_name(step_id)
    step=load(checked(directory/'steps'/step_id/'step.json',config['exclusions']))
    if not os.environ.get('CODEX_THREAD_ID') or os.environ['CODEX_THREAD_ID']!=step['actor'].get('thread_id') or step_id not in state['active_steps']:raise Refusal('Check belongs to actual active specialist')
    if not isinstance(request, dict):
        request=load(checked(request,config['exclusions'],directory/'steps'/step_id),65536)
    if unit_deadline is not None and (time.monotonic() >= unit_deadline or state['requested'] != 'run'):
        raise Refusal('Unit deadline or run control prevents launch')
    argv=request.get('argv');cwd=checked(request.get('cwd',config['project']),config['exclusions'])
    if not (below(cwd,Path(config['project'])) or below(cwd,directory/'steps'/step_id)):raise Refusal('Check cwd outside assigned scope')
    if not isinstance(argv,list) or not argv or len(argv)>100 or any(not isinstance(v,str) or len(v)>4000 for v in argv):raise Refusal('Bounded argv list required')
    allowed=config.get('check_executables',[sys.executable,'python3','node','npm','pytest'])
    if argv[0] not in allowed:raise Refusal('Check executable outside configured capability')
    folder=directory/'steps'/step_id/'checks'/ident;folder.mkdir(parents=True)
    before=inventory(config);stamp=now();config_deadline=state['deadline_unix']
    resource_before=None
    if config.get('resources',{}).get('enabled'):
        from ad_resources import collect,permitted_processes
        observer=process_identity(os.getpid());resource_before=collect(observer,[observer],config['project'],{'samples':1},config['exclusions'],config['project'])
        write(folder/'resource-before.json',resource_before,exclusive=True)
    process=subprocess.Popen(argv,cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    identity=process_identity(process.pid)
    if not identity:
        process.wait(timeout=2);raise Refusal('Check process identity unavailable')
    mutate(directory,lambda s:s.setdefault('active_checks',{}).update({ident:{'process':identity,'step_id':step_id}}))
    interrupted=None;progress=progress_mode(config);deadline=None if progress else min(time.time()+config['check_seconds'],config_deadline)
    try:
        while True:
            _,current=root_record(directory)
            if current['requested']=='stop' or deadline is not None and time.time()>=deadline or unit_deadline is not None and time.monotonic()>=unit_deadline:
                interrupted='stop' if current['requested']=='stop' else 'timeout';terminate_owned(identity)
            try:stdout,stderr=process.communicate(timeout=.1);break
            except subprocess.TimeoutExpired:continue
    finally:
        if process.poll() is None:terminate_owned(identity);process.wait(timeout=3)
        # Settle the check and observe the control under the same run lock.
        # Stop may have ended the child while communicate was waiting.
        def settle(state):
            state.setdefault('active_checks',{}).pop(ident,None)
            return state['requested']
        requested=mutate(directory,settle)
    if interrupted is None:
        if requested=='stop':
            interrupted='stop'
        elif process.returncode<0:
            interrupted='signal'
    if len(stdout)+len(stderr)>4_000_000:raise Refusal('Check output exceeds bound; no successful evidence claimed')
    write(folder/'stdout.log',stdout.decode('utf-8',errors='replace'),exclusive=True);write(folder/'stderr.log',stderr.decode('utf-8',errors='replace'),exclusive=True)
    resource_after=None
    if resource_before is not None:
        resource_after=collect(observer,[observer],config['project'],{'samples':1},config['exclusions'],config['project']);write(folder/'resource-after.json',resource_after,exclusive=True)
    receipt={'resource_evidence':{'before':'resource-before.json','after':'resource-after.json','scope':'check controller only; child peak not measured'} if resource_before is not None else None,'id':ident,'step_id':step_id,'task_id':step['task_id'],'role':step['role'],'native_thread_id':step['actor']['thread_id'],'argv':argv,'cwd':str(cwd),'start_utc':stamp,'end_utc':now(),'exit_code':process.returncode,'expected_exit':expected_exit,'matched_expected_exit':interrupted is None and process.returncode==expected_exit,'interrupted':interrupted,'process':identity,'sources_before':before,'sources_after':inventory(config),'stdout_sha256':digest(stdout),'stderr_sha256':digest(stderr)}
    write(folder/'receipt.json',receipt,exclusive=True);return receipt

def admit_result(directory,config,task,step,result,after):
    """Common strict source/evidence/stage admission, without persistence."""
    folder=directory/'steps'/step['id'];step_id=step['id'];actor=step['actor'];role=step['role']
    mapped='qa' if role=='verify' else role;before=step['source_before'];delta=changed(before,after)
    for path in delta:
        if mapped!='development' or covers(path,config['protected_paths']) or not covers(path,task['allowed_write_paths']):raise Refusal('Role changed product outside its assigned source scope')
    checks=[]
    for ident in result['checks']:
        safe_name(ident);receipt=load(folder/'checks'/ident/'receipt.json')
        if receipt['step_id']!=step_id or receipt['native_thread_id']!=actor['thread_id']:raise Refusal('Check evidence belongs to another assignment')
        if mapped!='development' and (receipt['sources_before']!=before or receipt['sources_after']!=after):raise Refusal('Check evidence does not cover the admitted source version before and after execution')
        checks.append(receipt)
    if role=='qa' and result['status']=='finding' and not checks:
        raise Refusal('Finding needs executed reproduction evidence; a failed product test is not a successful verification')
    if role=='development' and result['status']=='implemented' and not delta:raise Refusal('Implementation report has no source change')
    if mapped in {'ci'} or role=='verify':
        if result['status']=='passed' and (not checks or any(not r['matched_expected_exit'] or r['exit_code']!=0 for r in checks)):raise Refusal('Passing integration/verification needs actual successful checks')
    if role=='qa':
        if result['status']=='finding' and not result['findings']:raise Refusal('Finding requires its observed discrepancy')
        task['stage']={'finding':'finding','no-finding':'investigated','blocked':'blocked'}.get(result['status'],'blocked');task['qa_actor']=dict(actor)
    elif role=='development':
        task.update(integrated=False,automated_verified=False,workflow_verified=False)
        task['implemented']=result['status']=='implemented';task['stage']='implemented' if task['implemented'] else 'blocked'
    elif role=='ci':
        task['integrated']=result['status']=='passed';task['automated_verified']=task['integrated'];task['stage']='integrated' if task['integrated'] else 'ci-failed'
    else:
        if actor['thread_id']==next((s['actor']['thread_id'] for s in (load(directory/'steps'/p/'outcome.json') for p in task['steps']) if s['role']=='development'),None):raise Refusal('Implementation cannot independently verify itself')
        task['workflow_verified']=result['status']=='passed';task['stage']='verified' if task['workflow_verified'] else 'verification-failed'
    task['steps'].append(step_id);task['source_versions']=after
    outcome={**step,'actor':dict(actor),'status':'recorded','end_utc':now(),'result':result,'source_after':after,'changed_files':delta}
    return task,outcome

def validate_resource_append(directory,config,state,step,previous,links):
    """Pure existing append-only schema/check/ownership admission, shared by recovery."""
    if (not isinstance(previous,list) or not isinstance(links,list)
            or links[:len(previous)]!=previous or len(links)!=len(set(str(p) for p in links))):
        raise Refusal('Resource evidence must be append-only unique links')
    for link in links[len(previous):]:
        if not isinstance(link,str):raise Refusal('Invalid resource evidence link')
        path=checked(link,config['exclusions'],directory)
        if not path.name.startswith('resource-') or path.suffix!='.json':raise Refusal('Invalid resource evidence filename')
        evidence=load(path,524288)
        if not isinstance(evidence,dict):raise Refusal('Resource evidence object required')
        from ad_resources import workload,baseline
        schema=evidence.get('schema')
        if schema=='wb.active-development.workload.v1':workload(evidence)
        elif schema=='wb.active-development.baseline.v1':baseline(evidence)
        elif schema!='wb.active-development.resources.v1':raise Refusal('Unknown resource evidence schema')
        specialist=evidence.get('step_id')==step['id']
        expected=directory/'steps'/step['id']/'scratch' if specialist else directory/'scratch'
        owner=step['actor']['thread_id'] if specialist else state['manager']['thread_id']
        if (path.parent!=expected
                or evidence.get('run_id')!=state['id'] or evidence.get('task_id')!=step['task_id']
                or evidence.get('step_id')!=(step['id'] if specialist else None)
                or evidence.get('created_by_thread')!=owner or evidence.get('acceptance_granted') is not False):
            raise Refusal('Resource evidence ownership mismatch')
        if evidence.get('check_id') is not None:
            if not specialist:raise Refusal('Manager resource evidence cannot own a specialist check')
            receipt=load(checked(directory/'steps'/step['id']/'checks'/safe_name(evidence['check_id'])/'receipt.json',config['exclusions']))
            if receipt.get('step_id')!=step['id'] or receipt.get('native_thread_id')!=owner:
                raise Refusal('Resource check ownership mismatch')

def persist_role_result(directory,config,state,task,step,result,after):
    """Admit under the run lock, retaining only validated append-only resource links."""
    with locked(directory):
        _,current=root_record(directory)
        active=current.get('active_steps',{}).get(step['id'])
        if (current['id']!=state['id'] or current['manager']!=state['manager']
                or current.get('expected_sources')!=state.get('expected_sources')
                or not active or any(active.get(k)!=step.get(k) for k in ('id','task_id','role','actor'))):
            raise Refusal('Admission run, source or assignment identity changed')
        task_path=checked(directory/'tasks'/(safe_name(task['id'])+'.json'),config['exclusions'],directory/'tasks')
        fresh=load(task_path)
        if ({k:v for k,v in fresh.items() if k!='resource_evidence'}
                !={k:v for k,v in task.items() if k!='resource_evidence'}):
            raise Refusal('Admission task identity, source or stage changed')
        validate_resource_append(directory,config,current,step,task.get('resource_evidence',[]),fresh.get('resource_evidence',[]))
        admitted,outcome=admit_result(directory,config,fresh,step,result,after)
        write(directory/'steps'/step['id']/'outcome.json',outcome,exclusive=True)
        write(task_path,admitted)
        current.update(expected_sources=after,next_action=task['id']+' '+admitted['stage'],updated_at=now())
        write(directory/'run.json',current)
        return admitted,outcome

# Validate the assigned role, scope, task state and dependencies before preparing a specialist step.
def role_delegate(directory,task_id,role,instruction_path):
    directory,state=root_record(directory);config=get_config(directory);assert_manager(state);before=check_scope(state,config)
    safe_name(task_id);task_path=directory/'tasks'/(task_id+'.json');task=load(task_path)
    if state['delegations']>=config['max_delegations']:raise Refusal('Delegation budget exhausted')
    if state['active_steps']:raise Refusal('One specialist writer at a time; await the assigned outcome')
    instruction=read(checked(instruction_path,config['exclusions'],directory),32000).decode()
    if not instruction.strip():raise Refusal('Specific assignment instruction required')
    if role=='verify' and task['stage']=='verification-failed':
        from ad_recovery import retry_partial_verification
        retry_partial_verification(directory,task_id);task=load(task_path)
    allowed={'qa':{'new','verification-stale'},'development':{'finding','ci-failed','verification-failed'},'ci':{'implemented'},'verify':{'integrated'}}
    if role not in allowed or task['stage'] not in allowed[role]:raise Refusal('Independent workflow stage does not permit this assignment')
    mapped='qa' if role=='verify' else role
    actor=task.get('qa_actor') if role=='verify' else None
    if actor:agent(config,'resume',actor['name'],'--id',str(actor['id']),'--caller',actor['caller'])
    else:actor=allocate(config,mapped,state['manager']['thread_id'],task_id+': '+role+' — '+task['objective'])
    step_id='step-'+uuid.uuid4().hex;folder=directory/'steps'/step_id;folder.mkdir();(folder/'scratch').mkdir();(folder/'checks').mkdir()
    step={'id':step_id,'role':role,'task_id':task_id,'actor':actor,'process':None,'status':'starting','start_utc':now(),'source_before':before}
    write(folder/'step.json',step,exclusive=True)
    def update_actor(value):
        step['actor']=value;write(folder/'step.json',step);mutate(directory,lambda s:s['active_steps'].update({step_id:dict(step)}))
    def update_process(value):
        step['process']=value;write(folder/'step.json',step);mutate(directory,lambda s:s['active_steps'].update({step_id:dict(step)}))
    mutate(directory,lambda s:(s.update(delegations=s['delegations']+1),s['active_steps'].update({step_id:dict(step)})))
    result=None;error=None
    try:
        def tick():
            _,current=root_record(directory)
            if current['requested']=='stop' or not progress_mode(config) and time.time()>=current['deadline_unix']:raise Refusal('Owned specialist interrupted at control/time boundary')
        if not actor.get('bound'):bootstrap(config,actor,folder/'bootstrap',update_process,update_actor,tick)
        step['status']='work';update_actor(dict(actor))
        context={'run_dir':str(directory),'step_id':step_id,'task':task,'project':config['project'],'role':role,'work_directory':str(folder/'scratch'),'parent_manager_thread':state['manager']['thread_id'],'source_versions':before,'protected_paths':config['protected_paths'],'assignment':instruction,'authority_reference':config['authorization_source']}
        write(folder/'context.json',context,exclusive=True)
        prompt=('AUTHORIZED BOUNDED SPECIALIST ASSIGNMENT. First verify your native CODEX_THREAD_ID matches the assigned actor and run installed Session startup for that actual child. Read only its named owner/latest handoff and give the required concise recovery summary in '+config.get('conversation_language','English')+'; historical tasks remain inactive. '
            'Write technical artifacts and all final structured result strings in '+config.get('artifact_language','English')+'. '
            'You are a delegated specialist, not owner of the parent handoff or development run. Never bind another Profile, save/park a shared Session Profile, delegate further, edit managed run/task/Profile projections, install dependencies, leave jobs or expand authority. '
            'Your full immutable persona was supplied to this same Thread during bootstrap. Preserve its boundaries. Inspect current assigned sources selectively. '
            'QA/verification/CI MUST NOT change product sources; Development may change ONLY task.allowed_write_paths and must preserve protected requirements and independent QA artifacts. '
            f'Write reports/tests/evidence only in your supplied work_directory. Run the assigned CLI {CLI} with python3, followed by the subcommand and --run {directory} --step {step_id}. '
            'If the next check depends on interpreting an earlier result, read it before choosing the next check. For a single check use check --argv-file FILE with a local JSON argv/cwd object and optional --expected-exit N. '
            f'For independent, predefined checks you can use check-unit --operation OP --plan FILE with a stable OP and a step-local plan as described in {PACKAGE / "references/logical-refactoring.org"} (Operating a fixed check unit). '
            'Inspect item statuses and first_error. After an interrupted reply, recover the original observation with unit-result --operation OP using the same operation ID. '
            'Return only bare per-check receipt IDs in checks. Put explanations in summary/evidence. Retain failure logs. A product test expected to pass may correctly fail when reproducing a finding; keep the honest expected and actual exit codes instead of relabelling the product failure as success. A nonzero harness error alone is not a reproduced defect: inspect its cause and provide expected/actual behavior plus evidence. CI/verification passed requires actual zero-exit check receipts. '
            'Return exactly the output schema. Parent records lifecycle memory after observing exit; do not change managed lifecycle files. No actual scientific/provider job is authorized from source examples.\n\nASSIGNED ACTOR\n'+json.dumps(actor)+'\n\nEXACT BOUNDED CONTEXT\n'+json.dumps(context,ensure_ascii=False))
        if config.get('resources',{}).get('enabled'):prompt+='\n\n'+RESOURCE_GUIDANCE+'\nResource CLI: resource --run RUN --request FILE, a bounded JSON request under the current run; inspect references in task.resource_evidence.'
        result=Native(config,actor,folder/'work',update_process,update_actor,tick).phase('work',prompt,SCHEMA)
        task,outcome=persist_role_result(directory,config,state,task,step,result,inventory(config))
        lifecycle='IDLE' if role=='qa' and task['stage']=='finding' else 'DONE'
        memory(config,actor,'Native '+role+' outcome for '+task_id+': '+result['status']+'\n'+result['summary'],folder/'outcome.json',lifecycle)
        return outcome
    except Exception as exc:
        error=type(exc).__name__+': '+str(exc);step.update(status='interrupted',error=error,end_utc=now(),actor=dict(actor))
        write(folder/'interrupted.json',step,exclusive=True)
        memory(config,actor,'Interrupted '+role+' for '+task_id+'; partial files/evidence retained. '+error,folder/'interrupted.json','PARKED')
        raise
    finally:
        mutate(directory,lambda s:s['active_steps'].pop(step_id,None))

# Maintain one worker per run through a nonblocking local lock and explicit control states.
def manager_worker(directory):
    directory,state=root_record(directory);config=get_config(directory);actor=state['manager']
    with locked(directory,'worker.lock',blocking=False):
        # Avoid the launcher's small state-registration race.
        mutate(directory,lambda s:s.update(worker=process_identity(os.getpid()),status='active'))
        def process(value):mutate(directory,lambda s:s.update(manager_process=value))
        def actor_update(value):mutate(directory,lambda s:s.update(manager=value))
        def tick():
            _,s=root_record(directory)
            if s['requested']=='stop':raise Refusal('Explicit Stop')
            if s['requested']=='pause' and not s['active_steps']:raise Refusal('Explicit Pause reached safe boundary')
            if not progress_mode(config) and time.time()>=s['deadline_unix']:raise Refusal('Configured run time exhausted')
        outcome=None;error=None;terminal='blocked'
        try:
            if not actor.get('bound'):bootstrap(config,actor,directory/('manager-bootstrap-'+str(time.time_ns())),process,actor_update,tick)
            while True:
                _,s=root_record(directory);tick()
                context={'run_dir':str(directory),'project':config['project'],'objective':config['objective'],'authority_reference':config['authorization_source'],'profile':config['profile_selection']['profile'],'current_state':s,'config':{k:config[k] for k in ['protected_paths','write_paths','max_tasks','max_delegations']},'cli':str(CLI)}
                prompt=('AUTHORIZED ACTIVE DEVELOPMENT MANAGER. Verify actual CODEX_THREAD_ID equals your assigned native Thread; run installed Session startup for this child, read named owner/latest handoff and provide the concise recovery summary in '+config.get('conversation_language','English')+' as required. Keep historical tasks inactive. '
                    'Write technical artifacts and all final structured result strings in '+config.get('artifact_language','English')+'. '
                    'Your task is ONLY the explicitly configured project, objective and current authorization below. Parent owns work outside this run. Historical recovery may describe other projects or completed stages; those descriptions do not activate them. Do not substitute a historical project or stage for this current target. '
                    'The full immutable Agent Profile snapshot was loaded in this same Thread during bootstrap. You must actively inspect the project/requirements/evidence, choose useful priorities and coordinate actual specialists. Do not wait for a submitted issue. '
                    'Product source is read-only for you; bounded remediation belongs to Development. Do not edit managed run/task/Profile records directly. Do not invoke a new orchestration framework, unapproved network/MCP, dependencies, external push/deploy or scientific jobs. '
                    'Use the EXISTING package CLI via ordinary local tools. inspect --run RUN returns source inventory/current tasks/control. '
                    'Author a task specification JSON under RUN/scratch with title, objective, acceptance (nonempty list), source_references ([{path,sha256}] from inspect), allowed_write_paths (within configured write_paths). '
                    'task --run RUN --spec FILE creates a stable task ID. Write each bounded assignment text under RUN/scratch. '
                    'delegate --run RUN --task ID --role qa|development|ci|verify --instruction-file FILE invokes the actual assigned role. '
                    'The enforced order for corrections is qa finding → development → ci → independent verify; inspect returned evidence and actual source before choosing next action. QA finding requires actual executed reproduction, not passing product tests: inspect failed assertions and distinguish a demonstrated defect from a broken harness. QA no-finding is valid but not an invented defect or behavioral pass. '
                    'If CI or verification fails, return to Development with bounded corrections. Never weaken QA or protected requirements. '
                    'checkpoint --run RUN --text TEXT records exact continuation. Check control via inspect between substantive actions. '
                    'After a VERIFIED task, you MUST independently reassess and SELECT/INITIATE another meaningful investigation without another user prompt. Do not end after a task list, first correction or passing CI. Avoid repeating unchanged coverage. '
                    'At explicit Pause/Stop, a configured time/task/delegation bound or a genuine blocking prerequisite, save exact next action and end truthfully. For no actionable work, explain evidence and bounded idle/reinspection rather than manufacture tasks. '
                    'Do not save/park shared Session Profile handoffs or leave background jobs; parent owns native/lifecycle completion. Your tool commands may await actual delegated native instances. '
                    'Return the final schema with status paused/stopped/idle/bounded/blocked/partial only at that real boundary. No prose or synthetic response is independent runtime evidence.\n\nEXACT RUN CONTEXT\n'+json.dumps(context,ensure_ascii=False))
                if config.get('resources',{}).get('enabled'):prompt+='\n\n'+RESOURCE_GUIDANCE+'\nUse resource --run RUN --request FILE for observe/workload/baseline/compare/dispatch records. Required resource cost estimates and unsupported availability may defer native launch; preserve exact recovery.'
                folder=directory/('manager-turn-'+str(time.time_ns()))
                outcome=Native(config,actor,folder,process,actor_update,tick).phase('work',prompt,SCHEMA,timeout=max(1,int(s['deadline_unix']-time.time())))
                _,s=root_record(directory)
                if s['requested']!='run':terminal='paused' if s['requested']=='pause' else 'stopped';break
                if not progress_mode(config) and time.time()>=s['deadline_unix'] or len(s['tasks'])>=config['max_tasks'] or s['delegations']>=config['max_delegations']:terminal='bounded';break
                if outcome['status'] in ['idle','blocked']:terminal=outcome['status'];break
                if s['continuations']>=config['max_continuations']:terminal='interrupted';break
                mutate(directory,lambda row:row.update(continuations=row['continuations']+1,next_action='Manager ended before a run boundary; resume its native Thread for reassessment'))
        except Exception as exc:
            error=type(exc).__name__+': '+str(exc);_,s=root_record(directory)
            terminal='paused' if s['requested']=='pause' else 'stopped' if s['requested']=='stop' else 'bounded' if not progress_mode(config) and time.time()>=s['deadline_unix'] else 'blocked'
        finally:
            _,s=root_record(directory)
            # Account for owned descendants if manager interruption ended its tool call.
            for step in [*s.get('active_checks',{}).values(),*s['active_steps'].values()]:
                terminate_owned(step.get('process'))
            body='Run '+terminal+'.\n'+(error or (outcome or {}).get('summary','No completed native outcome'))+'\nNext: '+s['next_action']
            note=memory(config,actor,body,directory,'DONE' if terminal in ['stopped','idle'] and not s['active_steps'] else 'PARKED')
            mutate(directory,lambda row:row.update(status=terminal,manager_process=None,ended_at=now(),error=error,manager_lifecycle=note.get('state'),next_action=(outcome or {}).get('next_action') or row['next_action']))
    return status(directory)
