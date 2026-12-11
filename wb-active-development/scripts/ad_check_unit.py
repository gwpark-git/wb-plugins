"""Compose existing specialist checks and recover their original receipts."""
import os
from pathlib import Path
import time
import uuid

from ad_common import Refusal, checked, digest, encoded, load, locked, safe_name, write
from ad_run import get_config, root_record, run_check


def validate(plan):
    if not isinstance(plan, dict) or set(plan) != {'timeout_seconds', 'items'}:
        raise Refusal('Expected timeout_seconds and items')
    seconds, items = plan['timeout_seconds'], plan['items']
    if type(seconds) is not int or not 1 <= seconds <= 3600:
        raise Refusal('Select a unit deadline of 1 to 3600 seconds')
    if not isinstance(items, list) or not 1 <= len(items) <= 30:
        raise Refusal('Select one to thirty ordered checks')
    earlier = set()
    for item in items:
        if not isinstance(item, dict) or set(item) - {'id', 'argv', 'cwd', 'expected_exit', 'requires'}:
            raise Refusal('Invalid check fields')
        name = safe_name(item.get('id'))
        deps = item.get('requires', [])
        argv = item.get('argv')
        if not isinstance(argv, list) or not argv or not all(isinstance(s, str) and len(s) <= 4000 for s in argv):
            raise Refusal('Expected bounded argv')
        if not isinstance(deps, list) or any(not isinstance(d, str) or d not in earlier for d in deps):
            raise Refusal('Dependencies must identify earlier items')
        if name in earlier or type(item.get('expected_exit', 0)) is not int:
            raise Refusal('Duplicate check or invalid expected exit')
        earlier.add(name)


def interrupted_result(result, base, exclusions):
    """Report durable receipts after controller loss; never repeat an unknown effect."""
    for row in result['items']:
        if row['status'] == 'running':
            receipt_path = Path('checks')/safe_name(row['check_id'])/'receipt.json'
            path = checked(base/receipt_path, exclusions, base)
            if path.exists():
                receipt = load(path)
                if receipt['id'] != row['check_id'] or receipt['step_id'] != result['step']:
                    raise Refusal('Original check receipt identity mismatch')
                row.update(status='passed' if receipt['matched_expected_exit'] else 'failed',
                           exit_code=receipt['exit_code'], interrupted=receipt['interrupted'],
                           receipt=str(receipt_path))
            else:
                row.update(status='unknown')
        elif row['status'] == 'pending':
            row.update(status='not-run')
    result['status'] = 'interrupted'
    result['first_error'] = next((r['id'] for r in result['items'] if r['status'] != 'passed'), None)
    return result


def check_unit(directory, step_id, operation, plan_path=None):
    directory, state = root_record(directory)
    config = get_config(directory)
    base = checked(directory/'steps'/safe_name(step_id), config['exclusions'], directory)
    step = load(base/'step.json')
    caller = os.environ.get('CODEX_THREAD_ID')
    if not caller or caller != step['actor'].get('thread_id'):
        raise Refusal('Check unit belongs to another assignment')
    folder = checked(base/'check-units'/safe_name(operation), config['exclusions'], base)
    path = folder/'result.json'
    if plan_path is None:
        checked(path, config['exclusions'], base)
        if not path.is_file():
            raise Refusal('No admitted result at this operation')
        try:
            with locked(folder, blocking=False):
                result = load(path)
                if result['status'] == 'running':
                    return interrupted_result(result, base, config['exclusions'])
                return result
        except BlockingIOError:
            return load(path)
    plan = load(checked(plan_path, config['exclusions'], base), 65536)
    validate(plan)
    fingerprint = digest(encoded(plan))
    if not folder.exists() and step_id not in state['active_steps']:
        raise Refusal('Step no longer active')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with locked(folder, blocking=False):
            if path.exists():
                result = load(path)
                if result['plan_sha256'] != fingerprint:
                    raise Refusal('Operation already has different inputs')
                if result['status'] == 'running':
                    interrupted_result(result, base, config['exclusions'])
                    write(path, result)
                return result
            result = {'schema': 'wb.check-unit.v1', 'operation': operation, 'step': step_id,
                      'plan_sha256': fingerprint, 'status': 'running', 'first_error': None,
                      'items': [{'id': item['id'], 'status': 'pending'} for item in plan['items']]}
            write(path, result)
            deadline = time.monotonic() + plan['timeout_seconds']
            passed = set()
            for item, row in zip(plan['items'], result['items']):
                if not set(item.get('requires', [])) <= passed:
                    row.update(status='skipped', reason='dependency')
                elif time.monotonic() >= deadline or root_record(directory)[1]['requested'] != 'run':
                    row.update(status='skipped', reason='deadline or run control')
                else:
                    ident = 'check-' + uuid.uuid4().hex
                    row.update(status='running', check_id=ident)
                    write(path, result)
                    try:
                        receipt = run_check(directory, step_id, item, item.get('expected_exit', 0), ident, deadline)
                        row.update(status='passed' if receipt['matched_expected_exit'] else 'failed',
                                   exit_code=receipt['exit_code'], interrupted=receipt['interrupted'],
                                   receipt='checks/'+ident+'/receipt.json')
                        if row['status'] == 'passed':
                            passed.add(item['id'])
                    except (OSError, ValueError, TimeoutError) as error:
                        row.update(status='error', reason=str(error))
                if row['status'] != 'passed' and result['first_error'] is None:
                    result['first_error'] = row['id']
                write(path, result)
            result['status'] = 'passed' if not result['first_error'] else 'incomplete' if any(
                row['status'] in {'error','skipped'} for row in result['items']) else 'failed'
            write(path, result)
            return result
    except BlockingIOError:
        # A concurrent same-ID submission never launches another check.
        if path.exists():
            result = load(path)
            if result['plan_sha256'] == fingerprint:
                return result
        raise Refusal('Operation is being admitted or has different inputs')
