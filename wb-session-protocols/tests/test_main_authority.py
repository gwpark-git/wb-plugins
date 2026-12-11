"""Owner effects and refusals in a fresh workspace."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import session_protocols as core


class MainAuthorityTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.config = {
            "schema": "agent-plugins.session-protocols.config.v1",
            "registry": "records/profiles.json", "bindings": "records/bindings.json",
            "profiles_root": "records", "state_root": "state",
            "enabled_features": ["profile_gate", "parking", "startup_summary"],
            "single_main": True,
        }
        self.setup_config()
        (self.root / "body.org").write_text("Synthetic accepted task and return criteria.\n")

    def setup_config(self):
        core.write_json(self.root / core.CONFIG, self.config)

    def cli(self, *args):
        return [sys.executable, "-B", str(SCRIPTS / "session_protocols.py"),
                "--workspace", str(self.root), *args]

    def bind(self, thread, profile, create=False):
        return core.bind(self.root, self.config, thread, profile, "Synthetic Profile selection", create)

    def park(self, thread, *, close=True):
        saved = core.save(self.root, self.config, thread, "body.org", "Synthetic handoff")
        core.write_json(self.root / "checks.json", {
            "blocking_issues": [], "evidence_paths": [saved["handoff_path"]],
            "ui_closure_requested": close,
            "verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
                             "startup_guide_available": True},
        })
        return core.park(self.root, self.config, thread, saved["receipt"], "checks.json")

    def designate(self, profile, thread, operation, expected=None, receipt=None):
        return core.component("main_authority").designate(
            core._api(), self.root, self.config, profile, thread,
            "Synthetic Main designation", operation, expected, receipt,
        )

    def seed_duplicates(self):
        self.config["single_main"] = False
        self.bind("alice-old", "alpha", create=True)
        self.bind("alice-new", "alpha")
        self.config["single_main"] = True
        self.setup_config()

    def test_concurrent_first_selection_publishes_one_main_and_no_second_binding(self):
        core.write_json(self.root / "records/profiles.json", {"profiles": {"alpha": {"entry": "records/alpha/INDEX.org"}}})
        first = subprocess.Popen(self.cli("bind", "--profile", "alpha", "--thread", "alice", "--confirmation", "One"),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        second = subprocess.Popen(self.cli("bind", "--profile", "alpha", "--thread", "bob", "--confirmation", "Two"),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        results = []
        for proc in (first, second):
            out, err = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 0, err)
            results.append(json.loads(out))
        bound = next(result for result in results if result["state"] == "BOUND")
        reuse = next(result for result in results if result["state"] == "REUSE_MAIN")
        self.assertEqual(reuse["thread"], bound["thread_id"])
        self.assertEqual(list(core.bindings(self.root, self.config)["bindings"]), [reuse["thread"]])

    def test_adoption_and_replacement_fence_writes_and_keep_original_operation(self):
        self.seed_duplicates()
        with self.assertRaisesRegex(ValueError, "explicit designation"):
            core.save(self.root, self.config, "alice-old", "body.org", "Before decision")
        operation = str(uuid4())
        original = self.designate("alpha", "alice-old", operation)
        self.assertEqual(self.bind("alice-new", "alpha")["state"], "REUSE_MAIN")
        self.assertEqual(core.startup(self.root, self.config, "alice-new")["thread"], "alice-old")
        payload = {"cwd": str(self.root), "session_id": "alice-new", "hook_event_name": "UserPromptSubmit"}
        self.assertEqual(core.hook(payload)["decision"], "block")
        with self.assertRaisesRegex(ValueError, "lacks current Main"):
            core.save(self.root, self.config, "alice-new", "body.org", "Wrong writer")
        parked = self.park("alice-old")
        replacement = self.designate("alpha", "alice-new", str(uuid4()), 1, parked["receipt"])
        self.assertEqual(replacement["activation"], 2)
        self.assertEqual(self.designate("alpha", "alice-old", operation), original)
        self.assertEqual(core.main_target(self.root, self.config, "alpha")["thread"], "alice-new")
        with self.assertRaisesRegex(ValueError, "lacks current Main"):
            core.save(self.root, self.config, "alice-old", "body.org", "Stale writer")
        with self.assertRaisesRegex(ValueError, "different data"):
            self.designate("alpha", "alice-new", operation)

    def test_existing_profile_can_migrate_independently(self):
        self.seed_duplicates()
        self.config["single_main_legacy_profiles"] = ["alpha"]
        self.assertEqual(self.bind("alice-old", "alpha")["state"], "BOUND")
        core.save(self.root, self.config, "alice-old", "body.org", "Historical workspace continuity")
        self.bind("bob", "beta", create=True)
        self.assertEqual(self.bind("other", "beta")["state"], "REUSE_MAIN")
        self.designate("alpha", "alice-new", str(uuid4()))
        with self.assertRaisesRegex(ValueError, "lacks current Main"):
            core.save(self.root, self.config, "alice-old", "body.org", "Stale writer")

    def test_switch_to_occupied_target_does_not_prepare_or_change_bindings(self):
        self.bind("alice", "alpha", create=True)
        self.bind("bob", "beta", create=True)
        before = core.bindings(self.root, self.config)
        route = core.prepare_switch(self.root, self.config, "alice", "beta", "Change to beta", "alpha")
        self.assertEqual((route["state"], route["thread"]), ("REUSE_MAIN", "bob"))
        self.assertEqual(core.bindings(self.root, self.config), before)

    def test_confirmed_fresh_successor_replaces_parked_main_and_binds_once(self):
        self.bind("alice", "alpha", create=True)
        operation = str(uuid4())
        park = self.park("alice")
        authority = core.component("main_authority")
        args = (core._api(), self.root, self.config, "alpha", "successor",
                "Explicit successor choice", operation, 1, park["receipt"], True)
        with self.assertRaisesRegex(ValueError, "current fresh"):
            authority.designate(*args)
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "successor", "CODEX_SESSION_ID": "successor"}):
            first = authority.designate(*args)
            self.assertEqual(first["activation"], 2)
            self.assertEqual(first, authority.designate(*args))
        self.assertEqual(core.bound(self.root, self.config, "successor")["activation_id"], operation)
        self.assertEqual(core.startup(self.root, self.config, "alice")["thread"], "successor")

    def test_interrupted_parking_completes_the_original_receipt(self):
        self.bind("alice", "alpha", create=True)
        saved = core.save(self.root, self.config, "alice", "body.org", "Synthetic handoff")
        core.write_json(self.root / "checks.json", {
            "blocking_issues": [], "evidence_paths": [saved["handoff_path"]],
            "ui_closure_requested": True,
            "verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
                             "startup_guide_available": True},
        })
        write = core.write_json

        def interrupted(path, value):
            if path.name == "PARKING.json":
                raise OSError("interrupted receipt write")
            return write(path, value)

        args = (self.root, self.config, "alice", saved["receipt"], "checks.json")
        with patch.object(core, "write_json", interrupted), self.assertRaises(OSError):
            core.park(*args)
        verified = core.park(*args)
        self.assertEqual(core.startup(self.root, self.config, "alice")["record_state"], "PARKED")
        self.assertEqual(core.park(*args), verified)

    def test_same_thread_switch_uses_a_new_profile_activation(self):
        self.bind("alice", "alpha", create=True)
        self.bind("seed", "beta", create=True)
        core.write_json(self.root / "records/bindings.json", {
            "schema": "agent-plugins.session-bindings.v1", "bindings": {"alice": core.bound(self.root, self.config, "alice")},
            "ordinary_main_v1": {"alpha": core.component("main_authority").designation(
                core._api(), core.bound(self.root, self.config, "alice"), "alice", 1),
                "beta": {"phase": "VACANT", "activation": 1}},
        })
        for source, target in (("alpha", "beta"), ("beta", "alpha")):
            plan = core.prepare_switch(self.root, self.config, "alice", target, "Change Profile", source)
            receipt = self.park("alice", close=False)
            result = core.switch_profile(self.root, self.config, "alice", target, plan["intent_id"], receipt["receipt"])
            self.assertEqual(result["state"], "SWITCHED")
            self.assertEqual(core.main_target(self.root, self.config, target)["activation"], 2)

    def test_rendezvous_redeem_requires_current_recipient_and_is_once_only(self):
        self.seed_duplicates()
        self.designate("alpha", "alice-old", str(uuid4()))
        self.bind("bob", "beta", create=True)
        authority = core.component("main_authority")
        def call(action, thread, operation):
            with patch.dict(os.environ, {"CODEX_THREAD_ID": thread, "CODEX_SESSION_ID": thread}):
                return authority.handoff(core._api(), self.root, self.config, action, thread, operation,
                                         "alpha" if action == "offer" else None,
                                         "body.org" if action == "offer" else None)
        first = str(uuid4())
        offer = call("offer", "bob", first)
        self.assertNotIn("body", offer)
        with self.assertRaisesRegex(ValueError, "current Main"):
            call("redeem", "alice-new", first)
        self.assertEqual(call("redeem", "alice-old", first)["body"], (self.root / "body.org").read_text())
        self.assertEqual(call("status", "bob", first)["state"], "ADMITTED")
        with self.assertRaisesRegex(ValueError, "already admitted"):
            call("redeem", "alice-old", first)
        second = str(uuid4())
        call("offer", "bob", second)
        park = self.park("alice-old")
        self.designate("alpha", "alice-new", str(uuid4()), 1, park["receipt"])
        with self.assertRaisesRegex(ValueError, "destination activation changed"):
            call("redeem", "alice-new", second)
        self.assertEqual(call("status", "bob", second)["state"], "OFFERED")

    def test_command_main_is_authority_with_or_without_ordinary_opt_in(self):
        self.seed_duplicates()
        self.config["single_main"] = False
        self.config["command_affiliations"] = {"alpha": "state/enrollment.json"}
        record = {"schema": "wb.command-affiliation-enrollment.v1",
                  "scope": "workbench-commands", "profile": "alpha", "main": "alice-old",
                  "activation": 3, "binding_sha256": core.binding_digest(core.bound(self.root, self.config, "alice-old"))}
        core.write_json(self.root / "state/enrollment.json", record)
        self.assertEqual(self.bind("alice-new", "alpha")["thread"], "alice-old")
        self.assertEqual(core.main_target(self.root, self.config, "alpha")["activation"], 3)
        with self.assertRaisesRegex(ValueError, "lacks current Main"):
            core.save(self.root, self.config, "alice-new", "body.org", "Wrong command writer")
        with self.assertRaisesRegex(ValueError, "admitted managed Sub"):
            with core.managed_legacy_guard(self.root, self.config, "alpha", "alice-old", bootstrap=True):
                self.fail("Legacy allocation bypassed the command enrollment")
