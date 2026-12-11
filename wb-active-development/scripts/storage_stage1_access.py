#!/usr/bin/env python3
"""Materialize one first-stage member under a pinned internal-use decision.

The manager supplies the policy and its independently selected digest. A request
can select only the exact scope the manager recorded under a live delegation.
The policy is a local workflow control and assumes cooperating filesystem owners.
Distributed under the accompanying MIT license.
"""
from __future__ import annotations

import argparse
import builtins
import contextlib
import json
import lzma
import os
from pathlib import Path
import stat
import sys
import tarfile
import types

sys.dont_write_bytecode = True
import storage_quarantine as local
from ad_common import Refusal, below, digest, encoded, lexical, locked
from ad_storage import open_directory, route

REQUEST = 'wb.storage-stage1.request.v1'
POLICY = 'wb.storage-stage1.policy.v1'
DECISION = 'wb.storage-stage1.decision.v1'
JOURNAL = 'stage1-access.jsonl'
READER_MODULES = ('ad_common', 'ad_storage', 'ad_memory', 'ad_resources', 'storage_quarantine')
REQUEST_KEYS = ('owner', 'caller', 'item_id', 'purpose', 'destination')


def confined(workspace, relative, excluded=()):
    return route(workspace / local.rel(relative, 'internal path'), excluded, workspace)


def exclusions(workspace, declarations):
    if not isinstance(declarations, list) or len(declarations) > 256:
        raise Refusal('Bounded workspace-relative exclusions required')
    return [workspace / local.rel(path, 'exclusion', allow_excluded=True) for path in declarations]


def pinned_bytes(path, expected, limit):
    local.full_hash(expected)
    with local.file_fd(path) as (fd, info, _):
        if info['size'] > limit:
            raise Refusal('Pinned control or reader file exceeds its byte bound')
        with os.fdopen(os.dup(fd), 'rb') as stream:
            data = stream.read(limit + 1)
    if len(data) != info['size'] or digest(data) != expected:
        raise Refusal('Pinned control or reader bytes changed')
    return data


def pinned_control(workspace, pin, excluded):
    if not isinstance(pin, dict) or set(pin) != {'path', 'sha256'}:
        raise Refusal('Exact metadata file path and digest required')
    return pinned_bytes(confined(workspace, pin['path'], excluded), pin['sha256'], 65536)


def require_disjoint(path, roots):
    if any(below(path, root) or below(root, path) for root in roots):
        raise Refusal('Policy or authority evidence overlaps a protected input or control root')


def declared_payloads(manifest, grouped):
    if grouped:
        return [root for unit in manifest['units'] for root in unit['roots']]
    return [entry['source'] for entry in manifest['entries']] + [
        alternative['path'] for entry in manifest['entries'] for alternative in entry.get('active_alternatives', [])]


def load_reader(workspace, policy, excluded):
    """Load only the verified in-memory bytes of the exact dependency set."""
    if policy['layout'] not in ('single', 'grouped'):
        raise Refusal('Unsupported first-stage catalogue layout')
    names = READER_MODULES + (('storage_grouped',) if policy['layout'] == 'grouped' else ())
    bundle = confined(workspace, policy['reader_root'], excluded)
    pins = policy['reader_sha256']
    if set(pins) != {name + '.py' for name in names}:
        raise Refusal('Complete pinned reader dependency set required')
    bodies = {name: pinned_bytes(bundle / (name + '.py'), pins[name + '.py'], local.MIB)
              for name in names}
    modules = {name: types.ModuleType(name) for name in names}

    def bundle_import(name, globals=None, locals=None, fromlist=(), level=0):
        if not level and name in modules:
            return modules[name]
        return builtins.__import__(name, globals, locals, fromlist, level)

    for name in names:
        module = modules[name]
        module.__file__ = str(bundle / (name + '.py'))
        module.__dict__['__builtins__'] = {**vars(builtins), '__import__': bundle_import}
        exec(compile(bodies[name], module.__file__, 'exec'), module.__dict__)
    return modules['storage_quarantine'], modules.get('storage_grouped')


