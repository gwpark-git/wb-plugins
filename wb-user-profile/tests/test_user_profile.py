"""Bootstrap, refusal, and idempotence contracts for the standalone helper."""

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


PACKAGE = Path(__file__).resolve().parents[1]
SCRIPT = PACKAGE / "scripts/user_profile.py"


class UserProfileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.record = self.root / "user-profile.json"
        self.definition = self.root / "definition.json"
        self.confirmation = self.root / "confirmation.txt"
        self.confirmation.write_text("Synthetic human confirmation of the exact fixture account and roles.")
        self.profile = json.loads((PACKAGE / "assets/initial-profile.example.json").read_text())
        self.profile["bootstrap"].update(confirmed=True, source_ref="fixture:explicit-confirmation",
                                         source_sha256=hashlib.sha256(self.confirmation.read_bytes()).hexdigest())
        self.write(self.definition, self.profile)

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def argv(self, *args):
        return [sys.executable, "-B", str(SCRIPT), "--workspace", str(self.root), "--record", self.record.name, *args]

    def run_cli(self, *args):
        return subprocess.run(self.argv(*args), capture_output=True, text=True, timeout=8)

    def bootstrap(self, definition="definition.json", source="confirmation.txt", actor="user-EXAMPLE"):
        return self.run_cli("initialize", "--definition", definition, "--confirmation-source", source,
                            "--confirmed-by", actor)

    def test_fresh_install_and_identical_repeat(self):
        result = self.bootstrap()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("initialized", json.loads(result.stdout)["state"])
        before = self.record.read_bytes()
        modified = self.record.stat().st_mtime_ns
        result = self.bootstrap()
        self.assertEqual("already_initialized", json.loads(result.stdout)["state"], result.stderr)
        self.assertEqual(before, self.record.read_bytes())
        self.assertEqual(modified, self.record.stat().st_mtime_ns)
        inspected = self.run_cli("inspect", "--confirmation-source", self.confirmation.name)
        self.assertEqual({"state": "verified", "record": self.record.name, "profile": self.profile},
                         json.loads(inspected.stdout), inspected.stderr)

    def test_existing_authority_and_governance_are_create_only(self):
        self.assertEqual(0, self.bootstrap().returncode)
        before = self.record.read_bytes()
        different = deepcopy(self.profile)
        different["account"]["user_id"] = "user-OTHER"
        different["bootstrap"]["confirmed_by"] = "user-OTHER"
        self.write(self.definition, different)
        result = self.bootstrap(actor="user-OTHER")
        self.assertEqual(2, result.returncode)
        self.assertIn("existing User Profile differs", result.stderr)
        self.assertEqual(before, self.record.read_bytes())
        different = deepcopy(self.profile)
        different["project_roles"] = []
        self.write(self.definition, different)
        self.assertEqual(2, self.bootstrap().returncode)
        self.assertEqual(before, self.record.read_bytes())

    def test_ai_or_implicit_admin_fails_without_writing(self):
        for group, field, value in (
            ("account", "participant_type", "agent"),
            ("account", "status", "disabled"),
            ("account", "administrative_authority", "ordinary"),
            ("bootstrap", "actor_type", "ai"),
            ("bootstrap", "confirmed", False),
            ("bootstrap", "confirmed_by", "user-OTHER"),
        ):
            with self.subTest(group=group, field=field, value=value):
                invalid = deepcopy(self.profile)
                invalid[group][field] = value
                self.write(self.definition, invalid)
                self.assertEqual(2, self.bootstrap().returncode)
                self.assertFalse(self.record.exists())
        self.write(self.definition, self.profile)
        self.assertEqual(2, self.bootstrap(actor="user-OTHER").returncode)
        self.assertFalse(self.record.exists())

    def test_confirmation_pins_exact_bytes(self):
        self.confirmation.write_text("Changed confirmation.")
        result = self.bootstrap()
        self.assertIn("recorded digest", result.stderr)
        self.assertEqual(2, result.returncode)
        self.assertFalse(self.record.exists())

    def test_repeat_rechecks_directory_sync_after_uncertain_publication(self):
        spec = importlib.util.spec_from_file_location("user_profile_fixture", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sync = os.fsync
        steps = iter([False, True])

        def fail_first_directory_sync(fd):
            if next(steps):
                raise OSError("fixture directory sync failure")
            sync(fd)

        args = (self.record, self.definition, self.confirmation, "user-EXAMPLE")
        with patch.object(module.os, "fsync", side_effect=fail_first_directory_sync):
            with self.assertRaises(OSError):
                module.initialize(*args)
        published = self.record.read_bytes()
        with patch.object(module.os, "fsync", wraps=sync) as retry_sync:
            self.assertEqual("already_initialized", module.initialize(*args))
            retry_sync.assert_called_once()
        self.assertEqual(published, self.record.read_bytes())

    def test_unreadable_existing_record_and_symbolic_destination_refuse(self):
        self.record.write_text('{"malformed": true}')
        result = self.bootstrap()
        self.assertEqual(2, result.returncode)
        self.assertEqual('{"malformed": true}', self.record.read_text())
        self.record.unlink()
        self.record.symlink_to(self.root / "missing")
        result = self.bootstrap()
        self.assertIn("Symbolic", result.stderr)
        self.assertFalse((self.root / "missing").exists())

    def test_excluded_routes_refuse_before_reading_inputs(self):
        result = self.bootstrap(source="External_References/missing")
        self.assertIn("excluded path", result.stderr)
        self.assertEqual(2, result.returncode)
        self.assertFalse(self.record.exists())

    def test_competing_bootstraps_publish_at_most_one_account(self):
        different = deepcopy(self.profile)
        different["account"]["user_id"] = "user-ANOTHER"
        different["bootstrap"]["confirmed_by"] = "user-ANOTHER"
        other = self.root / "other.json"
        self.write(other, different)
        def argv(file, actor):
            return self.argv("initialize", "--definition", file, "--confirmation-source",
                             self.confirmation.name, "--confirmed-by", actor)

        with subprocess.Popen(argv(self.definition.name, "user-EXAMPLE"), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as first, \
                subprocess.Popen(argv(other.name, "user-ANOTHER"), stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) as second:
            outputs = [p.communicate(timeout=8) for p in (first, second)]
            self.assertEqual([0, 2], sorted([first.returncode, second.returncode]), outputs)
        self.assertIn(json.loads(self.record.read_bytes()), (self.profile, different))
        self.assertEqual([], list(self.root.glob(".user-profile-*")))


if __name__ == "__main__":
    unittest.main()
