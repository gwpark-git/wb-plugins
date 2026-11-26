"""Bounded no-follow artifact metadata, under the existing resource evidence owner.

No content reader, cleanup executor, platform adapter, registry or service.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import copy,os,stat,time
from pathlib import Path
from ad_common import Refusal,below,checked,digest,encoded,lexical,now,safe_name

FIELDS=('path','project','component','purpose','authoritative_location','retention',
        'reproduction','dependencies','consumers','cleanup_eligibility','authorization','recovery')
PURPOSES={'authoritative','generated-research','development','runtime-environment',
          'operational','backup-archive','unknown'}
RETENTION={'KEEP','REBUILDABLE','TEMPORARY','UNCLASSIFIED'}


def bounded(value,label,low,high):
    if type(value) is not int or not low<=value<=high:raise Refusal('Invalid storage '+label)
    return value


def route(path,exclusions=(),scope=None):
    """Pure lexical check first: forbidden routes are never probed."""
    path=lexical(path)
    if any(part.casefold()=='external_references' for part in path.parts) or any(below(path,lexical(p)) for p in exclusions):
        raise Refusal('Excluded storage path')
    if scope is not None and not below(path,lexical(scope)):raise Refusal('Storage root outside configured project')
    return path


# Resolve the selected directory within its declared route before observing metadata through a descriptor.
def open_directory(path,exclusions=(),scope=None):
    path=route(path,exclusions,scope)
    checked(path,exclusions,scope)
    # Open every component relative to an already open parent. O_NOFOLLOW on
    # only the final component would still allow an ancestor replacement race.
    fd=os.open(path.anchor,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
        return path,fd
    except BaseException:
        os.close(fd);raise


def filesystem(fd):
    info=os.fstat(fd);v=os.fstatvfs(fd)
    return {'device':info.st_dev,'inode':info.st_ino,'filesystem_id':getattr(v,'f_fsid',None)},v


def capacity_point(identity,provider,reason=None):
    """One coherent raw OS block-accounting point; never project physical usage."""
    fields=('f_frsize','f_blocks','f_bfree','f_bavail')
    raw={name:getattr(provider,name,None) for name in fields}
    invalid=[name for name,value in raw.items() if type(value) is not int]
    # Keep invalid provider NaN/objects out of JSON while retaining valid raw ints.
    raw={name:value if type(value) is int else None for name,value in raw.items()}
    if invalid:reason=reason or 'Unavailable/non-integer provider fields: '+', '.join(invalid)
    if not reason and not (raw['f_frsize']>0 and 0<=raw['f_bavail']<=raw['f_bfree']<=raw['f_blocks']):
        reason='Incoherent provider counts or unsupported block unit'
    values={name:None for name in ('total_bytes','used_bytes','free_bytes','available_to_caller_bytes',
                                  'reserved_or_unavailable_to_caller_bytes')}
    if not reason:
        unit=raw['f_frsize'];blocks,free,available=(raw[n] for n in ('f_blocks','f_bfree','f_bavail'))
        values.update(total_bytes=blocks*unit,used_bytes=(blocks-free)*unit,free_bytes=free*unit,
                      available_to_caller_bytes=available*unit,
                      reserved_or_unavailable_to_caller_bytes=(free-available)*unit)
    return {'filesystem':{k:identity.get(k) for k in ('device','filesystem_id')},'roots':[],
            'observed_at_utc':now(),'unit':'bytes','scope':'filesystem','source':'os.fstatvfs',
            'method':'total=f_blocks*f_frsize; free=f_bfree*f_frsize; used=(f_blocks-f_bfree)*f_frsize; available=f_bavail*f_frsize; reserved=(f_bfree-f_bavail)*f_frsize',
            'raw':raw,'values':values,'supported':not bool(reason),'unavailable_reason':reason,
            'limitations':'Non-atomic shared filesystem block accounting across unrelated workloads; not exclusive project/physical/reclaimable bytes, task causation or APFS/Docker/host accounting. Same-volume roots are associated, never summed.'}


def measured_filesystem(fd):
    """Keep artifact metadata available when capacity provider support is absent."""
    try:
        identity,provider=filesystem(fd)
        if type(identity['filesystem_id']) is not int:identity['filesystem_id']=None
        return identity,provider,None
    except (OSError,AttributeError) as exc:
        info=os.fstat(fd)
        return {'device':info.st_dev,'inode':info.st_ino,'filesystem_id':None},None,type(exc).__name__+': '+str(exc)


# Look up a named storage root and keep its identity separate from sampled filesystem capacity.
def root_target(settings,ident,exclusions=(),scope=None):
    safe_name(ident)
    roots=settings.get('storage',{}).get('roots',{})
    if not isinstance(roots,dict) or ident not in roots:raise Refusal('Unknown configured storage root ID')
    value=roots[ident]
    if not isinstance(value,str) or not Path(value).is_absolute():raise Refusal('Absolute configured storage root required')
    return route(value,exclusions,scope)


def root_probe(settings,ident,exclusions=(),scope=None):
    path=root_target(settings,ident,exclusions,scope)
    _,fd=open_directory(path,exclusions,scope)
    try:
        identity,v=filesystem(fd)
        return {'id':ident,'path':str(path),**identity},v.f_bavail*v.f_frsize
    finally:os.close(fd)


def configure(settings,project,exclusions):
    """Normalize bounded roots and capture actual initial filesystem identity."""
    if 'storage' not in settings:return settings
    out=copy.deepcopy(settings);s=out['storage']
    if not isinstance(s,dict) or not isinstance(s.get('roots'),dict) or not 1<=len(s['roots'])<=32:
        raise Refusal('Storage needs 1..32 explicitly configured roots')
    s['max_files']=bounded(s.get('max_files',512),'max_files',1,4096)
    s['max_depth']=bounded(s.get('max_depth',16),'max_depth',0,32)
    seconds=s.get('max_seconds',5)
    if type(seconds) not in (int,float) or not .001<=seconds<=30:raise Refusal('Invalid storage max_seconds')
    s['max_seconds']=seconds;s['project']=str(project);s['exclusions']=list(exclusions)
    s['initial_filesystems']={}
    for ident in s['roots']:
        path=root_target(out,ident,exclusions,project);s['roots'][ident]=str(path)
        try:s['initial_filesystems'][ident]=root_probe(out,ident,exclusions,project)[0]
        except OSError:s['initial_filesystems'][ident]=None
    return out


# Aggregate the declared roots and mount identities into a bounded measurement instead of summing overlapping scopes.
def measure(config,root_ids):
    from ad_resources import VERSION,metric
    settings=config.get('resources',{});s=settings.get('storage',{})
    if not isinstance(root_ids,list) or not 1<=len(root_ids)<=32 or not all(isinstance(i,str) for i in root_ids) or len(set(root_ids))!=len(root_ids):
        raise Refusal('Nonempty unique configured root IDs required')
    limit=bounded(s.get('max_files',512),'max_files',1,4096)
    depth_limit=bounded(s.get('max_depth',16),'max_depth',0,32)
    seconds=s.get('max_seconds',5)
    if type(seconds) not in (int,float) or not .001<=seconds<=30:raise Refusal('Invalid storage max_seconds')
    scope=config['project'];ex=config.get('exclusions',[])
    paths=[(ident,root_target(settings,ident,ex,scope)) for ident in root_ids]
    explicit_roots={p for _,p in paths}
    start=time.monotonic();roots=[];rows={};seen_dirs=set();issues=[];entries=0;omitted=0;capacities={}
    def remember_capacity(ident,path,identity,provider,reason=None):
        if any(ident==root['id'] for point in capacities.values() for root in point['roots']):return
        key=(identity['device'],identity.get('filesystem_id')) if identity.get('device') is not None else ('unknown',ident)
        if key not in capacities:
            capacities[key]=capacity_point(identity,provider,reason)
            capacities[key]['observed_from_root']=ident
        capacities[key]['roots'].append({'id':ident,'path':str(path),'inode':identity.get('inode')})
    def tick():
        if time.monotonic()-start>seconds:raise Refusal('Storage traversal time bound reached; incomplete')
    def signature(info):return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
    def visit(path,fd,depth):
        nonlocal entries,omitted
        tick();initial=os.fstat(fd);key=(initial.st_dev,initial.st_ino)
        if key in seen_dirs:return
        seen_dirs.add(key);file_checks=[]
        with os.scandir(fd) as scan:
            for item in scan:
                tick();entries+=1
                if entries>limit*4+128:raise Refusal('Storage entry bound reached; incomplete')
                child=path/item.name
                try:route(child,ex,scope)
                except Refusal:
                    omitted+=1;continue
                try:
                    info=os.stat(item.name,dir_fd=fd,follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode):omitted+=1;continue
                    if stat.S_ISDIR(info.st_mode):
                        if info.st_dev!=initial.st_dev:
                            if child not in explicit_roots:issues.append('Nested filesystem requires an explicit selected root: '+str(child))
                            continue
                        if depth>=depth_limit:issues.append('Depth bound reached: '+str(child));continue
                        sub=os.open(item.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                        try:
                            actual=os.fstat(sub)
                            if (actual.st_dev,actual.st_ino)!=(info.st_dev,info.st_ino):
                                issues.append('Directory changed during open: '+str(child));continue
                            visit(child,sub,depth+1)
                        finally:os.close(sub)
                    elif stat.S_ISREG(info.st_mode):
                        k=(info.st_dev,info.st_ino)
                        if k not in rows and len(rows)>=limit:raise Refusal('Storage file bound reached; incomplete')
                        allocated=info.st_blocks*512 if hasattr(info,'st_blocks') else None
                        old=rows.get(k)
                        if old:
                            if old['logical_bytes']!=info.st_size or old['allocated_bytes']!=allocated:
                                issues.append('Hardlink metadata changed: '+str(child))
                            old['aliases'].append(str(child))
                        else:
                            rows[k]={'path':str(child),'device':info.st_dev,'inode':info.st_ino,
                                     'logical_bytes':info.st_size,'allocated_bytes':allocated,
                                     'mtime_ns':info.st_mtime_ns,'ctime_ns':info.st_ctime_ns,'aliases':[str(child)]}
                        file_checks.append((item.name,signature(info)))
                    else:omitted+=1
                except OSError as exc:issues.append(type(exc).__name__+': '+str(child))
        for name,expected in file_checks:
            tick()
            try:
                if signature(os.stat(name,dir_fd=fd,follow_symlinks=False))!=expected:
                    issues.append('File changed during scan: '+str(path/name))
            except OSError as exc:issues.append(type(exc).__name__+': '+str(path/name))
        final=os.fstat(fd)
        if (initial.st_mtime_ns,initial.st_ctime_ns)!=(final.st_mtime_ns,final.st_ctime_ns):
            issues.append('Directory changed during scan: '+str(path))
    for ident,path in sorted(paths,key=lambda pair:str(pair[1])):
        tick()
        try:
            _,fd=open_directory(path,ex,scope)
            try:
                identity,provider,capacity_reason=measured_filesystem(fd)
                roots.append({'id':ident,'path':str(path),**identity})
                remember_capacity(ident,path,identity,provider,capacity_reason)
                visit(path,fd,0)
            finally:os.close(fd)
            _,fresh=open_directory(path,ex,scope)
            try:
                current,_,_=measured_filesystem(fresh)
                if current!=identity:issues.append('Root identity changed during scan: '+str(path))
            finally:os.close(fresh)
        except OSError as exc:
            roots.append({'id':ident,'path':str(path),'device':None,'unavailable_reason':type(exc).__name__})
            issues.append(type(exc).__name__+': root '+ident)
            remember_capacity(ident,path,{'device':None,'filesystem_id':None},None,type(exc).__name__+': root unavailable')
    manifest=[]
    for row in rows.values():
        row['aliases']=sorted(set(row['aliases']));row['path']=row['aliases'][0];manifest.append(row)
    manifest.sort(key=lambda row:row['path'])
    complete=not issues;logical=sum(r['logical_bytes'] for r in manifest)
    allocated=sum(r['allocated_bytes'] for r in manifest) if all(r['allocated_bytes'] is not None for r in manifest) else None
    reason='Incomplete/racy scope: '+'; '.join(issues[:16]) if issues else None
    metrics=[]
    for name,value,unit in [('storage_logical_bytes',logical,'bytes'),('storage_allocated_bytes',allocated,'bytes'),('storage_file_count',len(manifest),'files')]:
        metrics.append(metric(name,value if complete else None,unit,'owned-artifacts','os.stat.no-follow',root_ids,
                              'Unique device/inode regular-file metadata; allocated=st_blocks*512',reason or ('Allocated blocks unavailable' if value is None else None)))
    for name in ('storage_physical_bytes','storage_reclaimable_bytes'):
        metrics.append(metric(name,None,'bytes','unknown','unsupported',root_ids,'not inferred',
                              'No physical/shared/clone/snapshot/APFS/Docker/host accounting or disposal proof'))
    result={'schema':VERSION,'kind':'storage-measure','observed_at_utc':now(),'method':'bounded descriptor-relative no-follow device/inode union',
            'complete':complete,'roots':sorted(roots,key=lambda r:r['id']),'manifest':manifest,
            'filesystem_capacity':sorted(capacities.values(),key=lambda point:point['roots'][0]['id']),
            'manifest_sha256':digest(encoded(manifest)),'metrics':metrics,'elapsed_seconds':time.monotonic()-start,
            'omitted_nonregular_or_excluded':omitted,'issues':issues[:32],
            'limitations':'Non-atomic regular-file metadata only; observed races invalidate totals. Symlinks/exclusions/nonregular files omitted. Hardlinks and overlapping device/inode aliases count once. Allocated blocks are not physical or reclaimable space.'}
    if len(encoded(result))>524288:raise Refusal('Storage evidence exceeds bounded record size')
    return result


def validated(value):
    """Validate supplied evidence; never probe paths named by a manifest."""
    from ad_resources import number
    if not isinstance(value,dict) or value.get('kind')!='storage-measure' or value.get('complete') is not True:
        raise Refusal('Complete storage measure required')
    manifest=value.get('manifest');roots=value.get('roots')
    if not isinstance(manifest,list) or len(manifest)>4096 or not isinstance(roots,list) or not 1<=len(roots)<=32:
        raise Refusal('Bounded manifest and root identity required')
    if digest(encoded(manifest))!=value.get('manifest_sha256'):raise Refusal('Storage manifest pin mismatch')
    scope=[]
    for root in roots:
        if not isinstance(root,dict) or not isinstance(root.get('path'),str) or not Path(root['path']).is_absolute():raise Refusal('Invalid measured root')
        if route(root['path'])!=Path(root['path']):raise Refusal('Noncanonical measured root')
        safe_name(root['id']);bounded(root.get('device'),'root device',0,2**64)
        scope.append((root['id'],root['path'],root['device'],root.get('inode'),root.get('filesystem_id')))
    if len({r[0] for r in scope})!=len(scope):raise Refusal('Duplicate measured root ID')
    identities=set();paths=set();total=0;allocated=0;allocated_known=True
    for row in manifest:
        if not isinstance(row,dict):raise Refusal('Invalid storage manifest entry')
        path=row.get('path')
        if not isinstance(path,str) or not Path(path).is_absolute() or route(path)!=Path(path):raise Refusal('Invalid manifest path')
        device=bounded(row.get('device'),'device',0,2**64);inode=bounded(row.get('inode'),'inode',0,2**64)
        if (device,inode) in identities:raise Refusal('Duplicate storage identity')
        identities.add((device,inode))
        total+=number(row.get('logical_bytes'),'logical_bytes',integer=True)
        if row.get('allocated_bytes') is not None:allocated+=number(row['allocated_bytes'],'allocated_bytes',integer=True)
        else:allocated_known=False
        aliases=row.get('aliases',[path])
        if not isinstance(aliases,list) or not aliases or not all(isinstance(a,str) for a in aliases) or path not in aliases or len(aliases)!=len(set(aliases)):
            raise Refusal('Invalid storage alias record')
        for alias in aliases:
            if not Path(alias).is_absolute() or route(alias)!=Path(alias):raise Refusal('Invalid alias path')
            if alias in paths:raise Refusal('Colliding storage alias across distinct identities')
            paths.add(alias)
            if not any(below(Path(alias),Path(root['path'])) and root['device']==device for root in roots):
                raise Refusal('Storage alias outside declared measured filesystem roots')
    metrics={m.get('name'):m for m in value.get('metrics',[]) if isinstance(m,dict)};logical=metrics.get('storage_logical_bytes',{})
    if logical.get('value')!=total or logical.get('unit')!='bytes' or logical.get('scope')!='owned-artifacts' or not logical.get('source') or logical.get('source')=='unsupported':
        raise Refusal('Storage manifest and supported logical metric disagree')
    if 'storage_file_count' in metrics and metrics['storage_file_count'].get('value')!=len(manifest):raise Refusal('Storage file count disagrees')
    if 'storage_allocated_bytes' in metrics and metrics['storage_allocated_bytes'].get('value')!=(allocated if allocated_known else None):raise Refusal('Storage allocation disagrees')
    for key in ('storage_physical_bytes','storage_reclaimable_bytes'):
        if key in metrics and metrics[key].get('value') is not None:raise Refusal('Unsupported physical/reclaimable estimate')
    return total,tuple(sorted(scope))


# Compare validated measurement points only when their scopes permit attributed change.
def delta(before,after,attribution=None,task_id=None):
    from ad_resources import VERSION
    old,scope=validated(before);new,fresh=validated(after)
    if scope!=fresh:raise Refusal('Storage roots/filesystem identity changed')
    changes={name:[] for name in ('new','expanded','shrunk','removed','replaced')}
    a={(r['device'],r['inode']):r for r in before['manifest']};b={(r['device'],r['inode']):r for r in after['manifest']}
    oldpaths={p:k for k,r in a.items() for p in r.get('aliases',[r['path']])};paired=set()
    for key,row in b.items():
        if key in a:
            amount=row['logical_bytes']-a[key]['logical_bytes']
            if amount:changes['expanded' if amount>0 else 'shrunk'].append({'path':row['path'],'logical_delta_bytes':amount})
        else:
            prior=next((oldpaths[p] for p in row.get('aliases',[row['path']]) if p in oldpaths),None)
            replaced=prior is not None
            removed=prior is not None and prior not in b and prior not in paired
            amount=row['logical_bytes']-(a[prior]['logical_bytes'] if removed else 0)
            changes['replaced' if replaced else 'new'].append({'path':row['path'],'logical_delta_bytes':amount})
            if removed:paired.add(prior)
    for key,row in a.items():
        if key not in b and key not in paired:changes['removed'].append({'path':row['path'],'logical_delta_bytes':-row['logical_bytes']})
    if attribution is None:association={'status':'unattributed','reason':'Timestamps do not establish task causation'}
    else:
        if not isinstance(attribution,dict) or len(encoded(attribution))>16384 or any(not attribution.get(k) for k in ('task_id','component','capability','workload_id','operation','evidence')):
            raise Refusal('Explicit bounded operation/task/component/workload evidence required')
        if task_id and attribution['task_id']!=task_id:raise Refusal('Storage attribution belongs to another task')
        association={'status':'supplied-operation-evidence','value':copy.deepcopy(attribution),
                     'causation_independently_verified':False,'reason':'Evidence association; no timestamp-only or automatic causal claim'}
    return {'schema':VERSION,'kind':'storage-delta','observed_at_utc':now(),'before_manifest_sha256':before['manifest_sha256'],
            'after_manifest_sha256':after['manifest_sha256'],'logical_delta_bytes':new-old,'changes':changes,'attribution':association,
            'limitations':'Deduplicated logical growth only, not physical savings or cleanup permission'}


# Admit complete artifact classification fields before making any storage planning decision.
def classify(config,value):
    from ad_resources import VERSION
    if not isinstance(value,dict) or len(encoded(value))>16384 or any(k not in value for k in FIELDS):raise Refusal('Bounded complete artifact classification required')
    if value['purpose'] not in PURPOSES or value['retention'] not in RETENTION:raise Refusal('Unknown classification vocabulary')
    path=route(value['path'],config.get('exclusions',[]),config['project'])
    if type(value['cleanup_eligibility']) is not bool:raise Refusal('Explicit cleanup eligibility Boolean required')
    return {'schema':VERSION,'kind':'storage-classification','observed_at_utc':now(),'value':copy.deepcopy(value),
            'path':str(path),'effective_cleanup_eligibility':False,'cleanup_authorized':False,
            'limitations':'Evidence only; generated/duplicate/unknown/TEMPORARY or a supplied eligibility flag grants no disposal. No cleanup executor exists.'}


def dispatch_storage(settings,availability,cost):
    """Fresh exact target filesystem and owned-output planning; no reservation."""
    from ad_resources import number
    plan=cost.get('storage')
    if plan is None:return [],None
    if not isinstance(plan,dict):raise Refusal('Explicit storage cost record required')
    for key in ('temporary_bytes','output_bytes','reserve_bytes','owned_growth_budget_bytes'):number(plan.get(key),key,integer=True)
    reasons=[]
    if plan['temporary_bytes']+plan['output_bytes']>plan['owned_growth_budget_bytes']:
        reasons.append('Temporary/output estimate exceeds owned growth budget')
    s=settings.get('storage',{});ex=s.get('exclusions',[]);scope=s.get('project')
    try:
        target,actual_available=root_probe(settings,plan['root_id'],ex,scope)
        if 'initial_filesystems' in s and s['initial_filesystems'].get(plan['root_id'])!=target:
            reasons.append('Configured initial filesystem/root identity missing or changed; defer')
    except (OSError,Refusal,KeyError) as exc:
        return reasons+['Storage target unavailable; defer: '+str(exc)],None
    disk=next((m for m in availability['points'][-1]['metrics'] if m.get('name')=='disk_available'),{})
    expected={k:target[k] for k in ('device','inode','filesystem_id')}
    if disk.get('target')!=target['path'] or disk.get('filesystem')!=expected:
        reasons.append('Fresh disk observation does not identify configured target filesystem/root; defer')
    available=disk.get('value')
    required=max(cost['disk_bytes'],sum(plan[k] for k in ('temporary_bytes','output_bytes','reserve_bytes')))
    if available is None or min(number(available,'disk_available'),actual_available)<required:
        reasons.append('Storage temporary/output/reserve cost exceeds fresh target availability')
    return reasons,{'root':target,'required_bytes':required,'actual_available_bytes':actual_available,
                    'owned_growth_planned_bytes':plan['temporary_bytes']+plan['output_bytes'],
                    'limits':'Point availability and declared costs, not reservation, physical/reclaimable or observed task causation'}
