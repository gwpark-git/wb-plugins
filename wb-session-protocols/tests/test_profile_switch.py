"""Profile transition contracts in disposable synthetic consumer workspaces."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


PACKAGE = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("WB_PROFILE_SWITCH_TEST_SOURCE",
                             str(PACKAGE / "scripts/session_protocols.py")))


class ProfileSwitchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="profile-transition-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        spec = importlib.util.spec_from_file_location("transition_fixture", SOURCE)
        self.core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.core)
        self.config = {
            "schema": "agent-plugins.session-protocols.config.v1",
            "registry": ".profiles/registry.json", "bindings": ".profiles/bindings.json",
            "profiles_root": ".profiles/owners", "state_root": ".state",
            "enabled_features": ["profile_gate", "startup_summary", "parking"],
            "excluded_paths": ["excluded"],
        }
        self.core.write_json(self.root / self.core.CONFIG, self.config)
        self.core.bind(self.root, self.config, "primary-thread", "alpha", "Create alpha", True)
        self.core.bind(self.root, self.config, "other-thread", "beta", "Create beta", True)
        (self.root / "body.org").write_text("* Synthetic handoff\nResult and pending work.\n")
        self.core.write_json(self.root / "checks.json", {
            "verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
                             "startup_guide_available": True},
            "blocking_issues": [], "evidence_paths": ["body.org"], "ui_closure_requested": False,
        })

    def state(self):
        return (self.root / self.config["bindings"]).read_bytes()

    def active(self):
        return json.loads(self.state())["bindings"]["primary-thread"]["profile"]

    def owner(self, name):
        return self.root / self.core.profiles(self.root, self.config)[name]["entry"]

    def intent(self, target="beta", source="alpha"):
        return self.core.prepare_switch(self.root, self.config, "primary-thread", target,
                                        f"Switch from {source} to {target}", source)["intent_id"]

    def save(self, thread="primary-thread"):
        return self.core.save(self.root, self.config, thread, "body.org", "Synthetic result")

    def park(self, saved):
        return self.core.park(self.root, self.config, "primary-thread", saved["receipt"], "checks.json")

    def ready(self, target="beta", source="alpha"):
        token = self.intent(target, source)
        saved = self.save()
        self.park(saved)
        return token, saved

    def switch(self, token, saved, target="beta"):
        return self.core.switch_profile(self.root, self.config, "primary-thread", target,
                                        token, saved["receipt"])

    def test_transition_guidance_keeps_the_conversation_open(self):
        token = self.intent()
        saved = self.save()
        result = self.park(saved)
        self.assertIn("Keep the Conversation open", result["next"])
        self.assertNotIn("Render", result["next"])
        self.assertFalse(result["ui_closure_observed"])
        self.assertEqual("SWITCHED", self.switch(token, saved)["state"])

    def test_checked_closing_intent_retains_notice_guidance(self):
        path = self.root / "checks.json"
        checks = json.loads(path.read_text())
        checks["ui_closure_requested"] = True
        self.core.write_json(path, checks)
        self.assertTrue(self.park(self.save())["next"].startswith("Render the checked notice"))

    def test_prepare_does_not_read_target_records_before_source_parking(self):
        target_owner = self.owner("beta")
        target_index = target_owner.parent / "SESSION_RECORDS.json"
        target_index.write_text("Unreadable target record must not prevent intent recording")
        original = Path.read_text

        def restricted_read(path, *args, **kwargs):
            if path in (target_owner, target_index):
                self.fail("Intent recording read the target's records")
            return original(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", restricted_read):
            token = self.intent()
        self.assertTrue(token)
        self.assertEqual("alpha", self.active())

    def test_prepare_requires_current_source_and_existing_named_target(self):
        before = self.state()
        for target, confirmation, source in (("beta", "", "alpha"),
                                              ("unknown", "Select unknown", "alpha"),
                                              ("beta", "Select beta", "beta")):
            with self.subTest(target=target, source=source), self.assertRaises(ValueError):
                self.core.prepare_switch(self.root, self.config, "primary-thread", target,
                                         confirmation, source)
            self.assertEqual(before, self.state())

    def test_same_profile_needs_no_parking_and_preserves_binding(self):
        before = self.state()
        value = self.core.prepare_switch(self.root, self.config, "primary-thread", "alpha",
                                         "Keep alpha", "alpha")
        self.assertEqual("UNCHANGED", value["state"])
        self.assertEqual(before, self.state())

    def test_intent_cannot_be_replaced_and_exact_retry_returns_same_identifier(self):
        token = self.intent()
        before = self.state()
        self.assertEqual(token, self.intent())
        self.assertEqual(before, self.state())
        with self.assertRaisesRegex(ValueError, "different transition"):
            self.core.prepare_switch(self.root, self.config, "primary-thread", "beta",
                                     "A different confirmation", "alpha")
        self.assertEqual(before, self.state())

    def test_switch_preserves_source_receipts_and_recovers_both_owners(self):
        token, saved = self.ready()
        original = (self.root / saved["receipt"]).read_bytes()
        result = self.switch(token, saved)
        self.assertEqual("beta", self.active())
        self.assertEqual("beta", result["recovery"]["profile"])
        self.assertIsNone(result["recovery"]["handoff_path"])
        self.assertIs(result["ui_closed"], False)
        self.save()  # Target owner appends do not change the frozen source packet.
        self.core.bind(self.root, self.config, "source-reader", "alpha", "Select alpha")
        recovered = self.core.startup(self.root, self.config, "source-reader")
        self.assertEqual(saved["handoff_path"], recovered["handoff_path"])
        self.assertEqual("PARKED", recovered["record_state"])
        self.assertEqual(original, (self.root / saved["receipt"]).read_bytes())

    def test_legacy_receipts_without_activation_fields_survive_transition(self):
        saved = self.save()
        path = self.root / saved["receipt"]
        legacy = json.loads(path.read_text())
        del legacy["binding_sha256"]
        del legacy["transition_intent_id"]
        self.core.write_json(path, legacy)
        original = path.read_bytes()
        self.assertEqual(saved["handoff_path"],
                         self.core.startup(self.root, self.config, "primary-thread")["handoff_path"])
        token, fresh = self.ready()
        self.switch(token, fresh)
        owner, handoff = self.core.checked_record(self.root, self.config, legacy)
        self.assertEqual(self.owner("alpha"), owner)
        self.assertEqual(self.root / saved["handoff_path"], handoff)
        self.assertEqual(original, path.read_bytes())

    def test_saved_source_without_parking_is_rejected(self):
        token, saved = self.intent(), self.save()
        before = self.state()
        with self.assertRaisesRegex(ValueError, "fresh verified"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())

    def test_receipt_saved_before_intent_is_rejected(self):
        saved = self.save()
        self.park(saved)
        token, before = self.intent(), self.state()
        with self.assertRaisesRegex(ValueError, "fresh verified"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())

    def test_older_activation_parking_cannot_authorize_another_switch(self):
        token, old = self.ready()
        self.switch(token, old)
        back, saved = self.ready("alpha", "beta")
        self.switch(back, saved, "alpha")
        token, before = self.intent(), self.state()
        with self.assertRaisesRegex(ValueError, "fresh verified"):
            self.switch(token, old)
        self.assertEqual(before, self.state())

    def test_close_parking_cannot_be_used_for_profile_transition(self):
        token = self.intent()
        checks = json.loads((self.root / "checks.json").read_text())
        checks["ui_closure_requested"] = True
        self.core.write_json(self.root / "checks.json", checks)
        saved = self.save()
        self.park(saved)
        before = self.state()
        with self.assertRaisesRegex(ValueError, "fresh verified"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())

    def test_new_source_record_makes_previous_parking_stale(self):
        token, saved = self.ready()
        self.save()
        before = self.state()
        with self.assertRaisesRegex(ValueError, "not the latest"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())

    def test_missing_or_corrupt_target_preserves_source_binding_and_parking(self):
        other = self.save("other-thread")
        token, saved = self.ready()
        before, original = self.state(), (self.root / saved["receipt"]).read_bytes()
        (self.root / other["handoff_path"]).write_text("Changed target handoff")
        with self.assertRaisesRegex(ValueError, "changed after saving"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())
        self.owner("beta").unlink()
        with self.assertRaisesRegex(ValueError, "Missing named path"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())
        self.assertEqual(original, (self.root / saved["receipt"]).read_bytes())

    def test_historical_handoff_and_receipt_mutation_are_rejected(self):
        token, saved = self.ready()
        self.switch(token, saved)
        receipt_path = self.root / saved["receipt"]
        original = receipt_path.read_bytes()
        receipt = json.loads(original)
        receipt["saved_at_utc"] = "changed"
        self.core.write_json(receipt_path, receipt)
        with self.assertRaisesRegex(ValueError, "historical receipt"):
            self.core.profile_recovery(self.root, self.config, "alpha")
        receipt_path.write_bytes(original)
        (self.root / saved["handoff_path"]).write_text("Changed historical handoff")
        with self.assertRaisesRegex(ValueError, "changed after saving"):
            self.core.profile_recovery(self.root, self.config, "alpha")

    def test_return_to_profile_does_not_unfreeze_modified_historical_receipt(self):
        token, old = self.ready()
        self.switch(token, old)
        back, saved = self.ready("alpha", "beta")
        self.switch(back, saved, "alpha")
        path = self.root / old["receipt"]
        receipt = json.loads(path.read_text())
        receipt["saved_at_utc"] = "modified historical timestamp"
        receipt["binding_sha256"] = self.core.binding_digest(
            self.core.bound(self.root, self.config, "primary-thread"))
        self.core.write_json(path, receipt)
        with self.assertRaisesRegex(ValueError, "historical receipt"):
            self.core.profile_recovery(self.root, self.config, "alpha")
        token, fresh = self.ready()
        before = self.state()
        with self.assertRaisesRegex(ValueError, "historical receipt"):
            self.switch(token, fresh)
        self.assertEqual(before, self.state())

    def test_historical_read_permission_does_not_authorize_parking_writes(self):
        old = self.save()
        token, saved = self.ready()
        self.switch(token, saved)
        path, original = self.root / old["receipt"], (self.root / old["receipt"]).read_bytes()
        with self.assertRaisesRegex(ValueError, "current active"):
            self.park(old)
        self.assertEqual(original, path.read_bytes())

    def test_frozen_packet_cannot_claim_another_active_thread_of_same_profile(self):
        token, saved = self.ready()
        self.switch(token, saved)
        self.core.bind(self.root, self.config, "source-reader", "alpha", "Select alpha")
        path = self.root / saved["receipt"]
        receipt = json.loads(path.read_text())
        receipt["thread_id"] = "source-reader"
        receipt["binding_sha256"] = self.core.binding_digest(
            self.core.bound(self.root, self.config, "source-reader"))
        self.core.write_json(path, receipt)
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "historical receipt"):
            self.core.checked_record(self.root, self.config, receipt)
        self.assertEqual(before, path.read_bytes())
        index = self.owner("alpha").parent / "SESSION_RECORDS.json"
        records = json.loads(index.read_text())
        records["records"][-1]["thread_id"] = "source-reader"
        self.core.write_json(index, records)
        with self.assertRaisesRegex(ValueError, "historical receipt"):
            self.core.startup(self.root, self.config, "source-reader")
        self.assertEqual(before, path.read_bytes())

    def test_binding_tampering_and_discontinuous_history_are_detected(self):
        token, saved = self.ready()
        self.switch(token, saved)
        valid = json.loads(self.state())
        changed = json.loads(self.state())
        changed["bindings"]["primary-thread"]["profile"] = "alpha"
        self.core.write_json(self.root / self.config["bindings"], changed)
        with self.assertRaisesRegex(ValueError, "differs from transition history"):
            self.core.startup(self.root, self.config, "primary-thread")
        self.core.write_json(self.root / self.config["bindings"], valid)
        token, saved = self.ready("alpha", "beta")
        self.switch(token, saved, "alpha")
        changed = json.loads(self.state())
        changed["profile_transitions"][1]["from_binding"]["confirmation"] = "changed"
        self.core.write_json(self.root / self.config["bindings"], changed)
        with self.assertRaisesRegex(ValueError, "Discontinuous"):
            self.core.startup(self.root, self.config, "primary-thread")

    def test_ordinary_bind_reassignment_is_rejected_and_same_binding_is_noop(self):
        token, saved = self.ready()
        self.switch(token, saved)
        before = self.state()
        with self.assertRaisesRegex(ValueError, "already bound"):
            self.core.bind(self.root, self.config, "primary-thread", "alpha", "Select alpha")
        self.core.bind(self.root, self.config, "primary-thread", "beta", "Repeated beta selection")
        self.assertEqual(before, self.state())
        self.assertIs(self.switch(token, saved)["already_applied"], True)
        self.assertEqual(before, self.state())

    def test_target_startup_failure_restores_source_and_allows_retry(self):
        token, saved = self.ready()
        original = (self.root / saved["receipt"]).read_bytes()
        with mock.patch.object(self.core, "startup", side_effect=ValueError("Synthetic target failure")):
            with self.assertRaisesRegex(ValueError, "source binding verified restored"):
                self.switch(token, saved)
        data = json.loads(self.state())
        self.assertEqual("alpha", self.active())
        self.assertEqual([], data.get("profile_transitions", []))
        self.assertEqual(1, len(data["failed_profile_transitions"]))
        self.assertIn("primary-thread", data["pending_profile_transitions"])
        self.assertEqual(original, (self.root / saved["receipt"]).read_bytes())
        self.switch(token, saved)
        self.assertEqual("beta", self.active())

    def test_atomic_write_failure_before_publish_preserves_source(self):
        token, saved = self.ready()
        before = self.state()
        with mock.patch.object(self.core, "write_json", side_effect=OSError("Synthetic write failure")):
            with self.assertRaises(OSError):
                self.switch(token, saved)
        self.assertEqual(before, self.state())

    def test_error_after_atomic_publish_is_recoverable_by_idempotent_retry(self):
        token, saved = self.ready()
        original = self.core.write_json

        def publish_then_fail(path, value):
            original(path, value)
            raise OSError("Synthetic error after publication")

        with mock.patch.object(self.core, "write_json", side_effect=publish_then_fail):
            with self.assertRaises(OSError):
                self.switch(token, saved)
        self.assertEqual("beta", self.active())
        before = self.state()
        self.assertIs(self.switch(token, saved)["already_applied"], True)
        self.assertEqual(before, self.state())
        self.assertEqual(1, len(json.loads(before)["profile_transitions"]))

    def test_owner_index_symlink_is_rejected_before_save_or_park_writes(self):
        saved = self.save()
        source = self.owner("alpha")
        index = source.parent / "SESSION_RECORDS.json"
        target = self.owner("beta").parent / "foreign-index.json"
        target.write_bytes(index.read_bytes())
        index.unlink()
        index.symlink_to(target)
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        for operation in (self.save, lambda: self.park(saved)):
            with self.assertRaisesRegex(ValueError, "canonical owner"):
                operation()
            self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_packet_parent_symlinks_do_not_write_outside_active_owner(self):
        source = self.owner("alpha")
        with tempfile.TemporaryDirectory() as external:
            destinations = [Path(external), self.root / "excluded", self.owner("beta").parent]
            for destination in destinations:
                destination.mkdir(exist_ok=True)
                link = source.parent / "parking"
                link.symlink_to(destination, target_is_directory=True)
                before = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()}
                with self.subTest(destination=destination.name), self.assertRaises(ValueError):
                    self.save()
                self.assertEqual(before, {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()})
                self.assertFalse(any(p.is_dir() for p in destination.iterdir()))
                link.unlink()

    def test_source_index_and_receipt_symlink_targets_respect_exclusions(self):
        older = self.save()
        token, saved = self.ready()
        source_receipt = self.root / older["receipt"]
        excluded = self.root / "excluded/receipt.json"
        excluded.parent.mkdir()
        excluded.write_bytes(source_receipt.read_bytes())
        source_receipt.unlink()
        source_receipt.symlink_to(excluded)
        before = self.state()
        with self.assertRaisesRegex(ValueError, "Excluded resolved"):
            self.switch(token, saved)
        self.assertEqual(before, self.state())

    def test_hook_requests_summary_for_each_activation_without_closing(self):
        token, saved = self.ready()
        self.switch(token, saved)
        # Match the package script's sibling search path even when this test
        # runs alone, without other suites first importing profile_activity.
        with mock.patch.object(sys, "path", [str(SOURCE.parent), *sys.path]):
            value = self.core.hook({"cwd": str(self.root), "hook_event_name": "UserPromptSubmit",
                                    "session_id": "primary-thread"})
        context = value["hookSpecificOutput"]["additionalContext"]
        self.assertIn("explicitly bound to profile beta", context)
        self.assertIn("each confirmed Profile activation", context)
        self.assertIn("PROFILE_SWITCH.org", context)
        self.assertIn("does not close the Conversation", context)

    def test_optional_end_receipt_rejects_aliased_directories_before_writing(self):
        self.config["enabled_features"].append("end_receipt")
        self.core.write_json(self.root / self.core.CONFIG, self.config)
        source = self.owner("alpha")
        state = self.root / self.config["state_root"]
        with tempfile.TemporaryDirectory() as outside:
            destinations = [Path(outside), self.root / "excluded",
                            self.owner("beta").parent / "foreign-events"]
            for destination in destinations:
                destination.mkdir(exist_ok=True)
                for link, thread in ((source.parent / "lifecycle-events", "primary-thread"),
                                     (state, "unbound-thread")):
                    link.symlink_to(destination, target_is_directory=True)
                    before = sorted(destination.iterdir())
                    with self.subTest(link=link.name, destination=destination.name), self.assertRaises(ValueError):
                        self.core.hook({"cwd": str(self.root), "hook_event_name": "SessionEnd",
                                        "session_id": thread})
                    self.assertEqual(before, sorted(destination.iterdir()))
                    link.unlink()
            state.mkdir()
            for destination in destinations:
                link = state / "unassigned-events"
                link.symlink_to(destination, target_is_directory=True)
                before = sorted(destination.iterdir())
                with self.subTest(link=link.name, destination=destination.name), self.assertRaises(ValueError):
                    self.core.hook({"cwd": str(self.root), "hook_event_name": "SessionEnd",
                                    "session_id": "unbound-thread"})
                self.assertEqual(before, sorted(destination.iterdir()))
                link.unlink()

    def test_optional_end_receipt_records_events_without_claiming_parking(self):
        self.config["enabled_features"].append("end_receipt")
        self.core.write_json(self.root / self.core.CONFIG, self.config)
        before = self.state()
        for thread, profile in (("primary-thread", "alpha"), ("unbound-thread", None)):
            result = self.core.hook({"cwd": str(self.root), "hook_event_name": "SessionEnd",
                                     "session_id": thread, "reason": "synthetic-end"})
            self.assertEqual({}, result)
            directory = (self.owner("alpha").parent / "lifecycle-events" if profile else
                         self.root / self.config["state_root"] / "unassigned-events")
            paths = list(directory.glob("*.json"))
            self.assertEqual(1, len(paths))
            receipt = json.loads(paths[0].read_text())
            self.assertEqual(profile, receipt["profile"])
            self.assertEqual(thread, receipt["thread_id"])
            self.assertFalse(receipt["semantic_handoff_created_by_this_event"])
        self.assertEqual(before, self.state())

    def test_competing_switch_processes_publish_one_transition(self):
        token, saved = self.ready()
        command = [sys.executable, "-B", str(SOURCE.resolve()), "--workspace", str(self.root),
                   "switch", "--thread", "primary-thread", "--profile", "beta",
                   "--intent-id", token, "--receipt", saved["receipt"]]
        jobs = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for _ in range(2)]
        output = [job.communicate(timeout=15) for job in jobs]
        self.assertEqual([0, 0], [job.returncode for job in jobs], output)
        values = [json.loads(stdout) for stdout, stderr in output]
        self.assertEqual(["SWITCHED", "SWITCHED"], [value["state"] for value in values])
        self.assertEqual(1, sum(value.get("already_applied") is True for value in values))
        self.assertEqual(1, len(json.loads(self.state())["profile_transitions"]))

    def test_cli_prepare_save_park_switch_and_unbound_refusal(self):
        def cli(*args, success=True):
            completed = subprocess.run([sys.executable, "-B", str(SOURCE.resolve()),
                                        "--workspace", str(self.root), *args],
                                       capture_output=True, text=True, timeout=15)
            self.assertEqual(0 if success else 3, completed.returncode, completed.stderr)
            return json.loads(completed.stdout) if success else completed.stderr

        cli("switch", "--thread", "unbound-thread", "--profile", "beta", "--intent-id", "none",
            "--receipt", "absent.json", success=False)
        token = cli("prepare-switch", "--thread", "primary-thread", "--profile", "beta",
                    "--expected-profile", "alpha", "--confirmation", "Select beta")["intent_id"]
        saved = cli("save", "--thread", "primary-thread", "--body-file", "body.org", "--title", "Result")
        cli("park", "--thread", "primary-thread", "--receipt", saved["receipt"],
            "--checks-file", "checks.json")
        value = cli("switch", "--thread", "primary-thread", "--profile", "beta", "--intent-id", token,
                    "--receipt", saved["receipt"])
        self.assertEqual("beta", value["recovery"]["profile"])
        self.assertEqual("beta", self.active())


if __name__ == "__main__":
    unittest.main(verbosity=2)
