"""Metadata projections for the optional local accounting index."""
from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
import json

from wb_usage import label, text_bytes


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def key(kind, *identity):
    return kind + ':' + digest(encode(identity).encode())


def node(kind, ident, thread=None, turn=None, at=None, offset=None, **details):
    return dict(id=ident, kind=kind, thread=thread, turn=turn, at=at, offset=offset, details=details)


def edge(src, dst, relation, basis):
    return dict(src=src, dst=dst, relation=relation, basis=basis)


class Observation:
    """Holds only numeric activity, scoped identifiers and selected content matches."""
    def __init__(self, domain, requests, receipts=()):
        self.domain = domain
        self.requests = requests
        self.receipts = receipts
        self.events = []
        self.alias = None
        self.own = False
        self.boundaries = defaultdict(list)
        self.foreign_prefix = {}

    def observe(self, thread, turn, kind, event, data, at, offset):
        if kind == 'session_meta':
            if data.get('id') == thread:
                self.own = True
                self.alias = label(data.get('agent_path'))
            return
        if not self.own:
            return
        if kind == 'token_usage_record' and data.get('thread_id') == thread:
            self.boundaries[label(data.get('turn_id'))].append(offset)
            return
        meta = data.get('internal_chat_message_metadata_passthrough')
        if isinstance(meta, dict):
            turn = label(meta.get('turn_id')) or turn
        if not turn or not at:
            return
        details = {}
        if kind == 'compacted':
            category = 'compaction'
        elif kind == 'event_msg' and event in ('error', 'stream_error', 'turn_aborted'):
            category, details = 'failure', {'reason': event}
        elif kind != 'response_item':
            return
        elif event in ('custom_tool_call', 'function_call'):
            category = 'tool_request'
            details = dict(call_id=label(data.get('call_id')), tool=label(data.get('name')))
            if details['tool'] in ('send_message','followup_task') and isinstance(data.get('arguments'),str):
                try:
                    args=json.loads(data['arguments'])
                except ValueError:
                    args=None
                if isinstance(args,dict) and label(args.get('target')):
                    sender=self.alias or '/root'
                    target=args['target']
                    recipient=target if target.startswith('/') else sender+'/'+target
                    details.update(sender=sender,recipient=recipient)
                    if details['tool']=='send_message' and isinstance(args.get('message'),str):
                        details['match_id']=key('mail',self.domain,sender,recipient,args['message'])

        elif event in ('function_call_output', 'custom_tool_call_output'):
            category = 'tool_return'
            output=data.get('output')
            details = dict(call_id=label(data.get('call_id')), bytes=text_bytes(output))
            if self.receipts:
                if isinstance(output,list):
                    output=' '.join(b['text'] for b in output if isinstance(b,dict) and isinstance(b.get('text'),str))
                if isinstance(output,str):
                    details['receipt_matches']=[ident for ident,fields in self.receipts if all(f in output for f in fields)]

        elif event == 'agent_message':
            category = 'message_delivery'
            details = dict(sender=label(data.get('author')), recipient=label(data.get('recipient')))
            content=data.get('content')
            if isinstance(content,list) and len(content)>1 and isinstance(content[1],dict):
                payload=content[1].get('encrypted_content') or content[1].get('text')
                if isinstance(payload,str) and details['recipient']==(self.alias or '/root'):
                    details['match_id']=key('mail',self.domain,details['sender'],details['recipient'],payload)

        elif event == 'message' and data.get('role') in ('user', 'developer', 'system'):
            content = data.get('content')
            if not isinstance(content, list):
                return
            for index, block in enumerate(content):
                if not isinstance(block, dict) or not isinstance(block.get('text'), str):
                    continue
                text = block['text']
                matches = self.requests.get((thread, digest(text.encode())), []) if self.requests else []
                prefix = text.lstrip()
                exposure = next((name for marker, name in (
                    ('# AGENTS.md instructions', 'workspace_guidance'), ('<skills_instructions>', 'skill_catalog'),
                    ('This thread is explicitly bound to profile', 'profile_recovery'),
                    ('<environment_context>', 'environment'), ('<permissions instructions>', 'runtime_instructions')
                ) if prefix.startswith(marker)), None)
                if matches or exposure:
                    ident = key('input', self.domain, thread, offset, index)
                    self.events.append(node('input', ident, thread, turn, at, offset,
                                            category=exposure or 'request_input', bytes=len(text.encode()),
                                            request_candidates=sorted(matches), status='recorded_input_item',
                                            supplied_block_sha256=digest(text.encode()) if exposure else None,
                                            size_basis='utf8_bytes'))
            return
        else:
            return
        ident = key(category, self.domain, thread, offset)
        self.events.append(node(category, ident, thread, turn, at, offset, **details))

    def partition(self, thread, calls, activities, task, profile, instance):
        nodes, edges = [], []
        by_turn = defaultdict(list)
        for r in calls:
            by_turn[r['turn']].append(r)
        th = key('thread', self.domain, thread)
        nodes.append(node('thread', th, thread, profile_at_read=profile, agent_path=self.alias,
                          instance_at_read=instance))
        selected = defaultdict(list)
        for item in self.events:
            if item['turn'] in by_turn and item['offset'] > self.foreign_prefix.get(item['turn'], -1):
                selected[item['turn']].append(item)
        quality = defaultdict(int)
        for turn, rows in sorted(by_turn.items()):
            turn_key = key('turn', self.domain, thread, turn)
            membership = task.get((thread, turn), {}) if task else {}
            nodes.append(node('turn', turn_key, thread, turn, activity=activities.get(turn, {}), **membership))
            edges.append(edge(th, turn_key, 'has_turn', 'native_identity'))
            responses = {}
            prev = None
            for row in sorted(rows, key=lambda x: x['offset']):
                rid = key('response', self.domain, thread, row['response'])
                responses[row['offset']] = rid
                nodes.append(node('response', rid, thread, turn, row['at'], row['offset'],
                                  **{k: row[k] for k in ('response', 'model', 'effort', 'version', 'usage',
                                       'provider_route', 'window', 'input_window_fraction', 'after_compactions',
                                       'initial', 'input_delta', 'service_tier')}, **membership))
                edges.append(edge(turn_key, rid, 'contains', 'native_identity'))
                if prev:
                    edges.append(edge(prev, rid, 'next_in_turn', 'temporal'))
                prev = rid
            issues, returns = defaultdict(list), defaultdict(list)
            boundaries = self.boundaries[turn]
            for item in selected[turn]:
                nodes.append(item)
                eid, kind, info = item['id'], item['kind'], item['details']
                edges.append(edge(turn_key, eid, 'observed_in', 'native_turn_boundary'))
                idx = bisect_right(boundaries, item['offset'])
                following = responses.get(boundaries[idx]) if idx < len(boundaries) else None
                if kind in ('tool_request', 'tool_return'):
                    if info['call_id']:
                        (issues if kind == 'tool_request' else returns)[info['call_id']].append(item)
                    else:
                        quality['missing_tool_id'] += 1
                if following:
                    if kind == 'tool_request':
                        edges.append(edge(following, eid, 'issued', 'reconstructed_response_boundary'))
                    else:
                        edges.append(edge(eid, following, 'available_before', 'temporal'))
            for cid in sorted(issues.keys() | returns.keys()):
                left, right = issues[cid], returns[cid]
                if len(left) == len(right) == 1 and left[0]['offset'] < right[0]['offset']:
                    edges.append(edge(left[0]['id'], right[0]['id'], 'matched_return', 'native_call_id'))
                else:
                    quality['ambiguous_or_unpaired_tool_id'] += 1
        return dict(nodes=nodes, edges=edges, quality=dict(quality))
