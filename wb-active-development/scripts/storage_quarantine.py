#!/usr/bin/env python3
"""Data lifecycle management: reversible quarantine, reference tracking, evaluation.

Explicit regular files only. No delete endpoint, runner, watcher or application
restore. QIV is a consumer-local alias, not an external standard.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import argparse,base64,contextlib,fcntl,hashlib,io,json,lzma,os,stat,sys,tarfile
from pathlib import Path,PurePosixPath
sys.dont_write_bytecode=True
from ad_common import Refusal,below,digest,encoded,lexical,now,process_identity,safe_name
from ad_storage import route,open_directory,configure,classify,PURPOSES,RETENTION
import ad_resources

REQUEST='wb.storage-quarantine.request.v1'
MANIFEST='wb.storage-quarantine.manifest.v1'
VERSION='wb.storage-quarantine.batch.v1'
MIB=1024*1024
BUFFER=65536
MAX_JSON=512*1024
MAX_ENTRIES=128
MAX_EVENTS=4096
MAX_LOG=16*MIB
PRESET=6|lzma.PRESET_EXTREME
SUPPLEMENTARY_METADATA='visible-xattrs-v1'
MAX_XATTR_BYTES=4096
SUPPORTED_NATIVE_XATTRS=frozenset(('com.apple.provenance','com.apple.lastuseddate#PS'))
LIMITS=[
    'Explicit authorized regular single-link files; same filesystem only; no recursive selection.',
    'Exactly preserved metadata: mode, uid, gid, mtime_ns. Opt-in visible-xattrs-v1 also preserves supported visible user and selected native provenance attributes. ACLs, other attributes, birthtime and flags are outside this contract. atime is best effort; ctime/inode are identity evidence.',
    'Requires quiescent selected inputs and cooperating batch writers; no kernel isolation against a privileged concurrent filesystem owner.',
    'Only explicit lookup/reference events and named finite workload receipts are observed; uninstrumented readers and failed OS opens remain unknown.',
    'Resource estimates and shared capacity points are not reservations, running quotas, physical ownership or reclaim estimates.',
    'Only manifest-bound archive-only retirement is implemented; full verified archives/index survive. No blanket delete API or later permanent cleanup authority exists.'
]


def text(v,label,limit=2048):
    if not isinstance(v,str) or not v.strip() or len(v)>limit:raise Refusal('Bounded nonempty '+label+' required')
    return v


def uint(v,label,maximum=10**15):
    if type(v)is not int or not 0<=v<=maximum:raise Refusal('Invalid '+label)
    return v


def rel(v,label,allow_excluded=False):
    v=text(v,label,1024)
    p=PurePosixPath(v)
    if p.is_absolute() or str(p)!=v or any(x in ('','.','..') for x in v.split('/')):
        raise Refusal('Canonical workspace-relative '+label+' required')
    if any(part.casefold()=='external_references' for part in p.parts) and not allow_excluded:raise Refusal('Excluded storage path')
    return v


def snapshot(s):
    return {k:getattr(s,'st_'+k) for k in ('dev','ino','size','nlink','mode','uid','gid','mtime_ns','ctime_ns','atime_ns')}


def stable(s):return {k:v for k,v in s.items() if k!='atime_ns'}


def same_stat(s,pin):
    """A final no-follow pathname stat has no descriptor-based attribute fields."""
    return stable(s)=={k:v for k,v in stable(pin).items() if k!='xattrs'}


def validate_xattr_name(name):
    if not isinstance(name,str) or not (name.startswith('user.') or name in SUPPORTED_NATIVE_XATTRS):
        raise Refusal('Unsupported extended attribute namespace or name')
    if not name.isascii() or not all(33<=ord(c)<=126 for c in name):
        raise Refusal('Unsupported extended attribute name')


def supplementary_attributes(fd):
    """Capture a bounded allowlist without touching privileged attribute namespaces."""
    if not all(hasattr(os,operation) for operation in ('listxattr','getxattr','setxattr','removexattr')):
        raise Refusal('Visible extended attributes unavailable')
    if getattr(os.fstat(fd),'st_flags',0):raise Refusal('Nonzero native flags unsupported')
    found={};total=0
    for name in sorted(os.listxattr(fd)):
        validate_xattr_name(name)
        data=os.getxattr(fd,name)
        total+=len(name)+len(data)
        if total>MAX_XATTR_BYTES:raise Refusal('Extended attribute bound exceeded')
        found[name]=base64.b64encode(data).decode('ascii')
    return found


def uses_supplementary(manifest):
    return manifest.get('supplementary_metadata')==SUPPLEMENTARY_METADATA


def input_digest(core):
    value=json.loads(json.dumps({k:v for k,v in core.items() if k!='input_sha256'}))
    value['source_metadata']={k:stable(v) for k,v in value['source_metadata'].items()}
    return digest(encoded(value))


def equal_proof(a,b):
    if not a or not b:return False
    return a['sha256']==b['sha256'] and a['bytes']==b['bytes'] and stable(a['metadata'])==stable(b['metadata'])


def same(s,pin,initial=False,links=None):
    keys=['dev','ino','size','mode','uid','gid','mtime_ns']
    if initial:keys+=['ctime_ns','nlink']
    return (all(s[k]==pin[k] for k in keys) and (links is None or s['nlink'] in links)
            and s.get('xattrs')==pin.get('xattrs'))


@contextlib.contextmanager
def file_fd(path,ex=(),scope=None,links=(1,),*,capture_supplementary=False):
    path=route(path,ex,scope)
    _,parent=open_directory(path.parent,ex,scope)
    fd=None
    try:
        flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
        try:fd=os.open(path.name,flags|getattr(os,'O_NOATIME',0),dir_fd=parent)
        except PermissionError:fd=os.open(path.name,flags,dir_fd=parent)
        s=snapshot(os.fstat(fd))
        if not stat.S_ISREG(s['mode']) or s['nlink'] not in links:raise Refusal('Regular file with expected link count required')
        if stable(snapshot(os.stat(path.name,dir_fd=parent,follow_symlinks=False)))!=stable(s):raise Refusal('File identity changed during open')
        if capture_supplementary:s['xattrs']=supplementary_attributes(fd)
        yield fd,s,parent
        if capture_supplementary and supplementary_attributes(fd)!=s['xattrs']:
            raise Refusal('Extended attributes changed during read')
        if not same_stat(snapshot(os.fstat(fd)),s) or not same_stat(snapshot(os.stat(path.name,dir_fd=parent,follow_symlinks=False)),s):
            raise Refusal('File changed during read')
    finally:
        if fd is not None:os.close(fd)
        os.close(parent)


def read_json(path,limit=MAX_JSON,private=False,with_proof=False):
    with file_fd(path) as (fd,s,_):
        if private and (stat.S_IMODE(s['mode'])!=0o600 or s['uid']!=os.geteuid()):raise Refusal('Private control record permissions/owner changed')
        if s['size']>limit:raise Refusal('Record exceeds bounded JSON size')
        parts=[];remaining=s['size']
        while remaining:
            b=os.read(fd,min(BUFFER,remaining))
            if not b:raise Refusal('Truncated JSON record')
            parts.append(b);remaining-=len(b)
        raw=b''.join(parts)
        try:value=json.loads(raw)
        except (ValueError,UnicodeError) as exc:raise Refusal('Invalid JSON record') from exc
        return (value,{'sha256':digest(raw),'bytes':len(raw),'metadata':s}) if with_proof else value


def raw_hash(path,ex=(),scope=None,limit=10**15,links=(1,),*,capture_supplementary=False):
    with file_fd(path,ex,scope,links,capture_supplementary=capture_supplementary) as (fd,s,_):
        if s['size']>limit:raise Refusal('File exceeds declared byte bound')
        h=hashlib.sha256();n=0
        while True:
            b=os.read(fd,BUFFER)
            if not b:break
            n+=len(b)
            if n>limit:raise Refusal('Growing file exceeds declared byte bound')
            h.update(b)
        if n!=s['size']:raise Refusal('Read byte count differs from metadata')
        return {'sha256':h.hexdigest(),'bytes':n,'metadata':s}


def sync_dir(path):
    _,fd=open_directory(path)
    try:os.fsync(fd)
    finally:os.close(fd)


def store(path,value,exclusive=True):
    """Private no-follow records; replacement is only for the batch state projection."""
    raw=encoded(value)
    if len(raw)>MAX_JSON:raise Refusal('Control record exceeds bound')
    if exclusive:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    else:
        tmp=path.parent/('.state-'+str(os.getpid()))
        store(tmp,value)
        os.replace(tmp,path)
    sync_dir(path.parent)


def private_dir(path):
    os.mkdir(path,0o700);sync_dir(path.parent)


def directory_pin(path,ex,workspace,private=False):
    _,fd=open_directory(path,ex,workspace)
    try:
        s=os.fstat(fd)
        if private and (stat.S_IMODE(s.st_mode)!=0o700 or s.st_uid!=os.geteuid()):
            raise Refusal('Control/batch directory must already be private 0700 and owned by caller')
        return {'dev':s.st_dev,'ino':s.st_ino}
    finally:os.close(fd)


def source_pins():
    return {name:raw_hash(Path(__file__).parent/name,limit=MIB)['sha256']
            for name in ('storage_quarantine.py','ad_common.py','ad_storage.py','ad_resources.py','ad_memory.py')}


def normalize(m):
    if not isinstance(m,dict) or m.get('schema')!=MANIFEST:raise Refusal('Versioned explicit manifest required')
    if len(encoded(m))>MAX_JSON:raise Refusal('Manifest exceeds bound')
    required=('batch_id','workspace','source_roots','excluded_paths','protected_paths','control_root','entries',
              'source_edition','configuration_identity','codec','budget','required_workloads','coverage_limitations',
              'retention_mode','archive_layout','archive_only_authority')
    if any(k not in m for k in required):raise Refusal('Incomplete manifest')
    if 'supplementary_metadata' in m and not uses_supplementary(m):
        raise Refusal('Unsupported supplementary_metadata mode')
    safe_name(m['batch_id'])
    if m['retention_mode']!='archive-only' or m['archive_layout']!='one-entry-per-archive':raise Refusal('Only explicit archive-only, one-entry-per-archive mode is supported')
    workspace=text(m['workspace'],'workspace')
    if not Path(workspace).is_absolute() or str(lexical(workspace))!=workspace:raise Refusal('Canonical absolute workspace required')
    workspace=route(workspace)
    lists={}
    for key in ('source_roots','excluded_paths','protected_paths'):
        values=m[key]
        if not isinstance(values,list) or len(values)>256 or (key=='source_roots' and not values):raise Refusal('Bounded explicit '+key+' required')
        lists[key]=[workspace/rel(v,key,key=='excluded_paths') for v in values]
        if len(set(lists[key]))!=len(values):raise Refusal('Duplicate '+key)
    ex=lists['excluded_paths'];control=workspace/rel(m['control_root'],'control_root')
    # Entire path selection is checked lexically before any filesystem probe.
    for p in [workspace,control,*lists['source_roots']]:route(p,ex,workspace)
    if (any(below(p,control) for p in lists['source_roots'])
            or (any(below(control,p) for p in lists['source_roots']) and control not in lists['protected_paths'])):
        raise Refusal('Control cannot contain a source root; a contained control must be explicitly protected')
    entries=m['entries']
    if not isinstance(entries,list) or not 1<=len(entries)<=MAX_ENTRIES:raise Refusal('Explicit 1..128 entries required')
    ids=set();sources=set();members=set()
    for e in entries:
        if not isinstance(e,dict) or any(k not in e for k in ('id','source','member','owner','purpose','retention','consumer_assessment','recovery_route')):raise Refusal('Incomplete entry')
        safe_name(e['id']);s=workspace/rel(e['source'],'source');member=rel(e['member'],'member')
        if member!=e['source']:raise Refusal('Archive member must preserve the complete relative old path')
        route(s,ex,workspace)
        if not any(below(s,p) and s!=p for p in lists['source_roots']):raise Refusal('Source outside explicit source roots')
        if any(below(s,p) or below(p,s) for p in lists['protected_paths']):raise Refusal('Protected source selection')
        if e['id'] in ids or s in sources or member in members:raise Refusal('Duplicate selected id/path/member')
        ids.add(e['id']);sources.add(s);members.add(member)
        text(e['owner'],'owner');text(e['recovery_route'],'recovery_route')
        alternatives=e.get('active_alternatives',[])
        if not isinstance(alternatives,list) or len(alternatives)>32:raise Refusal('Bounded declared active alternatives required')
        for alternative in alternatives:
            if not isinstance(alternative,dict) or any(k not in alternative for k in ('id','path','source_edition','relationship','equivalence','provenance')):raise Refusal('Incomplete active relationship metadata')
            text(alternative['id'],'alternative id');route(workspace/rel(alternative['path'],'active alternative path'),ex,workspace)
            if alternative.get('original_sha256') is not None:full_hash(alternative['original_sha256'])
            if alternative['equivalence'] not in ('unknown','recorded-exact-bytes','related-only','known-declared-contract'):raise Refusal('Explicit recorded equivalence/unknown required')
            if not alternative['source_edition'] or not alternative['provenance']:raise Refusal('Alternative source/provenance required')
            text(alternative['relationship'],'relationship')
            if alternative['equivalence']=='recorded-exact-bytes' and alternative.get('original_sha256') is None:raise Refusal('Recorded byte equivalence requires a known full hash')
            if alternative['equivalence'] not in ('unknown','related-only'):text(alternative.get('equivalence_scope'),'declared equivalence scope')
        if e['purpose'] not in PURPOSES or e['retention'] not in RETENTION:raise Refusal('Use existing lifecycle vocabulary')
        c=e['consumer_assessment']
        if not isinstance(c,dict) or c.get('current_use') is not False or c.get('quarantine_authorized') is not True or not c.get('uncertainty'):
            raise Refusal('Explicit authorized non-current consumer assessment and uncertainty required')
        if e['purpose'] in ('authoritative','generated-research','development','runtime-environment','unknown'):
            raise Refusal('Current/research/source/environment/unknown inputs are not initial quarantine payloads')
    for key in ('source_edition','configuration_identity'):
        if not m[key] or len(encoded(m[key]))>8192:raise Refusal('Bounded '+key+' required')
    if m['codec']!={'name':'tar.xz','preset':6,'extreme':True}:raise Refusal('Only declared lossless tar.xz preset6 EXTREME is supported')
    if not isinstance(m['coverage_limitations'],list) or not m['coverage_limitations'] or any(not isinstance(v,str) or not v.strip() or len(v)>2048 for v in m['coverage_limitations']):raise Refusal('Explicit uncovered reader limitations required')
    workloads=m['required_workloads']
    if not isinstance(workloads,list) or len(workloads)>64:raise Refusal('Bounded required_workloads list required')
    seen=set()
    for w in workloads:
        if not isinstance(w,dict):raise Refusal('Workload needs id and coverage_identity')
        safe_name(w.get('id'));text(w.get('coverage_identity'),'coverage identity')
        if w['id'] in seen:raise Refusal('Duplicate workload id')
        seen.add(w['id'])
    b=m['budget']
    if not isinstance(b,dict):raise Refusal('Explicit budget required')
    for k in ('memory_bytes','restore_bytes','owned_growth_budget_bytes','reserve_bytes'):uint(b.get(k),k)
    if b['memory_bytes']<192*MIB:raise Refusal('Encoder estimate needs at least 192MiB worker RAM')
    ad_resources.number(b.get('estimated_seconds'),'estimated_seconds',.001,1800)
    a=m['archive_only_authority']
    if not isinstance(a,dict) or set(a)!= {'path','sha256'}:raise Refusal('Pinned archive_only_authority path/hash required')
    route(workspace/rel(a['path'],'authority path'),ex,workspace)
    full_hash(a['sha256'])
    return json.loads(json.dumps(m)),workspace,control,[str(p) for p in ex]


def full_hash(value):
    if not isinstance(value,str) or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):raise Refusal('Exact lowercase full SHA256 required')
    return value


def metadata_path(m,path):
    w=Path(m['workspace']);p=lexical(path)
    payloads=[w/e['source'] for e in m['entries']]
    payloads += [w/a['path'] for e in m['entries'] for a in e.get('active_alternatives',[])]
    batch=w/m['control_root']/m['batch_id']
    if p in payloads or any(below(p,batch/d) for d in ('archives','restore','detached')):raise Refusal('Payload cannot be authority/workflow metadata evidence')
    return p


def authority(m):
    w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']];a=m['archive_only_authority']
    proof=raw_hash(metadata_path(m,w/a['path']),ex,w,65536)
    if proof['sha256']!=a['sha256']:raise Refusal('Archive-only authority bytes missing/changed')
    return {'path':a['path'],'sha256':proof['sha256'],'bytes':proof['bytes'],
            'semantics':'Manager-owned current scoped instruction; hash binds bytes, never classifies consent.'}


def resource_gate(m,workspace,control,ex,total,phase):
    sizes=[e.get('_planned_size',0) for e in m['entries']]
    # One coherent member per archive. Use a conservative >no-compression bound.
    tar_bound=total+len(m['entries'])*53248
    archive_bound=2*tar_bound+len(m['entries'])*MIB
    active_restore=max(sizes) if sizes and max(sizes)>0 else total
    overhead=24*MIB
    packing=phase in ('plan','pack')
    restoring=phase in ('verify','rollback')
    temporary=active_restore if packing or restoring else 0
    output=archive_bound+overhead if packing else overhead if phase!='evaluate' else 0
    if m['budget']['restore_bytes']<active_restore:raise Refusal('Full active member restore budget is insufficient')
    settings=configure({'storage':{'roots':{'quarantine':str(control)}},'samples':1,'max_concurrency':1},workspace,ex)
    identity=process_identity(os.getpid())
    availability=ad_resources.collect(identity,[identity],control,settings,ex,workspace)
    cost={'memory_bytes':max(m['budget']['memory_bytes'],192*MIB if packing else 64*MIB),
          'disk_bytes':temporary+output+m['budget']['reserve_bytes'],'observation_overhead_bytes':32*MIB,
          'estimated_seconds':m['budget']['estimated_seconds'],
          'basis':'192MiB xz encoder / 64MiB decoder estimates; bounded64KiB streams; one FULL active member restore; original raw already allocated until verified retirement; no time-only termination',
          'storage':{'root_id':'quarantine','temporary_bytes':temporary,'output_bytes':output,
                     'reserve_bytes':m['budget']['reserve_bytes'],'owned_growth_budget_bytes':m['budget']['owned_growth_budget_bytes']}}
    admission=ad_resources.dispatch(settings,availability,[],cost)
    if not admission['allowed'] and phase!='plan':raise Refusal('Resource defer: '+'; '.join(admission['reasons']))
    return {'own_process':identity,'availability':availability,'dispatch':admission,'tar_decoded_bound':tar_bound,
            'archive_bound':archive_bound,'existing_raw_bytes':total,'active_full_restore_bytes':active_restore,
            'codec_estimates':{'encoder_bytes':192*MIB,'decoder_bytes':64*MIB,'measured_peak':False},
            'concurrency_scope':'One synchronous helper; no subprocesses/parallel codecs; supplied-owned process scope only, no global liveness claim'}


def phase_manifest(core,ids=None):
    m=json.loads(json.dumps(core['manifest']))
    m['entries']=[{**e,'_planned_size':core['source_metadata'][e['id']]['size']} for e in m['entries'] if ids is None or e['id'] in ids]
    return m


def planned(m):
    m,w,c,ex=normalize(m)
    roots={r:directory_pin(w/r,ex,w) for r in m['source_roots']}
    control_pin=directory_pin(c,ex,w,True)
    pins={};total=0;classes=[];identities=set()
    for e in m['entries']:
        with file_fd(w/e['source'],ex,w,capture_supplementary=uses_supplementary(m)) as (_,s,_):
            if s['dev']!=control_pin['dev']:raise Refusal('Same-filesystem source and control required')
            if (s['dev'],s['ino']) in identities:raise Refusal('Aliased input identity')
            identities.add((s['dev'],s['ino']));pins[e['id']]=s;total+=s['size']
        classes.append(classify({'project':str(w),'exclusions':ex},{
            'path':str(w/e['source']),'project':str(w),'component':e['owner'],'purpose':e['purpose'],
            'authoritative_location':e['source'],'retention':e['retention'],'reproduction':'Exact archive+raw hold; no app restore',
            'dependencies':e['recovery_route'],'consumers':e['consumer_assessment'],'cleanup_eligibility':False,
            'authorization':'Explicit manifest; not deletion authority','recovery':e['recovery_route']})['value'])
    core={'manifest':m,'source_metadata':pins,'source_root_pins':roots,'control_pin':control_pin,'helper_source_pins':source_pins(),'authority':authority(m)}
    core['input_sha256']=input_digest(core)
    preflight=resource_gate(phase_manifest(core),w,c,ex,total,'plan')
    return core,preflight,classes


def result(command,core,state,allowed=True,reasons=(),**extra):
    return {'command':command,'access_classification':{'lookup':'metadata-only','record-reference':'metadata-event-only','observe-workload':'metadata-event-only','pack':'manifest-bound-private-integrity-verification','isolate':'explicit-manifest-bound-archive-only-raw-retirement','rollback':'separately-authorized-operational-materialization','evaluate':'internal-integrity-maintenance-read-only','plan':'metadata-plan-read-only'}[command],'batch_id':core['manifest']['batch_id'],'state':state,'allowed':allowed,'reasons':list(reasons),
            'input_sha256':core['input_sha256'],'manifest_sha256':digest(encoded(core['manifest'])),
            'source_edition':core['manifest']['source_edition'],'configuration_identity':core['manifest']['configuration_identity'],
            'limitations':LIMITS+core['manifest']['coverage_limitations'],'coverage_limitations':core['manifest']['coverage_limitations'],'deletion_authorized':False,'deletion_scope':'No broader permanent archive/data disposal; explicit manifest-bound raw retirement is reported separately.',**extra}


class HashReader:
    def __init__(self,fd):self.fd=fd;self.h=hashlib.sha256();self.n=0
    def read(self,n):
        b=os.read(self.fd,min(n,BUFFER));self.h.update(b);self.n+=len(b);return b


def metadata(s):
    exact={k:s[k] for k in ('mode','uid','gid','mtime_ns')}
    if 'xattrs' in s:exact['xattrs']=s['xattrs']
    return exact


def decimal_ns(n):return str(n//10**9)+'.'+str(n%10**9).zfill(9)


class XZReader:
    """Bound compressed input, decoder dictionary RAM and every decoded byte."""
    def __init__(self,fd,limit):self.fd=fd;self.limit=limit;self.n=0;self.d=lzma.LZMADecompressor(memlimit=64*MIB)
    def read(self,n):
        if n<0 or n>BUFFER:raise Refusal('Bounded decode read required')
        if self.d.eof:return b''
        data=os.read(self.fd,BUFFER) if self.d.needs_input else b''
        if self.d.needs_input and not data:raise Refusal('Truncated xz stream')
        out=self.d.decompress(data,max_length=n);self.n+=len(out)
        if self.n>self.limit:raise Refusal('Decoded tar exceeds explicit bound')
        if self.d.eof and (self.d.unused_data or os.read(self.fd,1)):raise Refusal('Unexpected trailing/concatenated xz data')
        return out if out or self.d.eof else self.read(n)
    def exact(self,n):
        parts=[]
        while n:
            b=self.read(min(BUFFER,n))
            if not b:raise Refusal('Truncated tar stream')
            parts.append(b);n-=len(b)
        return b''.join(parts)


def pax_fields(raw):
    fields={};pos=0
    while pos<len(raw):
        space=raw.find(b' ',pos)
        if space<0 or space-pos>8:raise Refusal('Invalid bounded PAX field')
        try:n=int(raw[pos:space])
        except ValueError as exc:raise Refusal('Invalid PAX length') from exc
        if n<=space-pos+2 or pos+n>len(raw) or raw[pos+n-1:pos+n]!=b'\n':raise Refusal('Invalid PAX record')
        try:k,v=raw[space+1:pos+n-1].decode('utf8').split('=',1)
        except (ValueError,UnicodeError) as exc:raise Refusal('Invalid PAX data') from exc
        if k in fields or k not in ('path','mtime','wb.metadata','uid','gid'):raise Refusal('Unexpected/duplicate PAX field')
        fields[k]=v;pos+=n
    return fields


def restore_metadata(fd,s):
    actual=os.fstat(fd)
    if (actual.st_uid,actual.st_gid)!=(s['uid'],s['gid']):os.fchown(fd,s['uid'],s['gid'])
    os.fchmod(fd,stat.S_IMODE(s['mode']))
    if 'xattrs' in s:
        expected={};total=0
        for name,value in s['xattrs'].items():
            validate_xattr_name(name)
            data=base64.b64decode(value,validate=True)
            total+=len(name)+len(data)
            if total>MAX_XATTR_BYTES:raise Refusal('Extended attribute bound exceeded')
            expected[name]=data
        before=supplementary_attributes(fd)
        for name in before.keys()-expected.keys():os.removexattr(fd,name)
        for name,data in expected.items():
            if before.get(name)!=s['xattrs'][name]:os.setxattr(fd,name,data)
    os.utime(fd,ns=(s['atime_ns'],s['mtime_ns']));os.fsync(fd)
    restored=snapshot(os.fstat(fd))
    if 'xattrs' in s:restored['xattrs']=supplementary_attributes(fd)
    if metadata(restored)!=metadata(s):raise Refusal('Supported restored metadata does not match')


def verify_archive(batch,core,receipt,restore):
    m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
    expected={e['member']:e for e in m['entries'] if e['id'] in receipt['members']};seen=set();restored=[]
    proof=raw_hash(batch/receipt['archive_path'],ex,w,receipt['archive_bound'])
    if proof['sha256']!=receipt['archive_sha256'] or proof['bytes']!=receipt['archive_bytes']:raise Refusal('Archive hash/size changed')
    with file_fd(batch/receipt['archive_path'],ex,w) as (fd,_,_):
        stream=XZReader(fd,receipt['tar_decoded_bound']);pax={}
        while True:
            raw=stream.exact(512)
            if raw==b'\0'*512:
                if pax:raise Refusal('PAX header without member')
                if stream.exact(512)!=b'\0'*512:raise Refusal('Missing tar end marker')
                while True:
                    tail=stream.read(BUFFER)
                    if not tail:break
                    if tail.strip(b'\0'):raise Refusal('Unexpected tar data after end marker')
                break
            try:t=tarfile.TarInfo.frombuf(raw,'utf-8','strict')
            except (tarfile.TarError,ValueError,UnicodeError) as exc:raise Refusal('Invalid tar header') from exc
            if t.type==tarfile.XHDTYPE:
                if pax or not 0<t.size<=16384:raise Refusal('Unexpected or excessive PAX metadata')
                pax=pax_fields(stream.exact(t.size));stream.exact((-t.size)%512);continue
            name=pax.get('path',t.name);rel(name,'archive member')
            if not t.isreg() or name not in expected or name in seen:raise Refusal('Unexpected/duplicate/nonregular archive member')
            e=expected[name];saved=core['source_metadata'][e['id']];want=receipt['members'][e['id']]
            if (t.size,t.mode,int(pax.get('uid',t.uid)),int(pax.get('gid',t.gid)))!=(saved['size'],stat.S_IMODE(saved['mode']),saved['uid'],saved['gid']):raise Refusal('Archive member header metadata differs')
            if pax.get('mtime')!=decimal_ns(saved['mtime_ns']) or pax.get('wb.metadata')!=json.dumps(metadata(saved),sort_keys=True,separators=(',',':')):raise Refusal('Archive nanosecond/owner metadata differs')
            pax={};seen.add(name);target=restore/e['id'];h=hashlib.sha256();left=t.size
            out=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            try:
                while left:
                    b=stream.exact(min(BUFFER,left));h.update(b)
                    view=memoryview(b)
                    while view:view=view[os.write(out,view):]
                    left-=len(b)
                if h.hexdigest()!=want['sha256']:raise Refusal('Full member byte verification failed')
                restore_metadata(out,saved)
            finally:os.close(out)
            stream.exact((-t.size)%512)
            restored.append({'id':e['id'],'member':name,'bytes':t.size,'sha256':h.hexdigest(),'metadata':metadata(saved),'restore':str(target.relative_to(w))})
    if seen!=set(expected):raise Refusal('Incomplete archive member set')
    sync_dir(restore)
    # Independently re-read every plain restored file, rather than only the decode stream.
    for e in restored:
        p=raw_hash(w/e['restore'],ex,w,e['bytes'],capture_supplementary='xattrs' in e['metadata'])
        if p['sha256']!=e['sha256'] or metadata(p['metadata'])!=e['metadata']:raise Refusal('Plain restored byte/metadata roundtrip failed')
    return {'archive':proof,'restored':restored,'complete_member_set':True,'full_plain_byte_roundtrip':True,'mapping_checked':True}


def state_write(batch,core,state,verification=None,first_failure=None):
    value={'schema':VERSION,'input_sha256':core['input_sha256'],'batch_sha256':digest(encoded(core)),
           'state':state,'verification_sha256':verification,'first_failure':first_failure,'at_utc':now()}
    store(batch/'state.json',value,False);return value


def logs(batch,name):
    path=batch/name
    try:
        with file_fd(path) as (fd,s,_):
            if s['size']>MAX_LOG:raise Refusal('Bounded event log exhausted; preserve and hold')
            raw=b''
            while len(raw)<s['size']:
                b=os.read(fd,min(BUFFER,s['size']-len(raw)))
                if not b:raise Refusal('Truncated event log')
                raw+=b
    except FileNotFoundError:return []
    if raw and not raw.endswith(b'\n'):raise Refusal('Interrupted event append; manual readback required before recovery')
    out=[];previous=None
    for line in raw.splitlines():
        try:r=json.loads(line)
        except ValueError as exc:raise Refusal('Invalid event log') from exc
        if r.get('seq')!=len(out)+1 or r.get('previous_sha256')!=previous:raise Refusal('Event journal order/hash chain changed')
        previous=digest(encoded(r));out.append(r)
    if len(out)>MAX_EVENTS:raise Refusal('Event count bound exceeded')
    return out


def append(batch,name,event):
    records=logs(batch,name)
    if len(records)>=MAX_EVENTS:raise Refusal('Event count exhausted')
    event={'seq':len(records)+1,'previous_sha256':digest(encoded(records[-1])) if records else None,'at_utc':now(),**event}
    raw=json.dumps(event,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    if len(raw)>128*1024 or sum(len(encoded(r)) for r in records)+len(raw)>MAX_LOG:raise Refusal('Event record/log bound exceeded')
    fd=os.open(batch/name,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or stat.S_IMODE(s.st_mode)!=0o600:raise Refusal('Invalid private event log')
        if os.write(fd,raw)!=len(raw):raise Refusal('Incomplete journal append')
        os.fsync(fd)
    finally:os.close(fd)
    sync_dir(batch);return event


@contextlib.contextmanager
def batch_lock(batch,readonly=False):
    directory_pin(batch,[],batch,True)
    flags=os.O_RDONLY if readonly else os.O_RDWR
    fd=os.open(batch/'batch.lock',flags|os.O_NOFOLLOW)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or stat.S_IMODE(s.st_mode)!=0o600:raise Refusal('Invalid batch lock')
        fcntl.flock(fd,fcntl.LOCK_SH if readonly else fcntl.LOCK_EX);yield
    finally:os.close(fd)


def load_batch(path,*,additional_source_pins=()):
    batch=route(path);directory_pin(batch,[],batch,True);core=read_json(batch/'batch.json',private=True);m,w,c,ex=normalize(core['manifest'])
    if batch!=c/m['batch_id']:raise Refusal('Batch path/mapping differs')
    check={k:v for k,v in core.items() if k!='input_sha256'}
    if input_digest(check)!=core['input_sha256']:raise Refusal('Input/control pins changed')
    if core['helper_source_pins'] not in (source_pins(),*additional_source_pins):
        raise Refusal('Helper/common source edition changed; use the pinned source for recovery')
    if directory_pin(c,ex,w,True)!=core['control_pin']:raise Refusal('Control root identity changed')
    for root,pin in core['source_root_pins'].items():
        if directory_pin(w/root,ex,w)!=pin:raise Refusal('Source root identity changed')
    state=read_json(batch/'state.json',private=True)
    if state.get('input_sha256')!=core['input_sha256'] or state.get('batch_sha256')!=digest(encoded(core)):raise Refusal('State/input binding changed')
    return batch,core,state


def index_records(batch,core,state):
    v=read_json(batch/'verification.json',private=True)
    if digest(encoded(v))!=state.get('verification_sha256') or v.get('batch_sha256')!=digest(encoded(core)):raise Refusal('Verification receipt changed or missing')
    if v.get('authority')!=authority(core['manifest']) or v.get('authority')!=core['authority']:raise Refusal('Authority receipt changed')
    index=read_json(batch/'index.json',private=True)
    if digest(encoded(index))!=v.get('index_sha256') or index.get('input_sha256')!=core['input_sha256']:raise Refusal('Hot index binding changed')
    entries={e['id']:e for e in core['manifest']['entries']}
    if set(v['units'])!=set(entries) or {r['id'] for r in index['items']}!=set(entries) or len(index['items'])!=len(entries):raise Refusal('Incomplete per-item member/index proof')
    for item in index['items']:
        e=entries[item['id']];u=v['units'][e['id']];receipt=u['receipt'];member=receipt['members'].get(e['id'])
        if set(receipt['members'])!={e['id']} or not member or member['member']!=e['member']:raise Refusal('Unexpected archive member mapping')
        if receipt.get('input_sha256')!=core['input_sha256'] or receipt['archive_path']!='archives/'+e['id']+'.tar.xz':raise Refusal('Unit input/archive mapping changed')
        if item!=index_item(core,e,u):raise Refusal('Hot item/member metadata changed')
        if not all(u['proof'].get(k) is True for k in ('complete_member_set','full_plain_byte_roundtrip','mapping_checked')):raise Refusal('Incomplete full per-unit verification')
    return v,index


def index_item(core,e,unit):
    r=unit['receipt'];p=r['members'][e['id']]
    return {'id':e['id'],'source':e['source'],'original_sha256':p['sha256'],'bytes':p['bytes'],
            'archive':r['archive_path'],'archive_sha256':r['archive_sha256'],'archive_bytes':r['archive_bytes'],
            'member':e['member'],'metadata':p['metadata'],'source_edition':core['manifest']['source_edition'],'recovery_route':e['recovery_route'],
            'active_alternatives':e.get('active_alternatives',[]),'alternative_payloads_checked':False}


def verification(batch,core,state,item_ids=None,archives=True):
    v,index=index_records(batch,core,state)
    ids={e['id'] for e in core['manifest']['entries']} if item_ids is None else set(item_ids)
    w=Path(core['manifest']['workspace']);ex=[str(w/p) for p in core['manifest']['excluded_paths']]
    directory_pin(batch/'archives',ex,w,True);directory_pin(batch/'restore',ex,w,True)
    if archives:
        for ident in ids:
            r=v['units'][ident]['receipt'];a=raw_hash(batch/r['archive_path'],ex,w,r['archive_bound'])
            if a['sha256']!=r['archive_sha256'] or a['bytes']!=r['archive_bytes'] or stat.S_IMODE(a['metadata']['mode'])!=0o600:raise Refusal('Verified selected archive bytes/permissions changed: '+ident)
    return v,index


def retire_generated(batch,core,path,proof,operation):
    """Only exact fresh probe/staging files created by this operation; no selector."""
    w=Path(core['manifest']['workspace']);ex=[str(w/p) for p in core['manifest']['excluded_paths']]
    if path.parent.parent!=batch/'restore':raise Refusal('Generated retirement outside exact owned restore area')
    attributes='xattrs' in proof['metadata']
    actual=raw_hash(path,ex,w,proof['bytes'],capture_supplementary=attributes)
    if not equal_proof(actual,proof):raise Refusal('Fresh generated probe identity/bytes changed')
    append(batch,'journal.jsonl',{'event':'scratch-intent','operation':operation,'path':str(path.relative_to(w)),'proof':proof})
    with file_fd(path,ex,w,capture_supplementary=attributes) as (fd,s,parent):
        if stable(s)!=stable(proof['metadata']):raise Refusal('Fresh probe changed before retirement')
    _,parent=open_directory(path.parent,ex,w)
    try:
        if not same_stat(snapshot(os.stat(path.name,dir_fd=parent,follow_symlinks=False)),proof['metadata']):raise Refusal('Fresh probe changed before unlink')
        os.unlink(path.name,dir_fd=parent);os.fsync(parent)
    finally:os.close(parent)
    append(batch,'journal.jsonl',{'event':'scratch-complete','operation':operation,'path':str(path.relative_to(w)),'sha256':proof['sha256']})


def pack(core,preflight):
    m=core['manifest'];w=Path(m['workspace']);c=w/m['control_root'];ex=[str(w/p) for p in m['excluded_paths']];batch=c/m['batch_id']
    private_dir(batch);store(batch/'batch.json',core);store(batch/'batch.lock',{});state_write(batch,core,'PLANNED')
    try:
        with batch_lock(batch):
            private_dir(batch/'archives');private_dir(batch/'restore');private_dir(batch/'detached');store(batch/'preflight-pack.json',preflight)
            units={}
            for e in m['entries']:
                saved=core['source_metadata'][e['id']];ap='archives/'+e['id']+'.tar.xz'
                phase=phase_manifest(core,[e['id']]);gate=resource_gate(phase,w,c,ex,saved['size'],'pack')
                append(batch,'maintenance.jsonl',{'event':'pack-preflight','id':e['id'],'proof':gate})
                fd=os.open(batch/ap,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as raw:
                    with lzma.LZMAFile(raw,'w',format=lzma.FORMAT_XZ,preset=PRESET) as compressed:
                        with tarfile.open(fileobj=compressed,mode='w|',format=tarfile.PAX_FORMAT) as archive:
                            with file_fd(w/e['source'],ex,w,capture_supplementary=uses_supplementary(m)) as (source,s,_):
                                if not same(s,saved,True):raise Refusal('Source changed after plan')
                                t=tarfile.TarInfo(e['member']);t.size=s['size'];t.mode=stat.S_IMODE(s['mode']);t.uid=s['uid'];t.gid=s['gid'];t.mtime=s['mtime_ns']//10**9
                                t.pax_headers={'mtime':decimal_ns(s['mtime_ns']),'wb.metadata':json.dumps(metadata(s),sort_keys=True,separators=(',',':'))}
                                reader=HashReader(source);archive.addfile(t,reader)
                                if reader.n!=s['size']:raise Refusal('Incomplete source stream')
                    raw.flush();os.fsync(raw.fileno())
                sync_dir(batch/'archives');a=raw_hash(batch/ap,ex,w,gate['archive_bound'])
                receipt={'input_sha256':core['input_sha256'],'codec':m['codec'],'archive_path':ap,'archive_sha256':a['sha256'],'archive_bytes':a['bytes'],
                         'members':{e['id']:{'member':e['member'],'bytes':reader.n,'sha256':reader.h.hexdigest(),'metadata':metadata(saved)}},
                         'tar_decoded_bound':gate['tar_decoded_bound'],'archive_bound':gate['archive_bound']}
                vg=resource_gate(phase,w,c,ex,saved['size'],'verify');append(batch,'maintenance.jsonl',{'event':'verify-preflight','id':e['id'],'proof':vg})
                restore=batch/'restore'/('verify-'+e['id']);private_dir(restore)
                proof=verify_archive(batch,core,receipt,restore)
                unit={'receipt':receipt,'proof':proof,'full_materialized_bytes':saved['size'],'at_utc':now()}
                append(batch,'maintenance.jsonl',{'event':'unit-verified','id':e['id'],'proof':unit,'access_classification':'internal-manifest-bound-integrity-and-private-restoration-QA'});units[e['id']]=unit
                # All decoded bytes and full plain metadata are durably proved before
                # retiring only this exact operation-created materialization.
                fresh=raw_hash(restore/e['id'],ex,w,saved['size'],capture_supplementary=uses_supplementary(m))
                retire_generated(batch,core,restore/e['id'],fresh,'verified-probe-retirement')
            index={'schema':VERSION,'input_sha256':core['input_sha256'],'items':[index_item(core,e,units[e['id']]) for e in m['entries']]}
            store(batch/'index.json',index)
            v={'schema':VERSION,'batch_sha256':digest(encoded(core)),'authority':authority(m),'units':units,'index_sha256':digest(encoded(index)),'at_utc':now()}
            store(batch/'verification.json',v);state_write(batch,core,'VERIFIED',digest(encoded(v)))
            return result('pack',core,'VERIFIED',evidence={'batch':str(batch),'verification_sha256':digest(encoded(v)),'index_sha256':digest(encoded(index))},
                          archive_bytes=sum(u['receipt']['archive_bytes'] for u in units.values()),archive_count=len(units),
                          raw_bytes=sum(s['size'] for s in core['source_metadata'].values()),full_materialized_bytes=sum(s['size'] for s in core['source_metadata'].values()),retained_restore_bytes=0)
    except (Exception,KeyboardInterrupt) as exc:
        failure(batch,core,exc,None);raise


def failure(batch,core,exc,vhash):
    first={'error':type(exc).__name__+': '+str(exc),'at_utc':now(),'action':'Preserve verified archives, not-yet-retired raw and partial evidence; explicit subset rollback/reinstate; never overwrite.'}
    try:store(batch/'first-failure.json',first)
    except FileExistsError:first=read_json(batch/'first-failure.json')
    append(batch,'journal.jsonl',{'event':'error','reason':type(exc).__name__+': '+str(exc)})
    state_write(batch,core,'HOLD',vhash,first)


def source_proof(core,e,links=(1,)):
    w=Path(core['manifest']['workspace']);ex=[str(w/p) for p in core['manifest']['excluded_paths']]
    try:return raw_hash(w/e['source'],ex,w,core['source_metadata'][e['id']]['size'],links,capture_supplementary=uses_supplementary(core['manifest']))
    except FileNotFoundError:return None


def history(batch,ident,operation):
    return [r for r in logs(batch,'journal.jsonl') if r.get('id')==ident and r.get('operation')==operation and r.get('event') in ('intent','complete')]


def matching_raw(p,core,e,v,initial=True):
    return p and p['sha256']==v['units'][e['id']]['receipt']['members'][e['id']]['sha256'] and same(p['metadata'],core['source_metadata'][e['id']],initial=initial,links=(1,))


def detach_raw(batch,core,e,v,state,expected,slot=None):
    """Rename into a fresh private namespace before checking/unlinking any raw name.

    An external final-name replacement can be detached, but mismatching bytes are
    preserved and reported; they can never pass the private retirement guard.
    """
    m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
    source=w/e['source'];ident=e['id']
    verification(batch,core,state,[ident]);authority(m)
    if slot is None:
        slot=batch/'detached'/(ident+'-'+str(len(logs(batch,'journal.jsonl'))+1));private_dir(slot)
        append(batch,'journal.jsonl',{'event':'intent','operation':'isolate','id':ident,'source':e['source'],'slot':str((slot/'raw').relative_to(w)),
                                      'expected':expected,'input_sha256':core['input_sha256'],'authority':core['authority'],
                                      'archive_sha256':v['units'][ident]['receipt']['archive_sha256']})
        if not equal_proof(source_proof(core,e),expected):raise Refusal('Selected raw changed after retirement intent')
        _,parent=open_directory(source.parent,ex,w);_,dest=open_directory(slot,ex,w)
        try:
            # Destination is a never-used name in this freshly created private slot.
            try:os.stat('raw',dir_fd=dest,follow_symlinks=False)
            except FileNotFoundError:pass
            else:raise Refusal('Private detachment destination collision')
            os.rename(source.name,'raw',src_dir_fd=parent,dst_dir_fd=dest)
            os.fsync(parent);os.fsync(dest)
        finally:os.close(parent);os.close(dest)
    else:directory_pin(slot,ex,w,True)
    detached=slot/'raw'
    proof=raw_hash(detached,ex,w,max(expected['bytes'],core['source_metadata'][ident]['size']),capture_supplementary=uses_supplementary(m))
    append(batch,'journal.jsonl',{'event':'detached','operation':'isolate','id':ident,'slot':str(detached.relative_to(w)),'actual':proof})
    if proof['sha256']!=expected['sha256'] or not same(proof['metadata'],expected['metadata'],links=(1,)):
        raise Refusal('Detached bytes/identity mismatch; preserve private slot and any new original-path data: '+str(detached))
    verification(batch,core,state,[ident]);authority(m)
    _,parent=open_directory(slot,ex,w)
    try:
        if not same_stat(snapshot(os.stat('raw',dir_fd=parent,follow_symlinks=False)),proof['metadata']):raise Refusal('Private detached identity changed before retirement')
        os.unlink('raw',dir_fd=parent);os.fsync(parent)
    finally:os.close(parent)
    append(batch,'journal.jsonl',{'event':'complete','operation':'isolate','id':ident,'archive_sha256':v['units'][ident]['receipt']['archive_sha256']})


def isolate(batch,core,v,state):
    m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
    initial={};pending={}
    for e in m['entries']:
        p=source_proof(core,e);past=history(batch,e['id'],'isolate')
        if p and not matching_raw(p,core,e,v):raise Refusal('Selected raw source changed/current-path collision: '+e['id'])
        if not p and not past:raise Refusal('Selected raw missing without retirement intent: '+e['id'])
        if past and past[-1]['event']=='intent':
            intent=past[-1];slot=w/rel(intent['slot'],'journaled detached slot')
            expected_parent=batch/'detached'
            if slot.parent.parent!=expected_parent or slot.name!='raw':raise Refusal('Journaled private detachment mapping changed')
            try:
                raw_hash(slot,ex,w,core['source_metadata'][e['id']]['size'],capture_supplementary=uses_supplementary(m))
                pending[e['id']]=(slot.parent,intent['expected'])
            except FileNotFoundError:
                if not p:
                    # Source absent and private slot absent after a durable intent can
                    # mean a crash after private retirement. Only verified archives
                    # make this recoverable; no false unverified-byte assumption.
                    pending[e['id']]=(None,intent['expected'])
        initial[e['id']]=p
    preflight=resource_gate(phase_manifest(core),w,w/m['control_root'],ex,sum(s['size'] for s in core['source_metadata'].values()),'isolate')
    append(batch,'journal.jsonl',{'event':'preflight','operation':'isolate','proof':{'own_process':preflight['own_process'],'dispatch':preflight['dispatch']}})
    state_write(batch,core,'ISOLATING',digest(encoded(v)))
    for e in m['entries']:
        p=initial[e['id']]
        if e['id'] in pending:
            slot,expected=pending[e['id']]
            if slot is not None:detach_raw(batch,core,e,v,state,expected,slot)
            elif p is None:append(batch,'journal.jsonl',{'event':'complete','operation':'isolate','id':e['id'],'recovered_after_private_retirement':True,'archive_sha256':v['units'][e['id']]['receipt']['archive_sha256']})
            else:detach_raw(batch,core,e,v,state,p)
        elif p is not None:detach_raw(batch,core,e,v,state,p)
    for e in m['entries']:
        if source_exists(core,e):raise Refusal('A selected ordinary path is present; preserve later current bytes')
    state_write(batch,core,'ISOLATED',digest(encoded(v)))
    return result('isolate',core,'ISOLATED',evidence={'batch':str(batch),'journal_sha256':raw_hash(batch/'journal.jsonl',limit=MAX_LOG)['sha256']},retained_raw_hold_bytes=0,raw_retirement_authorized=True,retired_raw_logical_bytes=sum(s['size'] for s in core['source_metadata'].values()))


def selected_ids(core,request):
    ids=request.get('item_ids');all_ids={e['id'] for e in core['manifest']['entries']}
    if not isinstance(ids,list) or not ids or len(ids)>MAX_ENTRIES or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids) or not set(ids)<=all_ids:raise Refusal('Rollback requires an explicit nonempty unique selected item_ids subset')
    return set(ids)


def publish_restored(batch,core,e,v,staging,fresh,present=False):
    m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
    source=w/e['source'];_,parent=open_directory(source.parent,ex,w);_,stagefd=open_directory(staging,ex,w)
    try:
        if not present:
            os.link(e['id'],source.name,src_dir_fd=stagefd,dst_dir_fd=parent,follow_symlinks=False);os.fsync(parent)
        published=raw_hash(source,ex,w,fresh['bytes'],(2,),capture_supplementary=uses_supplementary(m))
        kept=raw_hash(staging/e['id'],ex,w,fresh['bytes'],(2,),capture_supplementary=uses_supplementary(m))
        if not equal_proof(published,kept) or published['sha256']!=fresh['sha256'] or not same(published['metadata'],fresh['metadata'],links=(2,)):
            raise Refusal('Restored published identity/bytes differ')
        append(batch,'journal.jsonl',{'event':'published','operation':'rollback','id':e['id'],'source':e['source'],'proof':published,'staging':str((staging/e['id']).relative_to(w))})
        if not same_stat(snapshot(os.stat(e['id'],dir_fd=stagefd,follow_symlinks=False)),kept['metadata']):raise Refusal('Fresh staging name changed before unlink')
        os.unlink(e['id'],dir_fd=stagefd);os.fsync(stagefd);os.fsync(parent)
    finally:os.close(stagefd);os.close(parent)
    final=raw_hash(source,ex,w,fresh['bytes'],capture_supplementary=uses_supplementary(m))
    append(batch,'journal.jsonl',{'event':'complete','operation':'rollback','id':e['id'],'destination_proof':final})


def rollback(batch,core,v,state,ids):
    m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
    entries=[e for e in m['entries'] if e['id'] in ids];todo=[];recover=[]
    for e in entries:
        p=source_proof(core,e,(1,2));past=history(batch,e['id'],'rollback');retired=history(batch,e['id'],'isolate')
        if p:
            if not retired and matching_raw(p,core,e,v):continue
            if past and past[-1]['event']=='complete' and equal_proof(p,past[-1]['destination_proof']):continue
            if past and past[-1]['event']=='intent':
                intent=past[-1];stage=w/rel(intent['staging'],'journaled restore staging')
                if stage.parent.parent!=batch/'restore' or stage.name!=e['id']:raise Refusal('Journaled staging scope changed')
                record=read_json(stage.parent/'verified.json');fresh=record['proof']
                if record['id']!=e['id'] or record['archive_sha256']!=v['units'][e['id']]['receipt']['archive_sha256']:raise Refusal('Prepared restoration proof changed')
                if p['sha256']==fresh['sha256'] and same(p['metadata'],fresh['metadata'],links=(1,2)):
                    try:held=raw_hash(stage,ex,w,fresh['bytes'],(2,),capture_supplementary=uses_supplementary(m))
                    except FileNotFoundError:held=None
                    if held and equal_proof(held,p):recover.append((e,stage.parent,fresh,True));continue
                    if held is None and p['metadata']['nlink']==1:recover.append((e,stage.parent,fresh,False));continue
            raise Refusal('No-overwrite rollback collision: '+e['id'])
        if not retired:raise Refusal('Missing raw without prior retirement intent')
        todo.append(e)
    phase=phase_manifest(core,ids);total=sum(core['source_metadata'][e['id']]['size'] for e in entries)
    gate=resource_gate(phase,w,w/m['control_root'],ex,total,'rollback')
    append(batch,'journal.jsonl',{'event':'preflight','operation':'rollback','proof':{'own_process':gate['own_process'],'dispatch':gate['dispatch']},'item_ids':sorted(ids)})
    state_write(batch,core,'RESTORING',digest(encoded(v)))
    for e,staging,fresh,held in recover:
        if held:publish_restored(batch,core,e,v,staging,fresh,True)
        else:append(batch,'journal.jsonl',{'event':'complete','operation':'rollback','id':e['id'],'recovered_after_staging_retirement':True,'destination_proof':source_proof(core,e)})
    for e in todo:
        staging=batch/'restore'/('rollback-'+e['id']+'-'+str(len(logs(batch,'journal.jsonl'))+1));private_dir(staging)
        append(batch,'journal.jsonl',{'event':'intent','operation':'rollback','id':e['id'],'staging':str((staging/e['id']).relative_to(w)),
                                      'archive_sha256':v['units'][e['id']]['receipt']['archive_sha256'],'authority':core['authority']})
        verify_archive(batch,core,v['units'][e['id']]['receipt'],staging)
        fresh=raw_hash(staging/e['id'],ex,w,core['source_metadata'][e['id']]['size'],capture_supplementary=uses_supplementary(m))
        store(staging/'verified.json',{'id':e['id'],'proof':fresh,'archive_sha256':v['units'][e['id']]['receipt']['archive_sha256']})
        publish_restored(batch,core,e,v,staging,fresh)
    complete=ids=={e['id'] for e in m['entries']} and all(source_exists(core,e) for e in m['entries']);final_state='RESTORED' if complete else 'HOLD'
    state_write(batch,core,final_state,digest(encoded(v)))
    return result('rollback',core,final_state,restored_item_ids=sorted(ids),evidence={'batch':str(batch)},remaining_isolated_item_ids=[e['id'] for e in m['entries'] if not source_exists(core,e)])


def source_exists(core,e):
    # Metadata only; subset rollback never reads unrelated raw/archive payloads.
    w=Path(core['manifest']['workspace']);ex=[str(w/p) for p in core['manifest']['excluded_paths']]
    p=w/e['source'];_,fd=open_directory(p.parent,ex,w)
    try:
        try:os.stat(p.name,dir_fd=fd,follow_symlinks=False);return True
        except FileNotFoundError:return False
    finally:os.close(fd)


def evidence(core,value):
    if not isinstance(value,dict):raise Refusal('Explicit evidence path/hash required')
    w=Path(core['manifest']['workspace']);p=metadata_path(core['manifest'],w/rel(value.get('path'),'evidence path'));ex=[str(w/r) for r in core['manifest']['excluded_paths']]
    route(p,ex,w)
    if any(p==w/e['source'] for e in core['manifest']['entries']):raise Refusal('Payload is not bounded workflow evidence')
    proof=raw_hash(p,ex,w,MIB)
    if proof['sha256']!=value.get('sha256'):raise Refusal('Evidence hash mismatch')
    return {'path':value['path'],'sha256':proof['sha256'],'bytes':proof['bytes']}


def mapping(core,index,request,batch):
    item=request.get('item');sha=request.get('original_sha256')
    if sha is not None:full_hash(sha)
    elif isinstance(item,str) and len(item)==64 and all(c in '0123456789abcdef' for c in item):sha=item
    if sha is not None:matches=[e for e in index['items'] if e['original_sha256']==sha];query={'original_sha256':sha}
    else:
        text(item,'exact item ID or old path');matches=[e for e in index['items'] if item in (e['id'],e['source'])];query={'item':item}
    events=logs(batch,'journal.jsonl');joined=[]
    for item in matches:
        done=[r for r in events if r.get('id')==item['id'] and r.get('event')=='complete' and r.get('operation') in ('isolate','rollback')]
        stage='FIRST_STAGE_QUARANTINE' if done and done[-1]['operation']=='isolate' else 'RECORDED_ACTIVE_RESTORED' if done else 'PACKED_PENDING_ISOLATION'
        joined.append({**item,'recorded_quarantine_stage':stage,'payload_access_authorized':False,'operational_authorization_required':True})
    return {'found':bool(matches),'query':query,'matches':joined,'metadata_only':True,
            'archive_integrity':'Recorded verified hashes; lookup opens/hashes/decodes no current or archived payload.',
            'next_action':'Use an already authorized nonquarantined alternative; request separate scoped permission before quarantined payload restore/use.'}


def access_permission(core,batch,state,request,ids):
    """Validate exact separate actual approval provenance BEFORE any payload open."""
    a=request.get('access_authority')
    if not isinstance(a,dict) or set(a)!= {'path','sha256'}:raise Refusal('Separate item-scoped access_authority is required before any operational restore')
    w=Path(core['manifest']['workspace']);ex=[str(w/p) for p in core['manifest']['excluded_paths']]
    path=metadata_path(core['manifest'],w/rel(a['path'],'access authority path'));route(path,ex,w);full_hash(a['sha256'])
    archive_authority=core['manifest']['archive_only_authority']
    if a['path']==archive_authority['path'] or a['sha256']==archive_authority['sha256']:raise Refusal('Archive-only authority is not release/use permission')
    record,record_proof=read_json(path,65536,with_proof=True)
    if record_proof['sha256']!=a['sha256']:raise Refusal('Access approval record hash changed')
    if not isinstance(record,dict) or record.get('schema')!='wb.storage-quarantine.access-authority.v1' or record.get('purpose')!='explicit-item-release':raise Refusal('Wrong kind of access approval')
    if record.get('batch_id')!=core['manifest']['batch_id'] or record.get('manifest_sha256')!=digest(encoded(core['manifest'])) or record.get('input_sha256')!=core['input_sha256']:raise Refusal('Access approval batch/manifest/input identities differ')
    allowed=record.get('item_ids')
    if not isinstance(allowed,list) or len(allowed)!=len(ids) or set(allowed)!=ids or record.get('operations')!=['rollback']:raise Refusal('Access approval must match exact requested item set and rollback operation')
    v,index=index_records(batch,core,state)
    if record.get('archive_sha256_by_id')!={i:v['units'][i]['receipt']['archive_sha256'] for i in ids}:raise Refusal('Access approval selected archive/unit identity differs')
    approval=record.get('approval_source')
    if not isinstance(approval,dict) or approval.get('path')==archive_authority['path'] or approval.get('sha256')==archive_authority['sha256']:raise Refusal('Distinct actual approval-source provenance required')
    proof=evidence(core,approval)
    return {'record':{'path':a['path'],'sha256':record_proof['sha256']},'approval_source':proof,'item_ids':sorted(ids),'operations':['rollback'],
            'manifest_sha256':record['manifest_sha256'],'input_sha256':record['input_sha256'],'archive_sha256_by_id':record['archive_sha256_by_id'],
            'scope':'Operational materialization; distinct from manifest-bound archive maintenance and internal private QA probe; Manager judges approval meaning.'}


def record_event(command,request,batch,core,state):
    v,index=index_records(batch,core,state)
    if command in ('lookup','record-reference'):
        mapped=mapping(core,index,request,batch);origin=request.get('origin','unknown')
        if origin not in ('operational','qa-verification','bookkeeping','historical-static','unknown'):raise Refusal('Invalid reference origin')
        outcome=request.get('outcome','request')
        if outcome not in ('request','missing','success','demand'):raise Refusal('Invalid reference outcome')
        event={'event':'reference','operation':command,'query':mapped['query'],'item_ids':[e['id'] for e in mapped['matches']],'found':mapped['found'],'origin':origin,'outcome':outcome,
               'caller':text(request.get('caller'),'caller'),'workflow_id':text(request.get('workflow_id'),'workflow id'),
               'source_identity':request.get('source_identity'),'evidence':evidence(core,request.get('evidence'))}
        if not event['source_identity']:raise Refusal('Explicit reference source_identity required')
        append(batch,'events.jsonl',event)
        return result(command,core,state['state'],mapping=mapped,recorded_origin=origin,needs_reinstate=origin in ('operational','unknown'))
    required={r['id']:r for r in core['manifest']['required_workloads']};wid=request.get('workflow_id')
    if wid not in required:raise Refusal('Named REQUIRED workflow id required')
    phase=request.get('phase');status=request.get('result')
    if phase not in ('baseline','after') or status not in ('pass','failed','unknown'):raise Refusal('Explicit baseline/after and actual result required')
    if phase=='baseline' and (state['state']!='VERIFIED' or any(r.get('event')=='intent' and r.get('operation')=='isolate' for r in logs(batch,'journal.jsonl'))):raise Refusal('Baseline must precede isolation')
    if phase=='after' and state['state']!='ISOLATED':raise Refusal('After workload requires complete actual isolation')
    event={'event':'workload','workflow_id':wid,'phase':phase,'result':status,'source_identity':request.get('source_identity'),
           'configuration_identity':request.get('configuration_identity'),'coverage_identity':request.get('coverage_identity'),
           'evidence':evidence(core,request.get('evidence')),'observed_state':state['state']}
    for k in ('source_identity','configuration_identity','coverage_identity'):
        if not event[k]:raise Refusal('Explicit workload '+k+' required')
    append(batch,'events.jsonl',event)
    return result(command,core,state['state'],recorded_workflow=wid,phase=phase,result=status)


def evaluate(batch,core,state):
    reasons=[]
    try:
        m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
        resource_gate(phase_manifest(core),w,w/m['control_root'],ex,0,'evaluate')
        v,index=verification(batch,core,state);journal=logs(batch,'journal.jsonl')
        if state['state']!='ISOLATED' or any(source_exists(core,e) for e in m['entries']):reasons.append('Complete actual isolation required')
        for e in m['entries']:
            own=history(batch,e['id'],'isolate')
            if not own or own[-1].get('event')!='complete':reasons.append('Incomplete ordered retirement journal: '+e['id'])
        events=logs(batch,'events.jsonl')
        for r in events:
            if r.get('event')=='reference' and (r.get('origin') in ('operational','unknown') or r.get('source_identity')!=m['source_edition']):reasons.append('Operational demand or unknown reference; rollback/reinstate assessment required')
            evidence(core,r.get('evidence'))
        required=m['required_workloads']
        if not required:reasons.append('No named required workflows; idle/time is not coverage')
        for required_flow in required:
            pair={}
            for r in events:
                if r.get('event')=='workload' and r.get('workflow_id')==required_flow['id']:
                    if r.get('result')!='pass':reasons.append('Observed workflow failure/uncertainty: '+required_flow['id'])
                    pair[r['phase']]=r
            if set(pair)!= {'baseline','after'}:reasons.append('Missing baseline/after workflow: '+required_flow['id']);continue
            for r in pair.values():
                if r['result']!='pass' or r['source_identity']!=m['source_edition'] or r['configuration_identity']!=m['configuration_identity'] or r['coverage_identity']!=required_flow['coverage_identity']:
                    reasons.append('Failed/incomparable workflow: '+required_flow['id'])
    except (Refusal,OSError,ValueError,KeyError) as exc:reasons.append('Missing/changed proof: '+str(exc))
    return result('evaluate',core,state['state'],not reasons,reasons,decision='HOLD' if reasons else 'PROVISIONAL_DISPOSAL_CANDIDATE',
                  next_action='Explicit subset rollback/reinstate assessment; preserve verified archives and current data' if reasons else 'Review only under declared coverage; later deletion remains deferred',evidence={'batch':str(batch)})


def run(command,request,execute=False):
    if not isinstance(request,dict) or request.get('schema')!=REQUEST:raise Refusal('Versioned request required')
    if command in ('plan','pack'):
        manifest=read_json(route(request.get('manifest')))
        core,preflight,classes=planned(manifest)
        if command=='plan' or not execute:
            return result(command,core,'PLANNED',command=='plan' and preflight['dispatch']['allowed'],
                          preflight['dispatch']['reasons'] if command=='plan' else ['Explicit --execute required',*preflight['dispatch']['reasons']],
                          plan={'input_sha256':core['input_sha256'],'source_metadata':core['source_metadata'],'mapping':core['manifest']['entries'],'classification':classes},preflight=preflight)
        if not preflight['dispatch']['allowed']:return result(command,core,'PLANNED',False,preflight['dispatch']['reasons'],preflight=preflight)
        if request.get('expected_input_sha256')!=core['input_sha256']:raise Refusal('Pack requires exact unchanged read-only plan input_sha256')
        return pack(core,preflight)
    batch,core,state=load_batch(route(request.get('batch')))
    if command in ('isolate','rollback') and not execute:return result(command,core,state['state'],False,['Explicit --execute required'])
    with batch_lock(batch,readonly=command=='evaluate'):
        batch,core,state=load_batch(batch)
        if command=='evaluate':return evaluate(batch,core,state)
        if command in ('isolate','rollback'):
            try:
                ids=selected_ids(core,request) if command=='rollback' else None
                if command=='rollback':
                    permission=access_permission(core,batch,state,request,ids)
                    append(batch,'journal.jsonl',{'event':'access-authorized','operation':'rollback','permission':permission})
                # Fresh phase proof precedes large archive/source hashing or output.
                m=core['manifest'];w=Path(m['workspace']);ex=[str(w/p) for p in m['excluded_paths']]
                phase=phase_manifest(core,ids);resource_gate(phase,w,w/m['control_root'],ex,sum(e['_planned_size'] for e in phase['entries']),command)
                v,index=verification(batch,core,state,ids)
                if state['state'] not in ('VERIFIED','ISOLATING','ISOLATED','RESTORING','RESTORED','HOLD'):raise Refusal('Verified recovery state required')
                return rollback(batch,core,v,state,ids) if command=='rollback' else isolate(batch,core,v,state)
            except (Exception,KeyboardInterrupt) as exc:
                failure(batch,core,exc,state.get('verification_sha256'));raise
        if state.get('verification_sha256') is None:raise Refusal('Verified batch evidence required')
        return record_event(command,request,batch,core,state)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',nargs='?',default='plan',choices=['plan','pack','isolate','rollback','lookup','record-reference','observe-workload','evaluate'])
    p.add_argument('--request',type=Path,required=True);p.add_argument('--execute',action='store_true')
    args=p.parse_args(argv)
    try:
        request=read_json(route(args.request))
        for k in ('manifest','batch'):
            if k in request:
                value=text(request[k],k)
                if '..' in Path(value).parts:raise Refusal('Parent traversal in request path')
                request[k]=str(route(args.request.absolute().parent/value))
        output=run(args.command,request,args.execute)
        print(json.dumps(output,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False))
        return 0 if output['allowed'] else 2
    except (Refusal,ValueError,OSError,KeyError,TypeError,lzma.LZMAError,tarfile.TarError) as exc:
        print(json.dumps({'command':args.command,'batch_id':None,'state':'HOLD','allowed':False,'reasons':[type(exc).__name__+': '+str(exc)],
                          'evidence':[],'source_edition':None,'configuration_identity':None,'input_sha256':None,'limitations':LIMITS,
                          'deletion_authorized':False,'next_action':'Preserve verified archives, not-yet-retired raw and partial evidence; explicit subset rollback; never overwrite.'},ensure_ascii=False,indent=2))
        return 2

if __name__=='__main__':sys.exit(main())
