"""Behavior checks in isolated consumer workspaces; no live session is parked."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from uuid import uuid4


PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
import session_protocols as core
import install


class ConsumerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="session-protocols-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = {"schema": "agent-plugins.session-protocols.config.v1",
            "registry": ".sessions/profiles.json", "bindings": ".sessions/bindings.json",
            "profiles_root": ".sessions/profiles", "state_root": ".sessions/state",
            "enabled_features": ["profile_gate", "parking", "end_receipt"],
            "excluded_paths": ["excluded"]}
        core.write_json(self.root / core.CONFIG, self.config)

    def payload(self, thread="thread-one", event="UserPromptSubmit"):
        return {"cwd": str(self.root), "session_id": thread,
                "hook_event_name": event, "prompt": "A casual question"}

    def test_every_unbound_prompt_gets_profile_choice(self):
        result = core.hook(self.payload())
        self.assertIn("BEFORE performing", result["hookSpecificOutput"]["additionalContext"])
        self.assertFalse((self.root / self.config["bindings"]).exists())

    def test_confirmed_binding_is_reused(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "Start a new alpha profile", True)
        result = core.hook(self.payload())
        self.assertIn("explicitly bound to profile alpha", result["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("BEFORE performing", result["hookSpecificOutput"]["additionalContext"])

    def test_unbound_hooks_list_profiles_without_opening_owner_records(self):
        for name in ("beta", "alpha"):
            core.bind(self.root, self.config, name + "-thread", name, "New " + name, True)
            owner = self.root / core.profiles(self.root, self.config)[name]["entry"]
            owner.unlink()
            (owner.parent / "SESSION_RECORDS.json").write_text("Must not be read")
        for event in ("SessionStart", "UserPromptSubmit"):
            context = core.hook(self.payload(event=event))["hookSpecificOutput"]["additionalContext"]
            line = next(line for line in context.splitlines() if line.startswith("Existing Profile names"))
            self.assertEqual(["alpha", "beta"], json.loads(line.split(": ", 1)[1]))
            self.assertNotIn('"owner_path"', context)
            self.assertFalse((self.root / self.config["state_root"]).exists())

    def test_empty_registry_hooks_explicitly_supply_empty_profile_choices(self):
        for event in ("SessionStart", "UserPromptSubmit"):
            context = core.hook(self.payload(event=event))["hookSpecificOutput"]["additionalContext"]
            self.assertIn("JSON data): []", context)
        self.assertFalse((self.root / self.config["registry"]).exists())

    def test_startup_unbound_lists_names_without_reading_profile_records(self):
        core.bind(self.root, self.config, "other-thread", "alpha", "New alpha", True)
        owner = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        (owner.parent / "SESSION_RECORDS.json").write_text("Not valid JSON: must not be read")
        result = core.startup(self.root, self.config, "thread-one")
        self.assertEqual("AWAITING_PROFILE", result["state"])
        self.assertEqual(["alpha"], result["profiles"])
        self.assertNotIn("owner_path", result)

    def test_startup_returns_latest_linked_handoff_without_changing_it(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "New alpha", True)
        (self.root / "body.org").write_text("First synthetic handoff")
        core.save(self.root, self.config, "thread-one", "body.org", "First")
        (self.root / "body.org").write_text("Latest synthetic work and unfinished item")
        latest = core.save(self.root, self.config, "thread-one", "body.org", "Latest")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = core.startup(self.root, self.config, "thread-one")
        self.assertEqual("alpha", result["profile"])
        self.assertEqual(latest["handoff_path"], result["handoff_path"])
        self.assertEqual("SAVED", result["record_state"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_independent_recovery_and_concurrent_local_workers_share_one_profile(self):
        core.bind(self.root, self.config, "native-thread", "alpha", "New alpha", True)
        (self.root / "body.org").write_text("A verified shared handoff")
        saved = core.save(self.root, self.config, "native-thread", "body.org", "Shared context")
        self.config["runtime_work_root"] = "work"
        (self.root / ".codex/session-protocols.json").write_text(json.dumps(self.config))
        helper = PACKAGE / "scripts" / "session_protocols.py"
        command = [sys.executable, "-B", str(helper), "--workspace", str(self.root)]

        def invoke(*args):
            return json.loads(subprocess.check_output(command + list(args), timeout=5, text=True))

        sessions = [str(uuid4()), str(uuid4())]
        before = core.bindings(self.root, self.config)["bindings"]
        for session, runtime in zip(sessions, ("openai-api", "antigravity")):
            directory = f"work/{runtime}"
            (self.root / directory).mkdir(parents=True)
            self.assertEqual("BOUND", invoke("bind-runtime", "--session", session, "--runtime", runtime,
                                             "--profile", "alpha", "--confirmation", "alpha",
                                             "--work-dir", directory)["state"])
            self.assertEqual("AWAITING_PROFILE", core.startup(self.root, self.config, session)["state"])
        self.assertEqual(saved["handoff_path"], invoke("recover", "--profile", "alpha", "--confirmation", "alpha")["handoff_path"])
        with self.assertRaisesRegex(ValueError, "confirmation"):
            core.selected_recovery(self.root, self.config, "alpha", " ")
        with self.assertRaisesRegex(ValueError, "independent Session"):
            core.bind(self.root, self.config, sessions[0], "alpha", "alpha")
        (self.root / "work/openai-api/nested").mkdir()
        with self.assertRaisesRegex(ValueError, "overlaps"):
            core.bind_runtime(self.root, self.config, str(uuid4()), "openai-api", "alpha", "alpha", "work/openai-api/nested")
        (self.root / "work/alias").symlink_to(self.root / "work/openai-api")
        with self.assertRaisesRegex(ValueError, "symlink"):
            core.bind_runtime(self.root, self.config, str(uuid4()), "openai-api", "alpha", "alpha", "work/alias")
        self.assertEqual(before, core.bindings(self.root, self.config)["bindings"])

        if not Path("/proc/self/ns/pid").exists():
            return
        for session, runtime in zip(sessions, ("openai-api", "antigravity")):
            self.assertEqual("UNKNOWN", next(r for r in core.runtime_status(self.root, self.config, "alpha")["sessions"]
                                              if r["session_id"] == session)["execution_state"])
        wrong_cwd = subprocess.run(
            [sys.executable, "-B", str(helper), "--workspace", str(self.root), "observe-runtime-job",
             "--session", sessions[0], "--runtime-agent", "shared-handle"], capture_output=True, text=True, timeout=5)
        self.assertNotEqual(0, wrong_cwd.returncode)
        self.assertIn("assigned directory", wrong_cwd.stderr)
        workers = []
        runner = (
            "import subprocess, sys; "
            "subprocess.run(sys.argv[1:], check=True); "
            "other = subprocess.run(sys.argv[1:-1] + ['another-handle'], capture_output=True, text=True); "
            "assert other.returncode and 'already belongs' in other.stderr; "
            "print('ready', flush=True); sys.stdin.read()"
        )
        for session, runtime in zip(sessions, ("openai-api", "antigravity")):
            argv = [sys.executable, "-B", str(helper), "--workspace", str(self.root), "observe-runtime-job",
                    "--session", session, "--runtime-agent", "shared-handle"]
            worker = subprocess.Popen(
                [sys.executable, "-B", "-c", runner, *argv],
                cwd=self.root / "work" / runtime, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            self.addCleanup(worker.__exit__, None, None, None)
            self.addCleanup(lambda process=worker: process.kill() if process.poll() is None else None)
            workers.append(worker)
            self.assertTrue(select.select([worker.stdout], [], [], 5)[0])
            self.assertEqual("OBSERVED", json.loads(worker.stdout.readline())["state"])
            self.assertEqual("ready", worker.stdout.readline().strip())

        def states():
            result = core.runtime_status(self.root, self.config, "alpha")
            self.assertEqual("UNKNOWN", next(r for r in result["sessions"] if r["runtime"] == "codex")["execution_state"])
            return {r["session_id"]: r["jobs"][0]["execution_state"] for r in result["sessions"] if r["jobs"]}

        self.assertEqual(dict.fromkeys(sessions, "RUNNING"), states())
        with mock.patch("profile_activity.process_scope", side_effect=PermissionError):
            self.assertEqual(dict.fromkeys(sessions, "UNKNOWN"), states())
        report = invoke("runtime-status", "--profile", "alpha")
        self.assertEqual(2, report["observed_running_sessions"])
        self.assertNotIn("process_identity", json.dumps(report))
        workers[0].communicate(timeout=5)
        self.assertEqual({sessions[0]: "STOPPED", sessions[1]: "RUNNING"}, states())
        workers[1].communicate(timeout=5)
        self.assertEqual(dict.fromkeys(sessions, "STOPPED"), states())
        self.assertEqual(saved["handoff_path"], core.startup(self.root, self.config, "native-thread")["handoff_path"])

    def test_new_profile_startup_does_not_invent_a_handoff(self):
        self.config["enabled_features"].append("startup_summary")
        bound = core.bind(self.root, self.config, "thread-one", "alpha", "New alpha", True)
        self.assertIn("display the startup summary now", bound["next"])
        result = core.startup(self.root, self.config, "thread-one")
        self.assertEqual("READY", result["state"])
        self.assertIsNone(result["handoff_path"])

    def test_startup_refuses_another_owner_or_excluded_handoff(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "New alpha", True)
        core.bind(self.root, self.config, "thread-two", "beta", "New beta", True)
        owner = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        other = core.profiles(self.root, self.config)["beta"]["entry"]
        core.write_json(owner.parent / "SESSION_RECORDS.json", {"records": [{"handoff_path": other}]})
        with self.assertRaisesRegex(ValueError, "confirmed profile"):
            core.startup(self.root, self.config, "thread-one")
        core.write_json(owner.parent / "SESSION_RECORDS.json", {"records": [{"handoff_path": "excluded/secret.org"}]})
        with self.assertRaisesRegex(ValueError, "Excluded"):
            core.startup(self.root, self.config, "thread-one")

    def test_startup_missing_backlink_is_an_explicit_error(self):
        saved = self.saved_fixture()
        owner = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        owner.write_text("Owner guide with broken recovery link")
        with self.assertRaisesRegex(ValueError, "recovery link"):
            core.startup(self.root, self.config, "thread-one")

    def test_startup_and_hook_refuse_changed_handoff_with_recovery_diagnostic(self):
        saved = self.saved_fixture()
        handoff = self.root / saved["handoff_path"]
        handoff.write_text(handoff.read_text() + "Changed after saving")
        with self.assertRaisesRegex(ValueError, "changed after saving"):
            core.startup(self.root, self.config, "thread-one")
        self.config["enabled_features"].append("startup_summary")
        core.write_json(self.root / core.CONFIG, self.config)
        context = core.hook(self.payload(event="SessionStart"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn('"state": "RECOVERY_UNAVAILABLE"', context)
        self.assertIn("changed after saving", context)
        self.assertNotIn('"state": "READY"', context)

    def test_startup_refuses_missing_or_inconsistent_receipt(self):
        saved = self.saved_fixture()
        receipt_path = self.root / saved["receipt"]
        receipt = json.loads(receipt_path.read_text())
        for key, value in (("profile", "another-owner"), ("state", "PARKED"),
                           ("schema", "unknown"), ("handoff_path", "other.org")):
            core.write_json(receipt_path, {**receipt, key: value})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "receipt does not match"):
                core.startup(self.root, self.config, "thread-one")
        receipt_path.unlink()
        with self.assertRaisesRegex(ValueError, "Missing named path"):
            core.startup(self.root, self.config, "thread-one")

    def test_bound_hooks_supply_latest_checked_paths_without_handoff_body(self):
        saved = self.saved_fixture()
        self.config["enabled_features"].append("startup_summary")
        core.write_json(self.root / core.CONFIG, self.config)
        body = (self.root / saved["handoff_path"]).read_text()
        for source in ("startup", "resume", "compact"):
            payload = {**self.payload(event="SessionStart"), "source": source}
            context = core.hook(payload)["hookSpecificOutput"]["additionalContext"]
            line = next(line for line in context.splitlines() if line.startswith("Confirmed startup recovery"))
            recovery = json.loads(line.split(": ", 1)[1])
            self.assertEqual(saved["handoff_path"], recovery["handoff_path"])
            self.assertEqual(saved["receipt"], recovery["receipt_path"])
            self.assertEqual("SAVED", recovery["record_state"])
            self.assertNotIn(body, context)
        # A new/forked thread has no implicit inheritance of the old binding.
        context = core.hook({**self.payload(thread="new-fork", event="SessionStart"),
                             "source": "fork"})["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn(saved["handoff_path"], context)

    def test_start_and_prompt_hooks_request_visible_summary_only_when_selected(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "New alpha", True)
        for event in ("SessionStart", "UserPromptSubmit"):
            result = core.hook(self.payload(event=event))
            self.assertNotIn("binding acknowledgement", result["hookSpecificOutput"]["additionalContext"])
        self.config["enabled_features"].append("startup_summary")
        core.write_json(self.root / core.CONFIG, self.config)
        for event in ("SessionStart", "UserPromptSubmit"):
            result = core.hook(self.payload(event=event))
            context = result["hookSpecificOutput"]["additionalContext"]
            self.assertEqual(event, result["hookSpecificOutput"]["hookEventName"])
            self.assertIn("binding acknowledgement alone is incomplete", context)
            self.assertIn("do not repeat", context)

    def test_disabled_startup_has_no_context_or_writes(self):
        self.config["enabled_features"] = []
        core.write_json(self.root / core.CONFIG, self.config)
        self.assertEqual({}, core.hook(self.payload(event="SessionStart")))
        self.assertFalse((self.root / self.config["state_root"]).exists())

    def test_unknown_or_unconfirmed_profile_cannot_bind(self):
        with self.assertRaises(ValueError):
            core.bind(self.root, self.config, "thread-one", "missing", "Select missing")
        with self.assertRaises(ValueError):
            core.bind(self.root, self.config, "thread-one", "alpha", "", True)
        self.assertFalse((self.root / self.config["bindings"]).exists())

    def test_reassignment_does_not_overwrite_binding(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "New alpha", True)
        before = (self.root / self.config["bindings"]).read_bytes()
        with self.assertRaises(ValueError):
            core.bind(self.root, self.config, "thread-one", "beta", "New beta", True)
        self.assertEqual(before, (self.root / self.config["bindings"]).read_bytes())

    def test_unbound_save_does_not_write_owner_records(self):
        (self.root / "body.org").write_text("Synthetic work record")
        with self.assertRaises(ValueError):
            core.save(self.root, self.config, "thread-one", "body.org", "Fixture")
        self.assertFalse((self.root / self.config["profiles_root"]).exists())

    def test_save_preserves_body_and_requires_separate_parking(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "New alpha", True)
        body = "* Decisions\nSynthetic fixture decision.\n* Open work\nStill unfinished.\n"
        (self.root / "body.org").write_text(body)
        result = core.save(self.root, self.config, "thread-one", "body.org", "Fixture handoff")
        receipt = json.loads((self.root / result["receipt"]).read_text())
        self.assertEqual("SAVED", receipt["state"])
        self.assertNotIn("task_jobs_accounted_for", receipt["verification"])
        self.assertIn(body, (self.root / result["handoff_path"]).read_text())
        owner = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        self.assertIn("HANDOFF.org", owner.read_text())

    def test_excluded_path_rejected_before_file_access(self):
        with self.assertRaises(ValueError):
            core.local(self.root, "excluded/never-read.dat", self.config, True)
        with self.assertRaises(ValueError):
            core.local(self.root, "../outside", self.config)

    def test_native_end_event_is_not_a_semantic_handoff(self):
        result = core.hook(self.payload(event="SessionEnd"))
        self.assertEqual({}, result)
        events = list((self.root / self.config["state_root"] / "unassigned-events").glob("*.json"))
        self.assertEqual(1, len(events))
        data = json.loads(events[0].read_text())
        self.assertIsNone(data["profile"])
        self.assertFalse(data["semantic_handoff_created_by_this_event"])
        self.assertFalse((self.root / self.config["profiles_root"]).exists())

    def test_disabled_end_receipt_has_no_write(self):
        self.config["enabled_features"].remove("end_receipt")
        core.write_json(self.root / core.CONFIG, self.config)
        core.hook(self.payload(event="SessionEnd"))
        self.assertFalse((self.root / self.config["state_root"]).exists())

    def test_org_adapter_preserves_old_profile_rows(self):
        self.config.update(registry="records/REGISTRY.org", registry_format="org", profiles_root="records")
        registry = self.root / "records/REGISTRY.org"
        registry.parent.mkdir()
        original = "#+title: Fixture registry\n\n| Name | Entry | State | Thread |\n|-\n| =alpha= | [[file:alpha/INDEX.org][Profile]] | SAVED | =original= |\n\nPreserved footer.\n"
        registry.write_text(original)
        core.bind(self.root, self.config, "thread-one", "beta", "Create beta", True)
        updated = registry.read_text()
        self.assertIn("| =alpha= | [[file:alpha/INDEX.org][Profile]] | SAVED | =original= |", updated)
        self.assertIn("Preserved footer.", updated)
        self.assertEqual({"alpha", "beta"}, set(core.profiles(self.root, self.config)))

    def test_parallel_confirmations_preserve_both_threads(self):
        core.bind(self.root, self.config, "thread-seed", "alpha", "Create alpha", True)
        def command(thread):
            return [sys.executable, str(PACKAGE / "scripts/session_protocols.py"), "--workspace", str(self.root), "bind", "--thread", thread, "--profile", "alpha", "--confirmation", "Select alpha"]
        children = [subprocess.Popen(command(thread), stdout=subprocess.PIPE, stderr=subprocess.PIPE) for thread in ("thread-a", "thread-b")]
        for child in children:
            child.communicate(timeout=8)
            self.assertEqual(0, child.returncode)
        data = core.bindings(self.root, self.config)["bindings"]
        self.assertTrue({"thread-a", "thread-b", "thread-seed"} <= set(data))

    def saved_fixture(self):
        core.bind(self.root, self.config, "thread-one", "alpha", "Synthetic new alpha", True)
        (self.root / "body.org").write_text("* Decisions\nSynthetic checked record.\n")
        result = core.save(self.root, self.config, "thread-one", "body.org", "Fixture")
        checks = {"verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
                  "startup_guide_available": True}, "blocking_issues": [],
                  "evidence_paths": [result["handoff_path"]], "ui_closure_requested": False}
        core.write_json(self.root / "checks.json", checks)
        return result

    def test_park_updates_receipt_and_index_without_closing(self):
        saved = self.saved_fixture()
        result = core.park(self.root, self.config, "thread-one", saved["receipt"], "checks.json")
        self.assertEqual("PARKED", result["state"])
        self.assertFalse(result["ui_closure_observed"])
        owner = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        index = json.loads((owner.parent / "SESSION_RECORDS.json").read_text())
        self.assertEqual("PARKED", index["records"][0]["state"])

    def test_changed_handoff_prevents_parking_and_later_notice(self):
        saved = self.saved_fixture()
        handoff = self.root / saved["handoff_path"]
        handoff.write_text(handoff.read_text() + "Changed after saving\n")
        with self.assertRaisesRegex(ValueError, "changed after saving"):
            core.park(self.root, self.config, "thread-one", saved["receipt"], "checks.json")
        receipt = json.loads((self.root / saved["receipt"]).read_text())
        self.assertEqual("SAVED", receipt["state"])
        with self.assertRaises(ValueError):
            core.checked_record(self.root, self.config, receipt)

    def test_missing_owner_backlink_or_check_evidence_prevents_parking(self):
        saved = self.saved_fixture()
        owner = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        owner.write_text("#+title: Owner with recovery link removed\n")
        with self.assertRaisesRegex(ValueError, "recovery link"):
            core.park(self.root, self.config, "thread-one", saved["receipt"], "checks.json")

    def test_incomplete_performed_checks_prevent_parking(self):
        saved = self.saved_fixture()
        checks = json.loads((self.root / "checks.json").read_text())
        checks["verification"]["task_jobs_accounted_for"] = False
        core.write_json(self.root / "checks.json", checks)
        with self.assertRaisesRegex(ValueError, "Performed"):
            core.park(self.root, self.config, "thread-one", saved["receipt"], "checks.json")


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="session-plugin-install-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.plan_path = self.root / "plan.json"
        self.approval_path = self.root / "approval.json"
        command = [sys.executable, str(PACKAGE / "scripts/install.py"), "plan", "--workspace", str(self.root), "--features", "profile_gate,parking"]
        self.plan = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
        core.write_json(self.plan_path, self.plan)

    def approve(self):
        core.write_json(self.approval_path, {"approved": True, "plan_sha256": self.plan["plan_sha256"],
            "features": self.plan["features"], "user_decision": "Synthetic fixture approval, not the researcher's installation consent"})

    def replan(self, *options, workspace=None):
        command = [sys.executable, str(PACKAGE / "scripts/install.py"), "plan", "--workspace",
                   str(workspace or self.root), "--features", "profile_gate,parking", *options]
        self.plan = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
        core.write_json(self.plan_path, self.plan)

    def test_plan_has_no_workspace_mutations(self):
        self.assertFalse((self.root / ".codex").exists())
        self.assertFalse((self.root / ".agents").exists())
        self.assertFalse((self.root / ".session-protocols").exists())

    def test_initial_management_tip_only_on_first_explicit_selection(self):
        self.replan("--features", "profile_gate,startup_summary,parking", "--startup-integration", "project")
        self.approve()
        install.apply(self.plan_path, self.approval_path)
        root, config = core.configuration(self.root)
        guide = json.loads((root / config["startup_guide"]).read_text())
        self.assertIn("first reply", guide["intro"])
        self.assertNotIn("first_use", core.startup(root, config, "one"))
        chosen = core.bind(root, config, "one", "session_management", "Use the default")
        self.assertIn("# JD:", chosen["first_use"])
        self.assertIn("startup --thread", chosen["next"])
        recovery = core.startup(root, config, "one")
        self.assertIn("First selection", (root / recovery["owner_path"]).read_text())
        self.assertIsNone(recovery["handoff_path"])
        self.assertNotIn("first_use", recovery)
        self.assertNotIn("first_use", core.bind(root, config, "one", "session_management", "Keep it"))
        self.assertNotIn("first_use", core.bind(root, config, "two", "session_management", "Same Profile"))
        self.assertNotIn("first_use", core.bind(root, config, "third", "ordinary", "Create it", True))
        self.assertNotIn("first_use", (root / config["bindings"]).read_text())

    def test_first_install_creates_selectable_default_without_binding_or_history(self):
        self.assertEqual("session_management", self.plan["initial_profile"]["name"])
        self.approve()
        install.apply(self.plan_path, self.approval_path)
        root, config = core.configuration(self.root)
        known = core.profiles(root, config)
        self.assertEqual(["session_management"], list(known))
        self.assertTrue((root / known["session_management"]["entry"]).is_file())
        self.assertFalse((root / config["bindings"]).exists())
        self.assertIsNone(core.bound(root, config, "first-thread"))
        self.assertEqual("AWAITING_PROFILE", core.startup(root, config, "first-thread")["state"])
        core.bind(root, config, "first-thread", "session_management", "Use the default profile")
        startup = core.startup(root, config, "first-thread")
        self.assertEqual("READY", startup["state"])
        self.assertIsNone(startup["handoff_path"])

    def test_empty_json_registry_metadata_and_bindings_are_preserved(self):
        registry = self.root / ".session-protocols/profiles.json"
        core.write_json(registry, {"profiles": {}, "consumer_metadata": {"keep": "original"}})
        bindings = self.root / ".session-protocols/bindings.json"
        core.write_json(bindings, {"bindings": {}, "consumer_metadata": "keep this too"})
        original_bindings = bindings.read_bytes()
        self.replan()
        self.approve()
        install.apply(self.plan_path, self.approval_path)
        updated = json.loads(registry.read_text())
        self.assertEqual({"keep": "original"}, updated["consumer_metadata"])
        self.assertEqual(["session_management"], list(updated["profiles"]))
        self.assertEqual(original_bindings, bindings.read_bytes())

    def test_missing_or_empty_org_registry_initializes_at_configured_paths(self):
        original = "#+title: Consumer registry\n\n| Name | Entry | State | Thread |\n|-\n\nKeep this footer."
        for label, content in (("missing", None), ("empty", original)):
            with self.subTest(registry=label):
                root = self.root / label
                root.mkdir()
                registry = root / "records/REGISTRY.org"
                if content is not None:
                    registry.parent.mkdir()
                    registry.write_text(content)
                self.replan("--registry", "records/REGISTRY.org", "--registry-format", "org",
                            "--profiles-root", "records/owners", workspace=root)
                self.approve()
                install.apply(self.plan_path, self.approval_path)
                _, config = core.configuration(root)
                entry = core.profiles(root, config)["session_management"]["entry"]
                self.assertEqual("records/owners/session_management/INDEX.org", entry)
                self.assertTrue((root / entry).is_file())
                if content is not None:
                    self.assertTrue(registry.read_text().startswith(content + "\n"))
                self.assertFalse((root / config["bindings"]).exists())

    def test_existing_json_or_org_profiles_gain_management_and_retain_original(self):
        for fmt in ("json", "org"):
            with self.subTest(registry_format=fmt):
                root = self.root / fmt
                root.mkdir()
                registry = root / ("registry." + fmt)
                text = (json.dumps({"profiles": {"existing": {"entry": "existing/INDEX.org"}}, "keep": True})
                        if fmt == "json" else
                        "#+title: Registry\n| =existing= | [[file:existing/INDEX.org][Owner]] | ACTIVE | =older= |\n")
                registry.write_text(text)
                self.replan("--registry", registry.name, "--registry-format", fmt, workspace=root)
                self.assertEqual("session_management", self.plan["initial_profile"]["name"])
                self.approve()
                install.apply(self.plan_path, self.approval_path)
                _, config = core.configuration(root)
                self.assertEqual({"existing", "session_management"}, set(core.profiles(root, config)))
                if fmt == "json":
                    self.assertTrue(json.loads(registry.read_text())["keep"])
                else:
                    self.assertTrue(registry.read_text().startswith(text))

    def test_legacy_and_management_owners_survive_repeat_setup(self):
        registry = self.root / "registry.json"
        legacy = self.root / "old" / "INDEX.org"
        legacy.parent.mkdir()
        legacy.write_text("Legacy work")
        core.write_json(registry, {"profiles":{"wb_plugins_management":{"entry":"old/INDEX.org"}}})
        self.replan("--registry", "registry.json")
        self.approve()
        install.apply(self.plan_path, self.approval_path)
        _, config = core.configuration(self.root)
        self.assertEqual({"wb_plugins_management", "session_management"}, set(core.profiles(self.root, config)))
        before = registry.read_bytes()
        self.assertEqual((None, []), install.initial_profile_changes(self.root, config))
        self.assertEqual(before, registry.read_bytes())
        self.assertEqual("Legacy work", legacy.read_text())
        data = json.loads(before)
        data["profiles"]["session_management"]["entry"] = "old/INDEX.org"
        core.write_json(registry, data)
        with self.assertRaisesRegex(ValueError, "Conflicting management"):
            install.initial_profile_changes(self.root, config)

    def test_default_profile_aliases_are_preserved(self):
        directory = self.root / ".session-protocols/profiles"
        directory.mkdir(parents=True)
        target = directory / "session_management"
        target.symlink_to(directory / "uncreated", target_is_directory=True)
        with self.assertRaises(subprocess.CalledProcessError):
            self.replan()
        self.assertTrue(target.is_symlink())
        target.unlink()
        core.write_json(self.root / "registry.json", {"profiles": {
            "previous": {"entry": ".session-protocols/profiles/session_management/INDEX.org"}}})
        with self.assertRaises(subprocess.CalledProcessError):
            self.replan("--registry", "registry.json")
        self.assertFalse(target.exists())

    def test_existing_unregistered_default_directory_is_preserved(self):
        directory = self.root / ".session-protocols/profiles/session_management"
        directory.mkdir(parents=True)
        (directory / "private.org").write_text("Existing unregistered work")
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            self.replan()
        self.assertIn("unregistered default profile directory", raised.exception.stderr)
        self.assertEqual("Existing unregistered work", (directory / "private.org").read_text())
        self.assertFalse((self.root / ".codex").exists())

    def test_new_profile_directory_after_plan_blocks_apply_without_overwrite(self):
        directory = self.root / ".session-protocols/profiles/session_management"
        directory.mkdir(parents=True)
        (directory / "later.org").write_text("Concurrent owner work")
        self.approve()
        with self.assertRaisesRegex(ValueError, "appeared after planning"):
            install.apply(self.plan_path, self.approval_path)
        self.assertFalse((self.root / ".codex").exists())
        self.assertEqual("Concurrent owner work", (directory / "later.org").read_text())

    def test_independent_work_root_is_explicit_and_rechecked_at_apply(self):
        work = self.root / "runtime-work"
        work.mkdir()
        self.replan("--runtime-work-root", work.name)
        settings = next(item for item in self.plan["changes"] if item["path"] == core.CONFIG)
        self.assertEqual(work.name, json.loads(settings["after_text"])["runtime_work_root"])
        self.approve()
        moved = work.with_name("old-runtime-work")
        work.rename(moved)
        work.symlink_to(moved)
        with self.assertRaisesRegex(ValueError, "symlink"):
            install.apply(self.plan_path, self.approval_path)
        self.assertFalse((self.root / core.CONFIG).exists())
        work.unlink()
        moved.rename(work)
        install.apply(self.plan_path, self.approval_path)
        self.assertEqual(work.name, core.configuration(self.root)[1]["runtime_work_root"])

    def test_restore_keeps_default_registry_later_profiles_and_owner_edits(self):
        self.approve()
        staged = install.apply(self.plan_path, self.approval_path)
        root, config = core.configuration(self.root)
        core.bind(root, config, "later-thread", "later_profile", "Create later_profile", create=True)
        owner = root / core.profiles(root, config)["session_management"]["entry"]
        owner.write_text(owner.read_text() + "\nLater user decisions\n")
        kept = [owner, root / config["registry"], root / config["bindings"]]
        before = {path: path.read_bytes() for path in kept}
        restored = install.restore(Path(staged["receipt"]))
        self.assertFalse(restored["profile_data_deleted"])
        self.assertEqual(before, {path: path.read_bytes() for path in kept})
        self.assertEqual({"session_management", "later_profile"}, set(core.profiles(root, config)))
        self.assertFalse((root / core.CONFIG).exists())

    def test_failed_default_registry_write_restores_owner_and_configuration(self):
        registry = self.root / ".session-protocols/profiles.json"
        core.write_json(registry, {"profiles": {}, "keep": "Original metadata"})
        original = registry.read_bytes()
        self.replan()
        self.approve()
        original_atomic = install.atomic
        def fail_registry(path, value):
            if path == registry:
                raise OSError("Synthetic registry write failure")
            return original_atomic(path, value)
        with mock.patch.object(install, "atomic", side_effect=fail_registry):
            with self.assertRaisesRegex(OSError, "Synthetic registry"):
                install.apply(self.plan_path, self.approval_path)
        self.assertEqual(original, registry.read_bytes())
        self.assertFalse((self.root / ".session-protocols/profiles/session_management/INDEX.org").exists())
        self.assertFalse((self.root / core.CONFIG).exists())

    def test_new_install_emits_workbench_package_identity(self):
        catalog = json.loads(next(change["after_text"] for change in self.plan["changes"]
                                  if change["path"] == ".agents/plugins/marketplace.json"))
        self.assertEqual(["wb-session-protocols"], [p["name"] for p in catalog["plugins"]])
        self.assertEqual("wb-session-protocols@local-wb-session-protocols", self.plan["plugin_selector"])
        self.approve()
        install.apply(self.plan_path, self.approval_path)
        snapshot = self.root / self.plan["package_destination"]
        manifest = json.loads((snapshot / ".codex-plugin/plugin.json").read_text())
        self.assertEqual("wb-session-protocols", manifest["name"])
        self.assertEqual("./" + self.plan["package_destination"], catalog["plugins"][0]["source"]["path"])

    def test_apply_rejects_missing_consent(self):
        core.write_json(self.approval_path, {})
        with self.assertRaises(ValueError):
            install.apply(self.plan_path, self.approval_path)
        self.assertFalse((self.root / ".codex").exists())

    def test_apply_rejects_concurrent_configuration_edit(self):
        self.approve()
        (self.root / "AGENTS.md").write_text("Concurrent user work\n")
        with self.assertRaises(ValueError):
            install.apply(self.plan_path, self.approval_path)
        self.assertEqual("Concurrent user work\n", (self.root / "AGENTS.md").read_text())

    def test_staging_and_restore_preserve_data_and_selected_features(self):
        self.approve()
        result = install.apply(self.plan_path, self.approval_path)
        self.assertEqual("STAGED", result["state"])
        hooks = json.loads((self.root / self.plan["package_destination"] / "hooks/hooks.json").read_text())
        self.assertEqual({}, hooks["hooks"])
        project_hooks = json.loads((self.root / ".codex/hooks.json").read_text())
        self.assertEqual({"SessionStart", "UserPromptSubmit"}, set(project_hooks["hooks"]))
        (self.root / "private-record.org").write_text("Keep this private work\n")
        restored = install.restore(Path(result["receipt"]))
        self.assertEqual("CONFIGURATION_RESTORED", restored["state"])
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertEqual("Keep this private work\n", (self.root / "private-record.org").read_text())

    def test_restore_refuses_to_erase_later_user_edits(self):
        self.approve()
        result = install.apply(self.plan_path, self.approval_path)
        path = self.root / "AGENTS.md"; path.write_text(path.read_text() + "\nLater work\n")
        with self.assertRaises(ValueError):
            install.restore(Path(result["receipt"]))
        self.assertIn("Later work", path.read_text())

    def test_failed_write_restores_completed_config_changes(self):
        self.approve()
        original_atomic = install.atomic
        def fail_agents(path, value):
            if path == self.root / "AGENTS.md":
                raise OSError("Synthetic write failure")
            return original_atomic(path, value)
        with mock.patch.object(install, "atomic", side_effect=fail_agents):
            with self.assertRaises(OSError):
                install.apply(self.plan_path, self.approval_path)
        self.assertFalse((self.root / ".agents/plugins/marketplace.json").exists())
        self.assertFalse((self.root / ".codex/config.toml").exists())
        failures = list((self.root / ".codex/session-protocols/installations").glob("*/failure.json"))
        self.assertEqual(1, len(failures))
        self.assertTrue(all(item["state"] == "RESTORED" for item in json.loads(failures[0].read_text())["recovery"]))

    def test_installed_compatibility_snapshot_can_prepare_setup(self):
        self.approve()
        install.apply(self.plan_path, self.approval_path)
        installed = self.root / self.plan["package_destination"]
        target = self.root / "new-consumer"; target.mkdir()
        result = subprocess.run([sys.executable, str(installed / "scripts/install.py"), "plan",
                   "--workspace", str(target), "--features", "profile_gate,parking"], capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        second_plan = json.loads(result.stdout)
        self.assertEqual(str(target), second_plan["workspace"])
        self.assertEqual("session_management", second_plan["initial_profile"]["name"])
        hook_change = next(change for change in second_plan["changes"]
                           if change["path"] == ".codex/hooks.json")
        second_hooks = json.loads(hook_change["after_text"])["hooks"]
        self.assertEqual({"SessionStart", "UserPromptSubmit"}, set(second_hooks))
        self.assertIn("scripts/session_protocols.py", second_hooks["UserPromptSubmit"][0]["hooks"][0]["command"])
        self.assertTrue((installed / "hooks/setup-hooks.json").is_file())

    def test_selected_startup_and_parking_events_are_distinct(self):
        self.assertEqual({"UserPromptSubmit"}, set(install.selected_hooks(["parking"])["hooks"]))
        self.assertEqual({"SessionStart", "UserPromptSubmit"},
                         set(install.selected_hooks(["startup_summary"])["hooks"]))
        self.assertEqual({"SessionEnd"}, set(install.selected_hooks(["end_receipt"])["hooks"]))

    def test_upgrade_from_prompt_only_adapter_adds_start_event(self):
        self.approve()
        staged = install.apply(self.plan_path, self.approval_path)
        # Model an older installed edition with only UserPromptSubmit.
        receipt_path = Path(staged["receipt"])
        receipt = json.loads(receipt_path.read_text())
        hooks_path = self.root / ".codex/hooks.json"
        hooks = json.loads(hooks_path.read_text())
        del hooks["hooks"]["SessionStart"]
        core.write_json(hooks_path, hooks)
        for item in receipt["changes"]:
            if item["path"] == ".codex/hooks.json":
                item["after_text"] = hooks_path.read_text()
        core.write_json(receipt_path, receipt)
        with tempfile.TemporaryDirectory(prefix="startup-upgrade-source-") as temporary:
            source = Path(temporary) / "package"
            shutil.copytree(PACKAGE, source, ignore=shutil.ignore_patterns("__pycache__"))
            for relative in ("plugin.json", ".codex-plugin/plugin.json"):
                path = source / relative
                manifest = json.loads(path.read_text()); manifest["version"] = "9.9.9"
                path.write_text(json.dumps(manifest))
            result = subprocess.run([sys.executable, str(source / "scripts/install.py"), "plan",
                       "--workspace", str(self.root), "--features", "profile_gate,parking",
                       "--upgrade-from", str(receipt_path)], capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        plan = json.loads(result.stdout)
        change = next(item for item in plan["changes"] if item["path"] == ".codex/hooks.json")
        self.assertEqual({"SessionStart", "UserPromptSubmit"}, set(json.loads(change["after_text"])["hooks"]))

    def test_explicit_upgrade_preserves_settings_records_and_unrelated_instructions(self):
        self.approve(); staged = install.apply(self.plan_path, self.approval_path)
        agents_path = self.root / "AGENTS.md"
        agents_path.write_text("# Existing GitHub guidance\n" + agents_path.read_text() + "\nUser's later instructions\n")
        before = agents_path.read_text()
        old_block = before[before.index(install.START):before.index(install.END) + len(install.END)]
        outside_block = before.replace(old_block, "", 1)
        (self.root / "private.org").write_text("Preserve this consumer record\n")
        config_path = self.root / ".codex/session-protocols.json"
        settings = json.loads(config_path.read_text())
        new_registry = self.root / "custom/REGISTRY.json"
        new_registry.parent.mkdir()
        (self.root / settings["registry"]).rename(new_registry)
        registry_before = new_registry.read_bytes()
        settings["registry"] = "custom/REGISTRY.json"
        core.write_json(config_path, settings)
        with tempfile.TemporaryDirectory(prefix="session-plugin-update-source-") as temporary:
            source = Path(temporary) / "package"
            shutil.copytree(PACKAGE, source, ignore=shutil.ignore_patterns("__pycache__"))
            for relative in ("plugin.json", ".codex-plugin/plugin.json"):
                path = source / relative; manifest = json.loads(path.read_text()); manifest["version"] = "9.9.9"
                path.write_text(json.dumps(manifest))
            command = [sys.executable, str(source / "scripts/install.py"), "plan", "--workspace", str(self.root),
                       "--features", "profile_gate,parking", "--upgrade-from", staged["receipt"]]
            result = subprocess.run(command, check=True, capture_output=True, text=True)
            plan = json.loads(result.stdout); core.write_json(self.plan_path, plan)
            self.assertIsNone(plan["initial_profile"])
            core.write_json(self.approval_path, {"approved": True, "plan_sha256": plan["plan_sha256"],
                       "features": plan["features"], "user_decision": "Synthetic update authorization"})
            subprocess.run([sys.executable, str(source / "scripts/install.py"), "apply", "--plan", str(self.plan_path),
                            "--approval", str(self.approval_path)], check=True, capture_output=True, text=True)
        after = agents_path.read_text()
        self.assertTrue(after.startswith(install.START))
        self.assertEqual(1, after.count(install.START))
        new_block = after[:after.index(install.END) + len(install.END)]
        self.assertEqual(new_block + "\n\n" + outside_block, after)
        self.assertIn("User's later instructions", after)
        self.assertEqual("custom/REGISTRY.json", json.loads(config_path.read_text())["registry"])
        self.assertEqual(new_registry.read_bytes(), registry_before)
        self.assertTrue((self.root / self.plan["package_destination"]).is_dir())
        self.assertEqual("Preserve this consumer record\n", (self.root / "private.org").read_text())

    def test_new_install_places_session_entry_first_and_preserves_existing_bytes(self):
        original = "\n\n# Existing GitHub guidance\nKeep trailing spaces.  \n\n"
        (self.root / "AGENTS.md").write_text(original)
        command = [sys.executable, str(PACKAGE / "scripts/install.py"), "plan",
                   "--workspace", str(self.root), "--features", "profile_gate,parking"]
        plan = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
        agents = next(item["after_text"] for item in plan["changes"] if item["path"] == "AGENTS.md")
        self.assertTrue(agents.startswith(install.START))
        block = agents[:agents.index(install.END) + len(install.END)]
        self.assertEqual(block + "\n\n" + original, agents)

    def test_startup_install_provides_installed_renderer_and_passthrough_launcher(self):
        native = self.root / "native-codex"
        native.write_text("#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        native.chmod(0o755)
        self.replan("--features", "profile_gate,startup_summary,parking",
                    "--startup-integration", "project", "--native-codex", str(native))
        launch = self.plan["startup_launcher"]
        self.assertFalse(launch["changes_global_entrypoint"])
        self.assertFalse((self.root / launch["path"]).exists())
        self.approve()
        staged = install.apply(self.plan_path, self.approval_path)
        self.assertEqual(launch, staged["startup_launcher"])
        installed = self.root / self.plan["package_destination"]
        result = subprocess.run([sys.executable, str(installed / "scripts/render_startup_guide.py"),
                                 "--workspace", str(self.root), "--color", "never"],
                                check=True, capture_output=True, text=True)
        self.assertIn("session_management", result.stdout)
        before = native.read_bytes()
        result = subprocess.run([*launch["command"], "--version"], check=True, capture_output=True, text=True)
        self.assertEqual(["--version"], json.loads(result.stdout))
        self.assertEqual(before, native.read_bytes())

    def test_custom_guide_is_preserved_during_install_and_restore(self):
        guide = self.root / "custom-guide.json"
        guide.write_text('{"schema":"agent-plugins.startup-guide.v1","title":"Consumer guide","profiles":{}}\n')
        original = guide.read_bytes()
        self.replan("--features", "startup_summary", "--startup-guide", guide.name)
        self.approve()
        staged = install.apply(self.plan_path, self.approval_path)
        self.assertEqual(original, guide.read_bytes())
        guide.write_text(guide.read_text() + "\n")
        later = guide.read_bytes()
        install.restore(Path(staged["receipt"]))
        self.assertEqual(later, guide.read_bytes())
        self.assertFalse((self.root / self.plan["startup_launcher"]["path"]).exists())

    def test_startup_guide_rejects_conflicting_paths_and_unknown_launcher(self):
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            self.replan("--features", "startup_summary", "--startup-guide", ".session-protocols/profiles.json")
        self.assertIn("overlaps", raised.exception.stderr)
        launcher = self.root / ".codex/session-protocols/launch.py"
        launcher.parent.mkdir(parents=True)
        launcher.write_text("Existing consumer launcher\n")
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            self.replan("--features", "startup_summary")
        self.assertIn("explicit integration", raised.exception.stderr)
        self.assertEqual("Existing consumer launcher\n", launcher.read_text())

    def test_upgrade_preserves_curated_guide_and_guards_edited_launcher(self):
        self.replan("--features", "startup_summary")
        self.approve()
        staged = install.apply(self.plan_path, self.approval_path)
        guide = self.root / self.plan["startup_launcher"]["guide_path"]
        guide.write_text(guide.read_text().replace("Profiles", "Consumer's curated guide"))
        before = guide.read_bytes()
        launcher = self.root / self.plan["startup_launcher"]["path"]
        with tempfile.TemporaryDirectory(prefix="startup-source-upgrade-") as temporary:
            source = Path(temporary) / "package"
            shutil.copytree(PACKAGE, source, ignore=shutil.ignore_patterns("__pycache__"))
            for relative in ("plugin.json", ".codex-plugin/plugin.json"):
                p = source / relative
                manifest = json.loads(p.read_text()); manifest["version"] = "9.9.9"
                p.write_text(json.dumps(manifest))
            command = [sys.executable, str(source / "scripts/install.py"), "plan", "--workspace", str(self.root),
                       "--features", "startup_summary", "--upgrade-from", staged["receipt"]]
            upgraded = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
            self.assertIsNone(upgraded["initial_profile"])
            self.assertNotIn(guide.relative_to(self.root).as_posix(), [x["path"] for x in upgraded["changes"]])
            self.assertIn("9.9.9", next(x["after_text"] for x in upgraded["changes"] if x["path"] == launcher.relative_to(self.root).as_posix()))
            self.assertEqual(before, guide.read_bytes())
            launcher.write_text(launcher.read_text() + "\n# Consumer edit\n")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("preserve later edits", result.stderr)
            self.assertEqual(before, guide.read_bytes())


if __name__ == "__main__":
    unittest.main()
