"""Sandbox activation checks use only disposable symlinks and fake native CLIs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
import codex_entrypoint as entrypoint
import install


class EntrypointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="codex-entrypoint-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.native = self.base / "native-codex"
        self.native.write_text("#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        self.native.chmod(0o755)
        self.link = self.base / "codex"
        self.link.symlink_to(self.native)
        self.storage = self.base / "dispatcher"

    def stage(self, name):
        root = self.base / name
        root.mkdir()
        command = [sys.executable, str(PACKAGE / "scripts/install.py"), "plan", "--workspace", str(root),
                   "--features", "profile_gate,startup_summary", "--startup-integration", "sandbox",
                   "--codex-entrypoint", str(self.link), "--entrypoint-root", str(self.storage)]
        plan = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
        path = root / "plan.json"; path.write_text(json.dumps(plan))
        approval = root / "approval.json"
        approval.write_text(json.dumps({"approved": True, "plan_sha256": plan["plan_sha256"],
            "features": plan["features"], "user_decision": "Synthetic disposable-entrypoint consent"}))
        staged = install.apply(path, approval)
        self.assertTrue(staged["next_entrypoint_commands"])
        self.assertEqual("PENDING_ENTRYPOINT_AND_PTY_VERIFICATION", staged["connection_session_setup"])
        return root, plan, path, approval

    def test_normal_codex_entry_is_connected_and_native_arguments_are_preserved(self):
        root, plan, path, approval = self.stage("first")
        original = self.native.read_bytes()
        result = entrypoint.activate(path, approval)
        self.assertEqual("ACTIVATED", result["state"])
        self.assertEqual(self.storage / "codex", self.link.resolve())
        for args in (["--version"], ["--help"], ["exec", "task"]):
            output = subprocess.run([str(self.link), *args], cwd=root, capture_output=True, text=True, check=True)
            self.assertEqual(list(args), json.loads(output.stdout))
        self.assertEqual(original, self.native.read_bytes())
        self.assertIn(str(self.native), (root / plan["startup_launcher"]["path"]).read_text())

    def test_multiple_projects_and_guarded_restoration_keep_other_registrations(self):
        first, _, path, approval = self.stage("first")
        receipt1 = entrypoint.activate(path, approval)["receipt"]
        second, _, path, approval = self.stage("second")
        receipt2 = entrypoint.activate(path, approval)["receipt"]
        state = json.loads((self.storage / "entrypoint.json").read_text())
        self.assertEqual({str(first), str(second)}, set(state["workspaces"]))
        restored = entrypoint.restore(Path(receipt1))
        self.assertFalse(restored["original_entry_restored"])
        self.assertEqual(self.storage / "codex", self.link.resolve())
        self.assertTrue(entrypoint.restore(Path(receipt2))["original_entry_restored"])
        self.assertEqual(self.native, self.link.resolve())

    def test_replanning_preserves_selected_main_and_restore_preserves_later_selection(self):
        root, _, path, approval = self.stage("first")
        receipt = Path(entrypoint.activate(path, approval)["receipt"])
        state_path = self.storage / "entrypoint.json"
        state = json.loads(state_path.read_text())
        selection = {"profile": "study", "thread": "00000000-0000-4000-8000-000000000001",
                     "peer_uid": 0, "socket": "/run/study/main.sock"}
        state["workspaces"][str(root)]["managed_main"] = selection
        state_path.write_text(json.dumps(state))
        update = entrypoint.plan_integration(root, "sandbox", self.link, self.storage)
        self.assertEqual(selection, update["state_after"]["workspaces"][str(root)]["managed_main"])
        with self.assertRaisesRegex(ValueError, "later entrypoint/workspace edits"):
            entrypoint.restore(receipt)
        self.assertEqual(state, json.loads(state_path.read_text()))

    def test_concurrent_entrypoint_edit_is_not_overwritten(self):
        _, _, path, approval = self.stage("first")
        other = self.base / "other"; other.write_text("Later work")
        self.link.unlink(); self.link.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "changed since planning"):
            entrypoint.activate(path, approval)
        self.assertEqual(other, self.link.resolve())

    def test_changed_staged_code_cannot_be_activated(self):
        root, plan, path, approval = self.stage("first")
        code = root / plan["package_destination"] / "scripts/launch_codex.py"
        code.write_text(code.read_text() + "\n# Later change\n")
        with self.assertRaisesRegex(ValueError, "Staged runtime changed"):
            entrypoint.activate(path, approval)
        self.assertEqual(self.native, self.link.resolve())

    def test_no_approval_means_no_activation(self):
        _, _, path, approval = self.stage("first")
        approval.write_text("{}")
        with self.assertRaisesRegex(ValueError, "approval"):
            entrypoint.activate(path, approval)
        self.assertFalse(self.storage.exists())

    def test_failed_symlink_write_restores_global_state(self):
        _, _, path, approval = self.stage("first")
        with mock.patch.object(entrypoint, "replace_link", side_effect=OSError("Synthetic link failure")):
            with self.assertRaises(OSError):
                entrypoint.activate(path, approval)
        self.assertEqual(self.native, self.link.resolve())
        self.assertFalse((self.storage / "entrypoint.json").exists())
        self.assertFalse((self.storage / "codex").exists())

    def test_restore_preserves_later_dispatcher_edits(self):
        _, _, path, approval = self.stage("first")
        receipt = entrypoint.activate(path, approval)["receipt"]
        wrapper = self.storage / "codex"
        wrapper.write_text(wrapper.read_text() + "\n# Later owner edit\n")
        with self.assertRaisesRegex(ValueError, "Preserve later"):
            entrypoint.restore(Path(receipt))
        self.assertIn("Later owner edit", wrapper.read_text())

    def test_unsupported_auto_environment_is_incomplete_and_project_mode_is_explicit(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            result = entrypoint.plan_integration(self.base, "auto")
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual("project", entrypoint.plan_integration(self.base, "project")["mode"])


if __name__ == "__main__":
    unittest.main()
