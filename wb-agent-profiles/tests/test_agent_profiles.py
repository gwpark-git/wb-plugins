"""Observable lifecycle, cross-process allocation, provenance and learning gates."""
import concurrent.futures
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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

    def test_selected_assignment_history_survives_reuse(self):
        inst = self.invoke()
        self.assertEqual(self.store.observations("P-Test", inst["id"], "thread-a")["events"], [])
        (self.root / "workflow-observation.json").write_text(json.dumps({"schema":"wb.assignment-observation.v1","enabled":True}))
        self.store.set_state("P-Test", inst["id"], "thread-a", "IDLE")
        self.store.set_state("P-Test", inst["id"], "thread-a", "ACTIVE", "new-worker")
        self.store.set_state("P-Test", inst["id"], "thread-a", "ACTIVE", "new-worker")
        observed = self.store.observations("P-Test",inst["id"],"thread-a")["events"]
        self.assertEqual([x["status"] for x in observed], ["IDLE","ACTIVE"])
        self.assertEqual(observed[1]["relations"][0]["id"], observed[0]["id"])
        with self.assertRaises(ValueError):
            self.store.observations("P-Test",inst["id"],"other-caller")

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

    def revision(self, **changes):
        return {"name": "P-Test", "expected_version": 1,
                "persona": {"purpose": "Inspect units and uncertainty", "limits": "No approval authority"},
                "revised_by": "Profile owner", "revision_basis": "Reviewed the role's observed responsibilities",
                "evidence": ["test-log:role-review"]} | changes

    def test_managed_invocation_replay_repairs_projection_and_checks_original_subject(self):
        ordinary = self.invoke()
        subject = m.digest(["fixture", "sub"])
        edition = m.digest(json.loads(self.store.master("P-Test")["document"]))
        keys = dict(operation="reservation", subject_sha256=subject, snapshot_sha256=edition)
        def invoke(store, **changes):
            return store.invoke_bound("P-Test", "sub-session", "Isolated task", "native-thread", **(keys | changes))
        with mock.patch.object(self.store, "project_instance", side_effect=OSError("interrupted projection")):
            with self.assertRaises(OSError):
                invoke(self.store)
        def concurrent_call(_):
            store = m.Store(self.root)
            try:
                return invoke(store)
            finally:
                store.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(concurrent_call, range(3)))
        self.assertEqual(len({r["id"] for r in rows}), 1)
        ident = rows[0]["id"]
        self.assertNotEqual(ordinary["id"], ident)
        self.assertEqual(json.loads((Path(rows[0]["instance_path"]) / "snapshot.json").read_text())["version"], 1)
        for changes in (dict(operation="different"), dict(subject_sha256="b"*64), dict(snapshot_sha256="a"*64)):
            with self.assertRaises(ValueError):
                invoke(self.store, **changes)
        with self.assertRaises(ValueError):
            self.store.instance_bound("P-Test", ident, "sub-session", subject_sha256="b"*64)
        self.assertEqual(self.store.instance_bound("P-Test", ident, "sub-session", subject_sha256=subject)["runtime_agent"],
                         "native-thread")
        self.assertEqual(self.store.status("P-Test")["next_instance_id"], 3)
        self.assertEqual(self.store.db.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_managed_settlement_requires_exact_original_receipt_and_commits_one_terminal_note(self):
        subject = m.digest(["fixture", "sub"])
        edition = m.digest(json.loads(self.store.master("P-Test")["document"]))
        ordinary = self.invoke()
        proof = dict(subject_sha256=subject, generation=1, operation="retire", body="Completed",
                     evidence=["completion-file", "completion-file-digest", "worker-closed"])
        with self.assertRaises(ValueError):
            self.store.settle_bound("P-Test", ordinary["id"], "thread-a", **proof)
        ident = self.store.invoke_bound("P-Test", "sub", "Investigation", "native-thread", operation="open",
                                        subject_sha256=subject, snapshot_sha256=edition)["id"]
        def settle(**changes):
            return self.store.settle_bound("P-Test", ident, "sub", **(proof | changes))
        for changes in (dict(generation=2), dict(subject_sha256="d"*64)):
            with self.assertRaises(ValueError):
                settle(**changes)
        with mock.patch.object(self.store, "project_instance", side_effect=OSError("after commit")):
            with self.assertRaises(OSError):
                settle()
        repaired = settle()
        self.assertEqual(repaired["state"], "DONE")
        with self.assertRaises(ValueError):
            settle(evidence=["changed"])
        actual = json.loads((Path(repaired["instance_path"]) / "memory.json").read_text())
        self.assertEqual([entry["evidence"] for entry in actual], [proof["evidence"]])
        self.assertEqual(self.store.instance("P-Test", ordinary["id"])["state"], "ACTIVE")
        self.store.set_state("P-Test", ident, "sub", "ACTIVE")
        with self.assertRaises(ValueError):
            settle()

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

    def test_caller_scoped_instance_status_does_not_disclose_sibling(self):
        first = self.store.invoke("P-Test", "api-session", "First caller's task", "shared-handle")
        self.store.invoke("P-Test", "different-runtime", "Sibling task", "shared-handle")
        argv = [sys.executable, "-B", str(SCRIPT), "--root", str(self.root), "instance-status",
                "--name", "P-Test", "--id", str(first["id"]), "--caller"]
        own = subprocess.run(argv + ["api-session"], capture_output=True, text=True, check=True)
        self.assertEqual("api-session", json.loads(own.stdout)["caller"])
        self.assertNotIn("Sibling task", own.stdout)
        other = subprocess.run(argv + ["different-runtime"], capture_output=True, text=True)
        self.assertEqual(2, other.returncode)
        self.assertNotIn("First caller's task", other.stderr)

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

    def test_revision_keeps_active_context_history_and_learning_receipts(self):
        completed = self.invoke()["id"]
        self.finish(completed)
        learning = self.proposal()
        learning["lessons"] = [{"summary": "Check units", "action": "Record the units", "scope": "Local review",
                                "evidence": ["test-log:case-1"], "source_instances": [{"id": completed, "generation": 1}]}]
        self.store.consolidate("P-Test", learning)
        predecessor = self.store.invoke("P-Test", "thread-a", "Ongoing review", "current-runtime")
        self.store.note("P-Test", predecessor["id"], "thread-a", "Pending review", ["test-log:active-work"])
        base = self.root / "P-Test"
        preserved = [base / "master/v000001.json", base / "master/v000002.json",
                     *list((base / "instances").glob("*/*.json"))]
        before = {path: path.read_bytes() for path in preserved}
        before_rows = [dict(self.store.instance("P-Test", ident)) for ident in (1, 2)]
        proposal = self.revision(expected_version=2)
        outcome = self.store.revise("P-Test", proposal)
        self.assertEqual((outcome["revision_version"], outcome["master_version"], outcome["replayed"]), (3, 3, False))
        latest = json.loads(Path(outcome["edition_path"]).read_text())
        previous = json.loads(before[base / "master/v000002.json"])
        for key in ("schema", "name", "authority", "created_utc", "lessons", "last_consolidation"):
            self.assertEqual(latest[key], previous[key], key)
        self.assertEqual(latest["persona"], proposal["persona"])
        self.assertEqual(latest["last_revision"], outcome["revision"])
        self.assertEqual(latest["last_revision"]["previous_document_sha256"], m.digest(previous))
        self.assertEqual(latest["last_revision"]["proposal_sha256"], m.digest(proposal))
        self.assertEqual({path: path.read_bytes() for path in preserved}, before)
        self.assertEqual([dict(self.store.instance("P-Test", ident)) for ident in (1, 2)], before_rows)

        resumed = self.store.set_state("P-Test", predecessor["id"], "thread-a", "ACTIVE", "current-runtime")
        self.assertEqual((resumed["id"], resumed["state"], resumed["generation"]), (2, "ACTIVE", 1))
        self.assertEqual((base / "instances/000002/snapshot.json").read_bytes(), before[base / "master/v000002.json"])
        successor = self.store.invoke("P-Test", "thread-a", "Reviewed successor handoff", "next-runtime")
        self.assertEqual(successor["id"], 3)
        self.assertEqual(json.loads(self.store.instance("P-Test", 3)["snapshot"]), latest)
        self.assertEqual(self.store.status("P-Test")["blocking_instances"], [2, 3])
        with self.assertRaisesRegex(ValueError, "must be DONE"):
            self.store.learning_input("P-Test")

    def test_revision_rejects_wrong_or_incompatible_inputs_without_writing(self):
        cases = [
            (self.revision(name="P-Other"), "different Agent Profile"),
            (self.revision(expected_version=True), "positive integer"),
            (self.revision(expected_version=9), "does not match"),
            (self.revision(persona={"purpose": " "}), "Persona purpose"),
            (self.revision(persona=[]), "nonempty JSON object"),
            (self.revision(persona={"purpose": "Inspect numerical evidence", "limits": "No approval authority"}),
             "must change"),
            (self.revision(revised_by=" "), "Reviser identity"),
            (self.revision(revision_basis=None), "Revision basis"),
            (self.revision(evidence=[]), "evidence locators"),
            (self.revision(evidence=["test-log:role-review", {}]), "Evidence locator"),
            (self.revision(authority="replace authority"), "schema"),
            (self.revision(instance_receipts=[]), "schema"),
        ]
        before = dict(self.store.master("P-Test"))
        for proposal, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.store.revise("P-Test", proposal)
        self.assertEqual(dict(self.store.master("P-Test")), before)
        self.assertFalse((self.root / "P-Test/master/v000002.json").exists())
        duplicate = self.base / "duplicate.json"
        duplicate.write_text('{"name":"P-Test",' + json.dumps(self.revision())[1:])
        result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root),
                                 "revise", "--name", "P-Test", "--proposal-file", str(duplicate)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Duplicate JSON field", result.stderr)
        self.assertEqual(dict(self.store.master("P-Test")), before)

    def test_revision_retry_after_projection_failure_and_later_edition(self):
        proposal = self.revision()
        write_projection = self.store.write_projection

        def interrupted_projection(path, value, **options):
            if path.name == "CURRENT.json":
                raise OSError("Simulated interruption after commit")
            return write_projection(path, value, **options)

        with mock.patch.object(self.store, "write_projection", side_effect=interrupted_projection):
            with self.assertRaisesRegex(OSError, "after commit"):
                self.store.revise("P-Test", proposal)
        self.assertEqual(self.store.status("P-Test")["master_version"], 2)
        current = self.root / "P-Test/master/CURRENT.json"
        self.assertEqual(json.loads(current.read_text())["version"], 1)
        repaired = self.store.revise("P-Test", proposal)
        self.assertTrue(repaired["replayed"])
        self.assertEqual(json.loads(current.read_text())["version"], 2)
        with self.assertRaisesRegex(ValueError, "Stale master"):
            self.store.revise("P-Test", self.revision(revision_basis="A different review"))

        self.store.revise("P-Test", self.revision(expected_version=2, persona={"purpose": "Third edition"}))
        retried = self.store.revise("P-Test", proposal)
        self.assertTrue(retried["replayed"])
        self.assertEqual((retried["revision_version"], retried["master_version"]), (2, 3))
        self.assertEqual(retried["revision"], repaired["revision"])
        self.assertEqual(json.loads(current.read_text())["version"], 3)

    def test_concurrent_revisions_share_one_edition_and_replay_winner(self):
        base_command = [sys.executable, str(SCRIPT), "--root", str(self.root), "revise", "--name", "P-Test"]
        commands = []
        for index, basis in enumerate(("First observed review", "Second observed review")):
            path = self.base / f"proposal-{index}.json"
            path.write_text(json.dumps(self.revision(revision_basis=basis)))
            commands.append(base_command + ["--proposal-file", str(path)])

        def call(command):
            return subprocess.run(command, capture_output=True, text=True, timeout=20)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(call, commands))
        self.assertEqual(sorted(result.returncode for result in results), [0, 2])
        winner = next(index for index, result in enumerate(results) if result.returncode == 0)
        self.assertIn("Stale master version", results[1 - winner].stderr)
        outcome = json.loads(results[winner].stdout)
        self.assertFalse(outcome["replayed"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for result in pool.map(call, [commands[winner], commands[winner]]):
                self.assertEqual(result.returncode, 0, result.stderr)
                replay = json.loads(result.stdout)
                self.assertTrue(replay["replayed"])
                self.assertEqual(replay["revision"], outcome["revision"])
        self.assertEqual(self.store.status("P-Test")["master_version"], 2)
        self.assertEqual(len(list((self.root / "P-Test/master").glob("v*.json"))), 2)

    def test_revision_stales_prepared_learning_without_consuming_receipts(self):
        ident = self.invoke()["id"]
        self.finish(ident)
        learning = self.proposal()
        proposal = self.revision()
        self.store.revise("P-Test", proposal)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.store.consolidate("P-Test", learning)
        current = self.proposal()
        self.assertEqual(current["instance_receipts"], learning["instance_receipts"])
        result = self.store.consolidate("P-Test", current)
        self.assertEqual(result["master_version"], 3)
        self.assertEqual(json.loads(Path(result["master_path"]).read_text())["persona"], proposal["persona"])
        self.assertTrue(self.store.revise("P-Test", proposal)["replayed"])


if __name__ == "__main__":
    unittest.main()
