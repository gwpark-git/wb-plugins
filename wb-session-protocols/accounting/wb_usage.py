"""Read-only, local analysis of registered native usage. No provider or hook."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

SCHEMA = 'wb.session-accounting.v1'
FIELDS = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens', 'total_tokens')
SAFE = re.compile(r'[A-Za-z0-9_.:/-]{1,160}\Z')
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z')
DEFAULTS = {'schema': 'wb.accounting-policy.v1', 'scope': 'workspace', 'include_descendant_directories': True}


def label(x):
    return x if isinstance(x, str) and SAFE.fullmatch(x) else None


def number(x):
    return x if type(x) is int and 0 <= x < 2**63 else None


def counts(raw):
    if not isinstance(raw, dict):
        return None
    data = {k: number(raw.get(k)) for k in FIELDS}
    if (data['input_tokens'] is None or any(k in raw and data[k] is None for k in FIELDS)
            or (data['cached_input_tokens'] or 0) > data['input_tokens']
            or (data['reasoning_output_tokens'] or 0) > raw.get('output_tokens', 2**63-1)):
        return None
    return data


def stamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc).isoformat(timespec='microseconds') if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def scoped_path(path):
    if '..' in path.parts or 'external_references' in path.parts or path.absolute() != path.resolve():
        raise ValueError('Unsafe input path')
    return path.absolute()


def open_rollout(root, path, thread):
    """Anchor all native reads at an explicitly selected runtime, including archive moves."""
    rel = path.relative_to(root)
    if (len(rel.parts) < 2 or rel.parts[0] not in ('sessions', 'archived_sessions')
            or any(p in ('.', '..', 'external_references') for p in rel.parts)
            or not rel.name.endswith('-' + thread + '.jsonl') or not rel.name.startswith('rollout-')):
        raise ValueError('Unrecognized indexed rollout path')
    directory_flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(root, directory_flags)
    try:
        for part in rel.parts[:-1]:
            child = os.open(part, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(rel.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError('Expected regular rollout')
    return os.fdopen(fd, 'rb')


def text_bytes(content):
    if isinstance(content, str):
        return len(content.encode())
    if isinstance(content, list):
        return sum(text_bytes(item.get('text')) for item in content if isinstance(item, dict))
    return 0


def allowance(limits, at):
    if not isinstance(limits, dict):
        return []
    rows = []
    for slot in ('primary', 'secondary'):
        w = limits.get(slot)
        if not isinstance(w, dict):
            continue
        percent = w.get('used_percent')
        if type(percent) not in (int, float) or not math.isfinite(percent) or not 0 <= percent <= 100:
            continue
        credits = limits.get('credits')
        credit_state = None
        if isinstance(credits, dict):
            credit_state = {k: credits.get(k) for k in ('has_credits','unlimited')
                            if type(credits.get(k)) is bool}
            balance = str(credits.get('balance',''))
            if re.fullmatch(r'\d{1,20}(?:\.\d{1,12})?', balance):
                credit_state['reported_balance'] = balance
        rows.append(dict(at=at, limit=label(limits.get('limit_id')), slot=slot,
                         minutes=number(w.get('window_minutes')), reset=number(w.get('resets_at')),
                         percent=percent, plan=label(limits.get('plan_type')), credits=credit_state))
    return rows


def read_thread(stream, thread, cwd, version, since=None, until=None, as_of=None, *, projection=None, end=None):
    """Return one fixed byte-cutoff projection. A native response proves turn ownership."""
    if end is None:
        end = os.fstat(stream.fileno()).st_size
    rows, limits, events, models, durations = {}, [], defaultdict(Counter), {}, {}
    lifecycle = defaultdict(list)
    byte_arrivals = defaultdict(list)
    service, turn_high = {}, {}
    tools_seen = set()
    diagnostics = Counter()
    base_bytes = provider = None
    turn = last = high = None
    verified = False
    rejected = set()
    while stream.tell() < end:
        offset = stream.tell()
        line = stream.readline(end-offset)
        if not line.endswith(b'\n'):
            diagnostics['partial_tail'] += 1
            break
        try:
            record = json.loads(line)
        except (ValueError, UnicodeError):
            diagnostics['invalid_json'] += 1
            continue
        if not isinstance(record, dict) or not isinstance(record.get('payload'), dict):
            continue
        at = stamp(record.get('timestamp'))
        if (as_of or until) and (not at or (as_of and at > as_of) or (until and at[:10] > until)):
            continue
        in_period = bool(at and (not since or at[:10] >= since))
        b = record['payload']
        kind, event = record.get('type'), b.get('type')
        if kind == 'session_meta':
            if b.get('id') == thread:
                if b.get('cwd') != cwd:
                    raise ValueError('Native workspace identity mismatch')
                verified = True
                version = label(b.get('cli_version')) or version
                provider = label(b.get('model_provider'))
                base = b.get('base_instructions')
                if isinstance(base, dict) and isinstance(base.get('text'),str):
                    base_bytes = text_bytes(base['text'])
            turn = last = None
        if not verified:
            continue
        if kind == 'event_msg' and event == 'thread_settings_applied' and b.get('thread_id') == thread:
            settings = b.get('thread_settings')
            if turn and isinstance(settings,dict):
                service[turn] = label(settings.get('service_tier'))
        if b.get('thread_id') not in (None, thread):
            if projection is not None and kind == 'token_usage_record':
                projection.foreign_prefix[label(b.get('turn_id'))] = offset
            diagnostics['foreign_usage'] += int(kind == 'token_usage_record')
            last = None
            continue
        if projection is not None and (in_period or kind == 'session_meta'):
            projection.observe(thread, turn, kind, event, b, at, offset)
        if kind == 'turn_context' or (kind == 'event_msg' and event == 'task_started'):
            turn = label(b.get('turn_id'))
            last = None
            if kind == 'turn_context' and turn:
                models[turn] = (label(b.get('model')), label(b.get('effort') or b.get('reasoning_effort')))
        elif kind == 'token_usage_record':
            response, turn = label(b.get('response_id')), label(b.get('turn_id'))
            raw = counts(b.get('usage'))
            last = None
            if not (b.get('thread_id') == thread and response and turn and raw and at):
                diagnostics['incomplete_usage'] += 1
                continue
            if response in rows:
                conflict = rows[response]['usage'] != raw or rows[response]['turn'] != turn
                diagnostics['conflicting_repeat' if conflict else 'repeated_response'] += 1
                if conflict:
                    rejected.add(response)
                continue
            total = counts(b.get('thread_token_usage'))
            if high and total:
                for key in FIELDS:
                    if None not in (high[key], total[key], raw[key]) and total[key]-high[key] != raw[key]:
                        diagnostics['counter_discontinuity_'+key] += 1
            elif not rows and total and total['input_tokens'] != raw['input_tokens']:
                diagnostics['nonzero_opening_baseline'] += 1
            high = total
            turn_total = counts(b.get('turn_token_usage'))
            prior_turn = turn_high.get(turn)
            if turn_total and prior_turn:
                for key in FIELDS:
                    if None not in (prior_turn[key],turn_total[key],raw[key]) and turn_total[key]-prior_turn[key] != raw[key]:
                        diagnostics['turn_counter_discontinuity_'+key] += 1
            turn_high[turn] = turn_total
            model, effort = models.get(turn,(None,None))
            last = dict(thread=thread, turn=turn, response=response, at=at, offset=offset,
                        model=label(b.get('model')) or model, effort=effort, version=version, provider_route=provider,
                        usage=raw, window=None, service_tier=service.get(turn))
            rows[response] = last
            if raw['total_tokens'] is not None and raw['output_tokens'] is not None and raw['total_tokens'] != raw['input_tokens'] + raw['output_tokens']:
                diagnostics['total_differs_from_input_plus_output'] += 1
        elif kind == 'event_msg' and event == 'token_count':
            info = b.get('info')
            if last and isinstance(info,dict) and counts(info.get('last_token_usage')) == last['usage']:
                window = number(info.get('model_context_window'))
                if window:
                    last['window'] = window
                at = stamp(record.get('timestamp'))
                if at:
                    for w in allowance(b.get('rate_limits'), at):
                        w.update(thread=thread, turn=last['turn'], response=last['response'], offset=offset)
                        limits.append(w)
            elif b.get('rate_limits'):
                diagnostics['unmatched_limit_snapshots'] += 1
        elif kind == 'response_item' and in_period:
            meta = b.get('internal_chat_message_metadata_passthrough')
            owner_turn = label(meta.get('turn_id')) if isinstance(meta,dict) else None
            event_turn = owner_turn or turn
            if not event_turn:
                continue
            if event in ('custom_tool_call', 'function_call'):
                call_id = label(b.get('call_id'))
                if call_id and (event_turn,call_id) not in tools_seen:
                    tools_seen.add((event_turn,call_id))
                    events[event_turn]['tool_calls'] += 1
                elif call_id:
                    diagnostics['repeated_tool_call'] += 1
                else:
                    diagnostics['unidentified_tool_call'] += 1
            elif event in ('function_call_output','custom_tool_call_output'):
                events[event_turn]['tool_output_bytes'] += text_bytes(b.get('output'))
            elif event == 'message' and b.get('role') in ('user','developer','system','assistant'):
                size = text_bytes(b.get('content'))
                events[event_turn][b['role']+'_message_bytes'] += size
                blocks = b.get('content')
                if isinstance(blocks,list):
                    for block in blocks:
                        text = block.get('text') if isinstance(block,dict) else None
                        if not isinstance(text,str):
                            continue
                        category = next((name for prefix,name in (
                            ('# AGENTS.md instructions','workspace_guidance'),
                            ('<permissions instructions>','runtime_instruction_bundle'),
                            ('<skills_instructions>','skill_catalog'),
                            ('This thread is explicitly bound to profile','profile_recovery'),
                            ('<environment_context>','environment')
                        ) if text.lstrip().startswith(prefix)), None)
                        if category:
                            size = text_bytes(text)
                            events[event_turn][category+'_bytes'] += size
                            byte_arrivals[event_turn].append((offset, category, size))
            elif event == 'additional_tools':
                events[event_turn]['tool_definition_records'] += 1
        elif kind == 'compacted' and turn:
            lifecycle[turn].append((offset, in_period))
        elif kind == 'event_msg' and event in ('error','turn_aborted','stream_error') and turn and in_period:
            events[turn][str(event)] += 1
        elif kind == 'event_msg' and event == 'task_complete' and label(b.get('turn_id')) and in_period:
            durations[b['turn_id']] = number(b.get('duration_ms'))
    if not verified:
        diagnostics['missing_identity'] += 1
    calls = [r for key,r in rows.items() if key not in rejected]
    if rejected:
        diagnostics['quarantined_responses'] = len(rejected)
    owned = {r['turn'] for r in calls}
    cuts = sorted(pos for t in owned for pos,_ in lifecycle[t])
    diagnostics['unattributed_failure_markers'] += sum(e[k] for t,e in events.items() if t not in owned for k in ('error','turn_aborted','stream_error'))
    # A same-turn, pre-compaction persistence scenario. Native cache allocation
    # to a component is unavailable. Byte-exposures are illustrative, never tokens.
    emission_offsets = defaultdict(list)
    for r in calls:
        emission_offsets[r['turn']].append(r['offset'])
    for t, offsets in emission_offsets.items():
        for pos, category, size in byte_arrivals[t]:
            stop = bisect_right(cuts,pos)
            bound = bisect_right(offsets,cuts[stop]) if stop < len(cuts) else len(offsets)
            events[t][category+'_possible_byte_exposures'] += size * max(0,bound-bisect_right(offsets,pos))
    i = 0
    for sequence, r in enumerate(calls):
        count = 0
        while i < len(cuts) and cuts[i] < r['offset']:
            i += 1
            count += 1
        r['after_compactions'] = count
        r['prior_input'] = calls[sequence-1]['usage']['input_tokens'] if sequence else None
        r['initial'] = sequence == 0
        r['model_changed'] = bool(sequence and r['model'] and calls[sequence-1]['model'] and r['model'] != calls[sequence-1]['model'])
        r['input_delta'] = r['usage']['input_tokens'] - r['prior_input'] if sequence else None
        r['input_window_fraction'] = r['usage']['input_tokens']/r['window'] if r['window'] else None
    return (calls, [w for w in limits if w.pop('response') not in rejected], {t: dict(events[t],compactions=sum(int(in_period) for _,in_period in lifecycle[t]),duration_ms=durations.get(t))
                            for t in owned}, diagnostics, end, base_bytes)


def index(runtime, workspace, recursive):
    path = scoped_path(runtime/'state_5.sqlite')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('pragma query_only=ON')
        db.execute('begin')
        rows = {}
        for thread, loc, cwd, version in db.execute('select id,rollout_path,cwd,cli_version from threads'):
            folder = Path(cwd)
            if (UUID.fullmatch(thread) and (folder == workspace or recursive and folder.is_relative_to(workspace))
                    and '..' not in folder.parts and 'external_references' not in folder.parts):
                rows[thread] = (Path(loc),cwd,label(version))
        tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        edges = dict(db.execute('select child_thread_id,parent_thread_id from thread_spawn_edges')) if 'thread_spawn_edges' in tables else {}
    return rows, edges


def descendants(roots, edges):
    children = defaultdict(list)
    for child,parent in edges.items():
        children[parent].append(child)
    result, stack = set(roots), list(roots)
    while stack:
        for child in children[stack.pop()]:
            if child not in result:
                result.add(child)
                stack.append(child)
    return result


def bindings(path):
    profiles, edges, intake, instances = {}, {}, set(), {}
    if path:
        raw = json.loads(scoped_path(path).read_bytes())
        for tid, data in raw.get('bindings',{}).items():
            if label(data.get('profile')):
                profiles[tid] = data['profile']
        for name,p in raw.get('managed_sessions_v1',{}).items():
            for tid,child in p['threads'].items():
                profiles[tid] = name
                parent = child.get('parent')
                if parent:
                    edges[tid] = parent['thread']
                    retiring = p['operations'].get(child.get('retirement'),{})
                    receipt = retiring.get('recognition',{})
                    instances[tid] = dict(state=child.get('state'),activation=child.get('activation'),
                                          retirement=child.get('retirement'),receiving_turn=receipt.get('turn'))
                    if receipt.get('turn'):
                        intake.add((parent['thread'],receipt['turn']))
    return profiles, edges, intake, instances


def aggregate(rows):
    n = len(rows)
    out = {'calls': n, 'threads': len({r['thread'] for r in rows}),
           'turns': len({(r['thread'],r['turn']) for r in rows})}
    for k in FIELDS:
        vals = [r['usage'][k] for r in rows if r['usage'][k] is not None]
        out[k] = sum(vals) if vals else None
        if len(vals) < n:
            out[k+'_missing_calls'] = n-len(vals)
    paired = [r['usage'] for r in rows if r['usage']['cached_input_tokens'] is not None]
    denom = sum(u['input_tokens'] for u in paired)
    cache = sum(u['cached_input_tokens'] for u in paired)
    out.update(uncached_input_tokens=denom-cache if paired else None,
               cached_fraction=cache/denom if denom else None)
    return out


def grouped(rows, key):
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return {k:aggregate(g) for k,g in sorted(groups.items())}


def studio_overlap(path, allowed, calls, since, until, as_of, turn, parent_turn):
    """Compare retained Studio rows only; older cumulative checkpoints overlap."""
    query = """
        SELECT json_extract(payload,'$.thread'), json_extract(j.value,'$.response_id'),
               json_extract(j.value,'$.turn_id'), json_extract(j.value,'$.usage_at'),
               json_extract(j.value,'$.input_tokens'), json_extract(j.value,'$.cached_input_tokens'),
               json_extract(j.value,'$.output_tokens')
        FROM native_checkpoints, json_each(payload,'$.context_usage.calls') AS j
        WHERE json_extract(payload,'$.identity_verified') = 1
              AND json_extract(payload,'$.context_usage.schema_version') = 1
    """
    lookup = {(r['thread'],r['response']):r for r in calls}
    seen = set()
    quality = Counter()
    retained_only = []
    with sqlite3.connect(scoped_path(path).as_uri()+'?mode=ro', uri=True) as db:
        db.execute('pragma query_only=ON')
        for tid,response,tid_turn,at,inp,cache,out in db.execute(query):
            at = stamp(at)
            if (tid not in allowed or not label(response) or not label(tid_turn) or not at
                    or since and at[:10] < since or until and at[:10] > until or as_of and at > as_of
                    or turn and tid_turn != turn or parent_turn and tid == parent_turn[0] and tid_turn != parent_turn[1]):
                continue
            key = (tid,response)
            if key in seen:
                quality['repeated_key'] += 1
                continue
            seen.add(key)
            fields = ('input_tokens','cached_input_tokens','output_tokens')
            values = counts({k:v for k,v in zip(fields,(inp,cache,out)) if v is not None})
            if not values:
                quality['invalid'] += 1
            elif key in lookup:
                row = lookup[key]
                matched = row['turn'] == tid_turn and all(row['usage'][k] == values[k] for k in fields)
                quality['matched' if matched else 'conflict'] += 1
            else:
                retained_only.append(dict(thread=tid,turn=tid_turn,response=response,at=at,usage=values))
    return dict(checked_unique=len(seen),disposition=dict(quality),
                retained_only=aggregate(retained_only), retained_only_calls=retained_only)


def api_observations(workspace, path, args):
    """Read only explicitly registered independent Responses Session journals."""
    registered = json.loads(scoped_path(path).read_bytes()).get('runtime_sessions',{})
    calls, quality, sources = {}, Counter(), {}
    rejected = set()
    for sid, spec in registered.items():
        if not UUID.fullmatch(sid) or spec.get('runtime') != 'openai-responses' or args.profile and args.profile != spec.get('profile'):
            continue
        folder = workspace/spec['work_dir']
        if not folder.is_relative_to(workspace) or folder.name != sid:
            raise ValueError('API journal registration outside assigned Session')
        try:
            journal = scoped_path(folder/'events.jsonl')
            with journal.open('rb') as stream:
                size = os.fstat(stream.fileno()).st_size
                sources[sid] = {'bytes_read':size, 'profile':label(spec.get('profile'))}
                bound = False
                while stream.tell() < size:
                    offset = stream.tell()
                    line = stream.readline(size-offset)
                    if not line.endswith(b'\n'):
                        quality['partial_tail'] += 1
                        break
                    try:
                        item = json.loads(line)
                    except (ValueError,UnicodeError):
                        quality['invalid_json'] += 1
                        continue
                    if not isinstance(item,dict):
                        continue
                    k,at = item.get('kind'),stamp(item.get('at'))
                    if k == 'session_bound':
                        bound = item.get('session') == sid and item.get('profile') == spec.get('profile')
                    if (not bound or not at or args.since and at[:10] < args.since or args.until and at[:10] > args.until
                            or args.as_of and at > args.as_of):
                        continue
                    if k in ('model_started','model_interrupted','model_error','context_tokens_counted'):
                        quality[k] += 1
                    if k != 'model_finished':
                        continue
                    u = item.get('usage')
                    response = label(item.get('response_id'))
                    raw = counts({native:u[key] for native,key in zip(FIELDS,('input','cached_input','output','reasoning','total'))
                                  if u.get(key) is not None}) if isinstance(u,dict) else None
                    if not response or not raw:
                        quality['incomplete_finished'] += 1
                        continue
                    key = (sid,response)
                    if key in calls:
                        if calls[key]['usage'] != raw:
                            rejected.add(key)
                        quality['repeated_response'] += 1
                        continue
                    calls[key] = dict(thread=sid,turn=None,response=response,at=at,offset=offset,
                                      model=label(item.get('model')),usage=raw)
                if not bound:
                    quality['missing_session_identity'] += 1
        except FileNotFoundError:
            quality['missing_journal'] += 1
    rows = [r for key,r in calls.items() if key not in rejected]
    quality['conflicting_responses'] = len(rejected)
    result = aggregate(rows)
    result['runtime_sessions'] = result.pop('threads')
    result['turns'] = None
    return dict(usage=result,events=dict(quality),sources=sources,**({'calls':rows} if args.detail else {}))


def task_members(path, workspace):
    if not path:
        return None
    if not scoped_path(path).is_relative_to(workspace):
        raise ValueError('Task manifest must belong to selected workspace')
    data = json.loads(path.read_bytes())
    if not isinstance(data,dict) or data.get('schema') != 'wb.accounting-task.v1' or not isinstance(data.get('turns'),list):
        raise ValueError('Expected versioned task turn list')
    pairs = {}
    for entry in data['turns']:
        if not isinstance(entry,dict) or not UUID.fullmatch(str(entry.get('thread'))) or not label(entry.get('turn')):
            raise ValueError('Task entry requires an exact Thread and Turn')
        key = (entry['thread'],entry['turn'])
        if key in pairs:
            raise ValueError('A Turn can appear once per task')
        pairs[key] = {k:label(entry.get(k)) or 'unattributed' for k in ('stage','component')}
    if not pairs:
        raise ValueError('Task manifest contains no Turns')
    return pairs


def policy_scope(args):
    workspace, runtime = scoped_path(args.workspace), scoped_path(args.runtime)
    policy_path = args.policy
    if policy_path is None:
        workspace_policy = scoped_path(workspace/'.codex/resource-accounting.json')
        if workspace_policy.is_file():
            policy_path = workspace_policy
    policy = json.loads(scoped_path(policy_path).read_bytes()) if policy_path else DEFAULTS
    if (set(policy) != set(DEFAULTS) or policy['schema'] != DEFAULTS['schema'] or policy['scope'] != 'workspace'
            or type(policy['include_descendant_directories']) is not bool):
        raise ValueError('Unsupported accounting policy')
    if args.bindings and not scoped_path(args.bindings).is_relative_to(workspace):
        raise ValueError('Bindings must belong to selected workspace')
    return workspace, runtime, policy


def native_scope(args, workspace, runtime, policy):
    indexed, edges = index(runtime,workspace,policy['include_descendant_directories'])
    profiles, managed, intake, instances = bindings(args.bindings)
    conflicts = {c for c,p in managed.items() if c in edges and edges[c] != p}
    edges.update(managed)
    for c in conflicts:
        del edges[c]
    task = task_members(getattr(args,'task',None),workspace)
    roots = set(indexed)
    if args.profile:
        if not args.bindings:
            raise ValueError('--profile needs explicit --bindings')
        roots = {t for t in roots if profiles.get(t) == args.profile}
    retirement_child = parent_turn = None
    if args.retirement:
        matches = [t for t,inst in instances.items() if inst['retirement'] == args.retirement and t in roots]
        if len(matches) != 1:
            raise ValueError('Retirement must match exactly one indexed managed instance in selected workspace')
        retirement_child = matches[0]
        if retirement_child in conflicts:
            raise ValueError('Conflicting managed and native parent identity')
        roots = {retirement_child}
        parent_turn = (managed[retirement_child], instances[retirement_child]['receiving_turn'])
    if args.thread:
        if args.thread not in roots:
            raise ValueError('Selected Thread unavailable in workspace/Profile')
        roots = {args.thread}
    scoped_edges = {child:parent for child,parent in edges.items() if child in indexed and parent in indexed}
    allowed = (descendants(roots,scoped_edges) if args.descendants else roots) & indexed.keys()
    if parent_turn and parent_turn[1] and parent_turn[0] in indexed:
        allowed.add(parent_turn[0])
    if task is not None:
        allowed &= {t for t,_ in task}
    return indexed, edges, profiles, intake, instances, conflicts, task, roots, retirement_child, parent_turn, allowed


def report(args):
    workspace, runtime, policy = policy_scope(args)
    api = api_observations(workspace,args.bindings,args) if getattr(args,'api',False) else None
    if api is not None and getattr(args,'view',None) == 'api':
        return dict(schema=SCHEMA,api=api,coverage={'registered_sources':len(api['sources'])},
                    range={'since':args.since,'until':args.until,'as_of':args.as_of})
    (indexed, edges, profiles, intake, instances, conflicts, task, roots, retirement_child,
     parent_turn, allowed) = native_scope(args, workspace, runtime, policy)
    calls, windows, turns, sources = [], defaultdict(list), {}, {}
    quality = Counter()
    for tid in sorted(allowed):
        path,cwd,version = indexed[tid]
        try:
            with open_rollout(runtime,path,tid) as stream:
                rows, limits, activities, quality_one, cutoff, base = read_thread(stream,tid,cwd,version,args.since,args.until,args.as_of)
        except (OSError,ValueError) as err:
            sources[tid] = {'unavailable':type(err).__name__}
            quality['unreadable_sources'] += 1
            continue
        sources[tid] = dict(bytes_read=cutoff, path=str(path.relative_to(runtime)),
                            base_instruction_bytes=base, diagnostics=dict(quality_one))
        quality.update(quality_one)
        def selected(at):
            return (not args.since or at[:10] >= args.since) and (not args.until or at[:10] <= args.until) and (not args.as_of or at <= args.as_of)
        selected_rows = [r for r in rows if selected(r['at']) and (not args.turn or r['turn']==args.turn)]
        if task is not None:
            selected_rows = [r for r in selected_rows if (tid,r['turn']) in task]
        if parent_turn and tid == parent_turn[0]:
            selected_rows = [r for r in selected_rows if r['turn'] == parent_turn[1]]
        calls.extend(selected_rows)
        for t in {r['turn'] for r in selected_rows}:
            turns[(tid,t)] = activities[t]
        for w in limits:
            if (selected(w['at']) and (task is None or (tid,w['turn']) in task) and (not args.turn or w['turn'] == args.turn)
                    and (not parent_turn or tid != parent_turn[0] or w['turn'] == parent_turn[1])):
                key = (w['limit'],w['slot'],w['minutes'],w['reset'],w['plan'])
                windows[key].append(w)
    calls.sort(key=lambda r:(r['at'],r['thread'],r['offset']))
    allowance_history = []
    for values in windows.values():
        values.sort(key=lambda w:w['at'])
        previous = None
        for w in values:
            state = (w['percent'],w['credits'])
            if state != previous:
                allowance_history.append(dict(w,last_at=w['at'],observations=1))
                previous = state
            else:
                allowance_history[-1].update(last_at=w['at'], observations=allowance_history[-1]['observations']+1,
                                             last_source={'thread':w['thread'],'offset':w['offset']})
    first, after = [r for r in calls if r['initial']], [r for r in calls if r['after_compactions']]
    turn_groups = defaultdict(list)
    for r in calls:
        turn_groups[(r['thread'],r['turn'])].append(r)
    activity = Counter()
    for a in turns.values():
        activity.update({k:v for k,v in a.items() if v is not None})
    output = dict(schema=SCHEMA, measured=aggregate(calls), coverage=dict(selected_threads=len(allowed),
                  diagnostics=dict(quality),conflicting_parent_edges=len(conflicts)),
                  day=grouped(calls,lambda r:r['at'][:10]),week=grouped(calls,lambda r:date.fromisoformat(r['at'][:10]).strftime('%G-W%V')),
                  configurations=grouped(calls,lambda r:' / '.join(str(r[k] or 'unknown') for k in ('version','model','effort'))),
                  role=grouped(calls,lambda r:'child' if r['thread'] in edges else 'no_observed_parent'),
                  phase={'first_observed':aggregate(first),'after_compaction':aggregate(after),
                         'first_observed_child':aggregate([r for r in first if r['thread'] in edges]),
                         'after_model_change':aggregate([r for r in calls if r['model_changed']]),
                         'subsequent_observed':aggregate([r for r in calls if not r['initial']]),
                         'parent_integration_turn':aggregate([r for r in calls if (r['thread'],r['turn']) in intake])},
                  exclusive_roots=aggregate([r for r in calls if r['thread'] in roots]),
                  activity=dict(activity),
                  allowance=sorted(allowance_history,key=lambda w:w['at']),
                  occupancy=None, billing=None, sources=sources,
                  profile=grouped(calls,lambda r:profiles.get(r['thread'],'unattributed')))
    ranked = sorted((r for r in calls if r['usage']['cached_input_tokens'] is not None),
                    key=lambda r:r['usage']['input_tokens']-r['usage']['cached_input_tokens'], reverse=True)
    output['largest_uncached'] = [{k:r[k] for k in ('thread','turn','response','at','usage')} for r in ranked[:10]]
    if task is not None:
        output['task'] = dict(usage=output['measured'], declared_turns=len(task), observed_turns=len(turn_groups),
                              **{k:grouped(calls,lambda r:task[(r['thread'],r['turn'])][k])
                                 for k in ('stage','component')})
    if api is not None:
        output['api'] = api
    if args.studio_db:
        if not scoped_path(args.studio_db).is_relative_to(workspace):
            raise ValueError('Studio snapshot must belong to selected workspace')
        output['studio'] = studio_overlap(args.studio_db,allowed,calls,args.since,args.until,args.as_of,args.turn,parent_turn)
    if retirement_child:
        output['instance'] = dict(instances[retirement_child],thread=retirement_child,
                                  direct=output['exclusive_roots'], main_turn=output['phase']['parent_integration_turn'])
    output['range'] = {'first_response':calls[0]['at'] if calls else None, 'last_response':calls[-1]['at'] if calls else None,
                       'as_of':args.as_of, 'since':args.since,'until':args.until}
    if args.detail:
        output.update(calls=calls,turns=[dict(thread=t,turn=u,usage=aggregate(turn_groups[(t,u)]),**a) for (t,u),a in sorted(turns.items())],
                      threads=grouped(calls,lambda r:r['thread']),
                      instances={t:inst for t,inst in instances.items() if t in allowed},
                      parents={t:p for t,p in edges.items() if t in allowed})
    if calls:
        last=calls[-1]
        output['latest'] = dict(last,input_window_fraction=last['usage']['input_tokens']/last['window'] if last['window'] else None)
    return output


def main():
    if sys.argv[1:2] and sys.argv[1] in ("snapshot", "map", "inspect", "compare", "audit-delta"):
        from wb_monitor import main as monitor_main
        return monitor_main(sys.argv[1:])
    parser = argparse.ArgumentParser(description=__doc__, epilog="Workflow monitoring: wb-usage snapshot|map|inspect|compare|audit-delta --help")
    parser.add_argument('--workspace', type=Path, default=Path.cwd())
    parser.add_argument('--runtime', type=Path, default=Path(os.environ.get('CODEX_HOME',Path.home()/'.codex')))
    parser.add_argument('--policy',type=Path,help='Operator-selected workspace policy JSON')
    parser.add_argument('--api',action='store_true',help='Also inspect registered wb-python API journals as a separate domain')
    parser.add_argument('--studio-db',type=Path,help='Optional authorized local Studio checkpoint database for reconciliation')
    parser.add_argument('--bindings',type=Path,help='Optional authorized Profile bindings and managed owner records')
    parser.add_argument('--thread',help='Exact native thread UUID')
    parser.add_argument('--profile',help='Explicitly bound Profile')
    parser.add_argument('--descendants',action='store_true',help='Include distinct reachable threads within workspace')
    parser.add_argument('--task',type=Path,help='Operator-selected exact native Turn membership manifest')
    parser.add_argument('--retirement',help='Managed retirement operation from supplied bindings; includes receiving Main turn separately')
    parser.add_argument('--as-of',help='UTC or timezone-qualified timestamp cutoff')
    parser.add_argument('--turn',help='Only responses attributed to this turn')
    for option in ('--since','--until'):
        parser.add_argument(option,type=lambda s:date.fromisoformat(s).isoformat(),help='Inclusive UTC date')
    parser.add_argument('--detail',action='store_true',help='Include individual numeric records and source offsets')
    parser.add_argument('--view',choices=('measured','latest','day','week','allowance','phase','configurations','profile','task','api','studio','instance','largest_uncached','all'),
                        default='measured',help='Default prints a compact token summary; all includes provenance and requested detail')
    args=parser.parse_args()
    if args.detail:
        args.view='all'
    if args.as_of:
        args.as_of = stamp(args.as_of)
        if args.as_of is None:
            parser.error('--as-of requires a timezone-qualified timestamp')
    if args.task and (args.api or args.retirement or args.studio_db) or args.view == 'task' and not args.task:
        parser.error('Task reports require a task manifest and native event scope')
    if args.view == 'api':
        args.api = True
    if args.api and (not args.bindings or args.thread or args.turn or args.retirement):
        parser.error('API journal observation requires --bindings and a workspace or Profile scope')
    if args.view == 'studio' and not args.studio_db or args.view == 'instance' and not args.retirement:
        parser.error('Select --studio-db for the studio view, or --retirement for the instance view')
    if args.retirement and (args.thread or args.turn or args.descendants or not args.bindings):
        parser.error('--retirement requires --bindings and selects its own child and receiving turn')
    if args.since and args.until and args.since > args.until:
        parser.error('Invalid date interval')
    try:
        result=report(args)
    except (OSError, ValueError, sqlite3.Error) as err:
        parser.exit(2, f'Accounting unavailable: {err}\n')
    if args.view != 'all':
        result = {k:result.get(k) for k in ('schema','range','coverage',args.view)}
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__ == '__main__':
    main()
