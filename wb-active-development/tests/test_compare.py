"""Refactoring evidence controls using invented answers, never a live Manager."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from ad_compare import compare


def example():
    """A missing limit must hold the reading open. Restoring it permits review."""
    scope = dict(owner='editor', purpose='repair', audience='desk',
                 policy='selection-2', rule='roles-1', oracle='hand-table-1')
    cases = []
    observations = []
    for key, kind, state in [('present','ordinary','review'),('lost','exception','open'),
                             ('back','recovery','review')]:
        value = dict(decision=state, evidence={'limit':key != 'lost'}, effects=[])
        pin = ('a' if state=='review' else 'b')*64
        cases.append(dict(id=key, input=pin, kind=kind, expected=value))
        observations.append(dict(id=key, input=pin, observed=deepcopy(value)))
    def route(edition, calls):
        return dict(edition=edition,scope=deepcopy(scope),cases=deepcopy(observations),
                    measures=dict(calls=calls,bytes=None))
    return dict(schema='wb.refactoring-comparison.v1', scope=scope, cases=cases,
                baseline=route('one',3), candidate=route('two',1))


def evaluate(case):
    return compare(BytesIO(json.dumps(case).encode()))


class CompareTest(unittest.TestCase):
    def test_correct_refusal_does_not_establish_recovery(self):
        """Even matching the open case cannot replace a receiving observation."""
        data = example()
        receipt = data['candidate']['cases'].pop()
        result = evaluate(data)
        self.assertEqual(result['counts'], {'matched':2, 'unmatched':1})
        self.assertEqual(result['candidate_minus_baseline'], {})
        data['candidate']['cases'].append(receipt)
        receipt['observed']['decision'] = 'open'
        self.assertEqual(evaluate(data)['checks'][-1]['differences'],
                         {'candidate':['decision']})
        receipt['observed']['decision'] = 'review'
        self.assertEqual(evaluate(data)['counts'], {'matched':3})

    def test_join_by_id_and_preserve_unmeasured(self):
        """Reordering observations changes no case. Deltas require both numbers."""
        data = example()
        data['candidate']['cases'].reverse()
        result = evaluate(data)
        self.assertEqual(result['counts'], {'matched':3})
        self.assertEqual(result['candidate_minus_baseline'], {'calls':-2,'bytes':None})
        self.assertFalse(result['approval_granted'])

    def test_shared_regression(self):
        """Two identical mistakes should both be diagnosed against the independent table."""
        data = example()
        for route in ['baseline','candidate']:
            data[route]['cases'][1]['observed']['decision'] = 'review'
        result = evaluate(data)
        self.assertEqual(result['checks'][1]['differences'],
                         {'baseline':['decision'],'candidate':['decision']})
        self.assertEqual(result['candidate_minus_baseline'], {})
        self.assertEqual(result['status'],'mismatch')

    def test_effect_and_typed_proof(self):
        """Same verdict loses its meaning with an extra write or a changed witness."""
        data = example()
        value = data['candidate']['cases'][1]['observed']
        value['effects'].append('private-effect')
        value['evidence']['limit'] = 0
        result = evaluate(data)
        self.assertEqual(result['checks'][1]['differences'], {'candidate':['evidence','effects']})
        self.assertNotIn('private-effect',json.dumps(result))
        self.assertEqual(result['counts'],{'matched':2,'mismatch':1})

    def test_unmatched(self):
        """Scope, absent rows and changed input block cost claims."""
        for issue in ('audience','policy','purpose','owner','rule','oracle','missing','input'):
            data = example()
            right = data['candidate']
            if issue=='missing':
                right['cases'].pop()
            elif issue=='input':
                right['cases'][2]['input']='c'*64
            else:
                right['scope'][issue]='other'
            with self.subTest(issue=issue):
                result = evaluate(data)
                self.assertEqual(result['status'],'unmatched')
                self.assertEqual(result['candidate_minus_baseline'],{})
                self.assertEqual(result['checks'][-1]['differences']['candidate'],
                                 [issue if issue in ('missing','input') else 'scope'])

    def test_invalid_input(self):
        """No silent omission, extra case, duplicate IDs, float anomalies or negative count."""
        for change in (lambda d:d['cases'].pop(),
                       lambda d:d['baseline']['cases'].append(d['baseline']['cases'][0]),
                       lambda d:d['candidate']['cases'][0].update(id='extra'),
                       lambda d:d['candidate']['measures'].update(calls=-1),
                       lambda d:d['candidate']['measures'].update(bytes=True),
                       lambda d:d['candidate'].update(scope={}),
                       lambda d:d['cases'][0].update(expected=None),
                       lambda d:d['cases'][0]['expected'].update(evidence={}),
                       lambda d:d['cases'][0].update(input='deadbeef'),
                       lambda d:d['cases'][0].update(kind='optional'),
                       lambda d:d.update(schema=None),
                       lambda d:d.update(extra=float('inf'))):
            data = example()
            change(data)
            with self.assertRaises(ValueError):
                evaluate(data)
        for raw in (b'{"x":1,"x":1}',b'1.0000000000000000001',b'['*2000,b'x'*2097153):
            with self.assertRaises(ValueError):
                compare(BytesIO(raw))

    def test_exit_and_no_run(self):
        """The normal entrypoint reads stdin only and reports match, gap or invalid."""
        data = example()
        for expected in [0,3,2]:
            if expected==3:
                data['baseline']['cases']=[]
            if expected==2:
                data['extra']=0
            p=subprocess.run([sys.executable,'-B',str(SCRIPTS/'active_development.py'),'compare'],
                             input=json.dumps(data),text=True,capture_output=True)
            self.assertEqual(p.returncode,expected)
            self.assertEqual(json.loads(p.stderr if expected==2 else p.stdout)['status'],
                             {0:'matched',3:'unmatched',2:'refused-or-incomplete'}[expected])