def delegated_scope(workspace, policy, request, excluded):
    if set(request) != {'schema', *REQUEST_KEYS} or request['schema'] != REQUEST:
        raise Refusal('Exact versioned internal-use request required')
    fields = {key: local.text(request[key], key) for key in REQUEST_KEYS}
    if any(fields[key] != policy[key] for key in ('owner', 'caller')):
        raise Refusal('Owner or caller is outside the selected delegation')
    live = json.loads(pinned_control(workspace, policy['live_record'], excluded))
    source = live['source']
    original = pinned_control(workspace, policy['live_original'], excluded)
    if (live.get('schema') != 'wb.user-request-record.v1' or live.get('id') != policy['live_request_id']
            or live.get('historical') is not False or source.get('kind') != 'live_conversation_message'
            or source.get('role') != 'user' or source.get('thread_id') != fields['caller']
            or live['original'].get('state') != 'exact'
            or live['original'].get('bytes') != len(original)
            or live['original'].get('sha256') != digest(original)):
        raise Refusal('Selected delegation does not identify the exact live user source')
    record_path = confined(workspace, policy['live_record']['path'], excluded)
    original_path = confined(workspace, policy['live_original']['path'], excluded)
    if (record_path.name != 'record.json' or original_path != record_path.with_name('original.txt')
            or record_path.parent.name != live['id']
            or live['original'].get('path') != f"requests/{live['id']}/original.txt"):
        raise Refusal('Live authority record/original pair changed')
    decision = json.loads(pinned_control(workspace, policy['decision'], excluded))
    expected = {'schema': DECISION, 'operation': 'internal-restore', 'live_request_id': live['id'],
                'catalogue': policy['catalogue'], 'input_sha256': policy['input_sha256'], **fields}
    if any(decision.get(key) != value for key, value in expected.items()):
        raise Refusal('Use decision is outside the live request, item, caller, or destination scope')
    local.text(decision.get('need'), 'actual internal-use need')
    local.text(decision.get('alternative_assessment'), 'active alternative assessment')
    if decision.get('reference_origin', 'operational') not in ('operational', 'qa-verification'):
        raise Refusal('Invalid Manager decision reference_origin')
    for key in ('archive_sha256', 'original_sha256'):
        local.full_hash(decision[key])
    return decision


def refuse_stage2(catalogue, unit_id):
    try:
        (catalogue / f'stage2-{unit_id}.json').lstat()
    except FileNotFoundError:
        return
    raise Refusal('Second-stage transition evidence exists for the selected unit')


def metadata_item(q, g, catalogue, core, state, item_id):
    if state.get('input_sha256') != core['input_sha256']:
        raise Refusal('Quarantine state/input identity changed')
    if g is None:
        verified, index = q.index_records(catalogue, core, state)
        matches = [item for item in index['items'] if item['id'] == item_id]
        if not matches or state['state'] not in ('ISOLATED', 'HOLD'):
            raise Refusal('Verified first-stage item required')
        refuse_stage2(catalogue, item_id)
        events = [row for row in q.logs(catalogue, 'journal.jsonl') if row.get('id') == item_id
                  and row.get('event') == 'complete' and row.get('operation') in ('isolate', 'rollback')]
        if not events or events[-1]['operation'] != 'isolate':
            raise Refusal('Item lacks completed first-stage isolation')
        entry = next(entry for entry in core['manifest']['entries'] if entry['id'] == item_id)
        item = {**matches[0], 'owner': entry['owner']}
        return item, item_id, verified['units'][item_id]['receipt'], None

    unit_id = item_id.split(':', 1)[0]
    selected = [unit for unit in core['manifest']['units'] if unit['id'] == unit_id]
    if not selected or state['units'][unit_id]['state'] != 'ISOLATED':
        raise Refusal('Verified first-stage grouped unit required')
    refuse_stage2(catalogue, unit_id)
    directory, unit = g.unit_record(catalogue, core, state, selected[0])
    matches = [row for row in g.records(directory, unit['index']) if row['id'] == item_id]
    if (len(matches) != 1 or matches[0]['kind'] != 'file'
            or unit['proof']['full_decoded_bytes'] != unit['plan']['logical_bytes']
            or unit['proof']['members'] != unit['plan']['members']):
        raise Refusal('Verified exact regular member required')
    item = {**matches[0], 'original_sha256': matches[0]['sha256'], 'owner': selected[0]['owner'],
            'archive_sha256': unit['receipt']['archive_sha256']}
    return item, unit_id, unit['receipt'], (directory, unit)


