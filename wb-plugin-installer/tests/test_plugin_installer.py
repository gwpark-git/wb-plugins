"""Behavioral boundary checks; no candidate/native program is executed."""

import argparse
import importlib.util
import io
import json
from pathlib import Path
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("plugin_installer", Path(__file__).parents[1] / "scripts/plugin_installer.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallFixture(unittest.TestCase):
    """Each case receives fresh disposable source, operator, destination and client paths."""

    def setUp(self):
        """Create the carrier, an inert candidate and an independent procedure outside the receiving workspace."""
        self.temp = tempfile.TemporaryDirectory(prefix="plugin-installer-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.consumer = self.root / "consumer"
        self.consumer.mkdir()
        self.native = self.root / "native"
        self.native.mkdir()
        self.binary = self.root / "codex"
        self.binary.write_text("THIS BINARY MUST NOT EXECUTE\n")
        self.binary.chmod(0o700)  # Simulated executable client. It must remain uncalled.
        self.source = self.root / "source"
        (self.source / "skills/example").mkdir(parents=True)
        (self.source / ".codex-plugin").mkdir()
        self.write(self.source / "plugin.json", {"name": "example", "version": "0.1.0", "description": "Fixture"})
        self.write(self.source / ".codex-plugin/plugin.json", {"name": "example", "version": "0.1.0", "skills": "./skills/"})
        (self.source / "skills/example/SKILL.md").write_text("---\nname: example\ndescription: Fixture skill.\n---\nUse this isolated fixture.\n")
        (self.source / "scripts").mkdir()
        (self.source / "scripts/candidate.py").write_text("raise RuntimeError('CANDIDATE MUST NOT EXECUTE')\n")
        # A data-only procedure fixture, deliberately outside the candidate.
        self.intake = self.root / "procedure"
        self.protocol = self.intake / "references/protocol.org"
        self.protocol.parent.mkdir(parents=True)
        self.protocol.write_text("Synthetic review procedure")
        self.skill = self.intake / "skills/security-intake/SKILL.md"
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("Synthetic review entry")
        (self.intake / ".codex-plugin").mkdir()
        for key in ("plugin.json", ".codex-plugin/plugin.json"):
            self.write(self.intake / key, {"name": "wb-security-intake", "version": "0.1.0"})
        self.control = self.root / "lock.txt"
        self.control.write_text("fixture input 1")
        self.review = self.root / "review.org"
        self.review.write_text("#+title: Synthetic performed-test attestation\nNo real user approval or audit claimed.\n")
        self.audit = self.root / "audit.json"
        self.plan_path = self.root / "plan.json"
        self.approval_path = self.root / "approval.json"

    @staticmethod
    def write(path, value):
        """Write this case’s local fixture data."""
        path.write_text(installer.text_json(value))

    def arguments(self, exclusions=()):
        """All paths are explicit operator choices, never suggestions in the audit."""
        return argparse.Namespace(workspace=self.consumer, source=[self.source], marketplace="fixture",
            codex=self.binary, codex_home=self.native, audit=self.audit, exclude=list(exclusions),
            intake=None, bootstrap_intake=self.intake, recipient="local analyst",
            control=[self.control], review_record=self.review)

    def complete_review(self, args):
        """Fill only synthetic declarations and preserve the generated subject."""
        audit = installer.request_review(args)
        audit.update(reviewer="synthetic unittest", review_record_sha256=installer.sha(self.review.read_bytes()),
                     reviewed_effects=["stage", "native-install"])
        for row, source in zip(audit["packages"], args.source):
            row.update(origin="test fixture", inspected_paths=list(installer.inventory(source, args.exclude)["files"]),
                       disposition="READY_WITH_LIMITS", limitations=["Test only. No actual user consent."])
        self.write(self.audit, audit)
        return audit

    def make_plan(self, exclusions=()):
        """Build a reproducible plan and a separate, test-only decision for both effects."""
        args = self.arguments(exclusions)
        self.complete_review(args)
        result = installer.plan(args)
        self.write(self.plan_path, result)
        self.write(self.approval_path, {"schema": "agent-plugins.install-authorization.v2", "approved": True,
            "plan_sha256": result["plan_sha256"], "user_decision": "Synthetic test only",
            "authorization_source": "unittest fixture", "effects": ["stage", "native-install"], "valid_until": None})
        return result

    def verify(self, staged, phase="before-native"):
        """Use a retained receipt and explicit decision, never the printed stage status alone."""
        return installer.check(argparse.Namespace(receipt=Path(staged["receipt"]), approval=self.approval_path,
                                                  phase=phase))

    def stage(self):
        """Stage with the test decision. Native execution is always out of scope."""
        return installer.stage(argparse.Namespace(plan=self.plan_path, approval=self.approval_path))

    def test_stage_copies_hidden_manifest_and_inert_script_without_native_execution(self):
        """The copy includes hidden metadata and scripts. Only the separate preflight may return native argv."""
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
        self.assertNotIn("native_install_commands", result)
        ready = self.verify(result)
        self.assertEqual(ready["native_install_commands"][0][1:4], ["plugin", "marketplace", "add"])

    def test_restore_preserves_snapshots_and_owner_records(self):
        """Restoring the catalogue leaves prepared versions and user files untouched."""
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
        """Later owner edits take precedence over a recorded reversal."""
        plan = self.make_plan()
        result = self.stage()
        catalog = self.consumer / plan["catalog_path"]
        catalog.write_text("later owner edit\n")
        with self.assertRaisesRegex(ValueError, "changed later"):
            installer.restore(argparse.Namespace(receipt=Path(result["receipt"]), confirm=True))
        self.assertEqual(catalog.read_text(), "later owner edit\n")

    def test_source_change_blocks_staging_before_any_consumer_write(self):
        """Changing a script after review leaves no managed output."""
        self.make_plan()
        (self.source / "scripts/candidate.py").write_text("changed\n")
        with self.assertRaisesRegex(ValueError, "changed after"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_changed_audit_evidence_blocks_staging(self):
        """An unchanged form cannot cover different evidence."""
        self.make_plan()
        self.review.write_text("Changed review\n")
        with self.assertRaisesRegex(ValueError, "evidence is missing or changed"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_native_config_drift_blocks_staging(self):
        """Another task’s client settings remain in force."""
        self.make_plan()
        (self.native / "config.toml").write_text("# another task changed config\n")
        with self.assertRaisesRegex(ValueError, "File changed"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_declined_authorization_blocks_staging(self):
        """A negative decision must prevent writes."""
        self.make_plan()
        data = installer.read_json(self.approval_path)
        data["approved"] = False
        self.write(self.approval_path, data)
        with self.assertRaisesRegex(ValueError, "Actual authorization"):
            self.stage()
        self.assertEqual(list(self.consumer.iterdir()), [])

    def test_excluded_approval_is_rejected_before_read(self):
        """Instrument the excluded approval so an accidental read fails the test."""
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
        """Reject an aliased plan before using its contents."""
        self.make_plan()
        linked = self.root / "linked-plan.json"
        linked.symlink_to(self.plan_path)
        with self.assertRaisesRegex(ValueError, "Symlink paths"):
            installer.stage(argparse.Namespace(plan=linked, approval=self.approval_path))

    def test_catalog_drift_blocks_staging(self):
        """Preserve the other writer’s catalogue."""
        plan = self.make_plan()
        catalog = self.consumer / plan["catalog_path"]
        catalog.parent.mkdir(parents=True)
        catalog.write_text("later catalog\n")
        with self.assertRaisesRegex(ValueError, "File changed"):
            self.stage()
        self.assertEqual(catalog.read_text(), "later catalog\n")

    def test_active_surface_declined(self):
        """Hook-bearing sources need a separate setup."""
        (self.source / "hooks").mkdir()
        (self.source / "hooks/hooks.json").write_text('{"hooks": {}}\n')
        with self.assertRaisesRegex(ValueError, "active integration"):
            installer.inventory(self.source)

    def test_unknown_manifest_setup_declined(self):
        """An unknown setup field is outside the generic allowlist."""
        data = installer.read_json(self.source / "plugin.json")
        data["setup"] = "run.sh"
        self.write(self.source / "plugin.json", data)
        with self.assertRaisesRegex(ValueError, "unsupported manifest"):
            installer.inventory(self.source)

    def test_symlink_declined_without_dereferencing(self):
        """A link cannot import the reviewer’s document."""
        (self.source / "foreign").symlink_to(self.review)
        with self.assertRaisesRegex(ValueError, "symlink"):
            installer.inventory(self.source)

    def test_exclusion_prunes_before_stat_read_or_descent_and_is_stored(self):
        """The excluded subtree must be absent in the snapshot and untouched in the source."""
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
        """Repeated staging keeps the first immutable copy."""
        plan = self.make_plan()
        self.stage()
        destination = self.consumer / plan["packages"][0]["destination"]
        before = installer.file_map(destination)
        with self.assertRaises(ValueError):
            self.stage()
        self.assertEqual(installer.file_map(destination), before)

    def test_excluded_native_config_is_rejected_before_read(self):
        """Do not inspect a native configuration outside the chosen scope."""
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
        """Reject a configuration whose target belongs elsewhere."""
        (self.native / "config.toml").symlink_to(self.review)
        with self.assertRaisesRegex(ValueError, "Symlink paths"):
            self.make_plan()

    def test_exclusion_cannot_hide_known_active_surface(self):
        """Hiding a hook is outside the exclusion contract."""
        hooks = self.source / "hooks"
        hooks.mkdir()
        (hooks / "hooks.json").write_text('{"hooks": {}}\n')
        with self.assertRaisesRegex(ValueError, "cannot remove known integration"):
            installer.inventory(self.source, [hooks])

    def test_restoration_recovers_exact_prior_catalog_and_other_entry(self):
        """Compare original bytes after adding and restoring beside another entry."""
        catalog = self.consumer / ".codex/plugin-installer/marketplaces/fixture/.agents/plugins/marketplace.json"
        catalog.parent.mkdir(parents=True)
        original = b'{"name":"fixture","plugins":[{"name":"other","source":{"source":"local","path":"./other"}}]}\n'
        catalog.write_bytes(original)
        self.make_plan()
        result = self.stage()
        installer.restore(argparse.Namespace(receipt=Path(result["receipt"]), confirm=True))
        self.assertEqual(catalog.read_bytes(), original)


    def test_request_has_no_decision(self):
        """A review handoff starts empty and cannot justify a plan."""
        args = self.arguments()
        pending = installer.request_review(args)
        row = pending["packages"][0]
        self.assertEqual(row["disposition"], "PENDING")
        self.assertFalse(row["inspected_paths"] or pending["reviewer"] or pending["reviewed_effects"])
        self.assertEqual(pending["subject"]["intake"]["route"], "inert-bootstrap")
        self.write(self.audit, pending)
        with self.assertRaises(ValueError):
            installer.plan(args)

    def test_selected_procedure_uses_the_named_native_home(self):
        """A selected edition belongs to this native cache, not a similarly named directory."""
        args = self.arguments()
        args.bootstrap_intake = None
        args.intake = self.native / "plugins/cache/fixture/wb-security-intake/0.1.0"
        shutil.copytree(self.intake, args.intake)
        data = installer.request_review(args)
        self.assertEqual(data["subject"]["intake"]["route"], "selected")
        args.codex_home = self.consumer
        with self.assertRaisesRegex(ValueError, "selected native"):
            installer.request_review(args)

    def test_missing_procedure_allows_only_inventory(self):
        """The operator can identify the candidate but cannot issue an unbound handoff."""
        self.assertEqual(installer.inventory(self.source)["name"], "example")
        args = self.arguments()
        args.bootstrap_intake = None
        with self.assertRaisesRegex(ValueError, "Choose one Intake route"):
            installer.request_review(args)
        args.bootstrap_intake = self.intake
        self.protocol.unlink()
        with self.assertRaises(FileNotFoundError):
            installer.request_review(args)
        self.assertFalse(list(self.consumer.iterdir()))

    def test_cli_reports_partial_receipt_on_copy_error(self):
        """The caller receives the original path after an error that leaves a managed receipt."""
        self.make_plan()
        argv = ["installer", "stage", "--plan", str(self.plan_path), "--approval", str(self.approval_path)]
        with patch.object(installer.shutil, "copyfileobj", side_effect=OSError("interrupted copy")), \
                patch.object(sys, "stderr", new_callable=io.StringIO) as errors, patch.object(sys, "argv", argv):
            with self.assertRaises(SystemExit) as stopped:
                installer.main()
        self.assertEqual(stopped.exception.code, 1)
        message = json.loads(errors.getvalue())
        self.assertEqual(message["error"], "interrupted copy")
        self.assertEqual(installer.read_json(message["receipt"])["status"], "FAILED")

    def test_self_update_requires_protocol_and_helper_review(self):
        """Review the machinery used on the next adoption even when the new copy is delivered inert."""
        (self.intake / "scripts").mkdir()
        (self.intake / "scripts/security_intake.py").write_text("raise RuntimeError('must stay inert')")
        args = self.arguments()
        args.source = [self.intake]
        data = self.complete_review(args)
        row = data["packages"][0]
        row["inspected_paths"].remove("scripts/security_intake.py")
        self.write(self.audit, data)
        with self.assertRaisesRegex(ValueError, "entrypoint"):
            installer.plan(args)

    def test_bootstrap_controls_are_not_optional_exclusions(self):
        """Do not drop the procedure that makes the next review possible."""
        for marker in (self.protocol, self.intake / "scripts"):
            with self.subTest(path=marker), self.assertRaisesRegex(ValueError, "bootstrap procedure"):
                installer.inventory(self.intake, [marker])

    def test_receiving_exclusion_prevents_even_preparation(self):
        """A restricted cache subtree cannot be verified as a whole."""
        forbidden = self.native / "plugins/cache/fixture/example/0.1.0/private"
        with self.assertRaisesRegex(ValueError, "overlaps"):
            installer.request_review(self.arguments([forbidden]))
        self.assertFalse(list(self.native.iterdir()))

    def test_native_client_must_still_be_executable(self):
        """Withhold a native sequence if the original client has lost execute permission."""
        self.make_plan()
        result = self.stage()
        self.binary.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "executable client"):
            self.verify(result)

    def test_unknown_existing_catalog_effects(self):
        """Do not combine a new local package with unrelated automatic installation."""
        target = self.consumer / ".codex/plugin-installer/marketplaces/fixture/.agents/plugins/marketplace.json"
        target.parent.mkdir(parents=True)
        other = {"name": "other", "source": {"source": "local", "path": "./other"},
                 "policy": {"installation": "INSTALLED_BY_DEFAULT"}}
        self.write(target, {"name": "fixture", "plugins": [other]})
        before = target.read_bytes()
        with self.assertRaisesRegex(ValueError, "existing catalog effects"):
            self.make_plan()
        self.assertEqual(target.read_bytes(), before)

    def test_permission_lost_before_catalogue_write(self):
        """During staging a later decision cancels publication and leaves a recoverable failure."""
        plan = self.make_plan()
        original = installer.shutil.copyfileobj

        def withdraw(source, target):
            original(source, target)
            current = installer.read_json(self.approval_path)
            self.write(self.approval_path, dict(current, approved=False))

        with patch.object(installer.shutil, "copyfileobj", withdraw), self.assertRaisesRegex(ValueError, "authorization"):
            self.stage()
        self.assertFalse((self.consumer / plan["catalog_path"]).exists())
        receipt, = self.consumer.glob(".codex/plugin-installer/installations/*/receipt.json")
        self.assertEqual(installer.read_json(receipt)["status"], "FAILED")

    def test_absent_review_and_old_edition(self):
        """A missing or historical review cannot become a fresh installation."""
        with self.assertRaises(FileNotFoundError):
            installer.plan(self.arguments())
        self.write(self.audit, {"schema": "agent-plugins.security-intake-attestation.v1"})
        with self.assertRaisesRegex(ValueError, "v2"):
            installer.plan(self.arguments())
        self.assertFalse(list(self.consumer.iterdir()))

    def test_required_coverage_and_real_limits(self):
        """Inspect both manifests and every skill, declaring gaps for inert files."""
        extra = self.source / "skills/second/SKILL.md"
        extra.parent.mkdir()
        extra.write_text("Another entry")
        args = self.arguments()
        data = self.complete_review(args)
        row = data["packages"][0]
        complete = row["inspected_paths"][:]
        for omitted in ("plugin.json", ".codex-plugin/plugin.json", "skills/example/SKILL.md", "skills/second/SKILL.md"):
            row["inspected_paths"] = [p for p in complete if p != omitted]
            self.write(self.audit, data)
            with self.subTest(path=omitted), self.assertRaisesRegex(ValueError, "entrypoint"):
                installer.plan(args)
        row["inspected_paths"] = [p for p in complete if p != "scripts/candidate.py"]
        row["limitations"] = []
        for decision in ("PENDING", "DEFERRED", "READY_WITH_LIMITS", "ADOPT"):
            row["disposition"] = decision
            self.write(self.audit, data)
            with self.subTest(decision=decision), self.assertRaises(ValueError):
                installer.plan(args)
        row["disposition"] = "READY_WITH_LIMITS"
        row["limitations"] = ["Leave scripts/candidate.py unread and inert"]
        self.write(self.audit, data)
        self.assertTrue(installer.plan(args))
        row.update(disposition="ADOPT", limitations=[], inspected_paths=complete)
        self.write(self.audit, data)
        self.assertTrue(installer.plan(args))

    def test_expired_review_and_authorization(self):
        """The owner can limit either evidence or permission independently."""
        for path in (self.audit, self.approval_path):
            self.make_plan()
            document = installer.read_json(path)
            document["valid_until"] = "2001-01-01T00:00:00Z"
            self.write(path, document)
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "expired"):
                self.stage()
        self.assertFalse(list(self.consumer.iterdir()))

    def test_same_bytes_different_origin_or_receiver(self):
        """No transfer across workspaces, audiences, native homes, sources or exclusion sets."""
        self.make_plan()
        clone = self.root / "other-source"
        shutil.copytree(self.source, clone)
        other = self.root / "other"
        other.mkdir()
        for key, value in (("workspace", other), ("codex_home", other), ("marketplace", "other"),
                           ("source", [clone]), ("exclude", [other]), ("recipient", "public"), ("control", [])):
            args = self.arguments()
            setattr(args, key, value)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "subject changed"):
                installer.plan(args)

    def test_review_controls_and_local_dependencies(self):
        """Reopen the declared procedure and actual dependent files and leave unrelated files alone."""
        self.make_plan()
        for path in (self.protocol, self.skill, self.control, self.binary):
            old = path.read_bytes()
            path.write_bytes(old + b"\n")
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "subject changed"):
                self.stage()
            self.assertFalse(list(self.consumer.iterdir()))
            path.write_bytes(old)
        (self.consumer / "unrelated.txt").write_text("Later owner's change")
        result = self.stage()
        self.control.write_text("changed")
        with self.assertRaisesRegex(ValueError, "subject changed"):
            self.verify(result)

    def test_stage_only_does_not_cover_activation(self):
        """A decision limited to snapshots cannot release a native command."""
        self.make_plan()
        approval = installer.read_json(self.approval_path)
        approval["effects"] = ["stage"]
        self.write(self.approval_path, approval)
        result = self.stage()
        self.assertEqual(self.verify(result, "staged")["staged_files"], "MATCH")
        for phase in ("before-native", "installed"):
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "explicit authorization"):
                self.verify(result, phase)
        self.assertFalse(list(self.native.iterdir()))

    def test_review_for_staging_only_limits_a_broader_decision(self):
        """Even a subsequent native decision cannot enlarge the reviewer's scope."""
        self.make_plan()
        data = installer.read_json(self.audit)
        for effects in ([], ["native-install"], ["stage", "hook"]):
            self.write(self.audit, dict(data, reviewed_effects=effects))
            with self.subTest(effects=effects), self.assertRaisesRegex(ValueError, "which effects"):
                installer.plan(self.arguments())
        self.write(self.audit, dict(data, reviewed_effects=["stage"]))
        plan = installer.plan(self.arguments())
        self.write(self.plan_path, plan)
        self.assertEqual(plan["native_install_commands"], [])
        self.assertEqual(plan["native_remove_commands"], [])
        full = dict(installer.read_json(self.approval_path), plan_sha256=plan["plan_sha256"])
        self.write(self.approval_path, full)
        with self.assertRaisesRegex(ValueError, "review covers staging only"):
            self.stage()
        self.assertFalse(list(self.consumer.iterdir()))
        self.write(self.approval_path, dict(full, effects=["stage"]))
        staged = self.stage()
        observed = self.verify(staged, "staged")
        self.assertEqual(observed["reviewed_effects"], ["stage"])
        self.assertEqual(observed["authorized_effects"], ["stage"])
        self.write(self.approval_path, full)
        with self.assertRaisesRegex(ValueError, "review covers staging only"):
            self.verify(staged)
        self.assertFalse(list(self.native.iterdir()))

    def test_placeholder_or_unknown_effects(self):
        """Reject example text, undeclared capabilities and a mismatched decision digest."""
        self.make_plan()
        original = installer.read_json(self.approval_path)
        for key, value in (("user_decision", "ACTUAL_USER_WORDS"), ("authorization_source", "  "),
                           ("effects", ["stage", "hook"]), ("plan_sha256", "0" * 64), ("scope", "all")):
            self.write(self.approval_path, dict(original, **{key: value}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.stage()
        self.assertFalse(list(self.consumer.iterdir()))

    def test_recompute_managed_action(self):
        """An internally consistent digest cannot widen helper effects beyond derived actions."""
        for key in ("catalog", "native", "snapshot", "hooks"):
            data = self.make_plan()
            if key == "catalog":
                data["catalog_path"] = "other.json"
            elif key == "native":
                data["native_install_commands"] = []
            elif key == "snapshot":
                data["packages"][0]["destination"] = "other"
            else:
                data["selected_hooks"] = ["unexpected"]
            data.pop("plan_sha256")
            data["plan_sha256"] = installer.sha(installer.encoded(data))
            self.write(self.plan_path, data)
            approval = installer.read_json(self.approval_path)
            approval["plan_sha256"] = data["plan_sha256"]
            self.write(self.approval_path, approval)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "reconstructed"):
                self.stage()
        self.assertFalse(list(self.consumer.iterdir()))

    def test_receiving_changes(self):
        """Reject a changed snapshot or unexpected native files. Cache equality alone leaves use unverified."""
        data = self.make_plan()
        result = self.stage()
        staged = self.consumer / data["packages"][0]["destination"]
        cache = self.native / "plugins/cache/fixture/example/0.1.0"
        with self.assertRaises(ValueError):
            self.verify(result, "installed")
        extra = staged / "later.pyc"
        extra.write_bytes(b"synthetic addition")
        with self.assertRaisesRegex(ValueError, "snapshot"):
            self.verify(result)
        extra.unlink()
        shutil.copytree(staged, cache)
        with self.assertRaisesRegex(ValueError, "Existing native version"):
            self.verify(result)
        (self.native / "config.toml").write_text("# simulated native effect")
        evidence = self.verify(result, "installed")
        self.assertEqual(evidence["native_cache"], "MATCH")
        self.assertEqual(evidence["effective_use"], "UNVERIFIED")
        self.assertNotEqual(evidence["config_before"], evidence["config_observed"])
        (cache / "scripts/candidate.py").write_text("altered")
        with self.assertRaisesRegex(ValueError, "snapshot"):
            self.verify(result, "installed")

    def test_mode_change_and_extra_link(self):
        """Detect changed source executability and refuse an aliased source."""
        self.make_plan()
        path = self.source / "scripts/candidate.py"
        path.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "changed after"):
            self.stage()
        plan = self.make_plan()
        result = self.stage()
        target = self.consumer / plan["packages"][0]["destination"] / "scripts/candidate.py"
        self.assertFalse(target.stat().st_mode & 0o111)
        target.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "executable"):
            self.verify(result)
        os.link(path, self.root / "another-link")
        with self.assertRaisesRegex(ValueError, "single-link"):
            installer.inventory(self.source)

    def test_failed_stage_preserves_prior_owner_and_can_restore(self):
        """Simulate a write failure after copying. Restoration stays narrow and independent of review expiry."""
        plan = self.make_plan()
        catalog = self.consumer / plan["catalog_path"]
        original = installer.atomic

        def failed_write(path, data):
            if path == catalog:
                raise OSError("injected fixture failure")
            original(path, data)

        with patch.object(installer, "atomic", failed_write), self.assertRaisesRegex(OSError, "fixture"):
            self.stage()
        receipt, = self.consumer.glob(".codex/plugin-installer/installations/*/receipt.json")
        self.assertEqual(installer.read_json(receipt)["status"], "FAILED")
        self.assertFalse(catalog.exists())
        self.assertFalse(list(self.native.iterdir()))
        self.review.unlink()
        restored = installer.restore(argparse.Namespace(receipt=receipt, confirm=True))
        self.assertEqual(restored["status"], "STAGE_RESTORED")
        self.assertTrue((self.consumer / plan["packages"][0]["destination"]).is_dir())
        with self.assertRaises(ValueError):
            installer.restore(argparse.Namespace(receipt=receipt, confirm=True))

    def test_independent_record_locations(self):
        """A candidate cannot be the place from which the operator accepts the review or its approval."""
        args = self.arguments()
        args.review_record = self.source / "plugin.json"
        with self.assertRaisesRegex(ValueError, "outside"):
            installer.request_review(args)
        self.make_plan()
        self.approval_path = self.source / "scripts/candidate.py"
        with self.assertRaisesRegex(ValueError, "outside"):
            self.stage()

    def test_ambiguous_source_and_json(self):
        """Reject ambiguous identities even when values happen to agree."""
        path = self.source / "plugin.json"
        path.write_text('{"name":"example","version":"0.1.0","version":"0.1.0"}')
        with self.assertRaisesRegex(ValueError, "Repeated JSON"):
            installer.inventory(self.source)
        with self.assertRaises(ValueError):
            installer.parsed(b'{"value":NaN}')
        with patch.object(installer.os, "walk", side_effect=lambda *a, **k: k["onerror"](PermissionError())):
            with self.assertRaises(PermissionError):
                installer.inventory(self.source)


if __name__ == "__main__":
    unittest.main()
