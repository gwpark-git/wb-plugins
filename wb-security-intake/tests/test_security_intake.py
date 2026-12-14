"""Synthetic declarations. Check decisions, never read candidate files or infer actual permission."""

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT = Path(__file__).parents[1] / "scripts/security_intake.py"
spec = importlib.util.spec_from_file_location("security_intake", SCRIPT)
intake = importlib.util.module_from_spec(spec)
spec.loader.exec_module(intake)


class UseTest(unittest.TestCase):
    """Check a reviewed local instruction against a proposed new use."""

    def setUp(self):
        """Use explicit invented inputs. These test pins represent no user decision."""
        self.current = dict(action="adopt", origin="note-A", purpose="local column labels",
                            recipient="analyst", authority="owner-decision-1",
                            capabilities=["read", "label"], data=["internal"],
                            inputs={"source": "a" * 64, "dependency": "b" * 64})
        self.prior = dict(scope=copy.deepcopy(self.current), disposition="READY_WITH_LIMITS",
                          limitations=["Only local use"], record_sha256="c" * 64, valid_until=None)
        self.request = dict(schema="wb.intake.use.v1", current=self.current, prior=self.prior,
                            observed_record_sha256="c" * 64)

    def route(self, request=None):
        """Every output must leave authority and execution outside the helper."""
        result = intake.assess(self.request if request is None else request)
        self.assertIs(result["authority_granted"], False)
        self.assertEqual(result["runtime"], "NOT_EXECUTED")
        return result["route"]

    def test_read_only(self):
        """Ordinary reading needs no review. A hidden additional effect is invalid."""
        simple = dict(schema="wb.intake.use.v1", current={"action": "read"})
        self.assertEqual(self.route(simple), "INERT")
        simple["current"]["adopt"] = True
        with self.assertRaises(ValueError):
            self.route(simple)

    def test_internal_origin_is_not_a_decision(self):
        """An internal note is still a new instruction when first adopted."""
        self.assertEqual(self.route(dict(schema="wb.intake.use.v1", current=self.current)), "REVIEW_REQUIRED")

    def test_same_use_preserves_limits(self):
        """Set order is irrelevant. Earlier constraints follow the candidate."""
        self.current["capabilities"].reverse()
        self.assertEqual(self.route(), "REUSE_CANDIDATE")
        self.assertEqual(intake.assess(self.request)["limitations"], ["Only local use"])

    def test_changed_use(self):
        """All material changes select their own field without rewriting prior facts."""
        for field, value in (("origin", "remote"), ("action", "transfer"), ("purpose", "share"),
                             ("recipient", "public"), ("authority", "other-owner"),
                             ("data", ["private"]), ("capabilities", ["network"])):
            with self.subTest(field=field):
                request = copy.deepcopy(self.request)
                request["current"][field] = value
                self.assertEqual(self.route(request), "REVIEW_REQUIRED")
                self.assertEqual(intake.assess(request)["changes"], [field])

    def test_added_changed_and_omitted_evidence(self):
        """A changed source and altered dependency set are visible together."""
        self.current["inputs"] = {"source": "d" * 64, "config": "e" * 64}
        self.assertEqual(self.route(), "REVIEW_REQUIRED")
        self.assertEqual(intake.assess(self.request)["changes"],
                         ["inputs.config", "inputs.dependency", "inputs.source"])

    def test_lost_control_or_review(self):
        """Unavailable controls and missing or stale review records stop reuse."""
        self.current["inputs"]["source"] = None
        self.assertEqual(self.route(), "HOLD")
        self.current["inputs"]["source"] = "a" * 64
        for observation in (None, "d" * 64):
            self.request["observed_record_sha256"] = observation
            self.assertEqual(self.route(), "HOLD")

    def test_missing_current_control_does_not_mask_invalid_history(self):
        """Check malformed evidence before interpreting an unavailable observation."""
        self.current["inputs"]["source"] = None
        self.assertEqual(self.route(dict(schema="wb.intake.use.v1", current=self.current)), "HOLD")
        with self.assertRaises(ValueError):
            self.route(dict(self.request, prior={}))
        with self.assertRaises(ValueError):
            self.route(dict(self.request, observed_record_sha256="mistyped"))

    def test_expiry_and_prior_refusal(self):
        """Renew stale evidence without promoting held dispositions."""
        self.prior["valid_until"] = "2001-01-01T00:00:00Z"
        self.assertEqual(self.route(), "REVIEW_REQUIRED")
        for value in ("REJECTED_FOR_SCOPE", "DEFERRED"):
            self.prior["disposition"] = value
            self.assertEqual(self.route(), "HOLD")

    def test_invalid_prior(self):
        """A partial declaration cannot stand in for past coverage."""
        for field, value in (("disposition", "APPROVED"), ("valid_until", "later"),
                             ("record_sha256", "short"), ("limitations", [])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.route(dict(self.request, prior=dict(self.prior, **{field: value})))

    def test_stdin_contract(self):
        """Observe CLI codes and rejection of duplicate, oversized and unknown fields."""
        payload = json.dumps(self.request).encode()
        duplicate = b'{"schema":"wb.intake.use.v1",' + payload[1:]
        self.current["capabilities"].append("write")
        for data, code in ((payload, 0), (json.dumps(self.request).encode(), 3),
                           (duplicate, 1), (b" " * 262145 + payload, 1), (b'{"current":"unknown"}', 1)):
            run = subprocess.run([sys.executable, "-IB", str(SCRIPT)], input=data, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, code)
            self.assertNotIn(b"note-A", run.stderr + run.stdout)
            self.assertIsInstance(json.loads(run.stderr if code == 1 else run.stdout), dict)


if __name__ == "__main__":
    unittest.main()