def path_exists(path, workspace, excluded):
    try:
        _, parent = open_directory(path.parent, excluded, workspace)
    except FileNotFoundError:
        return False
    try:
        try:
            os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return False
    finally:
        os.close(parent)
    return True


def check_attributes(q, g, path, item, manifest, workspace, excluded, links):
    if g is not None:
        with q.file_fd(path, excluded, workspace, links) as (fd, _, _):
            if g.attributes(fd, os.fstat(fd), manifest)['xattrs'] != item['attributes']['xattrs']:
                raise Refusal('Restored grouped xattrs differ from the pinned member')
    elif 'xattrs' in item['metadata']:
        with q.file_fd(path, excluded, workspace, links, capture_supplementary=True) as (_, metadata, _):
            if metadata['xattrs'] != item['metadata']['xattrs']:
                raise Refusal('Restored single-file xattrs differ from the pinned member')


def publish(q, g, item, manifest, staged, destination, expected, workspace, excluded, parent_pin, already_published):
    with contextlib.ExitStack() as stack:
        _, parent = open_directory(destination.parent, excluded, workspace)
        stack.callback(os.close, parent)
        info = os.fstat(parent)
        if {'dev': info.st_dev, 'ino': info.st_ino} != parent_pin:
            raise Refusal('Restore destination parent identity changed at publication')
        if path_exists(staged, workspace, excluded):
            _, source = open_directory(staged.parent, excluded, workspace)
            stack.callback(os.close, source)
            candidate = q.raw_hash(staged, excluded, workspace, expected['bytes'], (1, 2))
            if not q.same(candidate['metadata'], expected['metadata'], links=(1, 2)) or candidate['sha256'] != expected['sha256']:
                raise Refusal('Private verified staging identity or bytes changed')
            check_attributes(q, g, staged, item, manifest, workspace, excluded, (1, 2))
            if not already_published:
                os.link(staged.name, destination.name, src_dir_fd=source, dst_dir_fd=parent, follow_symlinks=False)
                os.fsync(parent)
            output = q.raw_hash(destination, excluded, workspace, expected['bytes'], (2,))
            if not q.same(output['metadata'], expected['metadata'], links=(2,)) or output['sha256'] != expected['sha256']:
                raise Refusal('Published bytes or identity differ from verified staging')
            if not q.same(q.snapshot(os.stat(staged.name, dir_fd=source, follow_symlinks=False)), expected['metadata'], links=(2,)):
                raise Refusal('Staging changed before retiring the generated link')
            os.unlink(staged.name, dir_fd=source)
            os.fsync(source)
        elif not already_published:
            raise Refusal('Verified staging and published output are both unavailable')
        output = q.raw_hash(destination, excluded, workspace, expected['bytes'])
        if not q.same(output['metadata'], expected['metadata'], links=(1,)) or output['sha256'] != expected['sha256']:
            raise Refusal('Final publication identity or bytes changed')
        check_attributes(q, g, destination, item, manifest, workspace, excluded, (1,))
        return output


