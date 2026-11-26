"""Observable duration/authority boundaries; virtual timestamps, no real sleeps."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("user_state", Path(__file__).parents[1] / "scripts/user_state.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class UserStateTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        self.meta = {"profile": "example", "last_input_utc": self.now.isoformat(), "last_task_utc": self.now.isoformat()}
        self.policy = {"profile": "example", "max_test_seconds": 1800,
                       "authorization": {"internal_tests": True, "evidence": "explicit local request"},
                       "roles": {"P-Profiler": {"max_seconds": 300, "max_helpers": 1}}}

    def decide(self, seconds, offset=0, role="P-Science"):
        return module.decide(self.meta, self.policy, seconds, role, self.now + timedelta(seconds=offset))

    def test_state_precedence_and_gap(self):
        for age, state, wt in [(0, "user-ready", 300), (300, "user-ready", 300),
                               (301, "user-responsive", 1200), (1200, "user-responsive", 1200),
                               (1201, "UNKNOWN", 1200), (3599, "UNKNOWN", 1200),
                               (3600, "user-inactive", 3600)]:
            with self.subTest(age=age):
                actual = self.decide(10, age)
                self.assertEqual((actual["state"], actual["waiting_seconds"]), (state, wt))
        self.meta["explicit_break"] = True
        self.assertEqual(self.decide(10)["state"], "user-inactive")

    def test_duration_thresholds_and_strict_four_wt(self):
        for seconds, action in [(299, "RUN"), (300, "NOTIFY_AND_RUN"),
                                (599, "NOTIFY_AND_RUN"), (600, "ASK"), (1199, "ASK")]:
            self.assertEqual(self.decide(seconds)["action"], action)
        self.policy["authorization"]["bounded_long_test_preapproval"] = True
        self.assertEqual(self.decide(1199)["action"], "NOTIFY_AND_RUN_PREAUTHORIZED")
        self.assertEqual(self.decide(1200)["action"], "ASK")

    def test_time_never_supplies_required_approval(self):
        self.policy["authorization"]["bounded_long_test_preapproval"] = True
        self.policy["unresolved_required_approval"] = True
        for offset in (0, 300, 1200, 3600, 100000):
            actual = self.decide(10, offset)
            self.assertEqual(actual["action"], "ASK")
            self.assertFalse(actual["approval_inferred_from_silence"])
        self.policy["unresolved_required_approval"] = False
        self.policy["authorization"]["internal_tests"] = False
        self.assertEqual(self.decide(10, 100000)["action"], "ASK")

    def test_role_cannot_expand_global_scope_or_budget(self):
        self.policy["roles"]["P-FEM"] = {"max_seconds": 100000}
        self.assertEqual(self.decide(1801, 3600, "P-FEM")["action"], "ASK")
        self.assertEqual(self.decide(301, 3600, "P-Profiler")["action"], "ASK")
        self.assertEqual(self.decide(10, 3600, "P-Profiler")["helper_limit"], 1)

    def test_invalid_or_foreign_inputs_rejected(self):
        for seconds in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError): self.decide(seconds)
        self.policy["profile"] = "another-profile"
        with self.assertRaises(ValueError): self.decide(10)
        self.policy["profile"] = "example"
        self.meta["last_task_utc"] = (self.now + timedelta(seconds=1)).isoformat()
        with self.assertRaises(ValueError): self.decide(10)


if __name__ == "__main__":
    unittest.main()
