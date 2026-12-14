"""An omitted decision can leave a perfectly matching sample. MIT license."""
from copy import deepcopy
import unittest

from test_compare import evaluate, example


class CoverageBoundary(unittest.TestCase):
    def test_population_is_independent_of_matched_cases(self):
        # The owner specifies two uses in the same internal review scope.
        population = {'view', 'export'}
        packet = example()
        for row in packet['cases']:
            row['id'] = 'view/' + row['id']
        for route in ('baseline', 'candidate'):
            for row in packet[route]['cases']:
                row['id'] = 'view/' + row['id']
        packet['scope']['purpose'] = 'inspect permitted uses'
        for side in ('baseline', 'candidate'):
            packet[side]['scope'] = deepcopy(packet['scope'])
        result = evaluate(packet)
        self.assertEqual(result['counts'], {'matched': 3})
        self.assertEqual(population - {c['id'].split('/')[0] for c in result['checks']}, {'export'})

        # An independently restored expectation exposes both missing observations.
        missing = dict(id='export/terms', input='c' * 64, kind='exception',
                       expected=dict(decision='open', evidence={'redistribution': 'unknown'}, effects=[]))
        packet['cases'].append(missing)
        result = evaluate(packet)
        self.assertEqual(result['counts'], {'matched': 3, 'unmatched': 1})
        self.assertFalse(result['candidate_minus_baseline'])
        for side in ('baseline', 'candidate'):
            packet[side]['cases'].append(dict(id=missing['id'], input=missing['input'],
                                             observed=dict(decision='open',
                                                           evidence={'redistribution': 'unknown'},
                                                           effects=[])))
            # The cost of the new observation is unknown for both routes.
            packet[side]['measures'] = {'calls': None, 'bytes': None}
        restored = evaluate(packet)
        self.assertEqual(restored['counts'], {'matched': 4})
        self.assertEqual({c['id'].split('/')[0] for c in restored['checks']}, population)
        self.assertEqual(restored['candidate_minus_baseline'], {'calls': None, 'bytes': None})
        self.assertFalse(restored['approval_granted'])
