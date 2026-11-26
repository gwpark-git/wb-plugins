"""Inert bounded resource evidence; no targets are authorized by this module.

Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import copy,math,os,time
from pathlib import Path
from ad_common import Refusal,alive,checked,digest,encoded,load,now,process_identity,read,write

VERSION='wb.active-development.resources.v1'
ROLE_CONTRACT='wb.active-development.resource-roles.v1'
def number(value,label,low=0,high=10**18,integer=False):
    if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high or (integer and type(value)is not int):
        raise Refusal('Invalid bounded resource number: '+label)
    return value

# Validate the bounded resource settings and carry units, scope, source and limits beside each reported measurement.
def policy(value):
    if not isinstance(value,dict):raise Refusal('Explicit resource policy required')
    out=dict(value)
    for key,default,low,high,integer in [('samples',1,1,120,True),('interval_seconds',.1,.01,5,False),('max_seconds',5,.01,30,False),('max_record_bytes',131072,2048,524288,True),('max_overhead_seconds',1,.001,5,False),('max_concurrency',1,1,10,True),('max_observation_age_seconds',5,.01,30,False)]:
        out[key]=number(out.get(key,default),key,low,high,integer)
    if (out['samples']-1)*out['interval_seconds']>out['max_seconds']:raise Refusal('Sampling duration exceeds ceiling')
    if out.get('unknown_policy','defer')!='defer':raise Refusal('Unknown resource support must defer dispatch')
    out['unknown_policy']='defer'
    return out

def metric(name,value,unit,scope,source,target,method,reason=None):
    if value is not None:number(value,name)
    return {'name':name,'value':value,'unit':unit,'scope':scope,'source':source,'target':target,'observed_at_utc':now(),'method':method,'limitations':reason or 'Point observation; no overlapping scopes are summed','unavailable_reason':reason if value is None else None}

# Match a sampled process to its exact permitted lifetime, not to a PID alone.
def owned(identity,permitted):
    if not isinstance(identity,dict) or not any(identity==item for item in permitted if isinstance(item,dict)):raise Refusal('Target is not explicitly owned/permitted')
    current=process_identity(identity.get('pid'))
    if current!=identity:raise Refusal('Stale process lifetime or command identity')
    return current

def sample(identity,permitted,disk_root,exclusions=(),scope_root=None):
    # Exclusions/symlinks checked before any target data or filesystem observation.
    disk_root=checked(disk_root,exclusions,scope_root)
    target=owned(identity,permitted);root=Path('/proc')/str(target['pid'])
    stat=read(checked(root/'stat',exclusions),65536).decode();fields=stat[stat.rindex(')')+2:].split()
    page=os.sysconf('SC_PAGE_SIZE');ticks=os.sysconf('SC_CLK_TCK')
    values=[metric('rss',int(fields[21])*page,'bytes','process','linux.proc.stat',target,'resident pages * page size'),
            metric('cpu_time',(int(fields[11])+int(fields[12]))/ticks,'seconds','process','linux.proc.stat',target,'user + system ticks / clock ticks')]
    try:
        io=dict(line.split(':',1) for line in read(checked(root/'io',exclusions),65536).decode().splitlines())
        for name in ['read_bytes','write_bytes']:values.append(metric(name,int(io[name]),'bytes','process','linux.proc.io',target,'cumulative process storage I/O'))
    except (OSError,KeyError,ValueError) as exc:
        for name in ['read_bytes','write_bytes']:values.append(metric(name,None,'bytes','process','linux.proc.io',target,'cumulative process storage I/O',type(exc).__name__))
    from ad_storage import open_directory,filesystem
    _,disk_fd=open_directory(disk_root,exclusions,scope_root)
    try:fs,v=filesystem(disk_fd)
    finally:os.close(disk_fd)
    disk=metric('disk_available',v.f_bavail*v.f_frsize,'bytes','filesystem','os.statvfs',str(disk_root),'available blocks for caller','Shared filesystem; delta is not attributable temporary-file growth')
    disk['filesystem']=fs;values.append(disk)
    try:
        mem=dict(line.split(':',1) for line in read(checked('/proc/meminfo',exclusions),65536).decode().splitlines())
        values.append(metric('memory_available',int(mem['MemAvailable'].split()[0])*1024,'bytes','linux-visible-system','linux.proc.meminfo','current Linux view','MemAvailable KiB * 1024','May exceed container limit; never substitutes for effective dispatch limit'))
    except (OSError,KeyError,ValueError):
        values.append(metric('memory_available',None,'bytes','linux-visible-system','linux.proc.meminfo','current Linux view','MemAvailable','Unavailable Linux system observation'))
    from ad_memory import effective_memory
    proof=effective_memory(target,permitted,exclusions)
    effective=metric('effective_memory_available',proof['value'],'bytes','effective-execution-limit','linux.cgroup-v2+proc.meminfo',target,proof['method'],proof.get('unavailable_reason'))
    effective['proof']=proof
    values.append(effective)
    for name,scope in [('cgroup_memory','cgroup'),('swap','process'),('heap','browser'),('compressed','host'),('cache','process'),('temporary_growth','filesystem')]:
        values.append(metric(name,None,'bytes',scope,'unsupported',target,'not collected','No reviewed adapter or attribution available; unavailable is not zero'))
    owned(identity,permitted)
    return {'observed_at_utc':now(),'metrics':values}

# Sample at configured intervals and track the observer's wall-time overhead alongside the points.
def collect(identity,permitted,disk_root,settings,exclusions=(),scope_root=None):
    settings=policy(settings);start=time.monotonic();overhead=0;points=[]
    for index in range(settings['samples']):
        if index:
            target=start+index*settings['interval_seconds'];time.sleep(max(0,target-time.monotonic()))
        if time.monotonic()-start>settings['max_seconds']:raise Refusal('Observation time ceiling reached')
        tick=time.monotonic();points.append(sample(identity,permitted,disk_root,exclusions,scope_root));overhead+=time.monotonic()-tick
        if overhead>settings['max_overhead_seconds']:raise Refusal('Observation overhead ceiling reached')
        if len(encoded(points))>settings['max_record_bytes']-1024:raise Refusal('Observation record growth ceiling reached')
    result={'schema':VERSION,'kind':'observation','start_utc':points[0]['observed_at_utc'],'end_utc':now(),'target':identity,'policy':settings,'points':points,'elapsed_seconds':time.monotonic()-start,'overhead_seconds':overhead,'peak_semantics':'maximum of sampled observations only; transient peaks may be missed','record_bytes':0}
    for _ in range(3):result['record_bytes']=len(encoded(result))
    if len(encoded(result))>settings['max_record_bytes']:raise Refusal('Observation record ceiling reached')
    return result

WORKLOAD_FIELDS=('workload_id','revision','environment','configuration','start_state','ordered_operations','repeats','method','sampling','stabilization','functional_oracle','evidence','uncertainty')
# Require comparable workload and baseline identities before judging resource differences.
def workload(value):
    if not isinstance(value,dict) or value.get('schema')!='wb.active-development.workload.v1':raise Refusal('Versioned workload required')
    if any(key not in value or value[key] in (None,'',[],{}) for key in WORKLOAD_FIELDS):raise Refusal('Incomplete reproducible workload contract')
    if len(encoded(value))>65536:raise Refusal('Workload contract exceeds bound')
    number(value['repeats'],'repeats',1,120,True)
    if not isinstance(value['ordered_operations'],list) or len(value['ordered_operations'])>100:raise Refusal('Bounded ordered operations required')
    if not all(isinstance(v,str) and 0<len(v)<=1000 for v in value['ordered_operations']):raise Refusal('Invalid ordered operation')
    policy(value['sampling'])
    for key in ['workload_id','revision','method','functional_oracle']:
        if not isinstance(value[key],str) or not 0<len(value[key])<=1000:raise Refusal('Invalid workload identity: '+key)
    return copy.deepcopy(value)

def baseline(value):
    if not isinstance(value,dict) or value.get('schema')!='wb.active-development.baseline.v1':raise Refusal('Versioned baseline required')
    if len(encoded(value))>524288:raise Refusal('Baseline exceeds bound')
    w=workload(value['workload']);cycles=value.get('cycles')
    if not isinstance(cycles,list) or len(cycles)!=w['repeats']:raise Refusal('Every repeated cycle needs initial/peak/post evidence')
    for cycle in cycles:
        if not isinstance(cycle,dict) or not cycle.get('evidence') or cycle.get('functional_pass') is not True:raise Refusal('Independent functional evidence must pass in every cycle')
        for key in ['initial','peak','post','stabilization_seconds']:
            number(cycle.get(key),key)
        if cycle['peak']<max(cycle['initial'],cycle['post']):raise Refusal('Peak cannot be below observed initial/post')
    for key in ['metric','unit','scope','source','target','method','limitations']:
        if not value.get(key):raise Refusal('Metric identity and limitations required')
    supported={'rss':('bytes','process'),'cpu_time':('seconds','process'),'read_bytes':('bytes','process'),'write_bytes':('bytes','process'),'disk_available':('bytes','filesystem'),'storage_logical_bytes':('bytes','owned-artifacts')}
    if value['metric'] not in supported or (value['unit'],value['scope'])!=supported[value['metric']]:raise Refusal('Unsupported metric or incorrect unit/scope')
    if value['source']=='unsupported':raise Refusal('Unsupported source cannot produce a baseline')
    if value['metric']=='storage_logical_bytes':
        from ad_storage import validated
        scopes=[]
        for cycle in cycles:
            manifests=cycle.get('storage_manifests',{})
            initial,scope=validated(manifests.get('initial'));post,fresh=validated(manifests.get('post'))
            if initial!=cycle['initial'] or post!=cycle['post'] or scope!=fresh:raise Refusal('Storage baseline numbers/root identities differ from pinned manifests')
            scopes.append(scope)
        if any(scope!=scopes[0] for scope in scopes):raise Refusal('Storage cycle scopes differ')
    return value

def compare(before,after,threshold):
    before=baseline(before);after=baseline(after)
    if before['metric'] not in ('rss','storage_logical_bytes') or after['metric'] not in ('rss','storage_logical_bytes'):
        raise Refusal('Peak reduction comparison supports RSS only; cumulative counters and available capacity require distinct delta/direction contracts')
    if not isinstance(threshold,dict) or not isinstance(threshold.get('justification'),str) or not threshold['justification'].strip():raise Refusal('Explicit justified threshold required')
    relative=number(threshold.get('minimum_fraction'),'minimum_fraction',0,1)
    retention_limit=number(threshold.get('max_retained_growth'),'max_retained_growth')
    for key in WORKLOAD_FIELDS:
        if key not in ('revision','evidence') and before['workload'][key]!=after['workload'][key]:raise Refusal('Materially incompatible workloads: '+key)
    for key in ['metric','unit','scope','source','method']:
        if before[key]!=after[key]:raise Refusal('Incompatible metric identity: '+key)
    if not isinstance(after.get('tradeoffs'),str) or not after['tradeoffs'].strip():raise Refusal('Measured tradeoffs and preservation statement required')
    if before['metric']=='storage_logical_bytes':
        from ad_storage import validated
        if validated(before['cycles'][0]['storage_manifests']['initial'])[1]!=validated(after['cycles'][0]['storage_manifests']['initial'])[1]:raise Refusal('Storage comparison root/filesystem scopes differ')
        old=sum(max(0,c['post']-c['initial']) for c in before['cycles'])/len(before['cycles'])
        new=sum(max(0,c['post']-c['initial']) for c in after['cycles'])/len(after['cycles'])
    else:
        old=sum(c['peak'] for c in before['cycles'])/len(before['cycles']);new=sum(c['peak'] for c in after['cycles'])/len(after['cycles'])
    retained=[c['post']-c['initial'] for c in after['cycles']]
    fraction=(old-new)/old if old else None
    return {'schema':VERSION,'kind':'comparison','observed_at_utc':now(),'before_sha256':digest(encoded(before)),'after_sha256':digest(encoded(after)),'threshold':threshold,'fraction_reduction':fraction,'retained_growth_by_cycle':retained,'improved':fraction is not None and fraction>=relative and max(retained)<=retention_limit,'functional_invariants_passed':True,'tradeoffs':after['tradeoffs'],'limits':'Supplied independently evidenced cycle observations, not causal attribution or native workflow acceptance'}

# Compare measured available space and memory with scoped estimates. This is admission evidence, not allocation.
def dispatch(settings,availability,owned_processes,cost):
    settings=policy(settings)
    for key in ['memory_bytes','disk_bytes','observation_overhead_bytes']:number(cost.get(key),key)
    number(cost.get('estimated_seconds'),'estimated_seconds',.001,1800)
    if not isinstance(cost.get('basis'),str) or not cost['basis'].strip():raise Refusal('Estimated cost basis required')
    if not isinstance(owned_processes,list) or len(owned_processes)>100:raise Refusal('Bounded owned process identities required')
    unique={}
    for item in owned_processes:
        if not isinstance(item,dict):raise Refusal('Invalid owned process identity')
        if alive(item):unique[(item['pid'],item['start_ticks'],item['boot_id'])]=item
    if not isinstance(availability,dict) or availability.get('schema')!=VERSION or not availability.get('points'):raise Refusal('Current supported observation required')
    import datetime
    try:age=(datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(availability['end_utc'])).total_seconds()
    except (ValueError,TypeError,KeyError):raise Refusal('Invalid observation UTC time')
    number(age,'observation age',0,settings['max_observation_age_seconds'])
    found={m['name']:m for m in availability['points'][-1]['metrics']}
    reasons=[]
    for name,required in [('effective_memory_available',cost['memory_bytes']+cost['observation_overhead_bytes']),('disk_available',cost['disk_bytes'])]:
        item=found.get(name)
        if not item or item.get('value') is None:reasons.append(name+' unavailable; defer under explicit unknown policy');continue
        if item.get('unit')!='bytes' or not item.get('source') or not item.get('scope') or item.get('source')=='unsupported':raise Refusal('Unsupported availability identity')
        if name=='effective_memory_available' and item['scope'] not in ['container','effective-execution-limit']:raise Refusal('Host memory cannot substitute for execution limit')
        if name=='disk_available' and item['scope']!='filesystem':raise Refusal('Disk availability requires filesystem scope')
        number(item['value'],name)
        if item['value']<required:reasons.append(name+' insufficient for estimated cost plus observation overhead')
    if len(unique)>=settings['max_concurrency']:reasons.append('Owned live concurrency limit reached')
    from ad_storage import dispatch_storage
    storage_reasons,storage_plan=dispatch_storage(settings,availability,cost)
    reasons.extend(storage_reasons)
    return {'schema':VERSION,'kind':'dispatch','observed_at_utc':now(),'allowed':not reasons,'reasons':reasons,'owned_live_count':len(unique),'cost':cost,'storage_plan':storage_plan,'next_action':'Launch only the already authorized bounded target' if not reasons else 'Preserve state; obtain supported fresh availability or reduce authorized noncritical workload, then retry','acceptance_granted':False}

# Derive permitted process identities only from the existing run and supervised work.
def permitted_processes(state):
    return [p for p in [state.get('worker'),state.get('manager_process'),*(v.get('process') for v in state.get('active_steps',{}).values()),*(v.get('process') for v in state.get('active_checks',{}).values())] if p]

RESOURCE_GUIDANCE=('Resource workflow: inspect resource evidence in existing run/task/step/check paths. Manager selects a scoped investigation and cost; QA separates observation, hypothesis and causal evidence; Development preserves independent functional oracles and useful caches/data/recovery; CI and SAME QA compare compatible workloads with functional AND resource evidence. Unsupported is null, never zero; no overlapping scope sums or host/browser inference. Storage uses configured roots and bounded no-follow union manifests, explicit task/component/workload operation evidence and conservative lifecycle. Separate logical/allocated bytes from unknown physical/reclaimable capacity; useful caches/authoritative/history/recovery survive. Compare pinned positive storage growth, never free capacity/raw I/O. Dispatch storage temporary/output/reserve and owned growth budgets against the configured fresh actual filesystem; missing/changed support defers without redirect or cleanup. A script/template cannot grant workflow or researcher acceptance.')

def native_preflight(config,actor):
    settings=policy(config['resources']);root=checked(config['resource_run_dir'],config['exclusions']);state=load(root/'run.json')
    # Current run-owned worker is a measurement target, never inferred host authority.
    identity=state.get('worker');permitted=permitted_processes(state)
    role=next((k for k,v in config['roles'].items() if v==actor['name']),None)
    cost=settings.get('costs',{}).get(role)
    if not isinstance(cost,dict):raise Refusal('Explicit per-role resource cost estimate required')
    disk_root=config['project']
    if cost.get('storage') is not None:
        from ad_storage import root_probe
        try:disk_root=root_probe(settings,cost['storage']['root_id'],config['exclusions'],config['project'])[0]['path']
        except (OSError,Refusal,KeyError) as exc:
            return {'schema':VERSION,'kind':'dispatch','observed_at_utc':now(),'allowed':False,
                    'reasons':['Storage target unavailable; defer: '+str(exc)],'cost':cost,
                    'next_action':'Preserve state and obtain the configured actual filesystem; no redirect',
                    'acceptance_granted':False}
    availability=collect(identity,permitted,disk_root,{**settings,'samples':1},config['exclusions'],config['project'])
    native=[p for p in [state.get('manager_process'),*(v.get('process') for v in state.get('active_steps',{}).values())] if p]
    result=dispatch(settings,availability,native,cost);result['availability']=availability
    return result

# Dispatch a versioned resource request through the same declared run and storage scope.
def resource_command(directory,request_path):
    from ad_run import root_record,get_config
    from ad_common import locked,safe_name
    directory,state=root_record(directory);config=get_config(directory);thread=os.environ.get('CODEX_THREAD_ID')
    step=next((s for s in state['active_steps'].values() if s['actor'].get('thread_id')==thread),None)
    if thread!=state['manager'].get('thread_id') and step is None:raise Refusal('Resource operation belongs to actual Manager or active specialist')
    output=directory/'steps'/step['id']/'scratch' if step else directory/'scratch'
    request=load(checked(request_path,config['exclusions'],output),524288)
    action=request.get('action');task_id=request.get('task_id') or (step['task_id'] if step else None)
    if task_id:safe_name(task_id)
    if step and task_id!=step['task_id']:raise Refusal('Resource evidence belongs to assigned task')
    if action=='storage':
        if not task_id:raise Refusal('Storage evidence needs an existing task ID')
        task=load(checked(directory/'tasks'/(task_id+'.json'),config['exclusions'],directory/'tasks'))
        if task.get('id')!=task_id:raise Refusal('Storage evidence task identity mismatch')
    if action=='observe':result=collect(request['target'],permitted_processes(state),config['project'],request['settings'],config['exclusions'],config['project'])
    elif action=='storage':
        from ad_storage import measure,delta,classify
        operation=request.get('operation')
        if operation=='measure':result=measure(config,request.get('root_ids'))
        elif operation=='delta':result=delta(request.get('before'),request.get('after'),request.get('attribution'),task_id)
        elif operation=='classify':result=classify(config,request.get('value'))
        else:raise Refusal('Unsupported storage operation; no cleanup executor')
    elif action=='workload':result=workload(request['value'])
    elif action=='baseline':result=baseline(request['value'])
    elif action=='compare':result=compare(request['before'],request['after'],request['threshold'])
    elif action=='dispatch':result=native_preflight(config,step['actor'] if step else state['manager'])
    else:raise Refusal('Unknown resource evidence action')
    result={**result,'run_id':state['id'],'task_id':task_id,'step_id':step['id'] if step else None,'check_id':request.get('check_id'),'created_by_thread':thread,'acceptance_granted':False}
    if request.get('check_id'):
        if step is None:raise Refusal('Check reference needs actual specialist')
        ident=safe_name(request['check_id']);receipt=load(checked(directory/'steps'/step['id']/'checks'/ident/'receipt.json',config['exclusions']))
        if receipt['native_thread_id']!=thread:raise Refusal('Check reference actor mismatch')
    path=checked(output/('resource-'+str(time.time_ns())+'.json'),config['exclusions'],output);write(path,result,exclusive=True)
    if task_id:
        with locked(directory):
            task_path=checked(directory/'tasks'/(task_id+'.json'),config['exclusions']);task=load(task_path)
            task.setdefault('resource_evidence',[]).append(str(path));write(task_path,task)
    return {'evidence_path':str(path),'kind':action,'result':result,'does_not_grant_verification':True}
