"""Independent expected records for the two operational questions in examples/."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PACKAGE = Path(__file__).absolute().parents[1]
PROGRAM = PACKAGE / "scripts/maintenance.py"
sys.path.insert(0, str(PROGRAM.parent))
import maintenance as audit

PIN = "85990651909f0560fac9bbfaffbb44061db39161d9e038579c828609131ee5dc"
NOW = "2026-01-03T10:00:00Z"


def seal(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Review(unittest.TestCase):
    def setUp(self):
        self.packet = json.loads((PACKAGE / "examples/calibration.json").read_bytes())
        self.base = self.packet["frame"]
        self.seen = self.packet["current"]
        self.checks = self.base["checks"]
        self.inputs = self.seen["inputs"]

    def compare(self, mode="routine"):
        return audit.compare(self.packet, seal(self.base), mode)

    def attest(self, key, outcome="unchanged", validity="unknown"):
        row = dict(comparison=seal([self.base, self.seen]), receiver="local", check=key,
                   outcome=outcome, validity=validity, witness=seal(["exercise", key, outcome]))
        self.packet["receipts"][key] = row
        return row

    def test_scoped_against_full_and_restored(self):
        self.assertEqual(PIN, seal(self.base))
        result = self.compare()
        self.assertEqual(["read"], result["selected"])
        self.assertEqual(["show"], result["quiet"])
        self.assertEqual(["channel"], result["delta"]["modified"])
        self.assertIsNone(result["checks"]["read"]["receipt"])
        self.assertEqual(["read", "show"], self.compare("comprehensive")["selected"])
        self.inputs.update(self.base["inputs"])
        self.assertEqual("no-trigger-in-scope", self.compare()["disposition"])

    def test_whole_reading_stop_is_separate_from_local_loss(self):
        self.inputs.update(self.base["inputs"])
        self.inputs["policy"] = "b" * 64
        self.assertEqual(["policy"], self.compare()["control_stop"])
        del self.inputs["policy"]
        self.assertEqual("withhold", self.compare()["disposition"])
        self.assertEqual(["read", "show"], self.compare()["selected"])
        self.assertFalse(self.compare()["checks"]["show"]["reached"])
        self.inputs.update(self.base["inputs"])
        self.inputs["receipt"] = None
        self.assertEqual(["read"], self.compare()["selected"])
        self.assertEqual(["evidence"], self.compare()["checks"]["read"]["reasons"])
        self.assertFalse(self.compare()["control_stop"])
        self.inputs.update(self.base["inputs"])
        del self.inputs["limit"]
        self.assertEqual(["limits"], self.compare()["checks"]["read"]["reasons"])
        self.assertEqual(["limit"], self.compare()["delta"]["omitted"])
        self.inputs.clear()
        self.assertEqual("withhold", self.compare()["disposition"])

    def test_reached_and_received_are_independent(self):
        self.attest("read")
        self.attest("show", "failed", "rerun")
        report = self.compare()
        self.assertTrue(report["checks"]["read"]["reached"])
        self.assertEqual("unchanged", report["checks"]["read"]["receipt"]["outcome"])
        self.assertEqual(["show"], report["outside_projection"])
        self.assertFalse(report["checks"]["show"]["reached"])
        self.assertEqual(["read", "show"], report["selected"])

    def test_input_loss_and_new_discovery_both_survive_a_candidate(self):
        self.attest("show", validity="reuse-candidate")
        self.assertEqual(["show"], self.compare()["candidates"])
        self.inputs["uncatalogued"] = "b" * 64
        self.attest("show", validity="reuse-candidate")
        self.assertFalse(self.compare()["candidates"])
        self.assertEqual(["uncatalogued"], self.compare()["delta"]["added"])
        self.base["inputs"].update(self.inputs)
        self.attest("show", validity="reuse-candidate")
        self.assertEqual(["uncatalogued"], self.compare()["delta"]["unassigned"])
        self.assertFalse(self.compare()["candidates"])

    def test_unchanged_unfinished_and_expiry(self):
        self.inputs.update(self.base["inputs"])
        for field, value, reason in [("coverage", "unknown", "unknown"), ("coverage", "partial", "partial"),
                                     ("issues", ["consent"], "open"), ("expires", NOW, "expired")]:
            with self.subTest(field=field, value=value):
                original = self.checks["show"][field]
                self.checks["show"][field] = value
                self.attest("show", validity="reuse-candidate")
                self.assertEqual([reason], self.compare()["checks"]["show"]["reasons"])
                self.assertFalse(self.compare()["candidates"])
                self.checks["show"][field] = original

    def test_strict_shape_and_time(self):
        for row, name, wrong in [(self.checks["read"], "evidence", []), (self.checks["read"], "uses", ["receipt"]),
                                  (self.base, "controls", ["unbound"]), (self.base, "controls", ["policy", "policy"]),
                                  (self.inputs, "channel", "abc"), (self.seen, "scope", "other"),
                                  (self.seen, "at", "2026-01-03"), (self.seen, "at", "2025-01-02T00:00:00Z"),
                                  (self.checks["read"], "expires", "2026-01-34T10:00:00Z")]:
            with self.subTest(name=name, value=wrong):
                original = row[name]
                row[name] = wrong
                with self.assertRaises(ValueError):
                    self.compare()
                row[name] = original
        self.checks["show"]["owner"] = "changed"
        with self.assertRaisesRegex(ValueError, "frame changed"):
            audit.compare(self.packet, PIN, "routine")

    def test_reject_stale_wrong_target_contradictory_or_circular_reporting(self):
        for field, value in [("check", "read"), ("witness", self.inputs["channel"]), ("witness", PIN),
                             ("comparison", "a" * 64), ("outcome", "failed"), ("outcome", "approved")]:
            with self.subTest(field=field):
                self.attest("show", validity="reuse-candidate")[field] = value
                with self.assertRaises(ValueError):
                    self.compare()
        self.attest("show")
        self.inputs["grid"] = None
        with self.assertRaisesRegex(ValueError, "stale receiver record"):
            self.compare()

    def test_cli_and_refusal_without_side_effects(self):
        with tempfile.TemporaryDirectory() as root:
            def cli(args, data, expected):
                raw = data if isinstance(data, bytes) else json.dumps(data).encode()
                result = subprocess.run([sys.executable, "-IB", PROGRAM, *args], input=raw,
                                        cwd=root, capture_output=True, timeout=15)
                self.assertEqual(expected, result.returncode, result.stderr)
                self.assertEqual([], list(Path(root).iterdir()))
                if expected == 2:
                    self.assertFalse(result.stdout)
                    self.assertEqual("invalid", json.loads(result.stderr)["status"])
                return result.stdout.strip()
            self.assertEqual(PIN, cli(["pin"], self.base, 0).decode())
            self.assertEqual(seal([self.base, self.seen]),
                             cli(["bind"], dict(frame=self.base, current=self.seen), 0).decode())
            for mode in ("routine", "comprehensive"):
                result = cli([mode, "--expect", PIN], self.packet, 3)
                self.assertEqual(mode, json.loads(result)["mode"])
            self.inputs.update(self.base["inputs"])
            cli(["routine", "--expect", PIN], self.packet, 0)
            for raw in (b'{"x":0,"x":1}', b'\xff', b'[', b'x' * (4 * 1024 * 1024 + 1), b'[' * 5000):
                cli(["pin"], raw, 2)


if __name__ == "__main__":
    unittest.main()
