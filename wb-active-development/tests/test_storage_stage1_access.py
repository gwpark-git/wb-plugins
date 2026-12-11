"""CLI oracles for scoped Stage 1 restoration using exact frozen readers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ad_common import digest, encoded
import storage_stage1_access as access
import test_storage_grouped as grouped_fixture
import test_storage_quarantine as single_fixture

SCRIPTS = Path(access.__file__).parent
# Detect refused archive opens even when the production CLI exits without output.
OBSERVED_MAIN = '''
import os, runpy, sys
script, *args = sys.argv[1:]
watch = set(os.environ['WB_STAGE1_TEST_FORBIDDEN'].split(':'))
def audit(event, args):
    if event == 'open' and isinstance(args[0], str) and (args[0] in watch or os.path.basename(args[0]) in watch):
        sys.stderr.write('FORBIDDEN archive open: ' + args[0] + '\\n')
sys.addaudithook(audit)
sys.path.insert(0, os.path.dirname(script))
sys.argv = [script, *args]
runpy.run_path(script, run_name='__main__')
'''


def save(path, body):
    path.write_bytes(encoded(body))
    return digest(path.read_bytes())


class Stage1(unittest.TestCase):
    def setUp(self):
        self.scratch = self.enterContext(tempfile.TemporaryDirectory(prefix='wb-stage1-'))
        self.base = Path(self.scratch)

    def prepare(self, layout, isolate=True, supplementary=False):
        fixture_module, fixture_type = ((grouped_fixture, grouped_fixture.Grouped) if layout == 'grouped'
                                        else (single_fixture, single_fixture.Quarantine))
        fixture = fixture_type('setUp')
        fixture.base = fixture.root = self.base
        fixture.setUp()
        self.w = fixture.w
        reader = self.w / 'reader'
        reader.mkdir()
        bundle = Path(os.environ.get(f'WB_STAGE1_{layout.upper()}_READER', SCRIPTS))
        names = access.READER_MODULES + (('storage_grouped',) if layout == 'grouped' else ())
        for name in names:
            shutil.copyfile(bundle / (name + '.py'), reader / (name + '.py'))
        pins = {entry.name: digest(entry.read_bytes()) for entry in reader.glob('*.py')}
        q, g = access.load_reader(self.w, {'layout': layout, 'reader_root': 'reader', 'reader_sha256': pins}, [])
        if g:
            os.setxattr(self.w / 'historical/a1/.hidden', 'user.stage1-synthetic', b'exact\x00attribute')
        if supplementary:
            if not hasattr(q, 'SUPPLEMENTARY_METADATA'):
                self.skipTest('Frozen v1 reader predates native xattr preservation')
            os.setxattr(self.w / 'old/a.sqlite3', 'user.stage1-synthetic', b'exact\x00attribute')
            fixture.m['supplementary_metadata'] = q.SUPPLEMENTARY_METADATA
            fixture.save()
        with patch.multiple(fixture_module, **({'q': q, 'g': g} if g else {'q': q})):
            packed = fixture.packed()
            if g:
                if isolate:
                    self.assertEqual(fixture.isolate()['state'], 'ISOLATED')
                self.catalogue = fixture.group
                self.item_id = 'A:historical/a1/.hidden'
                selected = g.run('lookup', {'schema': g.REQUEST, 'group': str(fixture.group), 'source': 'historical/a1/.hidden'})['matches'][0]
                self.old_path = self.w / selected['source']
                self.expected = fixture.known[selected['source']]
                self.owner = fixture.m['units'][0]['owner']
                self.archive_filename = 'payload.tar.xz'
                self.archive = self.catalogue / 'A' / self.archive_filename
            else:
                if isolate:
                    self.assertEqual(fixture.transition('isolate')['state'], 'ISOLATED')
                self.catalogue = fixture.batch
                self.item_id = 'a'
                selected = fixture.reference(item=self.item_id)['mapping']['matches'][0]
                self.old_path = self.w / selected['source']
                self.expected = fixture.a
                self.owner = fixture.m['entries'][0]['owner']
                self.archive_filename = 'a.tar.xz'
                self.archive = self.catalogue / selected['archive']
        for name in ('restored', 'authority'):
            (self.w / name).mkdir(mode=0o700)
        live_id = 'R-0123456789abcdef0123'
        source = self.w / 'authority' / 'requests' / live_id
        source.mkdir(parents=True)
        original = 'Synthetic user direction delegating needed internal first-stage access in this fixture.\n'.encode()
        (source / 'original.txt').write_bytes(original)
        self.save_live = lambda: save(source / 'record.json', self.live)
        self.live = {'schema': 'wb.user-request-record.v1', 'id': live_id, 'historical': False,
                     'source': {'thread_id': 'synthetic-thread', 'kind': 'live_conversation_message', 'role': 'user'},
                     'original': {'state': 'exact', 'sha256': digest(original), 'bytes': len(original),
                                  'path': f'requests/{live_id}/original.txt'}}
        self.save_live()
        self.policy = {'schema': access.POLICY, 'operation': 'internal-restore', 'workspace': str(self.w),
                       'catalogue': self.catalogue.relative_to(self.w).as_posix(), 'layout': layout,
                       'input_sha256': packed['input_sha256'], 'reader_root': 'reader', 'reader_sha256': pins,
                       'owner': self.owner, 'caller': 'synthetic-thread', 'restore_root': 'restored',
                       'excluded_paths': ['external_references'],
                       'live_request_id': live_id, 'live_record': self.pin(source / 'record.json'),
                       'live_original': self.pin(source / 'original.txt')}
        self.request = {'schema': access.REQUEST, 'owner': self.owner, 'caller': self.policy['caller'],
                        'item_id': self.item_id, 'purpose': 'compare a retained fixture', 'destination': 'restored/exact.bin'}
        self.decision = {**self.request, 'schema': access.DECISION, 'operation': 'internal-restore',
                         'catalogue': self.policy['catalogue'], 'input_sha256': self.policy['input_sha256'],
                         'live_request_id': live_id, 'source': selected['source'],
                         'original_sha256': digest(self.expected), 'archive_sha256': selected['archive_sha256'],
                         'need': 'Compare exact historical fixture bytes', 'alternative_assessment': 'Active fixture bytes differ'}
        self.policy_path = self.w / 'authority' / 'policy.json'
        self.request_path = self.w / 'authority' / 'request.json'
        self.decision_path = self.w / 'authority' / 'decision.json'
        self.save_scope()
        return fixture, q, g

    def pin(self, path):
        return {'path': str(path.relative_to(self.w)), 'sha256': digest(path.read_bytes())}

    def save_scope(self):
        save(self.decision_path, self.decision)
        self.policy['decision'] = self.pin(self.decision_path)
        self.policy_hash = save(self.policy_path, self.policy)

    def invoke(self, allow=False, execute=True, deny_archive=True, request_path=None, **request_updates):
        save(self.request_path, {**self.request, **request_updates})
        command = [sys.executable, '-c', OBSERVED_MAIN, str(SCRIPTS / 'storage_stage1_access.py'),
                   '--request', str(request_path or self.request_path), '--policy', str(self.policy_path),
                   '--policy-sha256', self.policy_hash]
        if execute:
            command.append('--execute')
        sibling = 'B' if self.policy['layout'] == 'grouped' else 'b.tar.xz'
        observed = self.archive_filename if deny_archive else sibling
        env = {**os.environ, 'WB_STAGE1_TEST_FORBIDDEN': observed}
        result = subprocess.run(command, capture_output=True, text=True, env=env, check=False, timeout=30)
        self.assertEqual(result.stderr, '', result)
        self.assertEqual(result.returncode, 0 if allow else 2, result)
        out = json.loads(result.stdout)
        self.assertEqual(out['allowed'], allow, out)
        return out

    def test_single_frozen_roundtrip_explicit_retry_and_legacy_rollback(self):
        fixture, q, _ = self.prepare('single')
        self.assertIn('execute', self.invoke(execute=False)['reason'])
        out = self.invoke(allow=True, deny_archive=False)
        restored = self.w / self.request['destination']
        self.assertEqual(restored.read_bytes(), self.expected)
        self.assertEqual(out['scope']['original_sha256'], digest(self.expected))
        self.assertFalse(self.old_path.exists())
        self.assertTrue(self.archive.exists())
        events = q.logs(self.catalogue, access.JOURNAL)
        self.assertEqual([event['event'] for event in events], ['authorized', 'verified', 'complete'])
        references = q.logs(self.catalogue, 'events.jsonl')
        self.assertEqual((references[-1]['origin'], references[-1]['outcome']), ('operational', 'demand'))
        self.assertEqual(self.invoke(allow=True), out)
        self.assertEqual(q.logs(self.catalogue, access.JOURNAL), events)
        self.assertEqual(q.logs(self.catalogue, 'events.jsonl'), references)
        with patch.object(single_fixture, 'q', q):
            self.assertEqual(fixture.transition('rollback', item_ids=['a'])['restored_item_ids'], ['a'])
        self.assertEqual(self.old_path.read_bytes(), self.expected)

    def test_single_qa_reference_records_request_and_pins_completion_separately(self):
        _, q, _ = self.prepare('single')
        initial_references = q.logs(self.catalogue, 'events.jsonl')
        self.decision['reference_origin'] = 'qa-verification'
        self.save_scope()
        out = self.invoke(allow=True, deny_archive=False)
        references = q.logs(self.catalogue, 'events.jsonl')
        self.assertEqual(references[:-1], initial_references)
        reference = references[-1]
        self.assertEqual((reference['origin'], reference['outcome']), ('qa-verification', 'request'))
        self.assertEqual(reference['evidence']['sha256'], self.policy['decision']['sha256'])
        journal = q.logs(self.catalogue, access.JOURNAL)
        self.assertEqual((journal[-1]['event'], journal[-1]['scope']['decision']), ('complete', self.policy['decision']))
        self.assertEqual(self.invoke(allow=True), out)
        self.assertEqual(q.logs(self.catalogue, 'events.jsonl'), references)
        self.assertEqual(q.logs(self.catalogue, access.JOURNAL), journal)

    def test_invalid_reference_origin_refuses_before_archive_and_journal(self):
        _, q, _ = self.prepare('single')
        initial_references = q.logs(self.catalogue, 'events.jsonl')
        for origin in ('historical-static', None):
            with self.subTest(origin=origin):
                self.decision['reference_origin'] = origin
                self.save_scope()
                self.assertIn('reference_origin', self.invoke()['reason'])
        self.assertEqual(q.logs(self.catalogue, 'events.jsonl'), initial_references)
        self.assertFalse((self.catalogue / access.JOURNAL).exists())
        self.assertFalse((self.w / self.request['destination']).exists())

    def test_grouped_frozen_exact_member_scope_and_stage2_hold(self):
        fixture, q, g = self.prepare('grouped')
        self.assertIn('scope', self.invoke(item_id='B:historical/b1/.hidden')['reason'])
        marker = self.catalogue / 'stage2-A.json'
        marker.symlink_to(self.w / 'sentinel')
        self.assertIn('Second-stage', self.invoke()['reason'])
        marker.unlink()
        (self.catalogue / 'stage2-B.json').write_text('unrelated sibling evidence')
        out = self.invoke(allow=True, deny_archive=False)
        self.assertFalse(out['co_members_materialized'])
        self.assertEqual([file.name for file in (self.w / 'restored').iterdir()], ['exact.bin'])
        restored = self.w / self.request['destination']
        self.assertEqual(restored.read_bytes(), self.expected)
        self.assertEqual(os.getxattr(restored, 'user.stage1-synthetic'), b'exact\x00attribute')
        self.assertFalse(self.old_path.exists())
        marked = g.run('lookup', {'schema': g.REQUEST, 'group': str(fixture.group), 'source': self.decision['source']})
        self.assertTrue(marked['metadata_only'])
        self.assertFalse(marked['matches'][0]['payload_access_authorized'])
        with patch.multiple(grouped_fixture, q=q, g=g):
            self.assertTrue(fixture.restore({self.item_id: 'released/legacy'})['allowed'])
        self.assertEqual((self.w / 'released/legacy').read_bytes(), self.expected)

    def test_wrong_or_stale_authority_and_protected_collision_precede_payload(self):
        self.prepare('grouped')
        self.assertIn('protected input', self.invoke(request_path=self.archive)['reason'])
        self.assertIn('Excluded', self.invoke(request_path=self.w / 'external_references' / 'request.json')['reason'])
        for mutation in ({'caller': 'another-thread'}, {'purpose': 'another-use'}, {'destination': 'restored/another'}):
            self.invoke(**mutation)
        self.assertIn('Pinned', self.changed_decision())
        self.save_scope()
        self.live['source']['role'] = 'assistant'
        live_path = self.w / self.policy['live_record']['path']
        self.save_live()
        self.policy['live_record'] = self.pin(live_path)
        self.save_scope()
        self.assertIn('live user source', self.invoke()['reason'])
        self.live['source']['role'] = 'user'
        self.save_live()
        self.policy['live_record'] = self.pin(live_path)
        self.save_scope()
        dest = self.w / self.request['destination']
        dest.write_bytes(b'new bytes that must survive')
        self.assertIn('collision', self.invoke()['reason'])
        self.assertEqual(dest.read_bytes(), b'new bytes that must survive')
        self.policy['restore_root'] = 'sentinel'
        self.request['destination'] = self.decision['destination'] = 'sentinel/unsafe'
        self.save_scope()
        self.assertIn('dedicated', self.invoke()['reason'])
        self.assertFalse((self.catalogue / access.JOURNAL).exists())

    def changed_decision(self):
        with self.decision_path.open('ab') as output:
            output.write(b'\n')
        return self.invoke()['reason']

    def test_interruption_after_publish_resumes_from_verified_identity(self):
        self.prepare('grouped')
        original = access.publish

        def interrupt(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError('fixture interruption after publication')

        with patch.object(access, 'publish', side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, 'fixture interruption'):
                access.run(self.request, self.policy_path, self.policy_hash, True)
        restored = self.w / self.request['destination']
        self.assertEqual(restored.read_bytes(), self.expected)
        self.assertEqual(self.invoke(allow=True)['bytes'], len(self.expected))
        self.assertEqual(restored.stat().st_nlink, 1)

    def test_verified_but_unisolated_archive_is_protected(self):
        self.prepare('single', isolate=False)
        self.assertIn('first-stage', self.invoke()['reason'])
        self.assertTrue(self.old_path.exists())

    def test_single_second_stage_marker_denies_delegated_access(self):
        self.prepare('single')
        marker = self.catalogue / 'stage2-a.json'
        marker.symlink_to(self.w / 'current')
        self.assertIn('Second-stage', self.invoke()['reason'])
        self.assertFalse((self.catalogue / access.JOURNAL).exists())
        marker.unlink()
        (self.catalogue / 'stage2-b.json').write_text('unrelated sibling evidence')
        self.assertTrue(self.invoke(allow=True, deny_archive=False)['allowed'])

    def test_single_new_supplementary_metadata_roundtrip(self):
        self.prepare('single', supplementary=True)
        self.invoke(allow=True, deny_archive=False)
        restored = self.w / self.request['destination']
        self.assertEqual(os.getxattr(restored, 'user.stage1-synthetic'), b'exact\x00attribute')

    def test_changed_archive_leaves_one_unverified_slot_and_no_output(self):
        self.prepare('grouped')
        with self.archive.open('r+b') as archive:
            offset = 32
            archive.seek(offset)
            byte = archive.read(1)
            archive.seek(offset)
            archive.write(bytes([byte[0] ^ 1]))
        self.assertIn('archive hash changed', self.invoke(deny_archive=False)['reason'])
        self.assertIn('Unverified private staging', self.invoke()['reason'])
        self.assertEqual(len(list(self.catalogue.glob('.stage1-*'))), 1)
        self.assertFalse((self.w / self.request['destination']).exists())
