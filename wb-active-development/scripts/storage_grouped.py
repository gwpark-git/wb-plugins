#!/usr/bin/env python3
"""Versioned grouped historical-fixture quarantine. Sequential codecs, <=4 units.

Companion adapter; the frozen single-file reader/layout is unchanged. No generic
cleanup, operational use without scoped approval, global scheduler or stage2.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import argparse,base64,contextlib,hashlib,json,lzma,os,resource,stat,sys,tarfile,time
from pathlib import Path
sys.dont_write_bytecode=True
import storage_quarantine as q
from ad_common import Refusal,encoded,digest,now,safe_name,below,locked
from ad_storage import route,open_directory,configure
import ad_resources

MANIFEST='wb.storage-grouped.manifest.v2'
REQUEST='wb.storage-grouped.request.v2'
CHUNK_BYTES=256*1024
CHUNK_RECORDS=128
RECORD_BYTES=65536
COUNTERS={'archive_integrity_passes':0,'source_member_hashes':0,'metadata_records':0,'journal_bytes_read':0,'plain_bytes_materialized':0}
LIMITS=['Only explicitly complete historical-fixture regular-single-link/directory trees; no links, Git markers, nested filesystems or silent omissions.',
 'Sequential codecs and one cooperating control-root lock; <=4 named units/live group. No OS-wide concurrency enforcement or parallel speed claim.',
 'Core restore metadata: mode/uid/gid/mtime_ns; exact xattr values retained and restored when supported. Birthtime/flags observations retained; nonzero unsupported flags HOLD. atime is informational; inode/ctime cannot be recreated.',
 'Quiescent/cooperating sources required; no kernel security against an owner rewriting private namespaces/proofs.',
 'Lookup is hot metadata only; unknown/incomplete relationships remain explicit. Operational member/destination authority is separate from archival maintenance.',
 'No automatic use, permanent archive deletion, stage2, global database or whole-project completion claim.']

# Exact canonical pre-Stage-2 reader that wrote compatible group controls.
PREVIOUS_SOURCE_PINS={
    'storage_quarantine.py':'34d68d6489fde229f7460fa624c4a24831c315a6498d1fad87be3bfeb902092e',
    'ad_common.py':'1bacfc2792886471771dbe1d36206568df1e83cbb85bf02fded24c2446364511',
    'ad_storage.py':'e12c342d6b29b82ded0ff8f0dce2d3092f0de14f591c642146988083e0650bb8',
    'ad_resources.py':'4aa2d359400266f98e46f0976b45529234c4c60026a6196ced697b7123f652f6',
    'ad_memory.py':'bd5927940920dd975f9ce37a80070552787fdc08e777f0bb3ab2c786f59c7ff1',
    'storage_grouped.py':'2daf164d5313cb58766eb78034f39325bc6a3d3327bcec3ca994fb55cc5d5e4b',
}

# The first canonical Stage 2 grouped reader preceded the v1 metadata update.
FIRST_STAGE2_SOURCE_PINS={**PREVIOUS_SOURCE_PINS,
    'storage_grouped.py':'0062fc0672faa050777ef92da63321864e77123312a8942d41009a8039317f28',
}


def path(m,value):return route(Path(m['workspace'])/q.rel(value,'path'),[str(Path(m['workspace'])/p) for p in m['excluded_paths']],m['workspace'])
def core(s):return {k:s[k] for k in ('mode','uid','gid','mtime_ns')}
def stable(s):return {k:v for k,v in s.items() if k!='atime_ns'}
def pins():return {**q.source_pins(),'storage_grouped.py':q.raw_hash(Path(__file__),limit=1024*1024)['sha256']}
def metrics(start):return {'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time(),'peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,'rss_scope':'Linux current helper process lifetime peak; CPU cumulative process lifetime','work_counts':dict(COUNTERS)}


# Validate the batch layout and group member declarations before walking the selected paths.
def normalize(m):
    if not isinstance(m,dict) or m.get('schema')!=MANIFEST or len(encoded(m))>q.MAX_JSON:raise Refusal('Bounded versioned grouped manifest required')
    for k in ('group_id','workspace','control_root','allowed_source_roots','excluded_paths','protected_paths','units','source_edition','configuration_identity','archive_only_authority','budget','bounds','coverage_limitations'):
        if k not in m:raise Refusal('Missing grouped field: '+k)
    safe_name(m['group_id'])
    if not Path(m['workspace']).is_absolute() or str(q.lexical(m['workspace']))!=m['workspace']:raise Refusal('Canonical absolute workspace required')
    w=route(m['workspace']);roots=[]
    for k in ('allowed_source_roots','excluded_paths','protected_paths'):
        if not isinstance(m[k],list) or len(m[k])>256:raise Refusal('Bounded explicit paths required')
        for v in m[k]:
            q.rel(v,k,k=='excluded_paths')
            if k=='allowed_source_roots':roots.append(path(m,v))
    if not roots:raise Refusal('Explicit allowed source roots required')
    control=path(m,m['control_root']);q.directory_pin(control,[],w,True)
    if any(below(control,p) or below(p,control) for p in roots):raise Refusal('Control/source scopes must be disjoint')
    if not isinstance(m['units'],list) or not 1<=len(m['units'])<=4:raise Refusal('Fixed4 counts named units, not members')
    ids=set();selected=[]
    for u in m['units']:
        safe_name(u.get('id'))
        if u['id'] in ids:raise Refusal('Duplicate unit id')
        ids.add(u['id'])
        if u.get('purpose')!='historical-fixture' or not u.get('owner') or not u.get('provenance') or not u.get('recovery_route'):raise Refusal('Accurate historical-fixture owner/provenance/recovery required')
        if u.get('consumer_assessment',{}).get('current_use') is not False or u.get('consumer_assessment',{}).get('quarantine_authorized') is not True:raise Refusal('Explicit owner-closed non-current historical scope required')
        if not isinstance(u.get('roots'),list) or not 1<=len(u['roots'])<=2:raise Refusal('One or two complete roots per unit required')
        for r in u['roots']:
            p=path(m,r)
            if '.git' in p.parts:raise Refusal('Git root refused lexically')
            if not any(below(p,a) and p!=a for a in roots):raise Refusal('Root outside allowed historical scope')
            if any(below(p,path(m,a)) or below(path(m,a),p) for a in m['protected_paths']):raise Refusal('Protected dependency/root')
            if any(below(p,a) or below(a,p) for a in selected):raise Refusal('Overlapping/duplicate roots')
            selected.append(p)
    b=m['bounds']
    for k,lo,hi in [('max_members',1,50000),('max_depth',1,48),('max_logical_bytes',0,10**12),('max_metadata_bytes',4096,128*1024**2),('max_xattr_bytes',0,16384)]:
        if type(b.get(k))is not int or not lo<=b[k]<=hi:raise Refusal('Invalid bound: '+k)
    for k in ('memory_bytes','owned_growth_budget_bytes','reserve_bytes','restore_bytes'):q.uint(m['budget'].get(k),k)
    if m['budget']['memory_bytes']<192*q.MIB or not 1<=m['budget'].get('max_codecs',1)<=4:raise Refusal('Encoder RAM / <=4 codec policy required')
    if not m['coverage_limitations'] or not m['source_edition'] or not m['configuration_identity']:raise Refusal('Coverage and source/config identities required')
    a=m['archive_only_authority'];q.full_hash(a['sha256']);path(m,a['path'])
    if any(below(path(m,a['path']),r) for r in selected):raise Refusal('Payload cannot be archival authority')
    q.ad_resources.number(m['budget'].get('estimated_seconds',60),'estimated_seconds',.001,1800)
    return m


def attributes(fd,info,m):
    if not hasattr(os,'listxattr'):raise Refusal('Supplementary attributes unavailable; unit HOLD')
    attrs={};total=0
    for name in sorted(os.listxattr(fd)):
        raw=os.getxattr(fd,name);total+=len(raw)+len(name.encode())
        if total>m['bounds']['max_xattr_bytes']:raise Refusal('Supplementary attribute bound exceeded')
        attrs[name]=base64.b64encode(raw).decode('ascii')
    flags=getattr(info,'st_flags',0)
    if flags:raise Refusal('Nonzero platform flags unsupported; retain unit')
    return {'xattrs':attrs,'flags':flags,'birthtime_ns':getattr(info,'st_birthtime_ns',None),'route':'Exact xattr values in member metadata/PAX; core+xattrs restored by this adapter; birthtime informational'}


# Capture each selected directory's relative routes and source identity for group verification.
def tree(m,u,override=None,hash_files=False,partial=False):
    """Descriptor traversal with lexical exclusions/Git refusal BEFORE child stat."""
    seen=set();count=0;size=0;metadata_bytes=0;w=Path(m['workspace']);device=q.directory_pin(path(m,m['control_root']),[],w)['dev']
    def visit(fd,source,depth):
        nonlocal count,size,metadata_bytes
        if depth>m['bounds']['max_depth']:raise Refusal('Tree depth bound exceeded')
        info=os.fstat(fd);s=q.snapshot(info)
        if not stat.S_ISDIR(s['mode']) or s['dev']!=device:raise Refusal('Wrong directory/foreign filesystem')
        initial=stable(s)
        rec={'id':u['id']+':'+source,'unit_id':u['id'],'source':source,'member':source,'kind':'directory','bytes':0,'metadata':s,'attributes':attributes(fd,info,m)}
        yield checked_record(rec)
        names=[]
        with os.scandir(fd) as listing:
            for item in listing:
                route(w/(source+'/'+item.name),[str(w/p) for p in m['excluded_paths']],w)
                if item.name=='.git':raise Refusal('Git marker refused before stat')
                if len(names)>=m['bounds']['max_members']:raise Refusal('Directory entry bound exceeded before accumulation')
                names.append(item.name)
        for name in sorted(names):
            child=source+'/'+name
            route(w/child,[str(w/p) for p in m['excluded_paths']],w)
            if name=='.git':raise Refusal('Git marker refused before stat')
            info=os.stat(name,dir_fd=fd,follow_symlinks=False);s=q.snapshot(info)
            if s['dev']!=device:raise Refusal('Nested filesystem refused')
            if stat.S_ISDIR(s['mode']):
                sub=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                try:
                    if (os.fstat(sub).st_dev,os.fstat(sub).st_ino)!=(s['dev'],s['ino']):raise Refusal('Directory replacement during traversal')
                    yield from visit(sub,child,depth+1)
                finally:os.close(sub)
            elif stat.S_ISREG(s['mode']):
                if s['nlink']!=1 or (s['dev'],s['ino']) in seen:raise Refusal('Hardlink/alias refused')
                seen.add((s['dev'],s['ino']))
                flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
                try:f=os.open(name,flags|getattr(os,'O_NOATIME',0),dir_fd=fd)
                except PermissionError:f=os.open(name,flags,dir_fd=fd)
                try:
                    actual=q.snapshot(os.fstat(f))
                    if stable(actual)!=stable(s):raise Refusal('File changed during open')
                    rec={'id':u['id']+':'+child,'unit_id':u['id'],'source':child,'member':child,'kind':'file','bytes':s['size'],'metadata':s,'attributes':attributes(f,os.fstat(f),m)}
                    if hash_files:
                        COUNTERS['source_member_hashes']+=1
                        h=hashlib.sha256();n=0
                        while True:
                            b=os.read(f,q.BUFFER)
                            if not b:break
                            n+=len(b);h.update(b)
                        if n!=s['size']:raise Refusal('File size changed during read')
                        rec['sha256']=h.hexdigest()
                    if stable(q.snapshot(os.fstat(f)))!=stable(s) or stable(q.snapshot(os.stat(name,dir_fd=fd,follow_symlinks=False)))!=stable(s):raise Refusal('Source changed during read')
                    yield checked_record(rec)
                finally:os.close(f)
            else:raise Refusal('Link/special entry refused')
        if not partial and stable(q.snapshot(os.fstat(fd)))!=initial:raise Refusal('Directory changed during traversal')
    def checked_record(rec):
        nonlocal count,size,metadata_bytes
        COUNTERS['metadata_records']+=1
        count+=1;size+=rec['bytes'];metadata_bytes+=len(encoded(rec))
        if count>m['bounds']['max_members'] or size>m['bounds']['max_logical_bytes'] or metadata_bytes>m['bounds']['max_metadata_bytes'] or len(encoded(rec))>RECORD_BYTES:raise Refusal('Declared member/byte/metadata bound exceeded')
        return rec
    # Each directory needs its own pre-walk signature (kept in generator frame).
    def directory_walk(fd,source,depth):return visit(fd,source,depth)
    for root in u['roots']:
        actual=override.get(root) if override else None
        p=path(m,root) if actual is None else actual
        _,fd=open_directory(p,[],w)
        # visit's stable end check is performed by its own local initial signature.
        try:yield from directory_walk(fd,root,0)
        finally:os.close(fd)


def record_identity(r):return {'source':r['source'],'kind':r['kind'],'metadata':stable(r['metadata']),'attributes':r['attributes']}
def summary(m,u):
    h=hashlib.sha256();count=files=dirs=size=meta=largest=0
    for r in tree(m,u):
        h.update(encoded(record_identity(r)));count+=1;size+=r['bytes'];meta+=len(encoded(r));largest=max(largest,r['bytes'])
        files+=r['kind']=='file';dirs+=r['kind']=='directory'
    return {'metadata_sha256':h.hexdigest(),'members':count,'files':files,'directories':dirs,'logical_bytes':size,'metadata_bytes':meta,'largest_member':largest}


# Verify scoped authorization and resource constraints before allowing a write-capable group operation.
def authority(m):
    a=m['archive_only_authority'];p=q.raw_hash(path(m,a['path']),limit=65536)
    if p['sha256']!=a['sha256']:raise Refusal('Archival authority changed')
    return {'path':a['path'],'sha256':p['sha256']}


def gate(m,plans,phase,restore_bytes=0):
    w=Path(m['workspace']);control=path(m,m['control_root']);ex=[str(w/p) for p in m['excluded_paths']]
    logical=sum(p.get('logical_bytes',0) for p in plans.values());members=sum(p.get('members',0) for p in plans.values());meta=sum(p.get('metadata_bytes',0) for p in plans.values())
    archive_bound=2*(logical+2*meta+members*2048)+len(plans)*q.MIB
    metadata_bound=8*meta+16*q.MIB
    temporary=max((p.get('largest_member',0) for p in plans.values()),default=0) if phase in ('plan','pack','verify') else restore_bytes
    output=archive_bound+metadata_bound if phase in ('plan','pack') else 16*q.MIB
    if temporary>m['budget']['restore_bytes']:raise Refusal('Probe/authorized restore budget insufficient')
    settings=configure({'storage':{'roots':{'grouped':str(control)}},'samples':1,'max_concurrency':1},w,ex)
    me=q.process_identity(os.getpid());observation=ad_resources.collect(me,[me],control,settings,ex,w)
    cost={'memory_bytes':m['budget']['memory_bytes']+3*m['bounds']['max_metadata_bytes'],'disk_bytes':output+temporary+m['budget']['reserve_bytes'],
          'observation_overhead_bytes':32*q.MIB,'estimated_seconds':m['budget'].get('estimated_seconds',60),
          'basis':'Sequential1 codec;192MiB encoder/64MiB decoder estimates; aggregate pessimistic archive+streamed index/journal, largest active probe/selected restore, retained source coexistence and one reserve; no assumed ratio',
          'storage':{'root_id':'grouped','temporary_bytes':temporary,'output_bytes':output,'reserve_bytes':m['budget']['reserve_bytes'],'owned_growth_budget_bytes':m['budget']['owned_growth_budget_bytes']}}
    dispatch=ad_resources.dispatch(settings,observation,[],cost)
    if phase!='plan' and not dispatch['allowed']:raise Refusal('Resource defer: '+';'.join(dispatch['reasons']))
    return {'observation':observation,'dispatch':dispatch,'archive_bound':archive_bound,'decoded_bound':logical+2*meta+members*2048,'aggregate_units':len(plans),'actual_active_codecs':1,'temporary_bound':temporary,'metadata_bound':metadata_bound}


def plan(m):
    normalize(m);authority(m);plans={};holds={}
    for u in m['units']:
        try:plans[u['id']]=summary(m,u)
        except (Refusal,OSError) as exc:holds[u['id']]=str(exc)
    admission=gate(m,plans,'plan');identity=digest(encoded({'manifest':m,'plans':plans,'holds':holds,'source_pins':pins()}))
    return {'manifest':m,'plans':plans,'holds':holds,'source_pins':pins(),'input_sha256':identity},admission


# Record bounded group operation intent and completion separately from the index.
class Journal:
    def __init__(self,directory):
        self.path=directory/'journal.jsonl';self.seq=0;self.previous=None;self.entries=[];self.bytes=0
        if self.path.exists():
            with q.file_fd(self.path) as (fd,s,_):
                if s['size']>16*q.MIB:raise Refusal('Unit journal bound')
                self.bytes=s['size'];COUNTERS['journal_bytes_read']+=s['size']
                with os.fdopen(os.dup(fd),'rb') as f:
                    for line in f:
                        r=json.loads(line)
                        if r['seq']!=self.seq+1 or r['previous']!=self.previous:raise Refusal('Journal chain changed')
                        self.seq+=1;self.previous=digest(encoded(r));self.entries.append(r)
    def add(self,event,**fields):
        r={'seq':self.seq+1,'previous':self.previous,'event':event,'at_utc':now(),**fields};raw=encoded(r).replace(b'\n',b'')+b'\n'
        if len(raw)>q.MAX_JSON or self.seq>=4096 or self.bytes+len(raw)>16*q.MIB:raise Refusal('Compact root/unit journal bound')
        fd=os.open(self.path,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            if os.write(fd,raw)!=len(raw):raise Refusal('Partial journal write')
            os.fsync(fd)
        finally:os.close(fd)
        self.seq+=1;self.previous=digest(encoded(r));self.bytes+=len(raw);self.entries.append(r);q.sync_dir(self.path.parent)


class IndexWriter:
    def __init__(self,directory):self.d=directory;self.buffer=[];self.bytes=0;self.chunks=[];self.count=0;self.shards={};self.sha_writers={}
    def add(self,r):
        raw=encoded(r)
        if self.buffer and (len(self.buffer)>=CHUNK_RECORDS or self.bytes+len(raw)>CHUNK_BYTES):self.flush()
        name='members-%04d.jsonl'%len(self.chunks)
        if r['kind']=='file':
            prefix=r['sha256'][0]
            if prefix not in self.sha_writers:
                p=self.d/('hash-'+prefix+'.jsonl');self.sha_writers[prefix]=p.open('xb');os.chmod(p,0o600)
            row={'sha256':r['sha256'],'id':r['id'],'source':r['source'],'unit_id':r['unit_id'],'chunk':name}
            self.sha_writers[prefix].write(json.dumps(row,sort_keys=True,separators=(',',':')).encode()+b'\n')
        self.buffer.append(r);self.bytes+=len(raw);self.count+=1
    def flush(self):
        if not self.buffer:return
        name='members-%04d.jsonl'%len(self.chunks);p=self.d/name
        raw=b''.join(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n' for r in self.buffer)
        fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        self.chunks.append({'path':name,'sha256':digest(raw),'bytes':len(raw),'records':len(self.buffer)});self.buffer=[];self.bytes=0
    def finish(self):
        self.flush()
        for prefix,f in self.sha_writers.items():
            f.flush();os.fsync(f.fileno());f.close();p=self.d/('hash-'+prefix+'.jsonl');proof=q.raw_hash(p,limit=128*q.MIB)
            self.shards[prefix]={'path':p.name,'sha256':proof['sha256'],'bytes':proof['bytes']}
        q.sync_dir(self.d)
        return {'chunks':self.chunks,'hash_shards':self.shards,'records':self.count,'metadata_chunk_bounds':{'bytes':CHUNK_BYTES,'records':CHUNK_RECORDS}}


def lines(path,proof,limit):
    with q.file_fd(path) as (fd,s,_):
        if s['size']!=proof['bytes'] or s['size']>limit:raise Refusal('Metadata chunk size/bound changed')
        h=hashlib.sha256()
        with os.fdopen(os.dup(fd),'rb') as f:
            for raw in f:
                if len(raw)>RECORD_BYTES:raise Refusal('Metadata record bound')
                h.update(raw);r=json.loads(raw)
                q.rel(r.get('source','bad'),'member source')
                yield r
        if h.hexdigest()!=proof['sha256']:raise Refusal('Metadata chunk hash changed')


def records(directory,index):
    count=0
    for number,p in enumerate(index['chunks']):
        if p.get('path')!='members-%04d.jsonl'%number:raise Refusal('Unsafe/noncanonical metadata chunk path')
        q.full_hash(p['sha256'])
        if type(p.get('records'))is not int or not 1<=p['records']<=CHUNK_RECORDS:raise Refusal('Invalid metadata chunk record count')
        for r in lines(directory/p['path'],p,CHUNK_BYTES):
            count+=1
            if count>index['records']:raise Refusal('Unexpected metadata record')
            yield r
    if count!=index['records']:raise Refusal('Incomplete metadata member set')


def tar_meta(r):return {'core':core(r['metadata']),'attributes':r['attributes']}
# Check declared group members and retain content and metadata verification at the archive boundary.
def archive_proof(directory,receipt,*,archive_path=None):
    COUNTERS['archive_integrity_passes']+=1
    p=q.raw_hash(archive_path if archive_path is not None else directory/'payload.tar.xz',limit=receipt['archive_bound'])
    if p['sha256']!=receipt['archive_sha256'] or p['bytes']!=receipt['archive_bytes']:raise Refusal('Grouped archive hash changed')
    return p


def apply_metadata(fd,r):
    q.restore_metadata(fd,r['metadata'])
    expected=r['attributes']['xattrs']
    for name in os.listxattr(fd):
        if name not in expected:os.removexattr(fd,name)
    for name,value in expected.items():os.setxattr(fd,name,base64.b64decode(value,validate=True))
    os.fchmod(fd,stat.S_IMODE(r['metadata']['mode']));os.utime(fd,ns=(r['metadata']['atime_ns'],r['metadata']['mtime_ns']));os.fsync(fd)
    if core(q.snapshot(os.fstat(fd)))!=core(r['metadata']) or attributes(fd,os.fstat(fd),{'bounds':{'max_xattr_bytes':16384}})['xattrs']!=expected:raise Refusal('Core/xattr restoration mismatch')


def decode(directory,receipt,index,materialize=None,maintenance=False,*,archive_path=None):
    """Validate every header/byte; only materialize explicitly selected members.
    Unapproved co-members are mechanically streamed and never exposed.
    """
    if archive_path is None:archive_proof(directory,receipt)
    else:archive_proof(directory,receipt,archive_path=archive_path)
    proof=hashlib.sha256();count=0;decoded=0;probe_peak=0
    work=directory/'probe' if maintenance else materialize['staging']
    if maintenance:q.private_dir(work)
    checks=directory/'verification.jsonl' if maintenance else work/'restoration.jsonl'
    out=open(checks,'xb');os.chmod(checks,0o600)
    try:
        with q.file_fd(archive_path if archive_path is not None else directory/'payload.tar.xz') as (fd,_,_):
            stream=q.XZReader(fd,receipt['decoded_bound']);pax={}
            for r in records(directory,index):
                header=stream.exact(512);t=tarfile.TarInfo.frombuf(header,'utf8','strict')
                if t.type==tarfile.XHDTYPE:
                    if not 0<t.size<=RECORD_BYTES:raise Refusal('Grouped PAX bound')
                    pax=q.pax_fields(stream.exact(t.size));stream.exact((-t.size)%512)
                    t=tarfile.TarInfo.frombuf(stream.exact(512),'utf8','strict')
                name=pax.get('path',t.name).rstrip('/');q.rel(name,'decoded member')
                if name!=r['member'] or (r['kind']=='file' and not t.isreg()) or (r['kind']=='directory' and not t.isdir()) or t.size!=r['bytes'] or pax.get('wb.metadata')!=json.dumps(tar_meta(r),sort_keys=True,separators=(',',':')) or pax.get('mtime')!=q.decimal_ns(r['metadata']['mtime_ns']):raise Refusal('Unexpected member/type/path/metadata')
                if (t.mode,int(pax.get('uid',t.uid)),int(pax.get('gid',t.gid)))!=(stat.S_IMODE(r['metadata']['mode']),r['metadata']['uid'],r['metadata']['gid']):raise Refusal('Tar core metadata changed')
                pax={};want=maintenance or r['id'] in materialize['selection'];target=work/('member-'+str(count));created=None
                if want:
                    if r['kind']=='directory':os.mkdir(target,0o700);created=os.open(target,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                    else:created=os.open(target,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                h=hashlib.sha256();left=t.size
                try:
                    while left:
                        b=stream.exact(min(q.BUFFER,left));h.update(b);decoded+=len(b);left-=len(b)
                        if created is not None:
                            COUNTERS['plain_bytes_materialized']+=len(b)
                            view=memoryview(b)
                            while view:view=view[os.write(created,view):]
                    stream.exact((-t.size)%512)
                    if r['kind']=='file' and h.hexdigest()!=r['sha256']:raise Refusal('Full decoded member SHA mismatch')
                    if created is not None:
                        apply_metadata(created,r)
                        if r['kind']=='file':
                            os.lseek(created,0,0);check=hashlib.sha256()
                            while True:
                                b=os.read(created,q.BUFFER)
                                if not b:break
                                check.update(b)
                            if check.hexdigest()!=r['sha256']:raise Refusal('Full plain-file reread mismatch')
                        line={'id':r['id'],'kind':r['kind'],'sha256':r.get('sha256'),'bytes':r['bytes'],'metadata_sha256':digest(encoded(tar_meta(r)))}
                        line['probe_path']=str(target);line['probe_identity']=q.snapshot(os.fstat(created))
                        out.write(json.dumps(line,sort_keys=True).encode()+b'\n');out.flush();os.fsync(out.fileno())
                        if not maintenance:materialize['prepared'][r['id']]={'record':r,'path':str(target)}
                        probe_peak=max(probe_peak,r['bytes'])
                finally:
                    if created is not None:os.close(created)
                if maintenance and want:
                    if stable(q.snapshot(os.stat(target,follow_symlinks=False)))!=stable(line['probe_identity']):raise Refusal('Fresh private verification probe was replaced; preserve it')
                    # Only our fresh privately verified probe, never source/unknown data.
                    if r['kind']=='file':os.unlink(target)
                    else:os.rmdir(target)
                proof.update(encoded({'id':r['id'],'sha256':r.get('sha256'),'metadata':tar_meta(r)}));count+=1
            if stream.exact(1024)!=b'\0'*1024:raise Refusal('Extra archive member / missing end markers')
            while True:
                tail=stream.read(q.BUFFER)
                if not tail:break
                if tail.strip(b'\0'):raise Refusal('Unexpected trailing tar bytes')
    finally:out.close()
    return {'members':count,'full_decoded_bytes':decoded,'full_materialized_bytes':decoded if maintenance else sum(v['record']['bytes'] for v in materialize['prepared'].values()),
            'probe_peak_bytes':probe_peak,'member_set_sha256':proof.hexdigest(),'verification_stream':q.raw_hash(checks,limit=128*q.MIB),
            'access_classification':'internal-archive-maintenance' if maintenance else 'separately-authorized-selected-member-restoration'}


def save_state(d,s):q.store(d/'state.json',s,False)
def load(group,*,additional_source_pins=()):
    group=route(group);q.directory_pin(group,[],group,True);c=q.read_json(group/'group.json',private=True);normalize(c['manifest'])
    if c['source_pins'] not in (pins(),PREVIOUS_SOURCE_PINS,FIRST_STAGE2_SOURCE_PINS,*additional_source_pins):raise Refusal('Grouped source edition changed')
    if group!=path(c['manifest'],c['manifest']['control_root'])/c['manifest']['group_id']:raise Refusal('Grouped path binding changed')
    if digest(encoded({k:v for k,v in c.items() if k!='input_sha256'}))!=c['input_sha256']:raise Refusal('Grouped immutable input changed')
    return c,q.read_json(group/'state.json',private=True)


# Create a pinned private archive for the selected group and verify its membership.
def pack(c,admission):
    m=c['manifest'];control=path(m,m['control_root']);d=control/m['group_id'];start=time.monotonic()
    if not admission['dispatch']['allowed']:return {'allowed':False,'state':'PLANNED','reasons':admission['dispatch']['reasons'],'input_sha256':c['input_sha256']}
    with locked(control,'group-manager.lock'):
        active=control/'active-group.json'
        if active.exists():
            previous=q.read_json(active)
            if previous['state'] not in ('ISOLATED','RESTORED'):raise Refusal('Current group must settle before another selected group')
        q.private_dir(d);q.store(d/'group.json',c);s={'input_sha256':c['input_sha256'],'state':'PACKING','units':{}}
        save_state(d,s);q.store(active,{'group_id':m['group_id'],'state':'ACTIVE'},False);j=Journal(d);q.store(d/'preflight.json',admission)
        for u in m['units']:
            if u['id'] in c['holds']:s['units'][u['id']]={'state':'HOLD','reason':c['holds'][u['id']]};continue
            ud=d/u['id'];q.private_dir(ud)
            try:
                gate(m,{u['id']:c['plans'][u['id']]},'pack');authority(m)
                if summary(m,u)!=c['plans'][u['id']]:raise Refusal('Source closure changed since plan')
                writer=IndexWriter(ud);fd=os.open(ud/'payload.tar.xz',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as raw:
                    with lzma.LZMAFile(raw,'w',preset=6|lzma.PRESET_EXTREME) as compressed:
                        with tarfile.open(fileobj=compressed,mode='w|',format=tarfile.PAX_FORMAT) as archive:
                            for r in tree(m,u):
                                t=tarfile.TarInfo(r['member']);t.mode=stat.S_IMODE(r['metadata']['mode']);t.uid=r['metadata']['uid'];t.gid=r['metadata']['gid'];t.mtime=r['metadata']['mtime_ns']//10**9
                                t.pax_headers={'mtime':q.decimal_ns(r['metadata']['mtime_ns']),'wb.metadata':json.dumps(tar_meta(r),sort_keys=True,separators=(',',':'))}
                                if r['kind']=='directory':t.type=tarfile.DIRTYPE;archive.addfile(t)
                                else:
                                    t.size=r['bytes']
                                    with q.file_fd(path(m,r['source'])) as (src,actual,_):
                                        if stable(actual)!=stable(r['metadata']):raise Refusal('Member changed before pack')
                                        reader=q.HashReader(src);archive.addfile(t,reader)
                                        if reader.n!=r['bytes']:raise Refusal('Incomplete packed member')
                                        r['sha256']=reader.h.hexdigest()
                                writer.add(r)
                    raw.flush();os.fsync(raw.fileno())
                index=writer.finish();a=q.raw_hash(ud/'payload.tar.xz',limit=admission['archive_bound'])
                if summary(m,u)!=c['plans'][u['id']]:raise Refusal('Source closure changed during pack')
                receipt={'archive_sha256':a['sha256'],'archive_bytes':a['bytes'],'archive_bound':admission['archive_bound'],'decoded_bound':admission['decoded_bound']}
                gate(m,{u['id']:c['plans'][u['id']]},'verify');proof=decode(ud,receipt,index,maintenance=True)
                unit={'receipt':receipt,'index':index,'proof':proof,'plan':c['plans'][u['id']],'source_edition':m['source_edition'],'provenance':u['provenance']}
                q.store(ud/'unit.json',unit);s['units'][u['id']]={'state':'VERIFIED','unit_sha256':digest(encoded(unit)),'roots':{}};j.add('unit-verified',unit=u['id'],unit_sha256=digest(encoded(unit)),counts=unit['plan'])
            except Exception as exc:s['units'][u['id']]={'state':'HOLD','reason':type(exc).__name__+': '+str(exc)};j.add('unit-error',unit=u['id'],reason=str(exc))
            save_state(d,s)
        s['state']='VERIFIED' if all(v['state']=='VERIFIED' for v in s['units'].values()) else 'HOLD';s['metrics']=metrics(start);save_state(d,s)
        return {'allowed':s['state']=='VERIFIED','state':s['state'],'group':str(d),'units':s['units'],'metrics':s['metrics'],'input_sha256':c['input_sha256']}


def unit_record(group,c,s,u):
    d=group/u['id'];unit=q.read_json(d/'unit.json',private=True)
    if digest(encoded(unit))!=s['units'][u['id']].get('unit_sha256'):raise Refusal('Unit proof/index changed')
    return d,unit


def validate_tree(m,u,unit,directory,overrides=None,partial=False):
    expected={r['source']:r for r in records(directory,unit['index'])};actual=[];found=set()
    for root in u['roots']:
        if overrides and root in overrides and not overrides[root].exists():
            if partial:continue
            raise Refusal('Detached root missing before retirement')
        one={**u,'roots':[root]}
        for r in tree(m,one,overrides,True,partial):
            e=expected.get(r['source'])
            if not e:raise Refusal('Unexpected private/source member; preserve it: '+r['source'])
            a=stable(r['metadata']);b=stable(e['metadata'])
            # Atomic root rename changes ctime. Retirement changes parent-directory
            # timestamps/linkcounts/sizes; file content/identity guards remain strict.
            if r['source']==root and overrides:a.pop('ctime_ns',None);b.pop('ctime_ns',None)
            if partial and r['kind']=='directory':
                for k in ('mtime_ns','ctime_ns','nlink','size'):a.pop(k,None);b.pop(k,None)
            if r['kind']!=e['kind'] or a!=b or r['attributes']!=e['attributes'] or r.get('sha256')!=e.get('sha256'):raise Refusal('Changed member identity/bytes/metadata: '+r['source'])
            found.add(r['source']);actual.append(r)
    if not partial and found!=set(expected):raise Refusal('Incomplete root/member set')
    return actual


def remove_private(m,u,root,slot,rows):
    """No recursive delete: only exact proved entries in private transaction roots."""
    selected=[r for r in rows if r['source']==root or r['source'].startswith(root+'/')]
    for r in sorted(selected,key=lambda x:len(Path(x['source']).parts),reverse=True):
        relative=r['source'][len(root):].lstrip('/');p=slot/relative if relative else slot
        _,parent=open_directory(p.parent,[],m['workspace'])
        try:
            current=q.snapshot(os.stat(p.name,dir_fd=parent,follow_symlinks=False));expected=r['metadata']
            if r['kind']=='file':
                if stable(current)!=stable(expected):raise Refusal('Private file changed before retirement')
                os.unlink(p.name,dir_fd=parent)
            else:
                if any(current[k]!=expected[k] for k in ('dev','ino','mode','uid','gid')):raise Refusal('Private directory replaced before retirement')
                os.rmdir(p.name,dir_fd=parent) # Unexpected child -> ENOTEMPTY, preserved/HOLD.
            os.fsync(parent)
        finally:os.close(parent)


# Admit raw retirement only for the verified groups covered by the current authority.
def isolate(group,c,s):
    m=c['manifest'];control=path(m,m['control_root']);j=Journal(group);start=time.monotonic()
    gate(m,c['plans'],'isolate');authority(m)
    for u in m['units']:
        us=s['units'][u['id']]
        if us['state']=='ISOLATED':continue
        if 'unit_sha256' not in us:continue
        d,unit=unit_record(group,c,s,u)
        try:
            archive_proof(d,unit['receipt']);overrides={}
            for r,step in us.get('roots',{}).items():
                p=path(m,step['slot'])
                if not below(p,group/u['id']/'private') or p.name!='tree':raise Refusal('Private transaction mapping changed')
                if p.exists() or us.get('retirement_started'):overrides[r]=p
            partial=us.get('retirement_started',False)
            validate_tree(m,u,unit,d,overrides or None,partial)
            if not partial:
                private=d/'private'
                if not private.exists():q.private_dir(private)
                for n,root in enumerate(u['roots']):
                    if root in overrides:continue
                    slot=private/('root-'+str(n))
                    if not slot.exists():q.private_dir(slot)
                    target=slot/'tree'
                    if target.exists():raise Refusal('Unjournaled detachment collision')
                    us.setdefault('roots',{})[root]={'slot':str(target.relative_to(Path(m['workspace']))),'phase':'INTENT'};us['state']='DETACHING';save_state(group,s)
                    j.add('root-intent',unit=u['id'],root=root,slot=us['roots'][root]['slot'])
                    _,srcfd=open_directory(path(m,root).parent,[],m['workspace']);_,dstfd=open_directory(slot,[],m['workspace'])
                    try:os.rename(Path(root).name,'tree',src_dir_fd=srcfd,dst_dir_fd=dstfd);os.fsync(srcfd);os.fsync(dstfd)
                    finally:os.close(srcfd);os.close(dstfd)
                    overrides[root]=target;us['roots'][root]['phase']='DETACHED';save_state(group,s);j.add('root-detached',unit=u['id'],root=root)
                # All roots must match before ANY irreversible private retirement.
                rows=validate_tree(m,u,unit,d,overrides,False);archive_proof(d,unit['receipt']);authority(m)
                us['retirement_started']=True;us['state']='RETIRING';save_state(group,s);j.add('unit-retirement-intent',unit=u['id'])
            else:rows=validate_tree(m,u,unit,d,overrides,True)
            for root in u['roots']:
                slot=overrides[root]
                if slot.exists():remove_private(m,u,root,slot,rows)
                us['roots'][root]['phase']='RETIRED';save_state(group,s);j.add('root-retired',unit=u['id'],root=root)
            us['state']='ISOLATED';us['new_original_paths_present']=[r for r in u['roots'] if path(m,r).exists()];save_state(group,s);j.add('unit-isolated',unit=u['id'])
        except Exception as exc:
            us['state']='HOLD';us['reason']=type(exc).__name__+': '+str(exc);save_state(group,s);j.add('unit-hold',unit=u['id'],reason=str(exc))
    s['state']='ISOLATED' if all(v['state']=='ISOLATED' for v in s['units'].values()) else 'HOLD';s['metrics']=metrics(start);save_state(group,s)
    q.store(control/'active-group.json',{'group_id':m['group_id'],'state':s['state']},False)
    return {'allowed':s['state']=='ISOLATED','state':s['state'],'units':s['units'],'metrics':s['metrics']}


# Return group metadata without treating the lookup as authorization to materialize the original files.
def lookup(group,c,s,request):
    start=time.monotonic();sha=request.get('original_sha256');old=request.get('source');matches=[];rows=bytes_read=0;complete=True
    if sha is not None:q.full_hash(sha)
    elif old is None:raise Refusal('Exact full hash or workspace-relative source required')
    else:q.rel(old,'lookup source')
    for u in c['manifest']['units']:
        if 'unit_sha256' not in s['units'][u['id']]:complete=False;continue
        d,unit=unit_record(group,c,s,u);found=[]
        if sha is not None:
            shard=unit['index']['hash_shards'].get(sha[0])
            if shard:
                if shard.get('path')!='hash-'+sha[0]+'.jsonl':raise Refusal('Unsafe metadata hash shard path')
                q.full_hash(shard['sha256'])
                bytes_read+=shard['bytes']
                for r in lines(d/shard['path'],shard,128*q.MIB):
                    rows+=1
                    if r['sha256']==sha:found.append(r)
        else:
            for r in records(d,unit['index']):
                rows+=1
                if r['source']==old:found.append(r)
        if sha is not None and found:
            wanted={r['id'] for r in found};needed={r['chunk'] for r in found};matched=[]
            for number,chunk in enumerate(unit['index']['chunks']):
                if chunk.get('path')!='members-%04d.jsonl'%number:raise Refusal('Unsafe member metadata chunk path')
                if chunk['path'] not in needed:continue
                bytes_read+=chunk['bytes']
                for member in lines(d/chunk['path'],chunk,CHUNK_BYTES):
                    rows+=1
                    if member['id'] in wanted:matched.append(member)
            if len(matched)!=len(found):raise Refusal('Hash location/member mapping incomplete')
            found=matched
        for r in found:
            archive_path=d/'payload.tar.xz'
            try:
                ainfo=archive_path.lstat();availability='recorded-path-present' if stat.S_ISREG(ainfo.st_mode) else 'unexpected-type'
            except FileNotFoundError:availability='missing'
            matches.append({**r,'archive_availability':availability,'archive':str((d/'payload.tar.xz').relative_to(Path(c['manifest']['workspace']))),
                'archive_sha256':unit['receipt']['archive_sha256'],'recorded_state':s['units'][u['id']]['state'],'quarantine_stage':'FIRST_STAGE_QUARANTINE' if s['units'][u['id']]['state']=='ISOLATED' else 'PACKED_PENDING_ISOLATION' if s['units'][u['id']]['state']=='VERIFIED' else 'PARTIAL_OR_HOLD',
                'active_alternatives':u.get('active_alternatives',[]),'provenance':u['provenance'],'source_edition':c['manifest']['source_edition'],'recovery_route':u['recovery_route'],
                'payload_access_authorized':False,'archive_hash_status':'Recorded verified proof; lookup opens no payload'})
            if len(matches)>256:raise Refusal('Lookup match bound; narrow unit/source query')
    return {'allowed':not any(r['archive_availability']!='recorded-path-present' for r in matches),'state':s['state'],'metadata_only':True,'found':bool(matches),'complete':complete,'matches':matches,'lookup_work':{'records_read':rows,'metadata_bytes_read':bytes_read,'seconds':time.monotonic()-start},'next_action':'Use an authorized active alternative; obtain separate exact member/use/destination permission before release.'}


# Apply item-scoped access evidence before the restore path may publish any bytes.
def access(group,c,s,request,*,approval_scope=None,approval_path_check=None):
    selection=request.get('destinations');a=request.get('access_authority');m=c['manifest'];w=Path(m['workspace'])
    if not isinstance(selection,dict) or not selection or len(selection)>256 or not isinstance(a,dict):raise Refusal('Exact selected member/destination map and separate access proof required')
    p=path(m,a['path'])
    if any(below(p,path(m,r)) for u in m['units'] for r in u['roots']) or below(p,group):raise Refusal('Payload/control cannot be release authority')
    if approval_path_check is not None:approval_path_check(p)
    approval,proof=q.read_json(p,65536,with_proof=True)
    if proof['sha256']!=a.get('sha256') or a==m['archive_only_authority']:raise Refusal('Distinct unchanged release approval required')
    expected={'schema':'wb.storage-grouped.access-authority.v2','purpose':'explicit-member-release','group_id':m['group_id'],'manifest_sha256':digest(encoded(m)),
              'input_sha256':c['input_sha256'],'operations':['restore'],'destinations':selection}
    if approval_scope is not None:expected.update(approval_scope)
    elif 'quarantine_stage' in approval or 'stage2_placement_ids' in approval:raise Refusal('Use the Stage 2 restore route for Stage 2 permission')
    if any(approval.get(k)!=v for k,v in expected.items()):raise Refusal('Wrong/stale member/use/destination scope')
    found={};units={};destinations=set();existing={}
    requested_units={ident.split(':',1)[0] for ident in selection}
    for u in m['units']:
        if u['id'] not in requested_units or 'unit_sha256' not in s['units'][u['id']]:continue
        d,unit=unit_record(group,c,s,u)
        for r in records(d,unit['index']):
            if r['id'] in selection:found[r['id']]=r;units[u['id']]=(d,unit)
    if set(found)!=set(selection):raise Refusal('Unknown or cross-scope member')
    for ident,destination in selection.items():
        if found[ident]['kind']!='file':raise Refusal('Initial operational release supports exact files only, not whole-directory release')
        dest=path(m,destination)
        if dest in destinations or any(below(dest,path(m,p)) or below(path(m,p),dest) for p in m['protected_paths']):raise Refusal('Protected/duplicate destination')
        destinations.add(dest)
        if any(below(dest,path(m,r)) for u in m['units'] for r in u['roots']):raise Refusal('Initial grouped restore requires a separate owned destination, not live source-tree publication')
        _,fd=open_directory(dest.parent,[],w)
        try:
            try:os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
            except FileNotFoundError:pass
            else:existing[ident]=q.snapshot(os.stat(dest.name,dir_fd=fd,follow_symlinks=False))
        finally:os.close(fd)
    expected_archives={uid:unit['receipt']['archive_sha256'] for uid,(d,unit) in units.items()}
    if approval.get('archive_sha256_by_unit')!=expected_archives:raise Refusal('Wrong selected archive/unit identities')
    source=approval.get('approval_source',{})
    if source==m['archive_only_authority']:raise Refusal('Archival permission is not member/use permission')
    sp=path(m,source['path'])
    if below(sp,group) or any(below(sp,path(m,r)) for u in m['units'] for r in u['roots']):raise Refusal('Payload cannot be approval provenance')
    if approval_path_check is not None:approval_path_check(sp)
    if q.raw_hash(sp,limit=65536)['sha256']!=source.get('sha256'):raise Refusal('Actual scoped approval provenance changed')
    recovery={};journal=Journal(group)
    for ident,actual in existing.items():
        intents=[r for r in journal.entries if r.get('event')=='member-publication-intent' and r.get('member_id')==ident and r.get('destination')==selection[ident]]
        if not intents:raise Refusal('No-overwrite destination collision before payload open')
        intent=intents[-1];proof=intent.get('expected',{})
        if not proof or not q.same(actual,proof['metadata'],links=(1,2)):raise Refusal('New/current destination collision; never overwrite')
        stage=path(m,intent['staging'])
        if not below(stage,group) or not stage.parent.name.startswith('release-'):raise Refusal('Recovery staging outside exact private operation')
        recovery[ident]={'path':str(stage),'expected':proof}
    return found,units,{'record':a,'approval_source':source,'destinations':selection,'archive_sha256_by_unit':expected_archives,'recovery':recovery}


def restore(group,c,s,request,*,archive_locations=None,approval_scope=None,approval_path_check=None):
    found,units,permission=access(group,c,s,request,approval_scope=approval_scope,approval_path_check=approval_path_check) # BEFORE any archive payload open.
    m=c['manifest'];start=time.monotonic();total=sum(r['bytes'] for r in found.values());gate(m,{uid:unit['plan'] for uid,(d,unit) in units.items()},'restore',total)
    j=Journal(group);j.add('member-release-authorized',permission=permission)
    prepared={};recovered=[]
    for ident,step in permission['recovery'].items():
        destination=path(m,request['destinations'][ident]);staged=Path(step['path']);expected=step['expected']
        p=q.raw_hash(destination,limit=expected['bytes'],links=(1,2))
        if p['sha256']!=expected['sha256']:raise Refusal('Changed recovered publication')
        if staged.exists():
            other=q.raw_hash(staged,limit=expected['bytes'],links=(2,))
            if not q.equal_proof(other,p):raise Refusal('Recovery staging differs; preserve both')
            _,fd=open_directory(staged.parent,[],m['workspace'])
            try:
                if stable(q.snapshot(os.stat(staged.name,dir_fd=fd,follow_symlinks=False)))!=stable(other['metadata']):raise Refusal('Recovery staging changed')
                os.unlink(staged.name,dir_fd=fd);os.fsync(fd)
            finally:os.close(fd)
        elif p['metadata']['nlink']!=1:raise Refusal('Missing expected publication link')
        j.add('member-publication-complete',member_id=ident,recovered=True);recovered.append(ident)
    for uid,(d,unit) in units.items():
        staging=group/('release-'+uid+'-'+str(j.seq));q.private_dir(staging)
        wanted={ident for ident in found if ident not in recovered and found[ident]['unit_id']==uid}
        if not wanted:continue
        materialization={'selection':wanted,'staging':staging,'prepared':{}}
        if archive_locations is None:decode(d,unit['receipt'],unit['index'],materialization,False)
        else:decode(d,unit['receipt'],unit['index'],materialization,False,archive_path=archive_locations[uid])
        prepared.update(materialization['prepared'])
    published=list(recovered)
    for ident,v in prepared.items():
        r=v['record'];staged=Path(v['path']);dest=path(m,request['destinations'][ident])
        j.add('member-publication-intent',member_id=ident,destination=request['destinations'][ident],staging=str(staged.relative_to(Path(m['workspace']))),expected=q.raw_hash(staged,limit=r['bytes']))
        if r['kind']=='directory':
            # Atomic same-FS rename has an overwrite risk for an existing empty dir;
            # initial operational release supports explicit regular files only.
            raise Refusal('Directory publication is unsupported; request exact files into an existing owned parent')
        _,parent=open_directory(dest.parent,[],m['workspace']);_,stagefd=open_directory(staged.parent,[],m['workspace'])
        try:
            os.link(staged.name,dest.name,src_dir_fd=stagefd,dst_dir_fd=parent,follow_symlinks=False);os.fsync(parent)
            a=q.raw_hash(dest,limit=r['bytes'],links=(2,));b=q.raw_hash(staged,limit=r['bytes'],links=(2,))
            if not q.equal_proof(a,b) or a['sha256']!=r['sha256']:raise Refusal('Published member proof failed')
            j.add('member-published',member_id=ident,destination=request['destinations'][ident],proof=a)
            if stable(q.snapshot(os.stat(staged.name,dir_fd=stagefd,follow_symlinks=False)))!=stable(b['metadata']):raise Refusal('Staging replacement before retirement')
            os.unlink(staged.name,dir_fd=stagefd);os.fsync(stagefd)
        finally:os.close(parent);os.close(stagefd)
        published.append(ident);j.add('member-publication-complete',member_id=ident)
    return {'allowed':True,'state':s['state'],'published_members':published,'metrics':metrics(start),'co_members_materialized':False,'access_classification':'separately-authorized-member/destination-use'}


def run(command,request,execute=False):
    for key in COUNTERS:COUNTERS[key]=0
    if request.get('schema')!=REQUEST:raise Refusal('Versioned grouped request required')
    if command in ('plan','pack'):
        c,admission=plan(q.read_json(route(request['manifest'])))
        if command=='plan' or not execute:return {'allowed':command=='plan' and not c['holds'] and admission['dispatch']['allowed'],'state':'PLANNED','input_sha256':c['input_sha256'],'units':c['plans'],'holds':c['holds'],'preflight':admission,'requires_execute':command!='plan'}
        if request.get('expected_input_sha256')!=c['input_sha256']:raise Refusal('Exact unchanged grouped plan required')
        return pack(c,admission)
    group=route(request['group']);c,s=load(group)
    if command=='lookup':return lookup(group,c,s,request)
    if not execute:return {'allowed':False,'state':s['state'],'reasons':['Explicit --execute required']}
    with locked(path(c['manifest'],c['manifest']['control_root']),'group-manager.lock'):
        c,s=load(group)
        if command=='isolate':return isolate(group,c,s)
        if command=='restore':return restore(group,c,s,request)
        raise Refusal('Unsupported grouped operation')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',nargs='?',default='plan',choices=['plan','pack','isolate','lookup','restore']);p.add_argument('--request',type=Path,required=True);p.add_argument('--execute',action='store_true');a=p.parse_args(argv)
    try:
        request=q.read_json(route(a.request))
        for key in ('manifest','group'):
            if key in request:request[key]=str(route(a.request.absolute().parent/request[key]))
        result=run(a.command,request,a.execute);result.update(command=a.command,limitations=LIMITS,permanent_disposal_authorized=False)
        print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2));return 0 if result['allowed'] else 2
    except Exception as exc:
        print(json.dumps({'command':a.command,'allowed':False,'state':'HOLD','reason':type(exc).__name__+': '+str(exc),'limitations':LIMITS,'permanent_disposal_authorized':False}));return 2
if __name__=='__main__':sys.exit(main())
