"""Behavioral evidence fixtures, not legal/authoritative-source verification.

"""
import copy
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit.py"
spec = importlib.util.spec_from_file_location("audit", SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class EvidenceBehavior(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "license.txt"
        self.source.write_text("Explicit fixture license and source evidence.\n")
        identity = {"source": "fixture", "version": "1.0", "method": "linear solver"}
        self.inv = {"schema": "wb-research-audit/1", "evidence": [
            {"id": "grant", "path": "license.txt", "sha256": audit.file_digest(self.source)}], "assets": [
            {"id": "solver", "name": "Fixture solver", "identity": identity,
             "citation": {"status": "independently_verified", "verified_identity": copy.deepcopy(identity), "evidence": ["grant"]},
             "rights": {"verified_identity": copy.deepcopy(identity), "operations": {
                 op: {"decision": "AUTO", "basis": "Fixture declared permission", "evidence": ["grant"]}
                 for op in audit.OPERATIONS}}}]}

    def run_audit(self, inv=None, previous=None):
        return audit.evaluate(self.inv if inv is None else inv, self.root, previous)

    def test_unchanged_dependency_reuses_its_verification(self):
        prior = self.run_audit()
        result = self.run_audit(previous=prior)["assets"][0]
        self.assertEqual(result["cache_state"], "unchanged_reused")
        self.assertEqual(result["citation"]["effective_status"], "independently_verified")

    def test_version_method_and_source_each_invalidate_previous_identity(self):
        prior = self.run_audit()
        for field, changed in (("version", "2.0"), ("method", "nonlinear solver"), ("source", "different upstream")):
            with self.subTest(field=field):
                inv = copy.deepcopy(self.inv)
                inv["assets"][0]["identity"][field] = changed
                result = self.run_audit(inv, prior)["assets"][0]
                self.assertEqual(result["cache_state"], "identity_changed_invalidated")
                self.assertEqual(result["citation"]["effective_status"], "unverified")
                self.assertEqual(result["rights"]["operations"]["internal_execution"]["decision"], "BLOCK")

    def test_unrelated_added_asset_keeps_previous_verification(self):
        prior = self.run_audit()
        inv = copy.deepcopy(self.inv)
        extra = copy.deepcopy(inv["assets"][0])
        extra["id"] = "unrelated"
        inv["assets"].append(extra)
        self.assertEqual(self.run_audit(inv, prior)["assets"][0]["cache_state"], "unchanged_reused")

    def test_no_evidence_cannot_confer_permission(self):
        self.inv["evidence"] = []
        result = self.run_audit()["assets"][0]
        self.assertEqual(result["citation"]["effective_status"], "unverified")
        self.assertTrue(all(x["decision"] == "BLOCK" for x in result["rights"]["operations"].values()))

    def test_changed_license_bytes_invalidates_reuse_without_mutating_them(self):
        prior = self.run_audit()
        self.source.write_text("Changed grant; not the reviewed license.\n")
        before = self.source.read_bytes()
        result = self.run_audit(previous=prior)["assets"][0]
        self.assertEqual(result["cache_state"], "assessment_or_evidence_changed")
        self.assertEqual(result["rights"]["operations"]["internal_execution"]["decision"], "BLOCK")
        self.assertEqual(self.source.read_bytes(), before)

    def test_internal_auto_does_not_approve_release_or_deployment(self):
        result = self.run_audit()
        ops = result["assets"][0]["rights"]["operations"]
        self.assertEqual(ops["internal_execution"]["decision"], "AUTO")
        self.assertEqual(ops["internal_modification"]["decision"], "AUTO")
        self.assertEqual(ops["public_redistribution"]["decision"], "REVIEW")
        self.assertEqual(ops["service_deployment"]["decision"], "REVIEW")
        self.assertEqual(result["publication_status"], "NOT_APPROVED_BY_CHECKER")

    def test_forged_checklist_fields_are_not_human_approval(self):
        self.inv.update({"approved": True, "user_decision": "APPROVED", "checklist_complete": True})
        result = self.run_audit()
        report = audit.render(result)
        self.assertIn("Decision: NOT RECORDED", report)
        self.assertIn("Approved for public redistribution: NO", report)
        self.assertEqual(result["publication_status"], "NOT_APPROVED_BY_CHECKER")

    def test_cli_preserves_input_and_existing_review(self):
        inventory = self.root / "inventory.json"
        inventory.write_text(json.dumps(self.inv))
        review = self.root / "review.org"
        review.write_text("Researcher decision already recorded.\n")
        result = self.root / "new-result.json"
        before = inventory.read_bytes()
        run = subprocess.run([sys.executable, str(SCRIPT), str(inventory), "--result", str(result), "--review", str(review)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("output already exists", run.stderr)
        self.assertFalse(result.exists())
        self.assertEqual(inventory.read_bytes(), before)
        self.assertEqual(review.read_text(), "Researcher decision already recorded.\n")

    def test_cli_missing_evidence_cannot_be_result_or_review(self):
        inventory = self.root / "inventory.json"
        for option in ("result", "review", "result-alias"):
            with self.subTest(option=option):
                missing = self.root / (option + "-missing-evidence.txt")
                self.inv["evidence"][0]["path"] = missing.name
                inventory.write_text(json.dumps(self.inv))
                before = inventory.read_bytes()
                result = self.root / (option + "-result.json")
                review = self.root / (option + "-review.org")
                if option == "result":
                    result = missing
                elif option == "review":
                    review = missing
                else:
                    result.symlink_to(missing)
                run = subprocess.run([sys.executable, str(SCRIPT), str(inventory),
                                      "--result", str(result), "--review", str(review)],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
                self.assertIn("declared evidence path", run.stderr)
                self.assertFalse(missing.exists())
                self.assertFalse(result.exists())
                self.assertFalse(review.exists())
                self.assertEqual(inventory.read_bytes(), before)

    def test_cli_rejects_blank_or_nonstring_identity_before_output(self):
        inventory = self.root / "inventory.json"
        for field in ("source", "version", "method"):
            for index, value in enumerate(("", " \t", None, 7)):
                with self.subTest(field=field, value=value):
                    inv = copy.deepcopy(self.inv)
                    identity = inv["assets"][0]["identity"]
                    identity[field] = value
                    inv["assets"][0]["citation"]["verified_identity"] = copy.deepcopy(identity)
                    inv["assets"][0]["rights"]["verified_identity"] = copy.deepcopy(identity)
                    inventory.write_text(json.dumps(inv))
                    target = self.root / f"{field}-{index}-invalid-result.json"
                    run = subprocess.run([sys.executable, str(SCRIPT), str(inventory),
                                          "--result", str(target)], capture_output=True, text=True)
                    self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
                    self.assertIn("nonblank strings", run.stderr)
                    self.assertFalse(target.exists())

    def test_cli_explicit_unknown_edition_is_preserved_without_release_approval(self):
        identity = self.inv["assets"][0]["identity"]
        identity["version"] = "unknown: selected source has no version metadata"
        self.inv["assets"][0]["citation"]["verified_identity"] = copy.deepcopy(identity)
        self.inv["assets"][0]["rights"]["verified_identity"] = copy.deepcopy(identity)
        inventory = self.root / "inventory.json"
        inventory.write_text(json.dumps(self.inv))
        target = self.root / "result.json"
        review = self.root / "review.org"
        run = subprocess.run([sys.executable, str(SCRIPT), str(inventory), "--result", str(target),
                              "--review", str(review)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(target.read_text())
        self.assertEqual(result["assets"][0]["identity"], identity)
        self.assertEqual(result["publication_status"], "NOT_APPROVED_BY_CHECKER")
        self.assertIn("Decision: NOT RECORDED", review.read_text())

    def test_late_output_creation_is_never_overwritten(self):
        inventory = self.root / "inventory.json"
        inventory.write_text(json.dumps(self.inv))
        target = self.root / "late-result.json"
        original = audit.evaluate

        def evaluate_then_create(*args):
            result = original(*args)
            target.write_text("Existing output arrived after preflight.\n")
            return result

        with mock.patch.object(audit, "evaluate", side_effect=evaluate_then_create):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                audit.main([str(inventory), "--result", str(target)])
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(target.read_text(), "Existing output arrived after preflight.\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
