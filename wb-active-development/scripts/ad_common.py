"""Bounded local records and process identity; no model/runtime replacement.

Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import contextlib,datetime,fcntl,hashlib,json,os,re,signal,stat,subprocess,tempfile,time
from pathlib import Path

class Refusal(ValueError): pass
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def digest(raw): return hashlib.sha256(raw).hexdigest()
def encoded(value): return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def below(path,root): return path==root or root in path.parents
def lexical(path): return Path(os.path.abspath(os.path.normpath(os.fspath(path))))
def checked(path,exclusions=(),root=None):
    """Reject lexical exclusions before probes, and never follow a symlink route."""
    path=lexical(path)
    if any(part.casefold()=='external_references' for part in path.parts):
        raise Refusal('Reserved reference path')
    excluded=[lexical(p) for p in exclusions]
    if any(below(path,p) for p in excluded):raise Refusal('Excluded path')
    if root is not None and not below(path,lexical(root)):raise Refusal('Path outside declared root')
    for member in [*reversed(path.parents),path]:
        try:info=member.lstat()
        except FileNotFoundError:continue
        if stat.S_ISLNK(info.st_mode):raise Refusal('Symlink route refused')
    return path
# Open bounded bytes without following the final link. JSON projection writes and receipt writes use different replace policies.
def read(path,limit=1_000_000):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>limit:raise Refusal('Expected bounded regular single-link file')
        raw=os.read(fd,limit+1)
        if len(raw)>limit:raise Refusal('File exceeds bound')
        return raw
    finally:os.close(fd)
def load(path,limit=1_000_000):
    try:return json.loads(read(path,limit))
    except (UnicodeError,json.JSONDecodeError) as exc:raise Refusal('Unreadable JSON record') from exc
def write(path,value,exclusive=False):
    """Atomic current projection; immutable receipts use exclusive=True."""
    path=Path(path);raw=value.encode() if isinstance(value,str) else encoded(value)
    if exclusive:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
        return
    fd,tmp=tempfile.mkstemp(prefix='.pending-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
# Serialize only the selected local record. External helper calls have a separate bounded JSON response.
@contextlib.contextmanager
def locked(directory,name='record.lock',blocking=True):
    path=Path(directory)/name;fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|(0 if blocking else fcntl.LOCK_NB));yield
    finally:os.close(fd)
def helper(argv,cwd,timeout=15):
    result=subprocess.run(argv,cwd=cwd,capture_output=True,timeout=timeout)
    if result.returncode or len(result.stdout)>1_000_000:raise Refusal('Installed helper refused or exceeded its response bound')
    return json.loads(result.stdout)
def process_identity(pid):
    """Linux identity check avoids signalling a recycled or unrelated PID."""
    if type(pid)is not int or pid<2:return None
    try:
        root=Path('/proc')/str(pid);raw=(root/'stat').read_text();fields=raw[raw.rindex(')')+2:].split()
        if fields[0]=='Z':return None
        return {'pid':pid,'start_ticks':fields[19],'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'argv_sha256':digest((root/'cmdline').read_bytes())}
    except (OSError,ValueError,IndexError):return None
def alive(identity):
    current=process_identity(identity.get('pid')) if identity else None
    # exec() can change argv while preserving the same owned process lifetime.
    return bool(current and all(current[key]==identity.get(key) for key in ['pid','start_ticks','boot_id']))
def terminate_owned(identity,grace=2):
    """Signal only the recorded Linux process lifetime and its owned process group.

    Remember group members before TERM so an ignoring child can be reaped even
    when the group leader has already exited. Never infer ownership from PID alone.
    """
    if not alive(identity):return {'observed':False,'remaining':[]}
    pid=identity['pid']
    if os.getpgid(pid)!=pid:raise Refusal('Owned job is not its recorded process-group leader')
    members=[]
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():continue
        try:
            child=int(path.name)
            if os.getpgid(child)==pid:
                item=process_identity(child)
                if item:members.append(item)
        except ProcessLookupError:continue
    try:os.killpg(pid,signal.SIGTERM)
    except ProcessLookupError:pass
    end=time.monotonic()+grace
    while any(alive(p) for p in members) and time.monotonic()<end:time.sleep(.03)
    if any(alive(p) for p in members):
        try:os.killpg(pid,signal.SIGKILL)
        except ProcessLookupError:pass
    end=time.monotonic()+2
    while any(alive(p) for p in members) and time.monotonic()<end:time.sleep(.03)
    return {'observed':True,'remaining':[p for p in members if alive(p)]}
# Match complete relative path components and reject invalid candidate names before source inventory.
def covers(path,prefixes):
    return any(path==p or path.startswith(p.rstrip('/')+'/') for p in prefixes)
def relative(value):
    if not isinstance(value,str) or not value or len(value)>1000:raise Refusal('Bounded relative path required')
    path=Path(value)
    if path.is_absolute() or any(p in {'.','..'} for p in path.parts):raise Refusal('Relative path escaped scope')
    return path
SKIP={'.git','node_modules','__pycache__','.work','.venv','dist','build','.pytest_cache'}
def inventory(config):
    """Declared project only; data/excluded/symlink roots are never traversed."""
    exclusions=config['exclusions'];root=checked(config['project'],exclusions);out={}
    for directory,dirs,files in os.walk(root,followlinks=False):
        base=Path(directory);kept=[]
        for name in dirs:
            child=base/name
            if name.casefold()=='external_references' or name in SKIP or any(below(child,Path(p)) for p in exclusions):continue
            checked(child,exclusions,root);kept.append(name)
        dirs[:]=kept
        for name in files:
            if name.casefold()=='external_references' or name.endswith(('.pyc','.pyo')):continue
            path=base/name
            if any(below(path,Path(p)) for p in exclusions):continue
            checked(path,exclusions,root);raw=read(path,config.get('source_file_bytes',2_000_000))
            out[path.relative_to(root).as_posix()]=digest(raw)
            if len(out)>config.get('source_file_limit',2000):raise Refusal('Declared source inventory exceeds its configured bound')
    return out
# Compare before and after hashes by relative pathname. A changed source identity is evidence for review.
def changed(before,after):return sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
def safe_name(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,99}',value):raise Refusal('Invalid stable record name')
    return value

def _validate_progress_policy(config,expected_package):
    """Explicit original-package validation also serves audited source migration."""
    policy=config.get('execution_policy')
    if policy is None or policy=={}:return False
    if not isinstance(policy,dict):raise Refusal('Invalid explicitly scoped execution policy')
    if policy.get('mode')=='fixed':return False
    expected={'mode':'progress','estimates':'advisory','elapsed_termination':False,'no_output_is_stall':False}
    if not isinstance(policy,dict) or set(policy)!=set(expected)|{'authority_receipt','run_id'} or any(policy.get(k)!=v or type(policy.get(k)) is not type(v) for k,v in expected.items()):raise Refusal('Invalid explicitly scoped execution policy')
    receipt=load(checked(policy['authority_receipt'],config['exclusions'],config['workspace']),4_000_000)
    if receipt.get('new_config')!=config or receipt.get('run_id')!=policy['run_id'] or receipt.get('policy')!=expected:raise Refusal('Progress policy lacks the exact reviewed configuration receipt')
    if receipt.get('schema')=='wb.active-development.progress-start.v1':
        directory=checked(receipt['run_dir'],config['exclusions'],config['workspace'])
        if Path(policy['authority_receipt'])!=directory/'progress-authority.json' or receipt.get('config_sha256')!=digest(encoded(config)):
            raise Refusal('Fresh progress config/run receipt mismatch')
        authority=config.get('progress_authority')
        if not isinstance(authority,dict) or receipt.get('authority')!=authority:raise Refusal('Fresh current authority differs')
        authority_path=checked(authority['path'],config['exclusions'],config['workspace'])
        if digest(read(authority_path,262144))!=authority.get('sha256'):raise Refusal('Fresh current authority source changed')
        source=checked(receipt['initial_sources_path'],config['exclusions'],directory/'scratch')
        if source!=directory/'scratch/initial-sources.json' or digest(read(source,4_000_000))!=receipt.get('initial_sources_sha256'):
            raise Refusal('Fresh initial source snapshot changed')
        if load(source,4_000_000)!=receipt.get('initial_sources'):raise Refusal('Fresh source receipt identity changed')
    elif receipt.get('schema')=='wb.active-development.progress-policy.v1':
        backup=checked(receipt['original_config_backup'],config['exclusions'],config['workspace'])
        if digest(read(backup,4_000_000))!=receipt.get('original_config_sha256'):raise Refusal('Original fixed policy/config backup changed')
    else:raise Refusal('Unsupported progress policy receipt')
    package=checked(config['runtime_package'],config['exclusions'])
    if package!=Path(expected_package).resolve():raise Refusal('Progress policy requires the reviewed SOURCE controller')
    for name,pinned in config['runtime_pins'].items():
        if digest(read(checked(package/relative(name),config['exclusions'],package)))!=pinned:raise Refusal('Reviewed progress controller source changed')
    return True

# Resolve the declared timing policy against the actual source package before emitting any execution directive.
def progress_mode(config):
    return _validate_progress_policy(config,Path(__file__).resolve().parents[1])

def execution_directive(config):
    return ('CURRENT SELECTED EXECUTION POLICY — genuine scoped authority receipt '+config['execution_policy']['authority_receipt']+'\n'
        'This directive supersedes only TIMING portions of historical objectives, assignments, snapshots and quoted context: duration estimates, cleanup reserves, remaining-time minima and elapsed run/native/check values are planning advisory. Do not reject a start or terminate authorized progressing work solely for these values, including an explicit old timeout. Missing output alone does not prove a stall; record uncertainty and investigate actual evidence. Explicit Stop/Pause, actual process failures, source/authority/ownership and real resource guards remain. Keep each task/workload/delegation scope finite. This changes no scientific/provider, release or data authority. All Manager, role, check and resource commands must use the reviewed SOURCE CLI '+str(Path(config['runtime_package'])/'scripts/active_development.py')+'. Original timing prose remains preserved history; write fresh instructions under the current policy.\n\n')
