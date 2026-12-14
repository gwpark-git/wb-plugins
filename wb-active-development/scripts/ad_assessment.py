"""Assess one optional change from bounded, actor-inspected evidence. MIT license."""
import json
import platform
import hashlib
from pathlib import Path


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise ValueError('Expected bounded nonempty evidence')
    return value


def _object(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys.split()):
        raise ValueError('Expected fields ' + keys)
    return value


def _list(value):
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError('Expected at most 50 entries')
    return value


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate field')
        result[key] = value
    return result


def assess(stream):
    raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError('Assessment exceeds 64 KiB')
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError('Excessive nesting') from exc
    _object(data, 'request profile discovery tools fallback change')
    result = {k: _text(data[k]) for k in ('request', 'profile', 'discovery', 'fallback')}
    usable = []
    for tool in _list(data['tools']):
        _object(tool, 'name evidence usable')
        _text(tool['name'])
        _text(tool['evidence'])
        if type(tool['usable']) is not bool:
            raise ValueError('Explicit tool applicability required')
        if tool['usable']:
            usable.append(tool['name'])
    result.update(route=usable or [data['fallback']], decision='reuse' if usable else 'fallback',
                  reasons=[], approval_granted=False, requirement=None)
    # Keep notices last for both the reuse and change paths.
    result['tests'] = result['recovery'] = result['scope'] = None
    result['license_summary'] = [
        {'material': 'wb Active Development', 'notice': 'Gunwoo Park’s wb Active Development 0.2.12 assessed these supplied effects. '
                   'SHA-256 of ad_assessment.py identifies this decision code: '
                   + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
                   + '. Retain the MIT notice in LICENSE with copies.'},
        {'material': platform.python_implementation() + ' ' + platform.python_version(),
         'notice': 'PSF License and bundled notices. See the interpreter LICENSE.'
                   if platform.python_implementation() == 'CPython' else 'Check the interpreter distribution terms.'},
    ]
    change = data['change']
    if change is None:
        return result

    details = 'module objective owner needs resources tests recovery revisit'
    flags = 'authorized small reversible impact_known resources_ready tests_ready'
    _object(change, details + ' ' + flags + ' effects')
    requirement = {key: _text(change[key]) for key in details.split()}
    reasons = result['reasons']
    for key in flags.split():
        if type(change[key]) is not bool:
            raise ValueError('Explicit change assessment required')
        if not change[key]:
            reasons.append('Unmet condition — ' + key)
    module = change['module']
    effects = _list(change['effects'])
    for edge in effects:
        _object(edge, 'source target impact')
        source, target = _text(edge['source']), _text(edge['target'])
        if edge['impact'] not in ('minor', 'material', 'unknown'):
            raise ValueError('Unknown effect category')
        if source != module or source == target:
            reasons.append('Downstream, cyclic or unconnected effect — ' + source + ' → ' + target)
        if edge['impact'] != 'minor':
            reasons.append('Interface effect — ' + edge['impact'] + ' at ' + target)
    if len({edge['target'] for edge in effects}) > 1:
        reasons.append('Multiple interfaces need a combined review')
    result['tests'] = change['tests']
    result['recovery'] = change['recovery']
    if reasons:
        result.update(decision='defer', requirement=dict(requirement, effects=effects,
                      request=result['request'], profile=result['profile'], reasons=reasons,
                      current_route=result['route']))
    else:
        result.update(decision='improve-now', scope='direct-interface' if effects else 'local')
    return result