def materialize(q, g, catalogue, core, state, request, decision, policy, policy_hash, workspace, excluded):
    manifest = core['manifest']
    item, unit_id, receipt, grouped_unit = metadata_item(q, g, catalogue, core, state, request['item_id'])
    for key in ('owner', 'source', 'original_sha256', 'archive_sha256'):
        if decision.get(key) != item[key]:
            raise Refusal('Decided source, member, or archive identity changed')
    source = confined(workspace, item['source'], excluded)
    dest = confined(workspace, request['destination'], excluded)
    target_root = confined(workspace, policy['restore_root'], excluded)
    protected = [workspace / entry for entry in manifest['protected_paths']]
    forbidden = protected + [workspace / entry for entry in declared_payloads(manifest, g is not None) + [manifest['control_root']]]
    if not below(dest.parent, target_root) or any(below(target_root, entry) or below(entry, target_root) for entry in forbidden):
        raise Refusal('A separate, dedicated internal restore root is required')
    if any(below(source, entry) or below(entry, source) for entry in protected) or path_exists(source, workspace, excluded):
        raise Refusal('Known source path is protected or currently present')
    dest_pin = q.directory_pin(dest.parent, excluded, workspace, private=True)
    if dest_pin['dev'] != q.directory_pin(catalogue, excluded, workspace, private=True)['dev']:
        raise Refusal('Restore destination must use the admitted local filesystem')
    q.directory_pin(target_root, excluded, workspace, private=True)
    scope = {'unit_id': unit_id, 'item_id': request['item_id'], 'owner': request['owner'], 'caller': request['caller'],
             'purpose': request['purpose'], 'archive_sha256': item['archive_sha256'], 'original_sha256': item['original_sha256'],
             'destination': request['destination'], 'destination_parent': dest_pin, 'decision': policy['decision'],
             'live_request_id': policy['live_request_id'], 'policy_sha256': policy_hash}
    audit = [row for row in q.logs(catalogue, JOURNAL) if row.get('scope') == scope]
    verified = next((row for row in reversed(audit) if row['event'] == 'verified'), None)
    present = path_exists(dest, workspace, excluded)
    if present:
        observed = q.snapshot(dest.lstat())
        if verified is None or not q.same(observed, verified['proof']['metadata'], links=(1, 2)):
            raise Refusal('No-overwrite destination collision before archive access')
    if not audit:
        if g is None:
            origin = decision.get('reference_origin', 'operational')
            outcome = 'request' if origin == 'qa-verification' else 'demand'
            q.record_event('record-reference', {'item': item['id'], 'origin': origin, 'outcome': outcome,
                'caller': request['caller'], 'workflow_id': request['purpose'], 'source_identity': manifest['source_edition'],
                'evidence': policy['decision']}, catalogue, core, state)
        q.append(catalogue, JOURNAL, {'event': 'authorized', 'scope': scope})
    if verified is None:
        if g is None:
            phase = q.phase_manifest(core, {item['id']})
            q.resource_gate(phase, workspace, workspace / manifest['control_root'],
                            [str(path) for path in excluded], item['bytes'], 'rollback')
        else:
            directory, unit = grouped_unit
            g.gate(manifest, {unit_id: unit['plan']}, 'restore', item['bytes'])
        staging = catalogue / ('.stage1-' + digest(encoded(scope)))
        try:
            q.private_dir(staging)
        except FileExistsError as exc:
            raise Refusal(f'Unverified private staging requires reconciliation: {staging.name}') from exc
        if g is None:
            q.verify_archive(catalogue, core, receipt, staging)
            staged = staging / item['id']
        else:
            selected = {'selection': {request['item_id']}, 'staging': staging, 'prepared': {}}
            g.decode(directory, receipt, unit['index'], selected, False)
            staged = Path(selected['prepared'][request['item_id']]['path'])
        proof = q.raw_hash(staged, excluded, workspace, item['bytes'])
        if proof['sha256'] != item['original_sha256'] or proof['bytes'] != item['bytes']:
            raise Refusal('Selected restoration bytes differ from the pinned original')
        q.sync_dir(staging)
        verified = q.append(catalogue, JOURNAL, {'event': 'verified', 'scope': scope,
            'staging': str(staged.relative_to(workspace)), 'proof': proof})
    staged = confined(workspace, verified['staging'], excluded)
    if staged.parent.parent != catalogue or not staged.parent.name.startswith('.stage1-'):
        raise Refusal('Verified staging is outside the private destination operation')
    if q.directory_pin(dest.parent, excluded, workspace, private=True) != dest_pin:
        raise Refusal('Restore destination parent identity changed')
    final = publish(q, g, item, manifest, staged, dest, verified['proof'], workspace, excluded, dest_pin, present)
    if not any(row['event'] == 'complete' for row in audit):
        q.append(catalogue, JOURNAL, {'event': 'complete', 'scope': scope, 'proof': final})
    return {'allowed': True, 'operation': 'internal-restore', 'quarantine_stage': 'FIRST_STAGE_QUARANTINE',
            'scope': scope, 'bytes': final['bytes'], 'co_members_materialized': False}


