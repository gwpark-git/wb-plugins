import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


TOOL = Path(__file__).resolve().parents[1] / "scripts" / "qualification.py"


class QualificationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.row = dict(id="science", procedure="solve", fixture="known-flow",
                        kind="component", basis="live", status="pass",
                        detail="Within the frozen tolerance.", evidence=["numeric.log"])
        self.pre = dict(schema="wb.environment-qualification.v1", phase="pre",
                        run_id="first", suite_sha256="b" * 64, results=[self.row])
        self.post = dict(copy.deepcopy(self.pre), phase="post", run_id="second")

    def invoke(self, *args):
        return subprocess.run([sys.executable, "-B", str(TOOL), *args],
                              capture_output=True, text=True, cwd=self.root)

    def inputs(self):
        for name, run in (("old", self.pre), ("new", self.post)):
            (self.root / name).write_text(json.dumps(run))
        return hashlib.sha256((self.root / "old").read_bytes()).hexdigest()

    def compare(self):
        digest = self.inputs()
        p = self.invoke("compare", "old", "new", "--pre-sha256", digest)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(hashlib.sha256((self.root / "old").read_bytes()).hexdigest(), digest)
        return json.loads(p.stdout)

    def test_scoped_success_and_regression(self):
        self.assertEqual(self.compare()["results"][0]["finding"], "preserved")
        self.post["results"][0].update(status="fail", detail="Outside the tolerance.")
        result = self.compare()
        self.assertEqual(result["results"][0]["finding"], "regression")
        self.assertEqual(result["acceptance"], "researcher-review-required")

    def test_untested_or_different_probe_cannot_establish_preservation(self):
        row = self.post["results"][0]
        row.update(status="untested", basis="historical")
        self.assertEqual(self.compare()["results"][0]["finding"], "preservation-unestablished")
        row.update(status="pass", basis="live", kind="provider")
        self.assertEqual(self.compare()["results"][0]["finding"], "review-comparability")
        row["kind"] = "component"
        self.post["suite_sha256"] = "c" * 64
        self.assertEqual(self.compare()["results"][0]["finding"], "review-comparability")

    def test_missing_and_new_rows_remain_visible(self):
        self.post["results"][0]["id"] = "new-method"
        self.assertEqual({r["finding"] for r in self.compare()["results"]},
                         {"missing-post-result", "added-capability"})

    def test_stale_baseline_and_false_evidence_fail(self):
        digest = self.inputs()
        (self.root / "old").write_text(json.dumps(self.pre, indent=2))
        self.assertNotEqual(self.invoke("compare", "old", "new", "--pre-sha256", digest).returncode, 0)
        self.row["basis"] = "historical"
        self.inputs()
        self.assertNotEqual(self.invoke("validate", "old").returncode, 0)
        self.row["basis"] = "live"
        self.pre["results"].append(self.row)
        self.inputs()
        self.assertNotEqual(self.invoke("validate", "old").returncode, 0)


if __name__ == "__main__":
    unittest.main()
