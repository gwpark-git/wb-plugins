"""Existing Codex exec/resume plus installed Profile lifecycles, with owned receipts.

No service, hook, model-provider client or alternative agent runtime is provided.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import json,os,re,selectors,signal,subprocess,sys,time
from pathlib import Path
from ad_common import Refusal,alive,checked,digest,execution_directive,helper,load,now,process_identity,progress_mode,read,relative,terminate_owned,write

THREAD=re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
# Send an explicit helper action to the configured Agent Profile store. Session operations use their separate workspace helper.
def agent(config,action,name,*args):
    return helper([sys.executable,config['agent_helper'],'--root',config['agent_store'],
        *sum((['--excluded-root',p] for p in config['exclusions']),[]),action,'--name',name,*args],config['workspace'])
def session(config,action,*args):
    return helper([sys.executable,config['session_helper'],'--workspace',config['workspace'],action,*args],config['workspace'])
# Reconcile pinned runtime files and installed helpers before handing work to a native process.
def dependency_check(config):
    for name,pinned in config.get('runtime_pins',{}).items():
        path=checked(Path(config['runtime_package'])/relative(name),config['exclusions'],config['runtime_package'])
        if digest(read(path))!=pinned:raise Refusal('Pinned coordination source changed; preserve this run and use its original edition')
    for name in ['agent_helper','session_helper']:
        if digest(read(checked(config[name],config['exclusions'])))!=config[name+'_sha256']:raise Refusal('Configured lifecycle dependency changed')
    version=subprocess.run([config['codex'],'--version'],capture_output=True,text=True,timeout=10)
    if version.returncode or version.stdout.strip()!=config['codex_version']:raise Refusal('Configured native CLI edition changed')
# Allocate an invocation in the selected role Profile and retain its exact snapshot identity.
def allocate(config,role,caller,task):
    row=agent(config,'invoke',config['roles'][role],'--caller',caller,'--task',task)
    path=checked(Path(row['instance_path'])/'snapshot.json',config['exclusions'],config['agent_store'])
    snapshot=read(path,262144);document=json.loads(snapshot)
    if document.get('name')!=config['roles'][role] or not document.get('persona',{}).get('purpose'):raise Refusal('Agent snapshot identity/purpose mismatch')
    return {'name':config['roles'][role],'id':row['id'],'caller':caller,'instance_path':row['instance_path'],
        'snapshot_path':str(path),'snapshot_sha256':digest(snapshot),'thread_id':None,'bound':False,'bootstrapped':False}
# Write a new invocation outcome receipt. Verify the pinned snapshot again before rendering it into an assignment.
def memory(config,actor,body,evidence,state):
    directory=Path(actor['instance_path']);path=directory/('outcome-'+str(time.time_ns())+'.org')
    write(path,'#+title: Active development invocation outcome\n#+language: en\n\n'+body+'\n',exclusive=True)
    agent(config,'note',actor['name'],'--id',str(actor['id']),'--caller',actor['caller'],'--body-file',str(path),'--evidence',str(evidence))
    return agent(config,'state',actor['name'],'--id',str(actor['id']),'--caller',actor['caller'],'--state',state)
def snapshot_text(actor):
    raw=read(actor['snapshot_path'],262144)
    if digest(raw)!=actor['snapshot_sha256']:raise Refusal('Immutable assigned snapshot changed')
    return raw.decode()

def validate_final(text,schema=None):
    """Validate the existing bounded native result contract; no new schema engine."""
    if not isinstance(text,str) or not text.strip():raise Refusal('Native final is empty or malformed')
    if schema is None:return text
    try:value=json.loads(text)
    except (ValueError,UnicodeError) as exc:raise Refusal('Native structured final is invalid JSON') from exc
    if not isinstance(value,dict) or set(value)!=set(schema['required']):raise Refusal('Native structured final fields differ from the assigned schema')
    for name,rule in schema['properties'].items():
        item=value[name]
        if rule['type']=='string':
            if not isinstance(item,str) or len(item)>rule.get('maxLength',1_000_000) or 'enum' in rule and item not in rule['enum']:raise Refusal('Native final string/status is invalid')
        elif rule['type']=='array':
            if not isinstance(item,list) or len(item)>rule.get('maxItems',1000) or any(not isinstance(x,str) or 'pattern' in rule.get('items',{}) and not re.fullmatch(rule['items']['pattern'],x) for x in item):raise Refusal('Native final array/check is invalid')
        else:raise Refusal('Unsupported assigned final field type')
    return value

def qualify_terminal(native,expected_thread):
    """One exact completed turn, with preserved preceding diagnostics of UNKNOWN cause."""
    if not isinstance(native,dict):raise Refusal('Malformed native receipt object')
    if not isinstance(expected_thread,str) or not expected_thread or native.get('thread_id')!=expected_thread or native.get('turn_completed') is not True or type(native.get('exit_code')) is not int or native['exit_code']!=0 or native.get('process_reaped') is not True or alive(native.get('process')):raise Refusal('Incomplete native terminal/process identity')
    events=native.get('events')
    if not isinstance(events,list) or not events or any(not isinstance(e,dict) or not isinstance(e.get('type'),str) or e['type'] not in {'thread.started','turn.started','turn.completed','turn.failed','error'} for e in events):raise Refusal('Malformed native lifecycle event')
    kinds=[e['type'] for e in events]
    if any(kinds.count(k)!=1 for k in ['thread.started','turn.started','turn.completed']) or 'turn.failed' in kinds:raise Refusal('Native lifecycle has failed/missing/duplicate terminal events')
    start,turn,terminal=(kinds.index(k) for k in ['thread.started','turn.started','turn.completed'])
    if not start<turn<terminal or terminal!=len(events)-1:raise Refusal('Native lifecycle reordered or event/error after terminal')
    if events[start].get('thread_id')!=expected_thread or any('thread_id' in e and e['thread_id']!=expected_thread for e in events):raise Refusal('Foreign/malformed native lifecycle Thread')
    diagnostics=[dict(e) for e in events if e['type']=='error']
    error=native.get('error')
    if error is not None and (not isinstance(error,str) or error not in {'','Refusal: Native reported error'}):raise Refusal('Native control/final/transport interruption remains ineligible')
    if error=='Refusal: Native reported error' and not diagnostics:raise Refusal('Legacy error refusal has no retained preceding diagnostic')
    return {'schema':'wb.active-development.native-terminal.v1','thread_id':expected_thread,'classification':'completed-with-diagnostics' if diagnostics else 'completed','diagnostics':diagnostics,'diagnostic_cause':'UNKNOWN' if diagnostics else None,'legacy_error':error,'retained_events_only':True,'does_not_grant_verification':True}

class Native:
    """A native turn can call the existing CLI delegate command for real specialists."""
    def __init__(self,config,actor,directory,on_process=None,on_thread=None,on_tick=None):
        self.config,self.actor,self.directory=config,actor,Path(directory)
        self.on_process=on_process or (lambda value:None);self.on_thread=on_thread or (lambda value:None)
        self.on_tick=on_tick or (lambda:None)
    def phase(self,name,prompt,schema=None,timeout=None):
        progress=progress_mode(self.config)
        if progress:prompt=execution_directive(self.config)+prompt
        if self.actor.get('thread_id')==self.config['profile_selection']['parent_thread']:raise Refusal('Never resume the parent Conversation as a worker')
        directory=self.directory;directory.mkdir(parents=True,exist_ok=False)
        write(directory/'input.txt',prompt,exclusive=True)
        argv=[self.config['codex'],'--no-daemon','exec']
        if self.actor.get('thread_id'):argv+=['resume']
        argv+=['--json','--skip-git-repo-check','--output-last-message',str(directory/'final.txt')]
        if schema is not None:
            write(directory/'schema.json',schema,exclusive=True);argv+=['--output-schema',str(directory/'schema.json')]
        if self.actor.get('thread_id'):argv+=[self.actor['thread_id']]
        argv+=['-']
        receipt={'phase':name,'argv':argv,'start_utc':now(),'thread_id':self.actor.get('thread_id'),'events':[],'source_body_sent':name!='bootstrap','prompt_bytes':len(prompt.encode()),'turn_completed':False}
        process=None;selector=selectors.DefaultSelector();failure=None
        try:
            with (directory/'stderr.private.log').open('wb') as err:
                if self.config.get('resources',{}).get('enabled'):
                    from ad_resources import native_preflight
                    preflight=native_preflight(self.config,self.actor);write(directory/'resource-preflight.json',preflight,exclusive=True)
                    if not preflight['allowed']:raise Refusal('Recoverable resource dispatch deferral: '+'; '.join(preflight['reasons']))
                process=subprocess.Popen(argv,cwd=self.config['workspace'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,start_new_session=True)
            receipt['process']=process_identity(process.pid)
            if not receipt['process']:raise Refusal('Cannot establish owned native process identity')
            self.on_process(receipt['process']);process.stdin.write(prompt.encode());process.stdin.close()
            selector.register(process.stdout,selectors.EVENT_READ);pending=b''
            deadline=None if progress else time.monotonic()+(timeout or self.config['native_turn_seconds'])
            receipt['execution_mode']='progress' if progress else 'fixed'
            receipt['watchdog']={'output_chunks':0,'no_output_is_proven_stall':False,'elapsed_limit_is_advisory':progress}
            while selector.get_map() or process.poll() is None:
                self.on_tick()
                if deadline is not None and time.monotonic()>deadline:raise Refusal('Native turn exceeded configured time bound')
                for key,_ in selector.select(.1):
                    raw=os.read(key.fileobj.fileno(),65536)
                    if not raw:selector.unregister(key.fileobj);continue
                    receipt['watchdog']['output_chunks']+=1;receipt['watchdog']['last_output_observed_at']=now()
                    pending+=raw
                    if len(pending)>4_000_000:raise Refusal('Native event envelope exceeds bound')
                    while b'\n' in pending:
                        line,pending=pending.split(b'\n',1)
                        if not line.strip():continue
                        value=json.loads(line)
                        if not isinstance(value,dict) or not isinstance(value.get('type'),str):raise Refusal('Malformed native event object/type')
                        kind=value['type']
                        # Preserve lifecycle/usage, never hidden reasoning or raw tool bodies.
                        if kind not in {'thread.started','turn.started','turn.completed','turn.failed','error'} and not (isinstance(kind,str) and kind.startswith(('thread.','turn.'))):continue
                        event={'type':kind,'observed_at':now()}
                        if 'thread_id' in value:event['thread_id']=value['thread_id']
                        if kind=='thread.started':
                            identity=value.get('thread_id')
                            if not isinstance(identity,str) or not THREAD.fullmatch(identity) or identity==self.config['profile_selection']['parent_thread']:raise Refusal('Invalid or parent native Thread identity')
                            if self.actor.get('thread_id') and identity!=self.actor['thread_id']:raise Refusal('Native resume changed Thread')
                            self.actor['thread_id']=identity;receipt['thread_id']=identity;event['thread_id']=identity
                            association=agent(self.config,'resume',self.actor['name'],'--id',str(self.actor['id']),'--caller',self.actor['caller'],'--runtime-agent',identity)
                            if association.get('runtime_agent')!=identity:raise Refusal('Runtime association failed')
                            self.on_thread(dict(self.actor))
                        if kind=='turn.completed':
                            receipt['turn_completed']=True
                            event['usage']={k:v for k,v in value.get('usage',{}).items() if type(v)is int and v>=0}
                        if kind=='turn.failed':failure='Native reported '+kind
                        receipt['events'].append(event)
            if pending.strip():raise Refusal('Unterminated native event data; terminal qualification refused')
            code=process.wait(timeout=2);receipt.update(exit_code=code,process_reaped=True)
            if code or failure:raise Refusal(failure or 'Native exit lacks successful lifecycle receipts')
            text=read(directory/'final.txt',262144).decode()
            result=validate_final(text,schema);self.on_tick()
            receipt['terminal_qualification']=qualify_terminal(receipt,self.actor.get('thread_id'))
            return result
        except Exception as exc:
            receipt['error']=type(exc).__name__+': '+str(exc);raise
        finally:
            selector.close()
            if process and process.poll() is None:
                terminate_owned(receipt.get('process'))
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    if alive(receipt.get('process')):os.killpg(process.pid,signal.SIGKILL)
                    process.wait(timeout=5)
            if process:
                receipt.update(exit_code=process.returncode,process_reaped=process.poll() is not None)
                for stream in [process.stdin,process.stdout]:
                    if stream and not stream.closed:stream.close()
            self.on_process(None);receipt['end_utc']=now();write(directory/'receipt.json',receipt,exclusive=True)

def bootstrap(config,actor,directory,on_process=None,on_thread=None,on_tick=None):
    """Source-free gate first; genuine recorded selection is forwarded after exit."""
    dependency_check(config)
    policies=[]
    for rel in config['policy_paths']:
        path=checked(Path(config['workspace'])/rel,config['exclusions'],config['workspace'])
        policies.append('MANDATORY CONSUMER POLICY '+rel+'\n'+read(path,100000).decode())
    prompt=('AUTHORIZED DELEGATED BOOTSTRAP ONLY. No project task/source is supplied. Follow the installed Profile gate: '
        'list existing Profile names, ask for selection and stop waiting. Do not bind or read Profile bodies/handoffs, '
        'work on any project, delegate, save/park a shared Session Profile or leave jobs. Parent forwards the genuine '
        'selected Profile only after this process exits. Active-work persona defaults do not start before that boundary.\n\n'+
        '\n\n'.join(policies)+'\n\nCOMPLETE IMMUTABLE AGENT PROFILE SNAPSHOT\n'+snapshot_text(actor))
    native=Native(config,actor,directory,on_process,on_thread,on_tick)
    native.phase('bootstrap',prompt,timeout=config['bootstrap_seconds'])
    actor['bootstrapped']=True
    selection=config['profile_selection']
    parent=session(config,'startup','--thread',selection['parent_thread'])
    if parent.get('state')!='READY' or parent.get('profile')!=selection['profile']:raise Refusal('Actual parent Profile selection no longer matches')
    # The selection input is copied from the genuine confirmed binding, not package text.
    selected=session(config,'bind','--thread',actor['thread_id'],'--profile',selection['profile'],'--confirmation',selection['confirmation'])
    if selected.get('state')!='BOUND':raise Refusal('Forwarded selected Profile binding failed')
    startup=session(config,'startup','--thread',actor['thread_id'])
    if startup.get('state')!='READY' or startup.get('profile')!=selection['profile']:raise Refusal('Child recovery unavailable')
    actor['bound']=True;on_thread and on_thread(dict(actor))
    write(Path(directory)/'binding.json',{'source_selection':selection,'receipt':selected,'startup':startup},exclusive=True)
    return startup