def run(request, policy_path, policy_hash, execute=False):
    if not execute:
        raise Refusal('Explicit --execute is required for internal restoration')
    policy = json.loads(pinned_bytes(policy_path, policy_hash, 65536))
    if policy.get('schema') != POLICY or policy.get('operation') != 'internal-restore':
        raise Refusal('A selected internal-use manager policy is required')
    workspace = Path(policy['workspace'])
    if not workspace.is_absolute() or lexical(workspace) != workspace:
        raise Refusal('Canonical absolute workspace required')
    workspace = route(workspace)
    excluded = exclusions(workspace, policy.get('excluded_paths', []))
    catalogue = confined(workspace, policy['catalogue'], excluded)
    if policy.get('layout') not in ('single', 'grouped'):
        raise Refusal('Unsupported first-stage catalogue layout')
    grouped = policy['layout'] == 'grouped'
    core_path = catalogue / ('group.json' if grouped else 'batch.json')
    initial = local.read_json(core_path, private=True)
    if (initial['manifest']['workspace'] != str(workspace) or initial['input_sha256'] != policy['input_sha256']
            or initial['source_pins' if grouped else 'helper_source_pins'] != policy['reader_sha256']):
        raise Refusal('Manager policy and fixed catalogue identities differ')
    expected_input = digest(encoded({key: value for key, value in initial.items() if key != 'input_sha256'})) if grouped else local.input_digest(initial)
    if expected_input != policy['input_sha256']:
        raise Refusal('Catalogue immutable input changed')
    manifest = initial['manifest']
    excluded = list(dict.fromkeys(excluded + exclusions(workspace, manifest['excluded_paths'])))
    metadata_forbidden = [workspace / entry for entry in manifest['protected_paths'] + declared_payloads(manifest, grouped)]
    metadata_forbidden.append(workspace / manifest['control_root'])
    require_disjoint(route(policy_path, excluded, workspace), metadata_forbidden)
    if isinstance(request, Path):
        request = route(request, excluded, workspace)
        require_disjoint(request, metadata_forbidden)
        if request.parent != policy_path.parent or request.suffix != '.json':
            raise Refusal('Request must be a JSON record beside the selected manager policy')
        request = local.read_json(request, 65536)
    for key in ('live_record', 'live_original', 'decision'):
        require_disjoint(confined(workspace, policy[key]['path'], excluded), metadata_forbidden)
    require_disjoint(confined(workspace, manifest['archive_only_authority']['path'], excluded), metadata_forbidden)
    decision = delegated_scope(workspace, policy, request, excluded)
    q, g = load_reader(workspace, policy, excluded)
    q.directory_pin(catalogue, excluded, workspace, private=True)
    if grouped:
        q.directory_pin(catalogue.parent, excluded, workspace, private=True)
    with (q.batch_lock(catalogue) if g is None else locked(catalogue.parent, 'group-manager.lock')):
        if g is None:
            _, core, state = q.load_batch(catalogue)
        else:
            core, state = g.load(catalogue)
        manifest = core['manifest']
        if manifest['workspace'] != str(workspace) or core['input_sha256'] != policy['input_sha256']:
            raise Refusal('Selected catalogue workspace or immutable input pin changed')
        return materialize(q, g, catalogue, core, state, request, decision, policy, policy_hash, workspace, excluded)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--policy', type=Path, required=True, help='Manager-selected policy, separate from the request')
    parser.add_argument('--policy-sha256', required=True, help='Policy digest supplied independently by the manager')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    try:
        out = run(args.request, route(args.policy), args.policy_sha256, args.execute)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, lzma.LZMAError, tarfile.TarError) as exc:
        out = {'allowed': False, 'state': 'HOLD', 'reason': str(exc)}
    print(json.dumps(out, sort_keys=True, indent=2))
    return 0 if out['allowed'] else 2


if __name__ == '__main__':
    sys.exit(main())
