"""Private, on-demand workflow maps for the wb-usage accounting CLI."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import sqlite3
import stat
import tempfile
import time

import wb_usage as usage
from wb_observations import Observation, digest, edge, encode, key, node

SCHEMA = 'wb.usage-map.v1'
EDITION = '1.2.0'
SHA = re.compile(r'[0-9a-f]{64}$')
REQUEST = re.compile(r'R-[0-9a-f]{20}$')
DDL = """
CREATE TABLE manifest(name TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE source(id TEXT PRIMARY KEY,identity TEXT NOT NULL,quality TEXT NOT NULL);
CREATE TABLE node(id TEXT PRIMARY KEY,partition_id TEXT NOT NULL,kind TEXT NOT NULL,
 thread TEXT,turn TEXT,at TEXT,offset INTEGER,details TEXT NOT NULL);
CREATE TABLE edge(partition_id TEXT NOT NULL,src TEXT NOT NULL REFERENCES node(id),
 dst TEXT NOT NULL REFERENCES node(id),relation TEXT NOT NULL,basis TEXT NOT NULL,
 PRIMARY KEY(src,dst,relation,basis));
CREATE INDEX event_scope ON node(kind,thread,turn,offset);
CREATE INDEX node_part ON node(partition_id);
CREATE INDEX incoming ON edge(dst,relation);
CREATE INDEX edge_part ON edge(partition_id);
CREATE VIEW calls AS SELECT id,thread,turn,at,offset,
 json_extract(details,'$.response') AS response,json_extract(details,'$.model') AS model,
 json_extract(details,'$.effort') AS effort,json_extract(details,'$.version') AS version,
 json_extract(details,'$.stage') AS stage,json_extract(details,'$.window') AS capacity,
 json_extract(details,'$.input_window_fraction') AS occupancy_estimate,
 json_extract(details,'$.after_compactions') AS after_compactions,
 json_extract(details,'$.usage.input_tokens') AS input,
 json_extract(details,'$.usage.cached_input_tokens') AS cached,
 json_extract(details,'$.usage.input_tokens')-json_extract(details,'$.usage.cached_input_tokens') AS uncached,
 json_extract(details,'$.usage.output_tokens') AS output,
 json_extract(details,'$.usage.reasoning_output_tokens') AS reasoning FROM node WHERE kind='response';
"""
TOTALS = 'count(*) calls,sum(input) input,sum(cached) cached,sum(uncached) uncached,sum(output) output,sum(reasoning) reasoning'
EVIDENCE_KINDS = {'configuration','assignment','exposure','operation','failure','verification',
                  'acceptance','observation','integration','capability','stage','visit','recovery'}
RELATIONS = {'depends_on','retry_of','observes','verifies','accepts','supersedes','continues',
             'assigned_to','exposed_to','recognized_by','configured_by','returned_to','failed_at'}


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def local_input(workspace, value):
    path = usage.scoped_path(workspace / value)
    if not path.is_relative_to(workspace) or not path.is_file():
        raise ValueError('Expected regular input inside the selected workspace')
    return path


def owner_stream(workspace, value):
    path=local_input(workspace,value)
    parts=path.relative_to(workspace).parts
    flags=os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory=os.open(workspace,flags)
    try:
        for component in parts[:-1]:
            child=os.open(component,flags,dir_fd=directory)
            os.close(directory)
            directory=child
        fd=os.open(parts[-1],os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,dir_fd=directory)
    finally:
        os.close(directory)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError('Expected regular owner file')
    return os.fdopen(fd,'rb')


def private_store(workspace, create=False):
    if not workspace.is_dir():
        raise ValueError('Select an existing workspace')
    root = usage.scoped_path(workspace / '.codex' / 'usage-snapshots')
    if create:
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
    s = root.stat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise ValueError('Snapshot directory must be owned by this user with mode 0700')
    return root


def hash_file(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def prefix_hash(stream, count):
    h = hashlib.sha256()
    stream.seek(0)
    while count:
        block = stream.read(min(count, 1024 * 1024))
        if not block:
            raise ValueError('Source truncated during observation')
        h.update(block)
        count -= len(block)
    stream.seek(0)
    return h.hexdigest()


def store_nodes(db, part, nodes, edges):
    db.executemany('insert into node values(?,?,?,?,?,?,?,?)',
                   [(n['id'], part, n['kind'], n['thread'], n['turn'], n['at'], n['offset'],
                     encode(n['details'])) for n in nodes])
    db.executemany('insert into edge values(?,?,?,?,?)', [(part,e['src'],e['dst'],e['relation'],e['basis']) for e in edges])


def owner_sources(args, workspace, allowed, task, parent_turn):
    """Read only explicitly named owners. Preserve exact editions and safe projections."""
    inputs, matches, nodes, edges = {}, defaultdict(list), [], []
    owner_groups = []
    def read(raw_path):
        p = local_input(workspace,raw_path)
        with owner_stream(workspace,p) as stream:
            data=stream.read()
        ref = str(p.relative_to(workspace))
        inputs[ref] = digest(data)
        return ref, data

    def inside(at):
        return bool(at and (not args.as_of or at <= args.as_of)
                    and (not args.since or at[:10] >= args.since) and (not args.until or at[:10] <= args.until))

    for raw_path in sorted(set(args.request)):
        ref, data = read(raw_path)
        doc = json.loads(data)
        rid = doc.get('id')
        if (doc.get('schema') != 'wb.user-request-record.v1' or not REQUEST.fullmatch(str(rid))
                or Path(ref).parts[-2:] != (rid,'record.json')):
            raise ValueError('Invalid request record identity')
        t = doc['source'].get('thread_id')
        if t not in allowed:
            raise ValueError('Request belongs outside selected Thread scope')
        rkey = key('request',ref,rid)
        source_at = usage.stamp(doc['source'].get('timestamp'))
        if args.as_of and (not source_at or source_at > args.as_of):
            raise ValueError('Request outside selected cutoff')
        nodes.append(node('request',rkey,t,at=source_at,request=rid,ref=ref))
        pin = doc['original'].get('sha256')
        if SHA.fullmatch(str(pin)):
            matches[t,pin].append(rkey)
        recorded_stages=[]
        previous_hash=None
        history, data = read(Path(ref).with_name('history.jsonl'))
        for sequence,line in enumerate(data.splitlines(),1):
            item = json.loads(line)
            event_hash=item.pop('event_sha256',None)
            if (item.get('seq')!=sequence or item.get('record_sha256')!=inputs[ref]
                    or item.get('previous_sha256')!=previous_hash or event_hash!=digest(encode(item).encode())):
                raise ValueError('Request history does not match the recorded owner edition')
            item['event_sha256']=previous_hash=event_hash
            at = usage.stamp(item['at'])
            if not inside(at):
                continue
            eid = key('request_event',ref,item['seq'])
            nodes.append(node('request_event',eid,t,at=at,request=rid,status=usage.label(item['status']),
                              edition=usage.label(item.get('event_sha256')),sequence=item['seq'],
                              evidence_count=len(item.get('evidence',[])),ref=history))
            edges.append(edge(rkey,eid,'recorded_status','owner_asserted'))
            for i, evidence in enumerate(item.get('evidence',[])):
                loc=evidence.get('locator')
                if not isinstance(loc,str):
                    continue
                if evidence.get('kind') == 'other' and loc == 'wb.request-observation.v1':
                    metadata=json.loads(evidence['description'])
                    if not isinstance(metadata,dict) or metadata.get('scope_id')!=rid:
                        raise ValueError('Workflow observation names a different request')
                    writer=metadata.get('thread')
                    writer_turn=metadata.get('turn')
                    if ((writer is None or writer in allowed)
                            and (not args.turn or not writer_turn or args.turn==writer_turn)
                            and (not task or not writer_turn or (writer,writer_turn) in task)
                            and (not parent_turn or writer!=parent_turn[0] or not writer_turn or writer_turn==parent_turn[1])):
                        identifier=rid+'.'+str(item['seq'])
                        recorded_stages.append({**metadata,'kind':'stage','owner':'request-ledger','id':identifier,
                                                'at':at,'status':item['status'],'source_edition':event_hash,
                                                'clock':'ledger_event_utc'})
                        edges.append(edge(eid,key('owner_event','request-ledger',identifier),'observes','owner_record'))
                    continue
                rid_ref=key('evidence_reference',ref,item['seq'],i)
                # Opaque pointer to the original event, whose ACL owns the full locator.
                nodes.append(node('evidence_reference',rid_ref,t,at=at,ref=history,sequence=item['seq'],
                                  ordinal=i,category=usage.label(evidence.get('kind')),target_edition=
                                  evidence.get('sha256') if SHA.fullmatch(str(evidence.get('sha256'))) else None))
                edges.append(edge(eid,rid_ref,'cites','owner_record'))


        owner_groups.append((history,recorded_stages))
    if args.bindings:
        ref, raw=read(args.bindings)
        for profile in json.loads(raw).get('managed_sessions_v1',{}).values():
            for child,info in profile.get('threads',{}).items():
                retire=info.get('retirement')
                op=profile.get('operations',{}).get(retire,{})
                receipt=op.get('recognition',{})
                if not receipt or child not in allowed:
                    continue
                parent=(info.get('parent') or {}).get('thread')
                if parent not in allowed or not all(usage.label(receipt.get(k)) for k in ('operation','turn','packet')):
                    continue
                # Preserve the specific returned packet within a multi-Sub receiving operation.
                effect=key('integration',parent,receipt['operation'],receipt['turn'],receipt['packet'])
                nodes.append(node('integration',effect,parent,receipt['turn'],retirement=retire,child=child,
                                  operation=receipt['operation'],packet=receipt['packet'],ref=ref,
                                  status='recognized',clock='binding_at_read'))
    for raw_path in sorted(set(args.visit_run)):
        ref,raw=read(raw_path)
        doc=json.loads(raw)
        run=doc.get('run')
        if not isinstance(run,dict) or not usage.label(doc.get('visit')):
            raise ValueError('Expected scoped visit operation readback')
        outcome=run.get('result') or {}
        native=outcome.get('result') or outcome
        worker=run.get('worker') or native.get('thread')
        operation=usage.label(run.get('operation'))
        if (worker not in allowed or not operation or doc.get('operation') not in (None,operation)
                or native.get('thread') not in (None,worker)):
            raise ValueError('Visit worker or operation outside selected scope')
        turn=usage.label(native.get('turn'))
        if (args.turn and turn!=args.turn) or (task and (worker,turn) not in task):
            raise ValueError('Visit receipt outside selected Turn membership')
        ident=key('visit_run',doc['visit'],operation)
        nodes.append(node('visit',ident,worker,turn,ref=ref,operation=operation,visit=doc['visit'],
                          status=usage.label(run.get('state')),disposition=usage.label(outcome.get('disposition')),
                          clock='owner_at_read'))
    for raw_path in sorted(set(args.assignment)):
        ref,raw=read(raw_path)
        path=Path(ref)
        doc=json.loads(raw)
        if (path.name!='STATE.json' or len(path.parts)<4 or path.parent.parent.name!='instances'
                or not path.parent.name.isdigit() or int(path.parent.name)!=doc.get('id')
                or type(doc.get('generation')) is not int):
            raise ValueError('Expected an Agent Profile instance STATE.json')
        snapshot_ref,snapshot_raw=read(path.with_name('snapshot.json'))
        persona=json.loads(snapshot_raw)
        if persona.get('name')!=path.parents[2].name or persona.get('schema')!='wb.agent-profiles.v1':
            raise ValueError('Assignment and issued snapshot disagree')
        actor=usage.label(doc.get('runtime_agent'))
        if not actor:
            raise ValueError('Assignment lacks a scoped runtime handle')
        stamp=usage.stamp(doc.get('updated_utc'))
        if args.as_of and (not stamp or stamp>args.as_of):
            raise ValueError('Current assignment revision postdates selected cutoff')
        t=actor if actor in allowed else None
        nodes.append(node('assignment',key('assignment',ref,doc['generation']),t,at=stamp,ref=ref,
                          name=persona['name'],instance=doc['id'],generation=doc['generation'],
                          caller=usage.label(doc.get('caller')),handle=actor,status=usage.label(doc.get('state')),
                          issued_revision=persona.get('version'),snapshot_ref=snapshot_ref,
                          created=usage.stamp(doc.get('created_utc')),clock='owner_revision'))

    if args.task:
        read(args.task)
    extra = {}
    observations = []
    for path in sorted(set(args.evidence)):
        ref, raw = read(path)
        doc = json.loads(raw)
        if doc.get('schema') != 'wb.monitor-evidence.v1' or not isinstance(doc.get('events'),list):
            raise ValueError('Unsupported evidence schema')
        owner_groups.append((ref,doc['events']))
    for ref, events in owner_groups:
        for seq, ev in enumerate(events):
            if not isinstance(ev,dict):
                raise ValueError('Invalid owner event')
            kind, owner, ident = ev.get('kind'), usage.label(ev.get('owner')), usage.label(ev.get('id'))
            if kind not in EVIDENCE_KINDS or not owner or not ident:
                raise ValueError('Invalid owner event identity')
            t,u = ev.get('thread'),ev.get('turn')
            if t is not None and (t not in allowed or not usage.UUID.fullmatch(t)):
                raise ValueError('Evidence outside selected Thread scope')
            if u is not None and (not t or usage.label(u) != u):
                raise ValueError('Turn requires an owning Thread')
            at = usage.stamp(ev.get('at'))
            if not at:
                raise ValueError('Evidence requires a timezone-qualified event time')
            if (not inside(at) or (args.turn and u and u != args.turn)
                    or (task and u and (t,u) not in task)
                    or (parent_turn and t==parent_turn[0] and u and u!=parent_turn[1])):
                continue
            meta = {}
            for field in ('category','status','component','config_id','target_edition','oracle_edition',
                          'assignment_id','scope_id','source_edition','clock','reason','level','operation',
                          'size_basis','capability','auth_category','runtime_version','effort','model',
                          'access_scope','recipient','source_ref','policy_edition','template_edition','release',
                          'prior_config','source_revision','digest_basis','result_ref','input_ref','effect_id','receiving_turn','packet_sha256'):
                if field in ev:
                    val=usage.label(ev[field])
                    if not val:
                        raise ValueError('Invalid bounded identifier in owner metadata')
                    meta[field]=val
            for field in ('started_at','completed_at','effective_from','effective_until'):
                if field in ev:
                    val=usage.stamp(ev[field])
                    if not val:
                        raise ValueError('Invalid owner interval time')
                    meta[field]=val
            for start,stop in (('started_at','completed_at'),('effective_from','effective_until')):
                if start in meta and stop in meta and meta[start]>meta[stop]:
                    raise ValueError('Invalid owner interval order')
            for field in ('bytes','items','elapsed_ns','cpu_ns','peak_rss_kib','attempt'):
                if field in ev:
                    val=usage.number(ev[field])
                    if val is None:
                        raise ValueError('Invalid numeric owner metadata')
                    meta[field]=val
            event_id = key('owner_event', owner, ident)
            logical = node(kind,event_id,t,u,at,owner=owner,identity=ident,**meta)
            if event_id in extra and extra[event_id] != logical:
                raise ValueError('Conflicting editions for the same owner event')
            extra[event_id] = logical
            obs = key('evidence',ref,seq)
            nodes.append(node('evidence',obs,t,u,at,ref=ref,ordinal=seq))
            edges.append(edge(obs,event_id,'observes','owner_record'))
            relations=ev.get('relations',[])
            if not isinstance(relations,list):
                raise ValueError('Owner relations must be a list')
            for rel in relations:
                if not isinstance(rel,dict):
                    raise ValueError('Invalid owner relation object')
                if rel.get('type') not in RELATIONS or not usage.label(rel.get('owner')) or not usage.label(rel.get('id')):
                    raise ValueError('Invalid typed owner relation')
                observations.append(edge(event_id,key('owner_event',rel['owner'],rel['id']),rel['type'],'owner_asserted'))
    nodes.extend(extra.values())
    unresolved = 0
    for relation in observations:
        if relation['dst'] in extra:
            edges.append(relation)
        else:
            unresolved += 1
    # Only the owning component and a documented effective interval can anchor
    # a temporal configuration association. Preserve all candidates on overlap.
    explicit={e['src'] for e in edges if e['relation']=='configured_by'}
    configs=[n for n in extra.values() if n['kind']=='configuration' and n['details'].get('effective_from')]
    for event in extra.values():
        info=event['details']
        if event['kind']=='configuration' or event['id'] in explicit or not info.get('component'):
            continue
        eligible=[]
        for config in configs:
            cfg=config['details']
            if (info['owner']==cfg['owner'] and info['component']==cfg.get('component')
                    and config['thread']==event['thread'] and cfg['effective_from']<=event['at']
                    and (not cfg.get('effective_until') or event['at']<cfg['effective_until'])):
                eligible.append(config)
        for config in eligible:
            edges.append(edge(event['id'],config['id'],'candidate_configuration',
                              'unique_owner_interval' if len(eligible)==1 else 'ambiguous_interval'))
    return inputs,matches,nodes,edges,unresolved


def open_snapshot(root, snapshot, workspace, runtime, policy):
    if not SHA.fullmatch(snapshot):
        raise ValueError('Snapshot ID must be the full SHA-256 printed at creation')
    p = usage.scoped_path(root/(snapshot+'.sqlite'))
    if hash_file(p) != snapshot:
        raise ValueError('Snapshot content identity mismatch')
    db = sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute('pragma trusted_schema=off')
        meta = {r[0]:json.loads(r[1]) for r in db.execute('select name,value from manifest')}
        if (meta['schema'] != SCHEMA or meta['domain'] != digest(str(runtime).encode())
                or meta['workspace'] != digest(str(workspace).encode()) or meta['policy'] != policy):
            raise ValueError('Snapshot workspace, authorized domain, schema or current policy differs')
        indexed,_ = usage.index(runtime,workspace,policy['include_descendant_directories'])
        # Revoked scope or source permissions prevent disclosure, even with a known snapshot ID.
        for tid, identity in db.execute('select id,identity from source'):
            if tid not in indexed:
                raise ValueError('Frozen source no longer registered in the current scope')
            if 'path' in json.loads(identity):
                with usage.open_rollout(runtime,indexed[tid][0],tid):
                    pass
        selection=meta['selection']
        if selection.get('bindings_ref') or selection.get('task_ref'):
            from argparse import Namespace
            task_ref=selection.get('task_ref')
            if task_ref and hash_file(local_input(workspace,task_ref))!=meta['owner_sources'][task_ref]:
                raise ValueError('Selected task membership has changed')
            bindings=selection.get('bindings_ref')
            scope=Namespace(thread=selection['thread'],turn=selection['turn'],profile=selection['profile'],
                            descendants=selection['descendants'],retirement=selection['retirement'],
                            task=local_input(workspace,task_ref) if task_ref else None,
                            bindings=local_input(workspace,bindings) if bindings else None)
            permitted=usage.native_scope(scope,workspace,runtime,policy)[-1]
            if any(r[0] not in permitted for r in db.execute('select id from source')):
                raise ValueError('Current membership no longer permits all frozen Threads')
        for ref in meta['owner_sources']:
            with owner_stream(workspace,ref):
                pass
        return db,meta
    except BaseException:
        db.close()
        raise


def snapshot(args, workspace, runtime, policy, root):
    inputs_before={str(path):hash_file(usage.scoped_path(path)) for path in (args.bindings,args.task) if path
                   and usage.scoped_path(path).is_relative_to(workspace)}
    (indexed, parents, profiles, _, instances, conflicts, task, _, _, parent_turn,
     allowed) = usage.native_scope(args,workspace,runtime,policy)
    if args.since and args.until and args.since > args.until:
        raise ValueError('Invalid date interval')
    inputs,matches,owner_nodes,owner_edges,unresolved = owner_sources(args,workspace,allowed,task,parent_turn)
    if any(hash_file(usage.scoped_path(Path(path)))!=pin for path,pin in inputs_before.items()):
        raise ValueError('Scope inputs changed during admission')
    receipts=[]
    for n in owner_nodes:
        info=n['details']
        if n['kind']=='integration':
            fields=(info.get('operation'),info.get('receiving_turn') or n['turn'],info.get('packet_sha256') or info.get('packet'))
            if (usage.UUID.fullmatch(str(fields[0])) and usage.UUID.fullmatch(str(fields[1]))
                    and SHA.fullmatch(str(fields[2]))):
                receipts.append((n['id'],fields))
    domain = digest(str(runtime).encode())
    selection = {f:str(getattr(args,f)) if getattr(args,f) is not None else None
                 for f in ('thread','turn','profile','since','until','as_of','retirement')}
    selection['descendants'] = args.descendants
    for attr in ('bindings','task'):
        value=getattr(args,attr)
        selection[attr+'_ref']=str(usage.scoped_path(value).relative_to(workspace)) if value else None
    reader_pin=digest(encode([hash_file(Path(__file__)),hash_file(Path(usage.__file__)),
                              hash_file(Path(__file__).with_name('wb_observations.py'))]).encode())
    manifest = dict(schema=SCHEMA, reader=EDITION, reader_sha256=reader_pin, sqlite=sqlite3.sqlite_version, policy=policy, domain=domain,
                    workspace=digest(str(workspace).encode()),selection=selection,owner_sources=inputs,
                    parent_conflicts=len(conflicts),unresolved_owner_relations=unresolved)
    metrics = Counter()
    with ExitStack() as stack:
        previous = None
        baseline = args.replay or args.baseline
        if baseline:
            previous,old = open_snapshot(root,baseline,workspace,runtime,policy)
            stack.callback(previous.close)
            if args.replay and manifest != old:
                raise ValueError('Replay requires the same selections, owner editions and toolchain')
            if args.replay and set(allowed) != {r[0] for r in previous.execute('select id from source')}:
                raise ValueError('Registered Thread population changed')
        fd,name = tempfile.mkstemp(dir=root,suffix='.building')
        os.close(fd)
        temp=Path(name)
        stack.callback(temp.unlink,missing_ok=True)
        db=sqlite3.connect(temp)
        stack.callback(db.close)
        db.executescript(DDL)
        db.executemany('insert into manifest values(?,?)',[(k,encode(v)) for k,v in sorted(manifest.items())])
        for tid in sorted(allowed):
            path,cwd,version=indexed[tid]
            prior=previous.execute('select identity,quality from source where id=?',(tid,)).fetchone() if previous else None
            try:
                stream=usage.open_rollout(runtime,path,tid)
            except (ValueError,OSError) as exc:
                db.execute('insert into source values(?,?,?)',(tid,'{}',encode({'unavailable':type(exc).__name__})))
                continue
            with stream:
                frozen=json.loads(prior[0]) if prior else {}
                end=os.fstat(stream.fileno()).st_size
                if args.replay:
                    end=frozen.get('bytes',end)
                pin=prefix_hash(stream,end)
                if prior and not args.replay and frozen.get('sha256')!=pin and 'bytes' in frozen:
                    old_end=frozen['bytes']
                    if old_end>end:
                        change='truncated_sources'
                    elif frozen['path']!=str(path.relative_to(runtime)):
                        change='rotated_sources'
                    elif old_end<end and prefix_hash(stream,old_end)==frozen.get('sha256'):
                        change='appended_sources'
                    else:
                        change='changed_prefixes'
                    metrics[change]+=1
                identity=dict(path=str(path.relative_to(runtime)),bytes=end,sha256=pin,
                              projection=digest(encode([reader_pin,domain,selection,sorted((pin,ids) for (t,pin),ids in matches.items() if t==tid),
                                           sorted((u,v) for (t,u),v in (task or {}).items() if t==tid),receipts,cwd,version,
                                           profiles.get(tid),instances.get(tid),parent_turn]).encode()))
                if args.replay and frozen!=identity:
                    raise ValueError('Frozen prefix or projection changed')
                if prior and frozen==identity and not args.replay:
                    for table in ('node','edge'):
                        data=previous.execute('select * from '+table+' where partition_id=? order by rowid',(tid,))
                        db.executemany('insert into '+table+' values('+','.join('?'*len(data.description))+')',data)
                    db.execute('insert into source values(?,?,?)',(tid,prior[0],prior[1]))
                    metrics['reused_threads']+=1
                    continue
                observer=Observation(domain,matches,receipts)
                calls,_,acts,diagnostics,_,_=usage.read_thread(stream,tid,cwd,version,args.since,args.until,args.as_of,
                                                               projection=observer,end=end)
                if prefix_hash(stream,end)!=pin:
                    raise ValueError('Source prefix changed during reconstruction')
            chosen=[r for r in calls if (not args.turn or r['turn']==args.turn)
                    and (not args.since or r['at'][:10]>=args.since)
                    and (task is None or (tid,r['turn']) in task)
                    and (not parent_turn or tid!=parent_turn[0] or r['turn']==parent_turn[1])]
            part=observer.partition(tid,chosen,acts,task,profiles.get(tid),instances.get(tid))
            diagnostics.update(part['quality'])
            store_nodes(db,tid,part['nodes'],part['edges'])
            db.execute('insert into source values(?,?,?)',(tid,encode(identity),encode(dict(diagnostics))))
            metrics['parsed_threads']+=1
        # References across partitions are reconciled after every partition has settled.
        present_threads={r[0] for r in db.execute("select thread from node where kind='thread'")}
        for child,parent in sorted(parents.items()):
            if child in present_threads and parent in present_threads:
                owner_edges.append(edge(key('thread',domain,parent),key('thread',domain,child),'parent_of','registered_identity'))
        for ident,detail in db.execute("select id,details from node where kind='input'"):
            candidates=json.loads(detail)['request_candidates']
            if len(candidates)==1:
                owner_edges.append(edge(candidates[0],ident,'matches_input','same_thread_exact_digest'))
        for ident, details in db.execute("select id,details from node where kind='tool_return'"):
            for target in json.loads(details).get('receipt_matches',[]):
                owner_edges.append(edge(ident,target,'contains_receipt_fields','recorded_field_cooccurrence'))
        mail=defaultdict(lambda:defaultdict(list))
        for ident,kind,signature in db.execute("select id,kind,json_extract(details,'$.match_id') from node "
                                              "where kind in ('tool_request','message_delivery') and json_extract(details,'$.match_id') is not null"):
            mail[signature][kind].append(ident)
        for endpoints in mail.values():
            sends=endpoints.get('tool_request',[])
            delivered=endpoints.get('message_delivery',[])
            if len(sends)==len(delivered)==1:
                owner_edges.append(edge(sends[0],delivered[0],'mail_delivered','unique_directed_payload_match'))
        known_turns={(t,u):i for t,u,i in db.execute("select thread,turn,id from node where kind='turn'")}
        aliases=defaultdict(list)
        for t,handle in db.execute("select thread,json_extract(details,'$.agent_path') from node where kind='thread'"):
            if handle:
                aliases[handle].append(t)
        for n in owner_nodes:
            if n['kind']=='assignment':
                if n['thread'] in present_threads:
                    owner_edges.append(edge(n['id'],key('thread',domain,n['thread']),'references_thread','owner_runtime_id'))
                else:
                    for t in aliases.get(n['details'].get('handle') or n['details'].get('recipient'),[]):
                        owner_edges.append(edge(n['id'],key('thread',domain,t),'candidate_assignment','alias_only'))
            turn_key=known_turns.get((n['thread'],n['turn']))
            if turn_key:
                owner_edges.append(edge(n['id'],turn_key,'references_turn','owner_asserted'))
        store_nodes(db,'owners',owner_nodes,sorted({encode(e):e for e in owner_edges}.values(),key=encode))
        if db.execute('pragma foreign_key_check').fetchone():
            raise ValueError('Unresolved graph reference')
        for ref,pin in inputs.items():
            with owner_stream(workspace,ref) as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=pin:
                    raise ValueError('Owner edition changed during reconstruction; retry with a stable edition')
        db.commit()
        db.close()
        identity=hash_file(temp)
        if args.replay and args.replay!=identity:
            raise ValueError('Replay differs from frozen snapshot')
        try:
            os.link(temp,root/(identity+'.sqlite'))
        except FileExistsError:
            if hash_file(root/(identity+'.sqlite'))!=identity:
                raise ValueError('Conflicting published snapshot')
        return dict(snapshot=identity, path=str(root/(identity+'.sqlite')), **metrics)


def coverage(db):
    diagnostics = Counter()
    unavailable = 0
    for identity, quality in db.execute('select identity,quality from source'):
        q = json.loads(quality)
        if 'unavailable' in q:
            unavailable += 1
        diagnostics.update({k:v for k,v in q.items() if type(v) is int})
    return dict(sources=db.execute('select count(*) from source').fetchone()[0],
                unavailable_sources=unavailable, diagnostics=dict(diagnostics),
                kinds=rows(db,'select kind,count(*) n from node group by kind order by kind'),
                relations=rows(db,'select relation,basis,count(*) n from edge group by relation,basis order by relation,basis'),
                missing_counters=dict(db.execute('select count(*)-count(cached) cached,count(*)-count(output) output,'
                                                 'count(*)-count(reasoning) reasoning from calls').fetchone()))


def interval_analysis(db):
    """Fixed numeric panels for an audit Case. No semantic classification is inferred."""
    from statistics import median
    positions=[r[0] for r in db.execute('select input from calls where input is not null')]
    links = db.execute("select count(distinct b.dst) from edge a join edge b on a.dst=b.src "
                       "where a.relation='matched_return' and b.relation='available_before'").fetchone()[0]
    occupancy=[r[0] for r in db.execute('select occupancy_estimate from calls where occupancy_estimate is not null')]
    return dict(measured=dict(db.execute('select '+TOTALS+' from calls').fetchone()),
                median_input=median(positions) if positions else None,
                occupancy=dict(observed=len(occupancy),median=median(occupancy) if occupancy else None,
                               above_one=sum(v>1 for v in occupancy)),
                responses_after_matched_return=links,
                responses_after_compaction=db.execute('select count(*) from calls where after_compactions>0').fetchone()[0],
                peak_days=rows(db,'select substr(at,1,10) day,'+TOTALS+' from calls group by day order by sum(input) desc,day limit 10'),
                peak_turns=rows(db,'select thread,turn,'+TOTALS+' from calls group by thread,turn order by sum(input) desc,thread,turn limit 10'),
                stages=rows(db,'select stage,'+TOTALS+' from calls group by stage order by stage'),
                configurations=rows(db,'select version,model,effort,'+TOTALS+' from calls group by version,model,effort order by version,model,effort'),
                deterministic_units=rows(db,"select json_extract(details,'$.category') category,count(*) units,"
                                     "sum(json_extract(details,'$.elapsed_ns')) sum_elapsed_ns from node "
                                     "where kind='operation' group by category order by category"),
                coverage=coverage(db))


def inspect_map(db, args):
    filt, values = [], []
    for field in ('thread','turn'):
        value = getattr(args,field)
        if value:
            filt.append(field+'=?')
            values.append(value)
    where=' where '+' and '.join(filt) if filt else ''
    pagination=' limit ? offset ?'
    page=[args.limit,args.offset]
    if args.path:
        if args.node or filt:
            raise ValueError('Path inspection selects its own scope')
        if not db.execute('select 1 from node where id=?',(args.path,)).fetchone():
            raise ValueError('Unknown starting node')
        bases=('owner_asserted','owner_record','native_identity','native_call_id','registered_identity',
               'owner_runtime_id','same_thread_exact_digest','unique_directed_payload_match')
        q="with recursive reachable(id) as (select ? union select e.dst from edge e join reachable r on e.src=r.id where e.basis in ("+','.join('?'*len(bases))+")) "
        return dict(basis='forward identity and owner relationships; reachability does not measure a critical path',
                    nodes=db.execute(q+'select count(*) from reachable',(args.path,*bases)).fetchone()[0],
                    measured=dict(db.execute(q+'select '+TOTALS+' from calls join reachable using(id)',(args.path,*bases)).fetchone()))
    if args.node:
        if filt:
            raise ValueError('Node inspection selects its own scope')
        n=db.execute('select * from node where id=?', (args.node,)).fetchone()
        if not n:
            raise ValueError('Unknown node')
        result=dict(n)
        result['details']=json.loads(result['details'])
        incident=rows(db,'select src,dst,relation,basis from edge where src=? or dst=? order by relation,src,dst'+pagination,
                      [args.node,args.node,*page])
        return dict(node=result,incident_edges=incident)
    if args.view in ('coverage','audit'):
        if filt:
            raise ValueError('Coverage describes the complete frozen selection')
        return coverage(db) if args.view=='coverage' else interval_analysis(db)
    if args.view=='summary':
        return dict(measured=dict(db.execute('select '+TOTALS+' from calls'+where,values).fetchone()),
                    tool_pairs=db.execute("select count(*) from edge where relation='matched_return' and src in "
                                          "(select id from node"+where+')',values).fetchone()[0])
    groups={'day':'substr(at,1,10)','week':"date(at,'-6 days','weekday 1')",'peaks':'substr(at,1,10)',
            'threads':'thread','turns':'thread,turn','stages':'stage','configurations':'version,model,effort'}
    if args.view in groups:
        group=groups[args.view]
        order='sum(input) desc,'+group if args.view=='peaks' else group
        return rows(db,'select '+group+','+TOTALS+',avg(input) mean_input from calls'+where+
                    ' group by '+group+' order by '+order+pagination,values+page)
    if args.view=='calls':
        return rows(db,'select * from calls'+where+' order by at,thread,offset'+pagination,values+page)
    kinds={'operations':['operation','failure','recovery'], 'exposures':['input','exposure','compaction','integration','tool_return'],
           'configuration-history':['configuration','capability'],'workflow':['request','request_event','stage','assignment',
           'acceptance','verification','visit','integration','observation','evidence_reference'],'tools':['tool_request','tool_return'],
           'messages':['message_delivery'],'nodes':[]}
    if kinds[args.view]:
        filt.append('kind in ('+','.join('?'*len(kinds[args.view]))+')')
        values+=kinds[args.view]
    where=' where '+' and '.join(filt) if filt else ''
    result=rows(db,'select * from node'+where+' order by at,thread,offset,id'+pagination,values+page)
    for n in result:
        n['details']=json.loads(n['details'])
    return result


def compare(before, after):
    """Match logical responses by identity. Missing counters remain unknown."""
    def measured(db):
        return {r['id']:dict(r) for r in db.execute('select * from calls')}
    left,right=measured(before),measured(after)
    common=left.keys() & right.keys()
    added=right.keys()-left.keys()
    removed=left.keys()-right.keys()
    def totals(data, ids):
        out={'calls':len(ids)}
        for k in ('input','cached','uncached','output','reasoning'):
            vals=[data[i][k] for i in ids if data[i][k] is not None]
            out[k]=sum(vals) if vals or not ids else None
            if len(vals)!=len(ids):
                out[k+'_missing_calls']=len(ids)-len(vals)
        return out
    keys=('thread','turn','at','input','cached','output','reasoning')
    changed=sum(any(left[i][k]!=right[i][k] for k in keys) for i in common)
    return dict(before=totals(left,left),after=totals(right,right),common_responses=len(common),
                changed_common_measurements=changed,added=totals(right,added),removed=totals(left,removed))


def diagram(db, args):
    """Return bounded DOT with identifiers and numeric labels only."""
    data=rows(db,"select thread,turn,count(*) n,sum(input) input from calls group by thread,turn "
                 "order by thread,turn limit ? offset ?",(args.limit,args.offset))
    lines=['digraph workflow {','  rankdir=LR;']
    for group in data:
        t,u=group['thread'],group['turn']
        th=key('thread_view',t)
        turn=key('turn_view',t,u)
        lines.append('  '+json.dumps(th)+' [label='+json.dumps('Thread '+t)+'];')
        lines.append('  '+json.dumps(turn)+' [label='+json.dumps(f"Turn {u}\n{group['n']} responses, {group['input']} input")+'];')
        lines.append('  '+json.dumps(th)+' -> '+json.dumps(turn)+' [label="contains"];')
    lines.append('}')
    return '\n'.join(lines)


def main(argv):
    parser=argparse.ArgumentParser(prog='wb-usage',description=__doc__)
    subs=parser.add_subparsers(dest='command',required=True)
    for cmd in ('snapshot','map','inspect','compare','audit-delta'):
        sub=subs.add_parser(cmd)
        sub.add_argument('--workspace',type=Path,default=Path.cwd())
        sub.add_argument('--runtime',type=Path,default=Path(os.environ.get('CODEX_HOME',Path.home()/'.codex')))
        sub.add_argument('--policy',type=Path)
        sub.set_defaults(bindings=None)
        if cmd in ('snapshot','map'):
            sub.add_argument('--thread')
            sub.add_argument('--turn')
            sub.add_argument('--profile')
            sub.add_argument('--bindings',type=Path)
            sub.add_argument('--descendants',action='store_true')
            sub.add_argument('--retirement')
            sub.add_argument('--task',type=Path)
            sub.add_argument('--as-of',type=valid_time)
            for flag in ('--since','--until'):
                sub.add_argument(flag,type=lambda s:date.fromisoformat(s).isoformat())
            sub.add_argument('--visit-run',action='append',default=[],metavar='RECEIPT.JSON')
            sub.add_argument('--assignment',action='append',default=[],metavar='STATE.JSON')
            sub.add_argument('--request',action='append',default=[],metavar='RECORD.JSON')
            sub.add_argument('--evidence',action='append',default=[],metavar='OWNER.JSON')
            mode=sub.add_mutually_exclusive_group()
            mode.add_argument('--baseline',help='Reuse byte-identical source partitions from an earlier edition')
            mode.add_argument('--replay',help='Verify and rebuild exactly the earlier source byte cutoffs')
        elif cmd=='inspect':
            sub.add_argument('snapshot')
            sub.add_argument('--view',default='summary',choices=('summary','calls','nodes','threads','turns','stages',
                             'day','week','peaks','tools','coverage','operations','configuration-history','exposures',
                             'configurations','workflow','messages','audit','dot'))
            sub.add_argument('--thread')
            sub.add_argument('--turn')
            sub.add_argument('--node')
            sub.add_argument('--path',help='Aggregate distinct responses reachable through identity and owner edges')
            sub.add_argument('--limit',type=int,default=50)
            sub.add_argument('--offset',type=int,default=0)
        else:
            sub.add_argument('before')
            sub.add_argument('after')
    args=parser.parse_args(argv)
    try:
        workspace,runtime,policy=usage.policy_scope(args)
        building=args.command in ('snapshot','map')
        root=private_store(workspace,create=building)
        if building:
            if args.retirement and (not args.bindings or args.thread or args.turn or args.descendants or args.task):
                raise ValueError('Retirement selects its own scope and requires bindings')
            start,cpu=time.monotonic_ns(),time.process_time_ns()
            result=snapshot(args,workspace,runtime,policy,root)
            now=datetime.now(timezone.utc).isoformat()
            op=os.urandom(16).hex()
            ev=dict(kind='operation',id=op,owner='wb-usage',at=now,component=EDITION,category='map_build',
                    status='completed',target_edition=result['snapshot'],elapsed_ns=time.monotonic_ns()-start,
                    cpu_ns=time.process_time_ns()-cpu,items=result.get('parsed_threads',0)+result.get('reused_threads',0))
            # Linux reports KiB. Other platforms have different ru_maxrss conventions.
            import sys
            if sys.platform.startswith('linux'):
                ev['peak_rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            receipt=root/('run-'+op+'.json')
            with os.fdopen(os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as out:
                json.dump({'schema':'wb.monitor-evidence.v1','events':[ev]},out)
            result['run_receipt']=str(receipt)
        else:
            with ExitStack() as stack:
                def load(ident):
                    db,meta=open_snapshot(root,ident,workspace,runtime,policy)
                    stack.callback(db.close)
                    return db,meta
                if args.command=='inspect':
                    db,meta=load(args.snapshot)
                    if not 1<=args.limit<=1000 or args.offset<0:
                        raise ValueError('Page size must be 1..1000 and offset nonnegative')
                    if args.view=='dot':
                        if args.thread or args.turn or args.node:
                            raise ValueError('DOT uses the snapshot scope and requested page')
                        print(diagram(db,args))
                        return
                    result=dict(snapshot=args.snapshot,result=inspect_map(db,args))
                    if args.view=='coverage':
                        result['manifest']=meta
                else:
                    before,first=load(args.before)
                    after,last=load(args.after)
                    result=compare(before,after)
                    result.update(before_snapshot=args.before,after_snapshot=args.after,
                                  same_selection=first['selection']==last['selection'],
                                  same_owner_editions=first['owner_sources']==last['owner_sources'])
                    if args.command=='audit-delta':
                        result.update(before_analysis=interval_analysis(before),after_analysis=interval_analysis(after),
                                      earlier_scope=first['selection'],later_scope=last['selection'])
        print(encode(result))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as err:
        parser.exit(2,f'Monitoring unavailable: {err}\n')


def valid_time(value):
    out=usage.stamp(value)
    if not out:
        raise argparse.ArgumentTypeError('Expected timezone-qualified timestamp')
    return out
