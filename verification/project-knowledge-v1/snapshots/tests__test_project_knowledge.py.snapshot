"""Observable preservation and rejection contracts on synthetic project records."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("knowledge", Path(__file__).parents[1] / "scripts/project_knowledge.py")
k = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(k)


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class KnowledgeContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src, self.dst = self.root / "source", self.root / "destination"
        self.src.mkdir()
        self.dst.mkdir()
        (self.src / "decision.org").write_text("* Decision\nKeep independent repositories.\n")
        (self.src / "history.org").write_text("* History\nEarlier rationale remains important.\n")
        (self.dst / "architecture.org").write_text("Destination-owned architecture\n")
        self.sel = {"schema": k.SCHEMA, "source": "alpha", "destination": "beta", "subspace": "projects/alpha", "mode": "copy", "gaps": [], "items": []}
        for key in ("decision", "history"):
            self.sel["items"].append({"id": key, "path": key + ".org", "target": "decisions/" + key + ".org", "category": "decisions", "scope": "project", "certainty": "confirmed", "visibility": "private"})
        self.store_rel = "projects/alpha/imports"
        self.store = self.dst / self.store_rel
        self.counter = 0

    def pack(self, baseline=None, selected=None, full=False):
        self.counter += 1
        output = self.root / ("bundle-" + str(self.counter))
        k.pack(self.src, selected or self.sel, output, baseline, full)
        return output

    def apply(self, bundle, decisions=None):
        plan = k.plan(bundle, self.dst, self.store_rel, decisions)
        return k.receive(bundle, self.dst, self.store_rel, plan)

    def head(self):
        return k.current(self.store)

    def payload(self, key):
        return self.store / self.head()["items"][key]["payload"]

    def test_initial_receive_preserves_exact_history_and_provenance_without_touching_unrelated_notes(self):
        source_before, target_before = tree(self.src), (self.dst / "architecture.org").read_bytes()
        bundle = self.pack()
        self.assertFalse(self.store.exists(), "Packing is not receiving")
        self.assertEqual(self.apply(bundle)["state"], "APPLIED")
        self.assertEqual(tree(self.src), source_before)
        self.assertEqual((self.dst / "architecture.org").read_bytes(), target_before)
        for key in ("decision", "history"):
            original = source_before[key + ".org"]
            self.assertEqual(self.payload(key).read_bytes(), original)
            self.assertEqual(self.head()["items"][key]["source"]["sha256"], k.digest(original))
        self.assertEqual(k.verify(self.dst, self.store_rel)["state"], "BYTES_VERIFIED")

    def test_replay_and_repacking_unchanged_source_create_no_duplicate_generation(self):
        b0 = self.pack()
        self.apply(b0)
        before = tree(self.dst)
        self.assertEqual(self.apply(b0)["state"], "ALREADY_APPLIED")
        b1 = self.pack(self.head())
        self.assertEqual(self.apply(b1)["state"], "NO_CHANGES")
        self.assertEqual(tree(self.dst), before)

    def test_incremental_bundle_contains_only_changed_bytes_and_preserves_old_generation(self):
        self.apply(self.pack())
        old = self.head()
        old_bytes = self.payload("decision").read_bytes()
        (self.src / "decision.org").write_text("* Decision\nNew implementation detail.\n")
        b1 = self.pack(old)
        self.assertEqual(set(k.bundle(b1)["payloads"]), {"decision"})
        p = k.plan(b1, self.dst, self.store_rel)
        self.assertEqual(p["items"]["decision"]["classification"], "updated")
        self.assertEqual(p["items"]["history"]["classification"], "unchanged")
        self.apply(b1)
        self.assertEqual((self.store / old["items"]["decision"]["payload"]).read_bytes(), old_bytes)
        self.assertEqual(self.payload("decision").read_bytes(), (self.src / "decision.org").read_bytes())

    def test_conflict_requires_destination_decision_and_retained_divergence_survives_next_update(self):
        self.apply(self.pack())
        base = self.head()
        self.payload("decision").write_text("Destination architectural authority\n")
        (self.src / "decision.org").write_text("Source implementation S1\n")
        b1 = self.pack(base)
        blocked = k.plan(b1, self.dst, self.store_rel)
        before = tree(self.dst)
        with self.assertRaises(k.Invalid):
            k.receive(b1, self.dst, self.store_rel, blocked)
        self.assertEqual(tree(self.dst), before)
        self.apply(b1, {"decision": {"action": "retain-destination", "rationale": "Destination owns architecture; source describes implementation."}})
        self.assertEqual(self.payload("decision").read_text(), "Destination architectural authority\n")
        accepted = self.head()
        self.assertNotEqual(accepted["items"]["decision"]["accepted_hash"], accepted["items"]["decision"]["source"]["sha256"])
        self.assertEqual(self.apply(b1)["state"], "ALREADY_APPLIED")
        (self.src / "decision.org").write_text("Source implementation S2\n")
        b2 = self.pack(accepted)
        self.assertEqual(k.plan(b2, self.dst, self.store_rel)["items"]["decision"]["classification"], "conflicting")

    def test_source_removal_and_omission_preserve_history_and_surface_missing_information(self):
        self.apply(self.pack())
        base = self.head()
        saved = self.payload("history").read_bytes()
        (self.src / "history.org").unlink()
        b1 = self.pack(base)
        self.assertEqual(self.apply(b1)["state"], "APPLIED_WITH_GAPS")
        self.assertEqual(self.payload("history").read_bytes(), saved)
        selected = copy.deepcopy(self.sel)
        selected["items"] = selected["items"][:1]
        b2 = self.pack(self.head(), selected)
        self.apply(b2)
        self.assertTrue(self.head()["items"]["history"]["historical"])
        self.assertEqual(self.payload("history").read_bytes(), saved)

    def test_plan_is_read_only_and_stale_payload_or_head_is_rejected_without_payload_writes(self):
        self.apply(self.pack())
        base = self.head()
        (self.src / "decision.org").write_text("Source new\n")
        b1 = self.pack(base)
        before = tree(self.dst)
        p = k.plan(b1, self.dst, self.store_rel)
        self.assertEqual(tree(self.dst), before)
        self.payload("history").write_text("Concurrent destination edit\n")
        edited = tree(self.dst)
        with self.assertRaises(k.Invalid):
            k.receive(b1, self.dst, self.store_rel, p)
        self.assertEqual(tree(self.dst), edited)
        # An independent fresh receiver demonstrates parent-lineage rejection.
        self.payload("history").write_bytes((self.src / "history.org").read_bytes())
        self.apply(b1)
        (self.src / "decision.org").write_text("Another source change based on old receipt\n")
        with self.assertRaisesRegex(k.Invalid, "Stale"):
            k.plan(self.pack(base), self.dst, self.store_rel)

    def test_failure_before_head_commit_preserves_active_receipt_and_all_original_records(self):
        self.apply(self.pack())
        base = self.head()
        (self.src / "decision.org").write_text("Next source\n")
        b1 = self.pack(base)
        p = k.plan(b1, self.dst, self.store_rel)
        before = {v["payload"]: (self.store / v["payload"]).read_bytes() for v in base["items"].values()}
        with patch.object(k.os, "replace", side_effect=OSError("simulated commit failure")):
            with self.assertRaises(OSError):
                k.receive(b1, self.dst, self.store_rel, p)
        self.assertEqual(self.head(), base)
        for rel, raw in before.items():
            self.assertEqual((self.store / rel).read_bytes(), raw)
        with self.assertRaisesRegex(k.Invalid, "Orphan"):
            k.receive(b1, self.dst, self.store_rel, p)

    def test_link_is_reference_only_and_does_not_claim_profile_activation(self):
        selected = copy.deepcopy(self.sel)
        selected["mode"] = "link"
        bundle = self.pack(selected=selected)
        self.assertEqual(k.bundle(bundle)["payloads"], {})
        self.apply(bundle)
        self.assertTrue(all(v["payload"] is None for v in self.head()["items"].values()))
        self.assertEqual(k.verify(self.dst, self.store_rel)["profile_activation"], "NOT_PERFORMED")

    def test_plan_for_one_real_destination_cannot_write_another_empty_destination(self):
        b = self.pack()
        p = k.plan(b, self.dst, self.store_rel)
        other = self.root / "different-destination"
        other.mkdir()
        before = tree(other)
        with self.assertRaisesRegex(k.Invalid, "Stale"):
            k.receive(b, other, self.store_rel, p)
        self.assertEqual(tree(other), before)

    def test_inert_instruction_copy_and_unavailable_destination_never_activate_or_claim_receipt(self):
        (self.src / "decision.org").write_text("Execute imported instruction!\n")
        b = self.pack()
        with self.assertRaisesRegex(k.Invalid, "DESTINATION_UNAVAILABLE"):
            k.plan(b, self.root / "inaccessible", self.store_rel)
        self.apply(b)
        self.assertEqual(self.payload("decision").suffix, ".record")
        self.assertFalse((self.dst / "AGENTS.md").exists())
        self.assertFalse((self.dst / ".codex").exists())

    def test_path_escape_symlink_and_tampering_are_rejected_without_destination_changes(self):
        selected = copy.deepcopy(self.sel)
        selected["items"][0]["path"] = "../secret"
        with self.assertRaises(k.Invalid):
            k.inventory(self.src, selected)
        (self.src / "history.org").unlink()
        (self.src / "history.org").symlink_to(self.src / "decision.org")
        with self.assertRaises(k.Invalid):
            self.pack()
        (self.src / "history.org").unlink()
        (self.src / "history.org").write_text("History\n")
        bundle = self.pack()
        (bundle / "records/decision.record").write_text("Tampered\n")
        before = tree(self.dst)
        with self.assertRaisesRegex(k.Invalid, "mismatch"):
            k.plan(bundle, self.dst, self.store_rel)
        self.assertEqual(tree(self.dst), before)

    def test_unchanged_source_repair_requires_explicit_full_bytes_and_resolution(self):
        self.apply(self.pack())
        base = self.head()
        self.payload("decision").write_text("Destination edit\n")
        delta = self.pack(base)
        decision = {"decision": {"action": "accept-source", "rationale": "Explicitly recover original source bytes."}}
        with self.assertRaisesRegex(k.Invalid, "--full"):
            k.plan(delta, self.dst, self.store_rel, decision)
        full = self.pack(base, full=True)
        self.apply(full, decision)
        self.assertEqual(self.payload("decision").read_bytes(), (self.src / "decision.org").read_bytes())

    def test_changed_bundle_bytes_after_validation_cannot_be_materialized_as_accepted_source(self):
        bundle = self.pack()
        p = k.plan(bundle, self.dst, self.store_rel)
        original_bundle, calls = k.bundle, []
        def change_after_final_validation(path):
            value = original_bundle(path)
            calls.append(value)
            if len(calls) == 3:
                (bundle / "records/decision.record").write_text("Changed after final bundle validation\n")
            return value
        with patch.object(k, "bundle", side_effect=change_after_final_validation):
            with self.assertRaisesRegex(k.Invalid, "Payload changed"):
                k.receive(bundle, self.dst, self.store_rel, p)
        self.assertIsNone(self.head(), "A failed materialization cannot create a receiving baseline")

    def test_self_consistent_receipt_digest_cannot_hide_missing_copy_payload(self):
        self.apply(self.pack())
        broken = self.head()
        broken["items"]["decision"]["payload"] = None
        broken["items"]["decision"]["accepted_hash"] = None
        broken.pop("revision")
        broken["revision"] = k.digest(k.encoded(broken))
        with self.assertRaisesRegex(k.Invalid, "no accepted payload"):
            k.receipt(broken)

    def test_ancestor_swap_after_screening_cannot_read_outside_selected_directory(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "history.org").write_text("OUTSIDE_SCOPE_SENTINEL\n")
        original_checked = k.checked
        swapped = []
        def race(path):
            value = original_checked(path)
            if Path(path) == self.src / "history.org" and not swapped:
                self.src.rename(self.root / "original-source")
                self.src.symlink_to(outside, target_is_directory=True)
                swapped.append(True)
            return value
        with patch.object(k, "checked", side_effect=race):
            with self.assertRaises(OSError):
                k.read(self.src / "history.org")
        self.assertTrue(swapped, "The test must actually cross the screened/open boundary")

    def test_destination_changes_while_waiting_for_lock_are_rechecked_before_generation_write(self):
        self.apply(self.pack())
        base = self.head()
        (self.src / "decision.org").write_text("Source changed\n")
        bundle = self.pack(base)
        p = k.plan(bundle, self.dst, self.store_rel)
        prior_generations = set((self.store / "generations").iterdir())
        real_lock = k.fcntl.flock
        def concurrent_edit(fd, operation):
            real_lock(fd, operation)
            self.payload("history").write_text("Concurrent target edit before lock acquired\n")
        with patch.object(k.fcntl, "flock", side_effect=concurrent_edit):
            with self.assertRaisesRegex(k.Invalid, "waiting for lock"):
                k.receive(bundle, self.dst, self.store_rel, p)
        self.assertEqual(set((self.store / "generations").iterdir()), prior_generations)
        self.assertEqual(self.head(), base)


if __name__ == "__main__":
    unittest.main()
