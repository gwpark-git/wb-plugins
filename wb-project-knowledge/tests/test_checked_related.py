"""One-hop edition checks over local selections, including omission and recovery."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import resolve_knowledge as resolver


class CheckedLinks(unittest.TestCase):
    def setUp(self):
        """One link, a duplicate, a cycle and a name outside the selection."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.selection = self.root / 'selection.json'
        self.rows = []
        for key, related in [('a', ['b', 'outside', 'b']), ('b', ['a', 'c']), ('c', [])]:
            data = ('* ' + key + '\n').encode()
            (self.root / (key + '.org')).write_bytes(data)
            self.rows.append(dict(id=key, owner='example', related=related, path=key + '.org',
                                  sha256=hashlib.sha256(data).hexdigest()))
        self.select(self.rows)

    def select(self, rows):
        """Update only a disposable owner selection between calls."""
        self.selection.write_text(json.dumps(dict(schema=resolver.SCHEMA, sources=rows)))

    def links(self, key='a'):
        """Use the same public resolver route as the terminal."""
        return resolver.resolve(self.root, self.selection, key, 'checked-related')

    def test_exact_direction_one_hop_and_descriptor_compatibility(self):
        """A cycle stops at one hop. A stale target survives only in the old view."""
        descriptor = {k: self.rows[1][k] for k in ('id', 'owner', 'sha256')}
        result = self.links()
        self.assertEqual(result['checked_related'], [descriptor])
        self.assertEqual(result['coverage'], 'matching-selected-editions-only')
        (self.root / 'b.org').write_text('* b\nchanged\n')
        old = resolver.resolve(self.root, self.selection, 'a', 'related')
        self.assertEqual(old['related'], [descriptor, descriptor])
        self.assertEqual(self.links()['checked_related'], [])
        (self.root / 'b.org').write_text('* b\n')
        self.assertEqual(self.links(), result)

    def test_revoked_hidden_stale_and_symlink_are_indistinguishable(self):
        """Compare every field, including ordering, when a target disappears."""
        self.select([self.rows[0]])
        with patch.object(resolver, 'read', wraps=resolver.read) as observe:
            absent = self.links()
            self.assertEqual([x.args[0].name for x in observe.call_args_list], ['a.org'])
        self.select(self.rows)
        doc = self.root / 'b.org'
        doc.unlink()
        self.assertEqual(self.links(), absent)
        doc.write_bytes(b'changed')
        self.assertEqual(self.links(), absent)
        doc.unlink()
        doc.symlink_to(self.root / 'c.org')
        self.assertEqual(self.links(), absent)
        with self.assertRaisesRegex(resolver.Invalid, '^Source unavailable$'):
            self.links('b')
        with self.assertRaisesRegex(resolver.Invalid, '^Source unavailable$'):
            self.links('outside')

    def test_packet_reuses_observations_and_preserves_partial_success(self):
        """A target requested later as an origin is opened just once."""
        queries = [dict(source=k, mode='checked-related') for k in ('a', 'b', 'outside', 'a')]
        with patch.object(resolver, 'read', wraps=resolver.read) as observe:
            packet = resolver.resolve_batch(self.root, self.selection, queries)
            self.assertEqual([x.args[0].name for x in observe.call_args_list], ['a.org', 'b.org', 'c.org'])
        self.assertEqual(packet['status'], 'partial')
        self.assertEqual([i['status'] for i in packet['items']], ['ok', 'ok', 'unavailable', 'ok'])
        self.assertEqual(packet['items'][0], packet['items'][3])
        self.assertEqual([r['id'] for r in packet['items'][1]['result']['checked_related']], ['a', 'c'])
        self.select(self.rows[:1])
        self.assertEqual(resolver.resolve_batch(self.root, self.selection, queries)['items'][0]
                         ['result']['checked_related'], [])

    def test_policy_change_invalidates_whole_response(self):
        """A mutable policy cannot release a result calculated under its old contents."""
        old = json.loads(self.selection.read_text())
        changed = dict(old, sources=[])
        with patch.object(resolver, 'document', side_effect=[old, changed]):
            with self.assertRaisesRegex(resolver.Invalid, 'Selection changed'):
                self.links()

    def test_cli_partial_and_malformed(self):
        """Check status, shape and no text fallback at the real command boundary."""
        cmd = [sys.executable, '-B', resolver.__file__, '--root', str(self.root),
               '--selection', str(self.selection), '--batch']
        for requests, status in [([{'source': 'a', 'mode': 'checked-related'},
                                   {'source': 'none', 'mode': 'metadata'}], 3),
                                 ([{'source': 'a', 'mode': 'checked-related', 'query': 'hidden'}], 2)]:
            proc = subprocess.run(cmd, input=json.dumps(requests), capture_output=True, text=True)
            self.assertEqual(proc.returncode, status)
            reply = json.loads(proc.stdout)
            self.assertEqual('items' in reply, status == 3)
            self.assertNotIn('hidden', proc.stdout)
