"""Synthetic CLI behavior oracles; no real requests, native runtime or network.

"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / 'scripts/request_records.py'


class RequestRecordsTests(unittest.TestCase):
    def setUp(self):
        self.area = tempfile.TemporaryDirectory(prefix='wb-request-fixture-')
        self.addCleanup(self.area.cleanup)
        self.work = Path(self.area.name)
        self.root = self.work / 'ledger'
        self.serial = 0

    def test_observation_is_optional_and_preserves_original(self):
        first,_,_=self.capture()
        self.assertEqual(self.call('observations','--id',first['id'])['events'],[])
        (self.root/'workflow-observation.json').write_text(json.dumps({'schema':'wb.request-observation.v1','enabled':True}))
        second,_,original=self.capture(key='second-observed')
        self.event(second['id'],status='in_progress',correlation={'operation':'fixture-check'})
        observed=self.call('observations','--id',second['id'])['events']
        self.assertEqual([v['status'] for v in observed],['received','in_progress'])
        self.assertEqual(observed[-1]['operation'],'fixture-check')
        self.assertEqual(Path(original).read_bytes(),(self.root/'requests'/second['id']/'original.txt').read_bytes())

    def call(self, *arguments, expected=0, extra=()):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-B', str(HELPER), '--root', str(self.root),
                                 *extra, *arguments], capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def input(self, name, value):
        self.serial += 1
        path = self.work / (str(self.serial) + '-' + name)
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode('utf8'))
        return str(path)

    def capture(self, key='source-one', raw=b'Please check a documentation link.\r\n', language='en', historical=False):
        meta = self.input('source.json', {'source': {'key': key, 'kind': 'synthetic_user_message',
                          'role': 'user', 'thread_id': 'synthetic-thread', 'timestamp': None,
                          'order': 7, 'locator': 'synthetic-message'}, 'language': language,
                          'historical': historical, 'provenance_note': 'Synthetic fixture only.'})
        original = self.input('original.txt', raw)
        return self.call('capture', '--metadata', meta, '--source-file', original), meta, original

    def event(self, identity, **patch):
        value = {'actor': 'synthetic-reviewer', 'status': 'in_progress',
                 'treatment': 'Inspect the declared link.', **patch}
        return self.call('event', '--id', identity, '--event', self.input('event.json', value))

    def manifest(self):
        return json.loads((self.root / 'manifest.json').read_bytes())

    def live(self, content, historical=False):
        meta = self.input('source.json', dict(source=dict(
            key='test-' + str(self.serial), kind='live_user_message',
            role='user', thread_id='fixture'), historical=historical))
        original = self.input('original.txt', content.encode())
        row = self.call('capture', '--metadata', meta, '--source-file', original)
        return ['brief', '--id', row['id'], '--thread', 'fixture']

    def test_brief_controls_are_independent_and_request_local(self):
        for body, prompt, urgent in [
            ('[urgent] go', False, True), ('[urgent]\nGo', False, True),
            ('(request bypass) go', True, False), ('[urgent] (request bypass)\nGo', True, True),
            ('(request bypass) [urgent] go', True, False),
            ('Text\n[urgent] go', False, False), (' [urgent] go', False, False),
            ('\n[urgent] go', False, False), ('[URGENT] go', False, False),
            ('> [urgent] go', False, False), ('\ufeff[urgent] go', False, False),
            ('Use \x60[urgent]\x60 or (request bypass) as examples', False, False),
            ('(request bypass)example', False, False), ('Go', False, False),
            ('(request bypass)', True, False), (' (request bypass) go', False, False),
            ('(Request bypass) go', False, False), ('(request  bypass) go', False, False),
            ('(request bypass)\nInspect', True, False), ('Inspect (request bypass)', False, False)
        ]:
            with self.subTest(body=body):
                args = self.live(body)
                before = self.manifest()
                result = self.call(*args)
                self.assertEqual((result['skip_prompt'], result['skip_tool_review']), (prompt, urgent))
                self.assertEqual(len(result['notices']), int(prompt) + int(urgent))
                self.assertEqual(result['needs_draft'], not prompt)
                self.assertFalse(result['approval_granted'])
                self.assertEqual(result['original_sha256'], hashlib.sha256(body.encode()).hexdigest())
                self.assertEqual(self.manifest(), before)

    def test_brief_actor_and_integrity(self):
        args = self.live('[urgent] (request bypass) is example input.')
        self.assertEqual(self.call(*args, '--quoted-prefix')['notices'], [])
        mixed = self.call(*args, '--quoted-prompt')
        self.assertTrue(mixed['skip_tool_review'])
        self.assertFalse(mixed['skip_prompt'])
        self.call('brief', '--id', '../other', '--thread', 'fixture', expected=2)
        cue = 'Run this method directly without rephrasing.'
        args = self.live(cue + '\nInspect local files.')
        self.assertFalse(self.call(*args)['skip_prompt'])
        self.assertTrue(self.call(*args, '--direct-cue', cue)['skip_prompt'])
        self.call(*args, '--direct-cue', 'method', expected=2)
        self.call(*args[:-1], 'wrong', expected=2)
        self.call(*self.live('[urgent] old', historical=True), expected=2)
        self.event(args[2], status='cancelled', response={'language': 'en', 'text': 'Cancelled.'})
        self.call(*args, expected=2)
        args = self.live('[urgent] inspect')
        target = self.root / 'requests' / args[2] / 'original.txt'
        target.chmod(0o600)
        target.write_bytes(b'changed')
        self.call(*args, expected=2)

    def test_brief_draft_is_separate(self):
        args = self.live('[urgent] report')
        draft = dict(objective='Find report', context='Latest', scope='Read only',
                     steps='Check path', acceptance='Exists', summary='Checking the report path.')
        path = self.input('draft.json', draft)
        out = self.call(*args, '--draft', path)
        self.assertFalse(out['needs_draft'])
        self.assertTrue(out['skip_tool_review'])
        self.assertIn('Read only', out['working_prompt'])
        self.assertEqual(out['summary'], draft['summary'])
        self.assertEqual(self.manifest()['records'][0]['title'], '[urgent] report')
        self.call(*self.live('(request bypass) run'), '--draft', path, expected=2)
        self.call(*args, '--draft', self.input('bad.json', {'summary': 'only'}), expected=2)

    def test_exact_unicode_crlf_and_source_dedup(self):
        body = 'Original  two spaces\r\nNext line🙂\n'.encode('utf8')
        first, meta, original = self.capture(raw=body, language='en')
        raw_path = self.root / 'requests' / first['id'] / 'original.txt'
        self.assertEqual(raw_path.read_bytes(), body)
        before = (self.root / 'manifest.json').read_bytes()
        second = self.call('capture', '--metadata', meta, '--source-file', original)
        self.assertTrue(second['deduplicated'])
        self.assertEqual(first['id'], second['id'])
        self.assertEqual((self.root / 'manifest.json').read_bytes(), before)
        third, _, _ = self.capture(key='different-source', raw=body, language='en')
        self.assertNotEqual(first['id'], third['id'])
        rows = self.manifest()['records']
        self.assertEqual([row['received_order'] for row in rows], [1, 2])
        self.assertEqual([row['source']['order'] for row in rows], [7, 7])
        self.assertIsNone(rows[0]['source']['timestamp'])
        self.assertEqual(rows[0]['original']['sha256'], hashlib.sha256(body).hexdigest())

    def test_same_key_cannot_replace_original(self):
        first, meta, _ = self.capture()
        folder = self.root / 'requests' / first['id']
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        error = self.call('capture', '--metadata', meta, '--source-file',
                          self.input('changed.txt', b'A reconstructed different prompt.'), expected=2)
        self.assertEqual(error['error']['code'], 'source_changed')
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)

    def test_modified_original_refused_without_status_write(self):
        first, _, _ = self.capture()
        folder = self.root / 'requests' / first['id']
        history = (folder / 'history.jsonl').read_bytes()
        projection = (self.root / 'manifest.json').read_bytes()
        original = folder / 'original.txt'
        original.chmod(0o600)
        original.write_bytes(b'Modified after capture.')
        event = self.input('event.json', {'actor': 'synthetic-reviewer', 'status': 'in_progress',
                                        'treatment': 'Try an update after tampering.'})
        error = self.call('event', '--id', first['id'], '--event', event, expected=2)
        self.assertEqual(error['error']['code'], 'original_changed')
        self.assertEqual((folder / 'history.jsonl').read_bytes(), history)
        self.assertEqual((self.root / 'manifest.json').read_bytes(), projection)

    def test_append_history_completion_and_separate_feedback(self):
        first, _, _ = self.capture()
        history = self.root / 'requests' / first['id'] / 'history.jsonl'
        before = history.read_bytes()
        self.event(first['id'])
        self.assertTrue(history.read_bytes().startswith(before))
        self.event(first['id'], status='completed', treatment='Checked the named documentation link.',
                   outcome='The declared local link resolves.',
                   evidence=[{'kind': 'artifact', 'locator': 'synthetic/check.json'}],
                   response={'language': 'en', 'text': 'The requested link check is complete; no product runtime was tested.'})
        row = self.manifest()['records'][0]
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['latest']['seq'], 3)
        self.assertEqual(row['latest']['evidence'][0]['kind'], 'artifact')
        self.assertFalse(row['latest']['notification']['delivered'])
        self.assertEqual(self.call('verify')['records'], 1)

    def test_host_input_interrupts_and_resumes_the_same_request(self):
        first, _, _ = self.capture(raw=b'Apply the change on the actual target.')
        identity = first['id']
        pending = dict(actor='operator', status='blocked', treatment='Wait for the Host command.',
                       incomplete_reason='Only the researcher can run the Host command.',
                       outcome='The local check passed.', evidence=[{'kind': 'behavior', 'locator': 'local/result'}],
                       response={'language': 'en', 'text': 'Can you run the Host command and return its result?'},
                       notification={'delivered': True, 'locator': 'synthetic conversation / question 1'})
        self.event(identity, **pending)
        refused = self.input('premature.json', dict(pending, status='completed'))
        self.assertEqual(self.call('event', '--id', identity, '--event', refused, expected=2)['error']['code'],
                         'incomplete_reason')
        self.assertEqual(self.manifest()['records'][0]['status'], 'blocked')
        self.event(identity, treatment='Received the Host reply and resumed the requested operation.')
        self.event(identity, status='completed', treatment='Checked the actual target.',
                   outcome='The target reported the requested state.',
                   evidence=[{'kind': 'behavior', 'locator': 'target/result'}],
                   response={'language': 'en', 'text': 'The target confirmed the change.'})
        row, = self.manifest()['records']
        self.assertEqual((row['id'], row['status'], row['latest']['seq']), (identity, 'completed', 4))

    def test_missing_original_and_historical_are_not_running(self):
        metadata = self.input('missing.json', {'source': {'key': 'missing', 'kind': 'unavailable_user_source',
                             'role': 'user', 'timestamp': None, 'order': None}, 'language': 'en'})
        record = self.call('capture', '--metadata', metadata, '--missing-original-reason', 'Original source was not retained.')
        self.assertEqual(record['status'], 'blocked')
        row = self.manifest()['records'][0]
        self.assertEqual(row['original']['state'], 'missing')
        self.assertIsNone(row['original']['path'])
        event = self.input('event.json', {'actor': 'reviewer', 'status': 'implemented',
                  'treatment': 'Do not claim missing-source work.', 'outcome': 'Unsupported claim.',
                  'evidence': [{'kind': 'source', 'locator': 'synthetic/source'}]})
        self.assertEqual(self.call('event', '--id', record['id'], '--event', event, expected=2)['error']['code'], 'original_missing')
        historical, _, _ = self.capture(key='historical', historical=True)
        self.assertEqual(historical['status'], 'deferred')

    def test_language_and_dependency_refusals_and_parallel_status(self):
        first, _, _ = self.capture(key='one', language='ko')
        second, _, _ = self.capture(key='two', language='ko')
        self.event(first['id'], queue_order=2, depends_on=[second['id']])
        self.event(second['id'], queue_order=1)
        self.assertEqual([row['status'] for row in self.manifest()['records']], ['in_progress', 'in_progress'])
        cycle = self.input('cycle.json', {'actor': 'reviewer', 'status': 'queued', 'treatment': 'Propose a cycle.',
                                        'depends_on': [first['id']]})
        self.assertEqual(self.call('event', '--id', second['id'], '--event', cycle, expected=2)['error']['code'], 'dependency_invalid')
        wrong = self.input('language.json', {'actor': 'reviewer', 'status': 'in_progress', 'treatment': 'Keep languages distinct.',
                                           'response': {'language': 'en', 'text': 'Wrong response language.'}})
        self.assertEqual(self.call('event', '--id', first['id'], '--event', wrong, expected=2)['error']['code'], 'response_language')

    def test_projection_rebuild_and_history_tamper_detection(self):
        record, _, _ = self.capture()
        original = self.root / 'requests' / record['id'] / 'original.txt'
        history = original.with_name('history.jsonl')
        raw, events = original.read_bytes(), history.read_bytes()
        (self.root / 'manifest.json').write_text('{}')
        self.assertEqual(self.call('verify', expected=2)['error']['code'], 'projection_stale')
        self.call('rebuild')
        self.call('verify')
        self.assertEqual((original.read_bytes(), history.read_bytes()), (raw, events))
        history.write_bytes(events.replace(b'Capture only', b'Changed only', 1))
        self.assertEqual(self.call('verify', expected=2)['error']['code'], 'history_changed')

    def test_nonempty_root_symlink_and_exclusion_leave_sources(self):
        self.root.mkdir()
        sentinel = self.root / 'manifest.json'
        sentinel.write_bytes(b'Unrelated protected source.')
        metadata = self.input('metadata.json', {'source': {'key': 'one', 'kind': 'synthetic', 'role': 'user'}})
        raw = self.input('raw.txt', b'Synthetic source.')
        self.assertEqual(self.call('capture', '--metadata', metadata, '--source-file', raw, expected=2)['error']['code'], 'root_unrecognized')
        self.assertEqual(sentinel.read_bytes(), b'Unrelated protected source.')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['manifest.json'])
        linked = self.work / 'linked.txt'
        linked.symlink_to(raw)
        self.call('capture', '--metadata', metadata, '--source-file', str(linked), expected=2)
        excluded = self.work / 'excluded'
        error = self.call('capture', '--metadata', metadata, '--source-file', str(excluded / 'never-probe.txt'),
                          expected=2, extra=('--excluded-root', str(excluded)))
        self.assertEqual(error['error']['code'], 'excluded_path')

    def test_busy_ledger_refuses_without_wait_or_status_write(self):
        first, _, _ = self.capture()
        history = self.root / 'requests' / first['id'] / 'history.jsonl'
        before = history.read_bytes(), (self.root / 'manifest.json').read_bytes()
        with (self.root / '.lock').open('rb') as locked:
            fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
            error = self.call('verify', expected=2)
        self.assertEqual(error['error']['code'], 'ledger_busy')
        self.assertEqual((history.read_bytes(), (self.root / 'manifest.json').read_bytes()), before)


if __name__ == '__main__':
    unittest.main()
