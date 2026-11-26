"""Public contracts: selective planning, source protection and evidence invalidation."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/modernization.py"
spec = importlib.util.spec_from_file_location("modernization", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Contracts(unittest.TestCase):
    """Exercise the planner with isolated source files and declared evidence."""
    def setUp(self):
        """Create a tiny relation source and a request to preserve its behavior."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "original").mkdir()
        (self.root / "original/model.txt").write_text("immutable source\n")
        self.request = dict(objective="explain model", source_root="original",
                            source_files=["model.txt"], behavior_to_preserve="unchanged equations",
                            template="portable-model", change_categories=["documentation"],
                            environment={"runtime": "test"},
                            validation=[dict(id="comment-accuracy", verifies="equation comments",
                                             does_not_verify="numerical convergence")])

    def test_documentation_does_not_invent_numerical_retests(self):
        """Check that a documentation plan carries the selected static validation only."""
        p = m.plan(self.request, self.root)
        self.assertEqual([c["id"] for c in p["selected_validation"]], ["comment-accuracy"])
        self.assertFalse(p["executed"])
        self.assertFalse(p["publication_approved"])

    def test_scientific_model_needs_named_decision(self):
        """Record a pending decision for a model change without an explicit decision."""
        self.request["change_categories"] = ["scientific-model"]
        self.assertEqual(m.plan(self.request, self.root)["state"], "SCIENTIFIC_DECISION_REQUIRED")

    def test_write_inside_original_rejected_without_mutation(self):
        """Refuse a plan in the source tree and compare original file bytes."""
        path = self.root / "request.json"
        path.write_text(json.dumps(self.request))
        target = self.root / "original/result.json"
        before = (self.root / "original/model.txt").read_bytes()
        result = subprocess.run([sys.executable, str(SCRIPT), "plan", "--request", str(path),
                                 "--output", str(target)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("protected source", result.stderr)
        self.assertFalse(target.exists())
        self.assertEqual((self.root / "original/model.txt").read_bytes(), before)

    def test_reuse_invalidates_each_material_dependency(self):
        """Invalidate previous PASS evidence on each changed identity or outcome."""
        receipt = dict(outcome="PASS", dependencies={"source": "a", "input": "b"},
                       environment={"compiler": "v1"}, oracle={"test": "c"})
        self.assertEqual(m.reuse(receipt, receipt)["state"], "REUSABLE")
        for key in ["dependencies", "environment", "oracle"]:
            with self.subTest(key=key):
                current = {**receipt, key: {"changed": "x"}}
                self.assertEqual(m.reuse(receipt, current)["state"], "INVALIDATED")
        self.assertEqual(m.reuse({**receipt, "outcome": "FAIL"}, receipt)["state"], "INVALIDATED")

    def test_source_escape_and_exclusion_rejected(self):
        """Refuse traversal or an explicitly excluded source."""
        for name in ["../request.json", "/etc/passwd"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                m.plan({**self.request, "source_files": [name]}, self.root)
        with self.assertRaisesRegex(ValueError, "Excluded source"):
            m.plan({**self.request, "excluded_roots": ["original"]}, self.root)

    def test_excluded_source_rejected_before_existence_probe(self):
        """Exercise an excluded source without granting any existence probe."""
        with self.assertRaisesRegex(ValueError, "Excluded source"):
            m.plan({**self.request, "source_root": "denied-not-present",
                    "excluded_roots": ["denied-not-present"]}, self.root)

    def test_excluded_output_rejected_before_metadata_probe(self):
        """Verify lexical output exclusion precedes a symlink metadata probe."""
        request = {**self.request, "excluded_roots": ["denied-not-present"]}
        with mock.patch.object(Path, "is_symlink", side_effect=AssertionError("metadata probe")):
            with self.assertRaisesRegex(ValueError, "Excluded output"):
                m.output_path(self.root / "denied-not-present/plan.json", self.root, request)

    def test_cli_excluded_output_and_symlink_parent_preserve_source(self):
        """Check fresh CLI output will not follow an alias or use the excluded route."""
        denied = self.root / "denied"
        denied.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(denied, target_is_directory=True)
        request = {**self.request, "excluded_roots": ["denied"]}
        path = self.root / "request.json"
        path.write_text(json.dumps(request))
        before = (self.root / "original/model.txt").read_bytes()
        for target, message in ((denied / "direct-plan.json", "Excluded output"),
                                (alias / "alias-plan.json", "symlink aliases")):
            with self.subTest(target=target):
                result = subprocess.run([sys.executable, str(SCRIPT), "plan", "--request", str(path),
                                         "--output", str(target)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertFalse((denied / target.name).exists())
                self.assertEqual((self.root / "original/model.txt").read_bytes(), before)

    def test_cli_creates_fresh_plan_outside_source(self):
        """Check the emitted local plan and refusal to silently replace it."""
        path = self.root / "request.json"
        path.write_text(json.dumps(self.request))
        before = (self.root / "original/model.txt").read_bytes()
        target = self.root / "new-output/plan.json"
        result = subprocess.run([sys.executable, str(SCRIPT), "plan", "--request", str(path),
                                 "--output", str(target)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        planned = json.loads(target.read_text())
        self.assertEqual(planned["state"], "PLANNED")
        self.assertFalse(planned["executed"])
        self.assertFalse(planned["publication_approved"])
        self.assertEqual((self.root / "original/model.txt").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
