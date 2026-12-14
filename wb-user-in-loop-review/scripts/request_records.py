#!/usr/bin/env python3
"""Finite local request records; no native-log discovery, network or execution.

Original UTF8 bytes and record metadata are create-only. Events append; the
manifest is a disposable projection. This is not an ACL against the same user.

"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

VERSION = '0.2.5'
MANIFEST_SCHEMA = 'wb.user-requests.v1'
STATES = {'received', 'queued', 'in_progress', 'implemented', 'verified',
          'blocked', 'deferred', 'completed', 'cancelled'}
REQUEST_ID = re.compile(r'R-[0-9a-f]{20}\Z')
MAX_RAW = 8_000_000
MAX_RECORDS = 10_000
MAX_HISTORY = 16_000_000
MAX_MANIFEST = 32_000_000


class Refusal(ValueError):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)


def require(condition, code, message):
    if not condition:
        raise Refusal(code, message)


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


# Constrain request record text, then reject excluded paths before resolving any explicit input.
def string(value, maximum, *, nullable=False, empty=False):
    require(nullable and value is None or isinstance(value, str) and
            (empty or bool(value.strip())) and len(value) <= maximum,
            'invalid_input', 'A bounded text field is required.')
    return value


def absolute(value, exclusions=()):
    require(isinstance(value, str) and value and not any(ord(c) < 32 for c in value)
            and '\\' not in value and '..' not in value.split('/'),
            'path_denied', 'Literal parent/control/backslash path components are refused.')
    result = Path(os.path.abspath(value))
    require(not any(result == p or result.is_relative_to(p) for p in exclusions),
            'excluded_path', 'The selected path is excluded.')
    return result


@contextmanager
def directory(path, *, create_last=False):
    """Hold nofollow directory descriptors; create only an explicit final root."""
    descriptor = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(path.parts[1:]):
            if create_last and index == len(path.parts) - 2:
                try:
                    os.mkdir(part, 0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


# Read only a bounded regular file through the stored directory descriptor. Record creation is exclusive.
def read_file(descriptor, name, limit):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
                'file_denied', 'A bounded single-link regular file is required.')
        with os.fdopen(os.dup(fd), 'rb') as stream:
            raw = stream.read(limit + 1)
        require(len(raw) <= limit, 'capacity', 'The file exceeds its declared byte bound.')
        return raw
    finally:
        os.close(fd)


def supplied_file(value, limit, exclusions):
    path = absolute(value, exclusions)
    with directory(path.parent) as descriptor:
        return read_file(descriptor, path.name, limit)


def new_file(descriptor, name, raw):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=descriptor)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
        os.fchmod(stream.fileno(), 0o444)
    os.fsync(descriptor)


def json_input(raw):
    try:
        value = json.loads(raw)
        encode(value)
    except (ValueError, TypeError, UnicodeError):
        raise Refusal('invalid_json', 'Bounded finite UTF8 JSON is required.') from None
    require(isinstance(value, dict), 'invalid_json', 'A JSON object is required.')
    return value


# Validate the source role, Thread identity and exact capture provenance separately from agent interpretation.
def source_metadata(value):
    require(set(value) <= {'schema', 'source', 'language', 'historical', 'provenance_note'},
            'invalid_input', 'Unknown capture metadata field.')
    require(value.get('schema', 'wb.user-request.capture.v1') == 'wb.user-request.capture.v1',
            'invalid_input', 'Unsupported capture metadata schema.')
    source = value.get('source')
    require(isinstance(source, dict) and set(source) <=
            {'key', 'kind', 'role', 'thread_id', 'timestamp', 'order', 'locator'},
            'invalid_input', 'An explicit source object is required.')
    require(source.get('role') == 'user', 'source_role', 'Only explicitly captured user source is accepted.')
    source = {'key': string(source.get('key'), 512), 'kind': string(source.get('kind'), 80),
              'role': 'user', 'thread_id': string(source.get('thread_id'), 200, nullable=True),
              'timestamp': string(source.get('timestamp'), 200, nullable=True),
              'order': source.get('order'), 'locator': string(source.get('locator'), 2_000, nullable=True)}
    require(source['order'] is None or type(source['order']) is int and source['order'] >= 0,
            'invalid_input', 'Source order is a nonnegative integer or explicit null.')
    language = value.get('language', 'und')
    require(isinstance(language, str) and re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8})*', language),
            'invalid_input', 'Use an explicit language code or und.')
    historical = value.get('historical', False)
    require(type(historical) is bool, 'invalid_input', 'historical must be explicit boolean data.')
    return {'source': source, 'language': language, 'historical': historical,
            'provenance_note': string(value.get('provenance_note', ''), 4_000, empty=True)}


# Validate an event's state, evidence routes and response language before appending it to the original request.
def event_input(value, language):
    allowed = {'schema', 'actor', 'status', 'treatment', 'outcome', 'incomplete_reason',
               'evidence', 'response', 'notification', 'queue_order', 'depends_on', 'verification_scope'}
    require(set(value) <= allowed and value.get('schema', 'wb.user-request.event-input.v1') ==
            'wb.user-request.event-input.v1', 'invalid_input', 'Unknown event field/schema.')
    state = value.get('status')
    require(state in STATES, 'invalid_status', 'An explicit supported request status is required.')
    evidence = value.get('evidence', [])
    require(isinstance(evidence, list) and len(evidence) <= 100, 'invalid_input', 'Bounded evidence list required.')
    for item in evidence:
        require(isinstance(item, dict) and set(item) <= {'kind', 'locator', 'description', 'sha256'}
                and item.get('kind') in {'source', 'artifact', 'behavior', 'receipt', 'decision', 'other'},
                'invalid_input', 'Evidence needs its actual kind and locator.')
        string(item.get('locator'), 4_000)
        string(item.get('description', ''), 4_000, empty=True)
        require('sha256' not in item or re.fullmatch(r'[0-9a-f]{64}', item['sha256'] or ''),
                'invalid_input', 'Evidence hash must be an explicitly supplied SHA256.')
    response = value.get('response', {'language': language, 'text': ''})
    require(isinstance(response, dict) and set(response) == {'language', 'text'},
            'invalid_input', 'Response is separate language/text agent data.')
    string(response['language'], 40)
    string(response['text'], 64_000, empty=True)
    require(language == 'und' or response['language'] == language,
            'response_language', 'Use the request language for its disposition.')
    notification = value.get('notification', {'delivered': False, 'locator': None})
    require(isinstance(notification, dict) and set(notification) == {'delivered', 'locator'}
            and type(notification['delivered']) is bool, 'invalid_input', 'Explicit notification disposition required.')
    string(notification['locator'], 4_000, nullable=True)
    require(not notification['delivered'] or bool(notification['locator']),
            'invalid_input', 'A claimed delivered notice needs its actual locator.')
    order = value.get('queue_order')
    require(order is None or type(order) is int and order > 0,
            'invalid_input', 'Queue order is positive plan metadata, not an execution claim.')
    dependencies = value.get('depends_on')
    require(dependencies is None or isinstance(dependencies, list) and len(dependencies) <= 100
            and len(set(dependencies)) == len(dependencies)
            and all(isinstance(v, str) and REQUEST_ID.fullmatch(v) for v in dependencies),
            'invalid_input', 'Dependencies require unique stable request IDs.')
    result = {'actor': string(value.get('actor'), 200), 'status': state,
              'treatment': string(value.get('treatment'), 64_000),
              'outcome': string(value.get('outcome', ''), 64_000, empty=True),
              'incomplete_reason': string(value.get('incomplete_reason'), 8_000, nullable=True),
              'evidence': evidence, 'response': response, 'notification': notification,
              'queue_order': order, 'depends_on': dependencies,
              'verification_scope': string(value.get('verification_scope'), 4_000, nullable=True)}
    if state in {'blocked', 'deferred'}:
        require(bool(result['incomplete_reason']), 'incomplete_reason', 'Blocked/deferred work needs its actual reason.')
    if state in {'implemented', 'verified', 'completed'}:
        require(bool(result['outcome']) and bool(evidence), 'outcome_required', 'A result claim needs outcome and evidence.')
    if state in {'verified', 'completed', 'cancelled'}:
        require(bool(response['text']), 'response_required', 'Final disposition needs separate same-language feedback.')
    if state == 'verified':
        require(bool(result['verification_scope']), 'verification_scope', 'State exactly what the evidence verifies.')
    if state == 'completed':
        require(not result['incomplete_reason'], 'incomplete_reason', 'Remaining requested work cannot be completed.')
    return result


# Keep immutable request bytes and append-only hashed events, deriving the current manifest from the verified history.
class Ledger:
    def __init__(self, root, exclusions=()):
        self.root = absolute(root, exclusions)

    @contextmanager
    def opened(self, create=False):
        with directory(self.root, create_last=create) as root:
            names = os.listdir(root)
            if 'ledger.json' not in names:
                require(create and not names, 'root_unrecognized',
                        'A nonempty unrecognized directory cannot become a request ledger.')
                new_file(root, 'ledger.json', encode({'schema': 'wb.user-request-ledger.v1',
                                                     'storage_version': 1}) + b'\n')
            owner = json_input(read_file(root, 'ledger.json', 4_000))
            require(owner == {'schema': 'wb.user-request-ledger.v1', 'storage_version': 1},
                    'root_unrecognized', 'Ledger owner identity is invalid.')
            if create:
                try:
                    os.mkdir('requests', 0o700, dir_fd=root)
                except FileExistsError:
                    pass
            lock = os.open('.lock', os.O_RDWR | os.O_NOFOLLOW | (os.O_CREAT if create else 0),
                           0o600, dir_fd=root)
            try:
                require(os.fstat(lock).st_nlink == 1 and stat.S_ISREG(os.fstat(lock).st_mode),
                        'file_denied', 'Ledger lock must be a single regular file.')
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Refusal('ledger_busy', 'Another ledger writer holds the lock; retry after that operation finishes.') from None
                requests = os.open('requests', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
                try:
                    yield root, requests
                finally:
                    os.close(requests)
            finally:
                os.close(lock)

    def records(self, requests):
        rows = []
        with os.scandir(requests) as entries:
            names = []
            for count, entry in enumerate(entries):
                require(count < MAX_RECORDS * 2, 'capacity', 'Ledger directory enumeration reached its bound.')
                require(REQUEST_ID.fullmatch(entry.name), 'unexpected_entry', 'Unexpected ledger entry; preserve and review it.')
                names.append(entry.name)
                require(len(names) <= MAX_RECORDS, 'capacity', 'Ledger record capacity reached; no data was removed.')
        rows = [self._record(requests, identity)[0] for identity in sorted(names)]
        require(len({r['received_order'] for r in rows}) == len(rows),
                'record_integrity', 'Receipt orders are duplicated.')
        self.dependencies(rows)
        return sorted(rows, key=lambda row: row['received_order'])

    @staticmethod
    def _record(requests, identity):
        require(isinstance(identity, str) and REQUEST_ID.fullmatch(identity),
                'unknown_request', 'A stable request ID is required.')
        fd = os.open(identity, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=requests)
        try:
            raw = read_file(fd, 'record.json', 64_000)
            record = json_input(raw)
            require(set(record) == {'schema', 'id', 'captured_at', 'received_order', 'source',
                                    'language', 'historical', 'provenance_note', 'original', 'title'}
                    and record.get('schema') == 'wb.user-request-record.v1' and record.get('id') == identity
                    and type(record.get('received_order')) is int and record['received_order'] > 0,
                    'record_integrity', 'Request metadata identity/order is invalid.')
            normalized = source_metadata({key: record[key] for key in
                                          ('source', 'language', 'historical', 'provenance_note')})
            require(all(record[key] == normalized[key] for key in normalized),
                    'record_integrity', 'Immutable source provenance is invalid.')
            string(record['captured_at'], 200)
            string(record['title'], 160, empty=True)
            expected_id = 'R-' + sha(record['source']['key'].encode('utf8'))[:20]
            require(identity == expected_id, 'record_integrity', 'Stable source identity changed.')
            original = record['original']
            require(isinstance(original, dict) and set(original) == {'state', 'path', 'sha256', 'bytes', 'reason'},
                    'record_integrity', 'Original descriptor is invalid.')
            if original['state'] == 'exact':
                require(original['path'] == 'requests/' + identity + '/original.txt'
                        and isinstance(original['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', original['sha256'])
                        and type(original['bytes']) is int and 0 <= original['bytes'] <= MAX_RAW
                        and original['reason'] is None,
                        'record_integrity', 'Exact original identity is invalid.')
                body = read_file(fd, 'original.txt', MAX_RAW)
                body.decode('utf8')
                require(sha(body) == original['sha256'] and len(body) == original['bytes'],
                        'original_changed', 'The preserved original changed; no record/status was written.')
            else:
                require(original['state'] == 'missing' and bool(original['reason'])
                        and original['path'] is None and original['sha256'] is None and original['bytes'] is None,
                        'record_integrity', 'Missing original provenance must stay explicit.')
            history = read_file(fd, 'history.jsonl', MAX_HISTORY)
            previous, events = None, []
            for line in history.splitlines():
                event = json_input(line)
                claimed = event.pop('event_sha256', None)
                public_fields = {'actor', 'status', 'treatment', 'outcome', 'incomplete_reason',
                                 'evidence', 'response', 'notification', 'queue_order', 'depends_on',
                                 'verification_scope'}
                require(set(event) == public_fields | {'seq', 'at', 'previous_sha256', 'record_sha256'},
                        'history_changed', 'History event fields changed.')
                event_input({key: event[key] for key in public_fields}, record['language'])
                string(event['at'], 200)
                require(event.get('seq') == len(events) + 1 and event.get('previous_sha256') == previous
                        and event.get('record_sha256') == sha(raw) and claimed == sha(encode(event)),
                        'history_changed', 'Append-only history integrity failed.')
                event['event_sha256'] = claimed
                events.append(event)
                previous = claimed
            require(events, 'record_incomplete', 'Initial request event is missing; preserve the partial capture.')
            queue_order, depends = record['received_order'], []
            for event in events:
                if event.get('queue_order') is not None:
                    queue_order = event['queue_order']
                if event.get('depends_on') is not None:
                    depends = event['depends_on']
            return ({**record, 'record_path': 'requests/' + identity + '/record.json',
                         'record_sha256': sha(raw), 'queue_order': queue_order, 'depends_on': depends,
                         'status': events[-1]['status'], 'latest': events[-1],
                         'history_path': 'requests/' + identity + '/history.jsonl'}, body if original['state'] == 'exact' else None)
        finally:
            os.close(fd)

    @staticmethod
    def dependencies(rows):
        graph = {row['id']: row['depends_on'] for row in rows}
        state = {}
        for start in graph:
            stack = [(start, False)]
            while stack:
                identity, leaving = stack.pop()
                require(identity in graph, 'dependency_invalid', 'Unknown request dependency.')
                if leaving:
                    state[identity] = 2
                    continue
                require(state.get(identity) != 1, 'dependency_invalid', 'Self/cyclic request dependency.')
                if state.get(identity) == 2:
                    continue
                state[identity] = 1
                stack.append((identity, True))
                stack.extend((dependency, False) for dependency in graph[identity])

    @staticmethod
    def projection(rows):
        return {'schema': MANIFEST_SCHEMA, 'generated_at': now(),
                'revision': sha(encode(rows)), 'records': rows}

    def publish(self, root, rows):
        manifest = self.projection(rows)
        encoded = encode(manifest) + b'\n'
        require(len(encoded) <= MAX_MANIFEST, 'capacity',
                'Projection capacity reached; originals and durable events are retained. Review a scoped ledger split; no data was evicted.')
        name = '.manifest-' + uuid.uuid4().hex
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, 'manifest.json', src_dir_fd=root, dst_dir_fd=root)
            os.fsync(root)
        finally:
            try:
                os.unlink(name, dir_fd=root)
            except FileNotFoundError:
                pass
        return manifest

    @staticmethod
    def append(fd, record_hash, previous, value):
        event = {**value, 'seq': 1 if previous is None else previous['seq'] + 1,
                 'at': now(), 'previous_sha256': None if previous is None else previous['event_sha256'],
                 'record_sha256': record_hash}
        event['event_sha256'] = sha(encode(event))
        raw = encode(event) + b'\n'
        output = os.open('history.jsonl', os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW,
                         0o600, dir_fd=fd)
        with os.fdopen(output, 'ab') as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size + len(raw) <= MAX_HISTORY,
                    'capacity', 'History file is invalid/full; nothing was evicted.')
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        return event

    def capture(self, metadata, body, missing_reason=None):
        metadata = source_metadata(metadata)
        if body is not None:
            require(len(body) <= MAX_RAW, 'capacity', 'Original exceeds eight million bytes; no truncation was performed.')
            body.decode('utf8')
        else:
            string(missing_reason, 8_000)
        identity = 'R-' + sha(metadata['source']['key'].encode('utf8'))[:20]
        with self.opened(create=True) as (root, requests):
            rows = self.records(requests)
            existing = next((row for row in rows if row['id'] == identity), None)
            if existing:
                require(all(existing[key] == metadata[key] for key in metadata)
                        and existing['original']['state'] == ('exact' if body is not None else 'missing')
                        and (existing['original']['sha256'] == sha(body) if body is not None
                             else existing['original']['reason'] == missing_reason),
                        'source_changed', 'The same source key cannot replace original bytes or immutable provenance.')
                return {'id': identity, 'deduplicated': True, 'status': existing['status'],
                        'received_order': existing['received_order'], 'original_sha256': existing['original']['sha256']}
            require(len(rows) < MAX_RECORDS, 'capacity', 'Record capacity reached; no data was removed.')
            order = max((row['received_order'] for row in rows), default=0) + 1
            original = {'state': 'exact' if body is not None else 'missing',
                        'path': 'requests/' + identity + '/original.txt' if body is not None else None,
                        'sha256': sha(body) if body is not None else None,
                        'bytes': len(body) if body is not None else None, 'reason': missing_reason}
            record = {'schema': 'wb.user-request-record.v1', 'id': identity, 'captured_at': now(),
                      'received_order': order, **metadata, 'original': original,
                      'title': ' '.join(body.decode('utf8').split())[:160] if body is not None else 'Original unavailable'}
            os.mkdir(identity, 0o700, dir_fd=requests)
            fd = os.open(identity, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=requests)
            try:
                if body is not None:
                    new_file(fd, 'original.txt', body)
                raw = encode(record) + b'\n'
                new_file(fd, 'record.json', raw)
                state = 'blocked' if body is None else 'deferred' if metadata['historical'] else 'received'
                reason = missing_reason if body is None else 'Historical capture; inactive until an explicit current request.' if metadata['historical'] else None
                self.append(fd, sha(raw), None, {'actor': 'request-records', 'status': state,
                            'treatment': 'Capture only; no task was started.', 'outcome': '',
                            'incomplete_reason': reason, 'evidence': [] if metadata['historical'] else self.observer(root, identity),
                            'response': {'language': metadata['language'], 'text': ''},
                            'notification': {'delivered': False, 'locator': None},
                            'queue_order': order, 'depends_on': [], 'verification_scope': None})
            finally:
                os.close(fd)
            manifest = self.publish(root, self.records(requests))
            return {'id': identity, 'deduplicated': False, 'status': state, 'received_order': order,
                    'original_sha256': original['sha256'], 'manifest_revision': manifest['revision']}

    @staticmethod
    def observer(root, identity, fields=None):
        """Supplement an existing admission or status event only in an enrolled ledger."""
        try:
            policy = json_input(read_file(root, 'workflow-observation.json', 4096))
        except FileNotFoundError:
            return []
        except (OSError, ValueError, UnicodeError):
            print('Workflow observation policy unavailable; request processing continues.', file=sys.stderr)
            return []
        if policy != {'schema': 'wb.request-observation.v1', 'enabled': True}:
            return []
        metadata = {'scope_id': identity}
        thread = os.environ.get('CODEX_THREAD_ID', '')
        if re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', thread):
            metadata['thread'] = thread
            turn = os.environ.get('CODEX_TURN_ID', '')
            if re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', turn):
                metadata['turn'] = turn
        allowed = {'turn', 'operation', 'assignment_id', 'config_id', 'target_edition',
                   'oracle_edition', 'reason', 'level', 'category'}
        if fields is not None:
            require(isinstance(fields, dict) and set(fields) <= allowed, 'invalid_input',
                    'Workflow correlation accepts only supported metadata identifiers.')
            for k, v in fields.items():
                require(isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}', v),
                        'invalid_input', 'Workflow metadata must be a bounded identifier.')
                metadata[k] = v
            require('turn' not in metadata or 'thread' in metadata, 'invalid_input',
                    'A correlated Turn requires an observed native writer Thread.')
        return [{'kind': 'other', 'locator': 'wb.request-observation.v1',
                 'description': encode(metadata).decode('utf8')}]

    def observations(self, identity):
        with self.opened() as (_, requests):
            row = next((r for r in self.records(requests) if r['id'] == identity), None)
            require(row is not None, 'unknown_request', 'Request is not captured.')
            fd = os.open(identity, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=requests)
            try:
                history = read_file(fd, 'history.jsonl', MAX_HISTORY)
            finally:
                os.close(fd)
        result = []
        for line in history.splitlines():
            item = json_input(line)
            for ref in item['evidence']:
                if ref['kind'] == 'other' and ref['locator'] == 'wb.request-observation.v1':
                    metadata = json.loads(ref['description'])
                    result.append({**metadata, 'kind': 'stage', 'owner': 'request-ledger',
                                   'id': identity + '.' + str(item['seq']), 'at': item['at'],
                                   'status': item['status'], 'source_edition': item['event_sha256'],
                                   'clock': 'ledger_event_utc'})
        return {'schema': 'wb.monitor-evidence.v1', 'events': result}

    def event(self, identity, value):
        require(isinstance(identity, str) and REQUEST_ID.fullmatch(identity), 'unknown_request', 'A stable request ID is required.')
        with self.opened() as (root, requests):
            rows = self.records(requests)
            row = next((row for row in rows if row['id'] == identity), None)
            require(row is not None, 'unknown_request', 'Request is not captured.')
            raw = dict(value)
            fields = raw.pop('correlation', None)
            value = event_input(raw, row['language'])
            require(not any(e['locator'] == 'wb.request-observation.v1' for e in value['evidence']),
                    'invalid_input', 'The workflow correlation locator is reserved for owner observations.')
            if not row['historical'] and len(value['evidence']) < 100:
                value['evidence'] = value['evidence'] + self.observer(root, identity, fields)
            require(row['original']['state'] == 'exact' or value['status'] not in {'implemented', 'verified', 'completed'},
                    'original_missing', 'Resolve/preserve a new exact capture before claiming this missing-source request is implemented/verified/completed.')
            candidate = [{**r, 'depends_on': value['depends_on'] if value['depends_on'] is not None else r['depends_on']}
                         if r['id'] == identity else r for r in rows]
            self.dependencies(candidate)
            fd = os.open(identity, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=requests)
            try:
                event = self.append(fd, row['record_sha256'], row['latest'], value)
            finally:
                os.close(fd)
            manifest = self.publish(root, self.records(requests))
            return {'id': identity, 'status': value['status'], 'event_seq': event['seq'],
                    'manifest_revision': manifest['revision']}

    def brief(self, identity, thread, draft=None, direct_cue=None, quoted_prefix=False, quoted_prompt=False):
        """Read a live original. Interpretive inputs are supplied by the responsible actor."""
        with self.opened() as (_, requests):
            row, raw = self._record(requests, identity)
            source = row['source']
            require(not row['historical'] and source['kind'] == 'live_user_message'
                    and source['role'] == 'user' and source['thread_id'] == thread
                    and row['original']['state'] == 'exact'
                    and row['status'] in {'received', 'queued', 'in_progress'},
                    'inactive_source', 'Select the current live original in its own Thread.')

        body = raw.decode('utf-8')
        urgent = not quoted_prefix and body.startswith('[urgent]')
        rest = body[len('[urgent]'):].lstrip() if urgent else body
        marker = '(request bypass)'
        skip = not (quoted_prefix or quoted_prompt) and (rest == marker or
                                      (rest.startswith(marker) and rest[len(marker)].isspace()))
        if direct_cue is not None:
            cue = string(direct_cue, 500)
            # The actor must identify an explicit request, never just a matching substring.
            require(not (quoted_prefix or quoted_prompt) and cue == cue.strip() and
                    (rest == cue or rest.startswith(cue + '\n') or rest.endswith('\n' + cue)
                     or rest.startswith(cue + ' ') or rest.endswith(' ' + cue)),
                    'invalid_cue', 'Supply the exact direct instruction at a request boundary.')
            skip = True
        notices = []
        if skip:
            notices.append('Skipping working-prompt preparation on your explicit instruction.')
        if urgent:
            notices.append('Skipping optional internal tool discovery and improvement work for this urgent request.')
        result = dict(id=identity, thread=thread, original_sha256=sha(raw),
                      skip_prompt=skip, skip_tool_review=urgent, notices=notices,
                      working_prompt=None, summary=None, approval_granted=False)
        if draft is not None:
            fields = ('objective', 'context', 'scope', 'steps', 'acceptance')
            require(not skip and isinstance(draft, dict) and set(draft) == {*fields, 'summary'},
                    'invalid_draft', 'Provide all working fields only when drafting applies.')
            result['working_prompt'] = '\n'.join(k.title() + ' — ' + string(draft[k], 8000) for k in fields)
            result['summary'] = string(draft['summary'], 1600)
        result['needs_draft'] = not skip and draft is None
        return result

    def inspect(self, rebuild=False):
        with self.opened() as (root, requests):
            rows = self.records(requests)
            expected = self.projection(rows)
            if rebuild:
                return self.publish(root, rows)
            saved = json_input(read_file(root, 'manifest.json', MAX_MANIFEST))
            require(saved.get('schema') == MANIFEST_SCHEMA and saved.get('revision') == expected['revision']
                    and saved.get('records') == rows,
                    'projection_stale', 'Manifest is missing/stale; explicit rebuild preserves originals/history.')
            return saved


# Dispatch explicit capture, disposition and verification commands without executing or transmitting recorded requests.
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='USER_REQUESTS/live_requests')
    parser.add_argument('--excluded-root', action='append', default=[])
    sub = parser.add_subparsers(dest='command', required=True)
    capture = sub.add_parser('capture')
    capture.add_argument('--metadata', required=True)
    original = capture.add_mutually_exclusive_group(required=True)
    original.add_argument('--source-file')
    original.add_argument('--missing-original-reason')
    brief = sub.add_parser('brief', help='Preview current-request controls and an optional actor draft.')
    brief.add_argument('--id', required=True)
    brief.add_argument('--thread', required=True)
    brief.add_argument('--draft', help='Local working fields in JSON')
    brief.add_argument('--direct-cue', help='Short, non-sensitive explicit waiver identified by the actor')
    brief.add_argument('--quoted-prefix', action='store_true', help='Opening markers are data or ambiguous')
    brief.add_argument('--quoted-prompt', action='store_true', help='Only the drafting marker is illustrative')
    event = sub.add_parser('event')
    event.add_argument('--id', required=True)
    event.add_argument('--event', required=True)
    sub.add_parser('observations').add_argument('--id', required=True)
    for name in ('verify', 'rebuild', 'list'):
        sub.add_parser(name)
    args = parser.parse_args(argv)
    try:
        exclusions = [absolute(value) for value in args.excluded_root]
        ledger = Ledger(args.root, exclusions)
        if args.command == 'capture':
            metadata = json_input(supplied_file(args.metadata, 64_000, exclusions))
            body = supplied_file(args.source_file, MAX_RAW, exclusions) if args.source_file else None
            result = ledger.capture(metadata, body, args.missing_original_reason)
        elif args.command == 'brief':
            draft = json_input(supplied_file(args.draft, 192_000, exclusions)) if args.draft else None
            result = ledger.brief(args.id, args.thread, draft, args.direct_cue, args.quoted_prefix, args.quoted_prompt)
        elif args.command == 'observations':
            result = ledger.observations(args.id)
        elif args.command == 'event':
            result = ledger.event(args.id, json_input(supplied_file(args.event, 256_000, exclusions)))
        else:
            manifest = ledger.inspect(rebuild=args.command == 'rebuild')
            result = {'ok': True, 'records': len(manifest['records']), 'revision': manifest['revision']} if args.command == 'verify' else manifest
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (Refusal, OSError, UnicodeError, KeyError, TypeError, RecursionError) as error:
        code = error.code if isinstance(error, Refusal) else 'record_io_or_integrity'
        message = error.message if isinstance(error, Refusal) else 'Request record input/IO/integrity failed; preserve files for review.'
        print(json.dumps({'error': {'code': code, 'message': message}}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
