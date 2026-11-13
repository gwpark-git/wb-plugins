"""Behavioral boundary checks; no candidate/native program is executed."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("plugin_installer", Path(__file__).parents[1] / "scripts/plugin_installer.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="plugin-installer-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.consumer = self.root / "consumer"
        self.consumer.mkdir()
        self.native = self.root / "native"
        self.native.mkdir()
        self.binary = self.root / "codex"
        self.binary.write_text("THIS BINARY MUST NOT EXECUTE\n")
        self.source = self.root / "source"
        (self.source / "skills/example").mkdir(parents=True)
        (self.source / ".codex-plugin").mkdir()
        self.write(self.source / "plugin.json", {"name": "example", "version": "0.1.0", "description": "Fixture"})
        self.write(self.source / ".codex-plugin/plugin.json", {"name": "example", "version": "0.1.0", "skills": "./skills/"})
        (self.source / "skills/example/SKILL.md").write_text("---\nname: example\ndescription: Fixture skill.\n---\nUse this isolated fixture.\n")
        (self.source / "scripts").mkdir()
        (self.source / "scripts/candidate.py").write_text("raise RuntimeError('CANDIDATE MUST NOT EXECUTE')\n")
        self.protocol = self.root / "security-skill.md"
        self.protocol.write_text("Synthetic protocol evidence; not a real security review.\n")
        self.review = self.root / "review.org"
        self.review.write_text("#+title: Synthetic performed-test attestation\nNo real user approval or audit claimed.\n")
        self.audit = self.root / "audit.json"
        self.plan_path = self.root / "plan.json"
        self.approval_path = self.root / "approval.json"

    @staticmethod
    def write(path, value):
        path.write_text(installer.text_json(value))

    def make_plan(self, exclusions=()):
        package = installer.inventory(self.source, exclusions)
        audit = {"schema": "agent-plugins.security-intake-attestation.v1", "protocol": "security-intake",
            "protocol_edition": "synthetic", "protocol_path": str(self.protocol),
            "protocol_sha256": installer.sha(self.protocol.read_bytes()), "reviewer": "synthetic unittest",
            "review_record": str(self.review), "review_record_sha256": installer.sha(self.review.read_bytes()),
            "packages": [{"name": package["name"], "version": package["version"],
                "source_tree_sha256": package["source_tree_sha256"],
                "inspected_paths": list(package["files"]), "disposition": "READY_WITH_LIMITS",
                "limitations": ["Synthetic test data, not performed security certification"]}]}
        self.write(self.audit, audit)
        args = argparse.Namespace(workspace=self.consumer, source=[self.source], marketplace="fixture",
            codex=self.binary, codex_home=self.native, audit=self.audit, exclude=list(exclusions))
        result = installer.plan(args)
        self.write(self.plan_path, result)
        self.write(self.approval_path, {"schema": "agent-plugins.install-authorization.v1", "approved": True,
            "plan_sha256": result["plan_sha256"], "user_decision": "Synthetic test only",
            "authorization_source": "unittest fixture; no real authority claim"})
        return result

    def stage(self):
        return installer.stage(argparse.Namespace(plan=self.plan_path, approval=self.approval_path))

    def test_stage_copies_hidden_manifest_and_inert_script_without_native_execution(self):
        before = installer.file_map(self.source)
        plan = self.make_plan()
        result = self.stage()
        self.assertEqual(result["native_state"], "NOT_EXECUTED")
        self.assertEqual(result["status"], "STAGED")
        staged = self.consumer / plan["packages"][0]["destination"]
        self.assertEqual(installer.file_map(staged), before)
        self.assertTrue((staged / ".codex-plugin/plugin.json").is_file())
        self.assertEqual(installer.file_map(self.source), before)
        self.assertFalse((self.native / "config.toml").exists())
        self.assertEqual(result["native_install_commands"][0][1:4], ["plugin", "marketplace", "add"])

    def test_restore_preserves_snapshots_and_owner_records(self):
        owner = self.consumer / "OWNER.org"
        owner.write_text("Owner data\n")
        plan = self.make_plan()
        staged = self.stage()
        restored = installer.restore(argparse.Namespace(receipt=Path(staged["receipt"]), confirm=True))
        self.assertEqual(restored["native_state"], "NOT_UNDONE")
        self.assertFalse((self.consumer / plan["catalog_path"]).exists())
        self.assertTrue((self.consumer / plan["packages"][0]["destination"]).is_dir())
        self.assertEqual(owner.read_text(), "Owner data\n")

    def test_restore_refuses_later_catalog_edits(self):
        plan = self.make_plan()
        result = self.stage()
        catalog = self.consumer / plan["catalog_path"]
        catalog.write_text("later owner edit\n")
        with self.assertRaisesRegex(ValueError, "changed later"):
            installer.restore(argparse.Namespace(receipt=Path(result["receipt"]), confirm=True))
        self.assertEqual(catalog.read_text(), "later owner edit\n")

    def test_source_change_blocks_staging_before_any_consumer_write(self):
        self.make_plan()
        (self.source / "scripts/candidate.py").write_text("changed\n")
        with self.assertRaisesRegex(ValueError, "changed after"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_changed_audit_evidence_blocks_staging(self):
        self.make_plan()
        self.review.write_text("Changed review\n")
        with self.assertRaisesRegex(ValueError, "evidence is missing or changed"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_native_config_drift_blocks_staging(self):
        self.make_plan()
        (self.native / "config.toml").write_text("# another task changed config\n")
        with self.assertRaisesRegex(ValueError, "File changed"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_declined_authorization_blocks_staging(self):
        self.make_plan()
        data = installer.read_json(self.approval_path)
        data["approved"] = False
        self.write(self.approval_path, data)
        with self.assertRaisesRegex(ValueError, "Actual authorization"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_excluded_approval_is_rejected_before_read(self):
        self.make_plan([self.approval_path])
        original_read = Path.read_text
        def guarded_read(path, *args, **kwargs):
            if path == self.approval_path:
                raise AssertionError("Excluded approval read")
            return original_read(path, *args, **kwargs)
        with patch.object(Path, "read_text", guarded_read):
            with self.assertRaisesRegex(ValueError, "explicit consumer exclusion"):
                self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_symlinked_plan_is_rejected_before_read(self):
        self.make_plan()
        linked = self.root / "linked-plan.json"
        linked.symlink_to(self.plan_path)
        with self.assertRaisesRegex(ValueError, "Symlink paths"):
            installer.stage(argparse.Namespace(plan=linked, approval=self.approval_path))

    def test_catalog_drift_blocks_staging(self):
        plan = self.make_plan()
        catalog = self.consumer / plan["catalog_path"]
        catalog.parent.mkdir(parents=True)
        catalog.write_text("later catalog\n")
        with self.assertRaisesRegex(ValueError, "File changed"):
            self.stage()
        self.assertEqual(catalog.read_text(), "later catalog\n")

    def test_active_surface_declined(self):
        (self.source / "hooks").mkdir()
        (self.source / "hooks/hooks.json").write_text('{"hooks": {}}\n')
        with self.assertRaisesRegex(ValueError, "active integration"):
            installer.inventory(self.source)

    def test_unknown_manifest_setup_declined(self):
        data = installer.read_json(self.source / "plugin.json")
        data["setup"] = "run.sh"
        self.write(self.source / "plugin.json", data)
        with self.assertRaisesRegex(ValueError, "unsupported manifest"):
            installer.inventory(self.source)

    def test_symlink_declined_without_dereferencing(self):
        (self.source / "foreign").symlink_to(self.review)
        with self.assertRaisesRegex(ValueError, "symlink"):
            installer.inventory(self.source)

    def test_exclusion_prunes_before_stat_read_or_descent_and_is_stored(self):
        forbidden = self.source / "consumer-private"
        forbidden.mkdir()
        (forbidden / "never-read").symlink_to(self.root / "does-not-exist")
        original_read = Path.read_bytes
        original_symlink = Path.is_symlink
        def guarded_read(path):
            if path == forbidden or path.is_relative_to(forbidden):
                raise AssertionError("Excluded file read")
            return original_read(path)
        def guarded_stat(path):
            if path == forbidden or path.is_relative_to(forbidden):
                raise AssertionError("Excluded path stat")
            return original_symlink(path)
        with patch.object(Path, "read_bytes", guarded_read), patch.object(Path, "is_symlink", guarded_stat):
            plan = self.make_plan([forbidden])
            staged = self.stage()
        destination = self.consumer / plan["packages"][0]["destination"]
        self.assertFalse((destination / "consumer-private").exists())
        self.assertEqual(plan["excluded_paths"], [str(forbidden)])
        self.assertEqual(staged["status"], "STAGED")

    def test_existing_version_is_never_overwritten(self):
        plan = self.make_plan()
        self.stage()
        destination = self.consumer / plan["packages"][0]["destination"]
        before = installer.file_map(destination)
        with self.assertRaises(ValueError):
            self.stage()
        self.assertEqual(installer.file_map(destination), before)

    def test_excluded_native_config_is_rejected_before_read(self):
        config = self.native / "config.toml"
        config.write_text("private fixture config\n")
        original_read = Path.read_bytes
        def guarded_read(path):
            if path == config:
                raise AssertionError("Excluded native config read")
            return original_read(path)
        with patch.object(Path, "read_bytes", guarded_read):
            with self.assertRaisesRegex(ValueError, "explicit consumer exclusion"):
                self.make_plan([config])

    def test_symlinked_native_config_is_rejected(self):
        (self.native / "config.toml").symlink_to(self.review)
        with self.assertRaisesRegex(ValueError, "Symlink paths"):
            self.make_plan()

    def test_exclusion_cannot_hide_known_active_surface(self):
        hooks = self.source / "hooks"
        hooks.mkdir()
        (hooks / "hooks.json").write_text('{"hooks": {}}\n')
        with self.assertRaisesRegex(ValueError, "cannot remove known integration"):
            installer.inventory(self.source, [hooks])

    def test_restoration_recovers_exact_prior_catalog_and_other_entry(self):
        catalog = self.consumer / ".codex/plugin-installer/marketplaces/fixture/.agents/plugins/marketplace.json"
        catalog.parent.mkdir(parents=True)
        original = b'{"name":"fixture","plugins":[{"name":"other","source":{"source":"local","path":"./other"}}]}\n'
        catalog.write_bytes(original)
        self.make_plan()
        result = self.stage()
        installer.restore(argparse.Namespace(receipt=Path(result["receipt"]), confirm=True))
        self.assertEqual(catalog.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
