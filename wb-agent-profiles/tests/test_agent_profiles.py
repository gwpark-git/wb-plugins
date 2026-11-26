"""Observable lifecycle, cross-process allocation, provenance and learning gates."""
import concurrent.futures
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent_profiles.py"
spec = importlib.util.spec_from_file_location("agent_profiles", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "store"
        self.store = m.Store(self.root, create=True)
        self.addCleanup(self.store.close)
        self.store.create("P-Test", {"purpose": "Inspect numerical evidence", "limits": "No approval authority"})

    def invoke(self, caller="thread-a"):
        return self.store.invoke("P-Test", caller, "Bounded inspection")

    def finish(self, ident, caller="thread-a"):
        self.store.note("P-Test", ident, caller, "Observed a bounded result", ["test-log:case-1"])
        self.store.set_state("P-Test", ident, caller, "DONE")

    def proposal(self):
        data = self.store.learning_input("P-Test")
        data.pop("memories")
        data.update(reviewed_by="P-Profiler", review_basis="Compared source and test-log:case-1", lessons=[])
        return data

    def test_snapshot_and_independent_memory(self):
        first, second = self.invoke(), self.invoke("thread-b")
        a = self.root / "P-Test/instances" / f"{first['id']:06d}"
        b = self.root / "P-Test/instances" / f"{second['id']:06d}"
        master = self.root / "P-Test/master/v000001.json"
        self.assertEqual(master.read_bytes(), (a / "snapshot.json").read_bytes())
        self.assertEqual((a / "snapshot.json").read_bytes(), (b / "snapshot.json").read_bytes())
        self.store.note("P-Test", first["id"], "thread-a", "A-only note", ["log:a"])
        self.assertEqual(json.loads((b / "memory.json").read_text()), [])
        self.assertEqual(json.loads(master.read_text())["lessons"], [])

    def test_wrong_caller_rejected_and_idle_retains_instance(self):
        ident = self.invoke()["id"]
        self.store.set_state("P-Test", ident, "thread-a", "IDLE")
        with self.assertRaisesRegex(ValueError, "Caller"):
            self.store.set_state("P-Test", ident, "thread-b", "ACTIVE")
        result = self.store.set_state("P-Test", ident, "thread-a", "ACTIVE")
        self.assertEqual(result["id"], ident)
        self.assertEqual(result["generation"], 1)
        self.assertEqual(self.store.status("P-Test")["next_instance_id"], 2)

    def test_active_and_parked_block_learning(self):
        ident = self.invoke()["id"]
        for state in ("ACTIVE", "IDLE", "PARKED"):
            with self.subTest(state=state):
                if state != "ACTIVE":
                    self.store.set_state("P-Test", ident, "thread-a", state)
                self.assertEqual(self.store.status("P-Test")["master_status"], "LOCKED")
                with self.assertRaisesRegex(ValueError, "must be DONE"):
                    self.store.learning_input("P-Test")

    def test_all_done_gate_rechecked_at_commit_after_new_invoke(self):
        first = self.invoke()["id"]
        self.finish(first)
        proposal = self.proposal()
        self.invoke("thread-b")
        with self.assertRaisesRegex(ValueError, "must be DONE"):
            self.store.consolidate("P-Test", proposal)
        self.assertEqual(self.store.status("P-Test")["master_version"], 1)

    def test_active_instance_cannot_be_merged_even_with_matching_receipt(self):
        ident = self.invoke()["id"]
        self.store.note("P-Test", ident, "thread-a", "Work not yet finished", ["test-log:in-progress"])
        row = self.store.instance("P-Test", ident)
        proposal = {"name": "P-Test", "expected_version": 1, "instance_receipts": [{"id": ident, "generation": 1, "memory_sha256": m.digest(json.loads(row["memory"]))}], "reviewed_by": "P-Profiler", "review_basis": "Attempted premature learning", "lessons": []}
        with self.assertRaisesRegex(ValueError, "must be DONE"):
            self.store.consolidate("P-Test", proposal)
        self.assertEqual(self.store.status("P-Test")["master_version"], 1)

    def test_reviewed_learning_and_archived_resume_generations(self):
        ident = self.invoke()["id"]
        self.finish(ident)
        proposal = self.proposal()
        proposal["lessons"] = [{"summary": "Observe actual outputs", "action": "Retain a direct numerical oracle", "scope": "Local numerical checks", "evidence": ["test-log:case-1"], "source_instances": [{"id": ident, "generation": 1}]}]
        self.store.consolidate("P-Test", proposal)
        result = self.store.status("P-Test")
        self.assertEqual(result["master_version"], 2)
        self.assertEqual(result["instances"][0]["archived"], 1)
        old = self.root / "P-Test/master/v000001.json"
        self.assertTrue(old.exists())
        resumed = self.store.set_state("P-Test", ident, "thread-a", "ACTIVE")
        self.assertEqual(resumed["generation"], 2)
        self.assertEqual(resumed["merged_generation"], 1)
        self.assertEqual(resumed["archived"], 0)
        self.assertTrue(json.loads((self.root / "P-Test/instances/000001/memory.json").read_text()))
        self.finish(ident)
        self.assertEqual(self.store.learning_input("P-Test")["instance_receipts"][0]["generation"], 2)
        self.assertEqual(self.invoke("thread-b")["id"], 2)

    def test_stale_or_changed_memory_proposals_rejected(self):
        ident = self.invoke()["id"]
        self.finish(ident)
        proposal = self.proposal()
        bad = dict(proposal, expected_version=2)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.store.consolidate("P-Test", bad)
        self.store.set_state("P-Test", ident, "thread-a", "ACTIVE")
        self.finish(ident)
        with self.assertRaisesRegex(ValueError, "receipts"):
            self.store.consolidate("P-Test", proposal)

    def test_malformed_lesson_cannot_change_persona_or_permissions(self):
        ident = self.invoke()["id"]
        self.finish(ident)
        proposal = self.proposal()
        proposal["lessons"] = [{"permissions": "approve-publication"}]
        with self.assertRaisesRegex(ValueError, "schema"):
            self.store.consolidate("P-Test", proposal)
        self.assertEqual(self.store.status("P-Test")["master_version"], 1)

    def test_projection_failure_never_reuses_reserved_id(self):
        blocked = self.root / "P-Test/instances/000001"
        blocked.mkdir(parents=True)
        (blocked / "snapshot.json").write_text("owner-edited snapshot")
        with self.assertRaisesRegex(ValueError, "Immutable projection"):
            self.invoke()
        self.assertEqual(self.store.status("P-Test")["next_instance_id"], 2)
        self.assertEqual((blocked / "snapshot.json").read_text(), "owner-edited snapshot")
        self.assertEqual(self.invoke("thread-b")["id"], 2)

    def test_concurrent_cli_invocations_allocate_unique_ids(self):
        def call(n):
            result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "invoke", "--name", "P-Test", "--caller", f"thread-{n}", "--task", "Concurrent bounded task"], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)["id"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(call, range(8)))
        self.assertEqual(sorted(ids), list(range(1, 9)))
        self.assertEqual(len(self.store.status("P-Test")["instances"]), 8)

    def test_concurrent_merge_and_invoke_have_serializable_outcome(self):
        ident = self.invoke()["id"]
        self.finish(ident)
        proposal_path = self.base / "proposal.json"
        proposal_path.write_text(json.dumps(self.proposal()))
        prefix = [sys.executable, str(SCRIPT), "--root", str(self.root)]
        commands = [prefix + ["consolidate", "--name", "P-Test", "--proposal-file", str(proposal_path)], prefix + ["invoke", "--name", "P-Test", "--caller", "thread-b", "--task", "Racing assignment"]]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda command: subprocess.run(command, capture_output=True, text=True, timeout=20), commands))
        merge, invocation = results
        self.assertEqual(invocation.returncode, 0, invocation.stderr)
        snapshot = json.loads(self.store.instance("P-Test", 2)["snapshot"])
        if merge.returncode == 0:
            self.assertEqual(snapshot["version"], 2)
            self.assertEqual(self.store.status("P-Test")["master_version"], 2)
        else:
            self.assertEqual(merge.returncode, 2)
            self.assertIn("must be DONE", merge.stderr)
            self.assertEqual(snapshot["version"], 1)
            self.assertEqual(self.store.status("P-Test")["master_version"], 1)

    def test_excluded_root_no_create_and_symlink_refusal(self):
        excluded = self.base / "denied-not-present"
        with self.assertRaisesRegex(ValueError, "Excluded"):
            m.Store(excluded / "store", create=True, excluded=[excluded])
        self.assertFalse(excluded.exists())
        link = self.base / "alias"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            m.Store(link)

    def test_init_refuses_unknown_existing_schema_without_relabeling(self):
        other = self.base / "future-store"
        other.mkdir()
        connection = m.sqlite3.connect(other / "index.sqlite3")
        connection.execute("PRAGMA user_version=7")
        connection.close()
        before = (other / "index.sqlite3").read_bytes()
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            unexpected = m.Store(other, create=True)
            unexpected.close()
        self.assertEqual((other / "index.sqlite3").read_bytes(), before)

    def test_done_requires_saved_memory_and_repeated_done_is_idempotent(self):
        ident = self.invoke()["id"]
        with self.assertRaisesRegex(ValueError, "Save completion"):
            self.store.set_state("P-Test", ident, "thread-a", "DONE")
        self.finish(ident)
        self.assertEqual(self.store.set_state("P-Test", ident, "thread-a", "DONE")["generation"], 1)
        with self.assertRaisesRegex(ValueError, "Resume"):
            self.store.note("P-Test", ident, "thread-a", "Late note", ["log:late"])


if __name__ == "__main__":
    unittest.main()
