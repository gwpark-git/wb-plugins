"""Compare two observed routes with independent case expectations. No execution."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import re

from ad_assessment import _object, _unique


SCHEMA = 'wb.refactoring-comparison.v1'
LIMIT = 2 * 1024 * 1024
KINDS = ('ordinary', 'exception', 'recovery')
SCOPE = 'owner purpose audience policy rule oracle'
MEASURES = 'calls bytes'
FIELDS = 'decision evidence effects'


def _label(value):
    """Labels identify supplied sources or budgets. Never treat them as paths."""
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or not value.isprintable():
        raise ValueError('Expected a bounded printable label')
    return value


def _fingerprint(value):
    """Require a full SHA-256 reference supplied by the observer."""
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('Expected a full input digest')
    return value


def _literal(value):
    """Compare typed JSON, ignoring object order only. Keep ordered witnesses."""
    return json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=False,
                      separators=(',', ':')).encode('utf-8')


def _observation(value):
    """Require an explicit answer, evidence and effects even on refusal."""
    _object(value, FIELDS)
    _label(value['decision'])
    if not isinstance(value['evidence'], dict) or not value['evidence']:
        raise ValueError('An observation requires named evidence')
    if not isinstance(value['effects'], list):
        raise ValueError('List observed effects explicitly')
    return {k: _literal(v) for k, v in value.items()}


def _scope(value):
    """A same-looking answer to another question is not a matched comparison."""
    _object(value, SCOPE)
    for label in value.values():
        _label(label)
    return value


def _rows(rows, *, oracle=False):
    """Bind by stable case ID, never by order or a many-to-many join."""
    if not isinstance(rows, list) or len(rows) > 256:
        raise ValueError('Expected at most 256 cases')
    out = {}
    for row in rows:
        _object(row, 'id input kind expected' if oracle else 'id input observed')
        key = _label(row['id'])
        if key in out:
            raise ValueError('Repeated case')
        if oracle and row['kind'] not in KINDS:
            raise ValueError('Unknown case kind')
        out[key] = (_fingerprint(row['input']), _observation(row['expected' if oracle else 'observed']))
    return out


def _route(value):
    """Resource observations describe the whole route at one stated boundary."""
    _object(value, 'edition scope cases measures')
    _label(value['edition'])
    _scope(value['scope'])
    for n in _object(value['measures'], MEASURES).values():
        if n is not None and (type(n) is not int or n < 0 or n >= 2**63):
            raise ValueError('Counts must be nonnegative integers or null')
    return _rows(value['cases'])


def _invalid_constant(_):
    raise ValueError('Supply measurements as integers or normalized strings')


def compare(stream):
    """Check all declared controls and withhold deltas if any comparison fails."""
    raw = stream.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise ValueError('Comparison exceeds 2 MiB')
    try:
        packet = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                            parse_constant=_invalid_constant, parse_float=_invalid_constant)
        _literal(packet)
    except (RecursionError, UnicodeError, ValueError) as error:
        raise ValueError('Invalid comparison JSON') from error
    _object(packet, 'schema scope cases baseline candidate')
    if packet['schema'] != SCHEMA:
        raise ValueError('Unsupported comparison schema')
    scope = _scope(packet['scope'])
    cases = _rows(packet['cases'], oracle=True)
    if {r['kind'] for r in packet['cases']} != set(KINDS):
        raise ValueError('Supply ordinary, exception and recovery controls')
    routes = ['baseline', 'candidate']
    left, right = [_route(packet[r]) for r in routes]
    if (left.keys() | right.keys()) - cases.keys():
        raise ValueError('Undeclared observation')
    # Preserve the specific reason a comparison stopped. Never echo raw payloads.
    scope_gaps = {r: [k for k in SCOPE.split() if packet[r]['scope'][k] != scope[k]]
                  for r in routes}
    checks = []
    for key, (fingerprint, expected) in cases.items():
        issues = {}
        for route, data in zip(routes, (left, right)):
            if scope_gaps[route]:
                issues[route] = ['scope']
            elif key not in data:
                issues[route] = ['missing']
            elif data[key][0] != fingerprint:
                issues[route] = ['input']
            else:
                actual = data[key][1]
                if actual != expected:
                    issues[route] = [k for k in FIELDS.split() if actual[k] != expected[k]]
        findings = {field for fields in issues.values() for field in fields}
        status = ('mismatch' if findings.intersection(FIELDS.split()) else
                  'unmatched' if issues else 'matched')
        checks.append(dict(id=key, status=status, differences=issues))
    totals = Counter(r['status'] for r in checks)
    status = ('mismatch' if totals['mismatch'] else 'unmatched' if totals['unmatched'] else 'matched')
    delta = {}
    if status == 'matched':
        for name in MEASURES.split():
            old, new = [packet[r]['measures'][name] for r in routes]
            delta[name] = None if old is None or new is None else new-old
    return dict(schema='wb.refactoring-result.v1', status=status, checks=checks,
                scope_differences=scope_gaps, counts=dict(totals), candidate_minus_baseline=delta,
                editions={r:packet[r]['edition'] for r in routes}, packet_sha256=hashlib.sha256(raw).hexdigest(),
                approval_granted=False, license_summary=[
                    dict(material='wb Active Development 0.2.12',
                         notice='Gunwoo Park. Keep LICENSE (MIT) with copies. SHA-256 of ad_compare.py identifies the comparison code.',
                         sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),
                    dict(material=platform.python_implementation()+' '+platform.python_version(),
                         notice='Retain the interpreter license and bundled notices. See LICENSE in the runtime distribution.')])
