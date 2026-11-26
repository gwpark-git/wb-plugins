"""Read-only Linux cgroup-v2 headroom; no host adapter or caller-supplied cap.

Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import errno,os,re,time
from pathlib import Path,PurePosixPath
from ad_common import Refusal,checked,digest,encoded,now,process_identity,read

def _source(path,exclusions,limit=4096):
    path=checked(path,exclusions)
    result={'path':str(path),'observed_at_utc':now(),'unit':'bytes'}
    try:
        raw=read(path,limit)
        result.update(text=raw.decode(),sha256=digest(raw),bytes_read=len(raw))
    except OSError as exc:
        result.update(errno=exc.errno,unavailable_reason=type(exc).__name__)
    return result

def _absolute(value):
    # Reject traversal before normalization, including mountinfo escape sequences.
    if not value.startswith('/') or '\\' in value or '//' in value or any(p in ('.','..') for p in value.split('/')[1:]):
        raise Refusal('Unsupported or non-normalized hierarchy path')
    result=PurePosixPath(value)
    if str(result)!=value:raise Refusal('Non-normalized hierarchy path')
    return result

# Read the configured memory source and retain whether the relevant bound is known. Unavailable telemetry is reported explicitly.
def effective_memory(identity,permitted,exclusions=()):
    start=time.monotonic()
    proof={'schema':'wb.active-development.effective-memory.v1','target':identity,
           'start_utc':now(),'scope':'effective-execution-limit','unit':'bytes',
           'sources':[],'ancestors':[],'complete':False,'value':None,
           'method':'Minimum of all finite ancestor max-current and same-kernel MemAvailable after genuine-root proof',
           'limitations':'Bounded non-atomic point estimate, not reservation; concurrent usage may change. No host/browser/platform inference.'}
    consumed=0
    def source(path,limit=4096,retain=True):
        nonlocal consumed
        if time.monotonic()-start>1:raise Refusal('Hierarchy observation time bound')
        row=_source(path,exclusions,limit);consumed+=row.get('bytes_read',0)
        if consumed>131072:raise Refusal('Hierarchy observation byte bound')
        if retain:proof['sources'].append(row)
        return row
    def text(row):
        if 'text' not in row:raise Refusal('Unreadable hierarchy source: '+row['path'])
        return row['text'].strip()
    def integer(value):
        if not re.fullmatch(r'[0-9]{1,19}',value):raise Refusal('Malformed finite memory number')
        return int(value)
    try:
        if not isinstance(identity,dict) or identity not in permitted or process_identity(identity.get('pid'))!=identity:raise Refusal('Stale or untrusted owned target')
        proc=Path('/proc')/str(identity['pid'])
        membership=source(proc/'cgroup');member_text=text(membership)
        entries=[line[3:] for line in member_text.splitlines() if line.startswith('0::')]
        if len(entries)!=1:raise Refusal('Ambiguous unified membership')
        member=_absolute(entries[0])
        mount=source(proc/'mountinfo',65536,False)
        rows=[line for line in text(mount).splitlines() if ' - cgroup2 ' in line]
        # Store only cgroup2 rows; the hash/size identifies the complete bounded source.
        proof['sources'].append({**mount,'text':'\n'.join(rows)})
        if identity['pid']!=os.getpid():
            local=source(Path('/proc')/str(os.getpid())/'mountinfo',65536,False)
            proof['sources'].append({k:v for k,v in local.items() if k!='text'})
            if local.get('sha256')!=mount.get('sha256'):raise Refusal('Target mount view differs from collector; namespace mapping unsupported')
        if len(rows)!=1:raise Refusal('Ambiguous or unavailable cgroup2 mount')
        fields=rows[0].split();separator=fields.index('-')
        if separator<6 or len(fields)<separator+4:raise Refusal('Malformed cgroup2 mount')
        mount_root=_absolute(fields[3]);mountpoint=_absolute(fields[4])
        proof['mount_root']=str(mount_root);proof['mountpoint']=str(mountpoint);proof['membership']=str(member)
        if str(mount_root)!='/':raise Refusal('Hidden hierarchy root; effective constraints unknown')
        root=Path(str(mountpoint));leaf=root/str(member).lstrip('/')
        if len(member.parts)>32:raise Refusal('Ancestor count bound')
        chain=[];node=leaf
        while True:
            checked(node,exclusions,root)
            chain.append(node)
            if node==root:break
            if len(chain)>=32:raise Refusal('Ancestor count bound')
            node=node.parent
        names=['cgroup.controllers','cgroup.subtree_control','cgroup.type','memory.max','memory.current']
        for node in chain:
            proof['ancestors'].append({'path':str(node),'files':{key:source(node/key) for key in names}})
        finite=[]
        for index,node in enumerate(proof['ancestors']):
            files=node['files'];controllers=text(files['cgroup.controllers']).split()
            text(files['cgroup.subtree_control'])
            if index==len(chain)-1:
                if ('memory' not in controllers or any(files[key].get('errno')!=errno.ENOENT for key in ['cgroup.type','memory.max','memory.current'])):
                    raise Refusal('Genuine hierarchy-root ABI not established')
                node['classification']='genuine-root-ABI'
            elif 'text' in files['memory.max'] and 'text' in files['memory.current']:
                if text(files['cgroup.type'])!='domain':raise Refusal('Unsupported cgroup type')
                maximum=text(files['memory.max']);current=integer(text(files['memory.current']))
                node['classification']='uncapped' if maximum=='max' else 'finite'
                if maximum!='max':finite.append(max(0,integer(maximum)-current))
            else:
                parent=proof['ancestors'][index+1]['files']
                if (any(files[key].get('errno')!=errno.ENOENT for key in ['memory.max','memory.current']) or
                    'memory' in controllers or 'memory' in text(parent['cgroup.subtree_control']).split() or text(files['cgroup.type'])!='domain'):
                    raise Refusal('Unreadable or unexplained memory constraint')
                node['classification']='controller-disabled-inherited'
        mem=source('/proc/meminfo',16384,False)
        values=[line.split(':',1)[1].split() for line in text(mem).splitlines() if line.startswith('MemAvailable:')]
        proof['sources'].append({**mem,'text':'\n'.join(line for line in text(mem).splitlines() if line.startswith('MemAvailable:'))})
        if len(values)!=1 or len(values[0])!=2 or values[0][1]!='kB':raise Refusal('Invalid same-kernel MemAvailable')
        physical=integer(values[0][0])*1024
        # Membership/mount and process identity are rechecked after observation.
        for original,name,limit in [(membership,'cgroup',4096),(mount,'mountinfo',65536)]:
            repeat=source(proc/name,limit,False)
            proof['sources'].append({k:v for k,v in repeat.items() if k!='text'})
            if repeat.get('sha256')!=original.get('sha256'):raise Refusal('Target membership or mount changed during observation')
        if process_identity(identity['pid'])!=identity:raise Refusal('Target lifetime or command changed during observation')
        proof.update(complete=True,value=min([physical]+finite),finite_headroom_bytes=finite,kernel_available_bytes=physical,unavailable_reason=None)
    except (OSError,UnicodeError,ValueError,KeyError,IndexError,TypeError) as exc:
        proof.update(complete=False,value=None,unavailable_reason=str(exc) or type(exc).__name__)
    proof.update(end_utc=now(),bytes_read=consumed,overhead_seconds=time.monotonic()-start)
    if len(encoded(proof))>110000:
        # Do not return a partial proof as supported.
        return {k:v for k,v in {**proof,'value':None,'complete':False,'unavailable_reason':'Hierarchy proof record bound'}.items() if k not in ('sources','ancestors')}
    return proof
