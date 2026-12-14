"""Decision and refusal oracles using the documented assessment example."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        protocol = (PACKAGE / 'references/protocol.org').read_text()
        example = protocol.split(':CUSTOM_ID: request-assessment', 1)[1]
        self.data = json.loads(example.split('#+begin_src json', 1)[1].split('#+end_src', 1)[0])
        self.change = self.data['change']

    def assess(self, valid=True, raw=None):
        with tempfile.TemporaryDirectory() as work:
            result = subprocess.run([sys.executable, '-B', str(PACKAGE / 'scripts/active_development.py'),
                                     'assess'], input=json.dumps(self.data) if raw is None else raw,
                                    text=True, cwd=work, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0 if valid else 2, result.stderr)
            self.assertEqual(list(Path(work).iterdir()), [])
            if valid:
                out = json.loads(result.stdout)
                self.assertFalse(out['approval_granted'])
                self.assertEqual(list(out)[-1], 'license_summary')
                self.assertIn('MIT', out['license_summary'][0]['notice'])
                import hashlib
                digest = hashlib.sha256((PACKAGE / 'scripts/ad_assessment.py').read_bytes()).hexdigest()
                self.assertIn(digest, out['license_summary'][0]['notice'])
                return out
            self.assertEqual(json.loads(result.stderr)['status'], 'refused-or-incomplete')

    def test_local_and_direct(self):
        direct = self.assess()
        self.assertEqual((direct['decision'], direct['scope']), ('improve-now', 'direct-interface'))
        self.change['effects'] = []
        self.assertEqual(self.assess()['scope'], 'local')
        self.data['change'] = None
        self.assertEqual(self.assess()['decision'], 'reuse')
        self.data['tools'][0]['usable'] = False
        self.assertEqual(self.assess()['decision'], 'fallback')

    def test_second_order(self):
        self.change['effects'].append(dict(source='view', target='exporter', impact='minor'))
        result = self.assess()
        self.assertEqual(result['decision'], 'defer')
        self.assertIn('view → exporter', ' '.join(result['reasons']))
        item = result['requirement']
        self.assertEqual(item['current_route'], ['reader'])
        self.assertEqual(item['owner'], self.change['owner'])
        self.assertEqual(item['effects'], self.change['effects'])

    def test_unmet_conditions(self):
        for field in ('authorized', 'small', 'reversible', 'impact_known', 'resources_ready', 'tests_ready'):
            self.change[field] = False
            self.assertEqual(self.assess()['decision'], 'defer')
            self.change[field] = True
        for impact in ('material', 'unknown'):
            self.change['effects'][0]['impact'] = impact
            self.assertEqual(self.assess()['decision'], 'defer')

    def test_invalid_facts(self):
        self.data['urgent'] = True
        self.assess(False)
        del self.data['urgent']
        self.change['authorized'] = 'true'
        self.assess(False)
        self.assess(False, '{"request":1,"request":2}')
        self.assess(False, ' ' * 65537)
        self.assess(False, '[]')
