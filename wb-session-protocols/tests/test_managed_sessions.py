"""Disposable owner, transaction, projection and compatibility checks."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import session_protocols as core
import render_parking_notice as notice


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Managed(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cfg = {
            "schema": "agent-plugins.session-protocols.config.v1",
            "registry": "profiles.json",
            "bindings": "bindings.json",
            "profiles_root": "profiles",
            "state_root": "state",
            "runtime_work_root": "work",
            "managed_policy": "policy.json",
            "enabled_features": ["profile_gate", "startup_summary", "parking", "end_receipt"],
            "excluded_paths": ["excluded"],
        }
        (self.root / "work").mkdir()
        core.write_json(self.root / core.CONFIG, self.cfg)
        self.legacy = core.bind(self.root, self.cfg, "main", "study", "explicit study", True)
        core.bind(self.root, self.cfg, "previous", "study", "select study")
        core.bind(self.root, self.cfg, "other", "other", "new other", True)
        (self.root / "body.org").write_text("Synthetic scientific observation")
        saved = core.save(self.root, self.cfg, "main", "body.org", "Initial")
        self.past = self.root / saved["receipt"]
        self.legacy_binding = self.root / "bindings.json"
        self.pre = self.legacy_binding.read_bytes()
        self.baseline = hash_file(self.root / saved["handoff_path"])
        self.proof = self.doc("proof.json", {"fixture": "controlled synthetic broker; no provider"})
        self.qual = self.doc(
            "qual.json",
            {
                "schema": "wb.managed-route-qualification.v1",
                "workspace_root": str(self.root),
                "profile_id": "stable-study",
                "mode": "private-broker",
                "endpoints": ["native-test"],
                "all_writers_accounted": True,
                "legacy_direct_writers": [],
                "unsettled_prior_work": [],
                "worker_uids": [65534],
                "checks": [self.proof],
            },
        )
        self.spec = {
            "profile_id": "stable-study",
            "operators": ["human"],
            "qualification": self.qual,
            "grants": {
                principal: {
                    "actions": ["status", "connect", "submit", "write", "retire", "lookup"],
                    "endpoints": ["native-test"],
                }
                for principal in ("human", "visitor")
            },
        }
        self.pol = {
            "schema": "wb.managed-policy.v1",
            "workspace_root": str(self.root),
            "workspace_id": "ws-1",
            "profiles": {"study": self.spec},
        }
        self.policy()
        self.enroll = {
            "operation": "enroll1",
            "thread": "main",
            "session": "main-session",
            "endpoint": "native-test",
            "confirmation": "Designate main",
            "expected_binding_sha256": core.binding_digest(core.bound(self.root, self.cfg, "main")),
            "expected_handoff_sha256": self.baseline,
        }
        self.act("enroll", self.enroll)
        self.calls = []

    def test_enrollment_cannot_overtake_a_legacy_native_bootstrap(self):
        import fcntl
        path = self.legacy_binding.with_suffix('.json.legacy-bootstrap.lock')
        with path.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            before = self.legacy_binding.read_bytes()
            with self.assertRaisesRegex(ValueError, 'bootstrap is still in flight'):
                self.act('enroll', self.enroll)
            self.assertEqual(self.legacy_binding.read_bytes(), before)
        self.assertEqual(self.act('enroll', self.enroll)['state'], 'OPEN')

    def policy(self):
        core.write_json(self.root / "policy.json", self.pol)

    def doc(self, rel, value):
        core.write_json(self.root / rel, value)
        return {"path": rel, "sha256": hash_file(self.root / rel)}

    def file(self, rel):
        return {"path": rel, "sha256": hash_file(self.root / rel)}

    def act(self, action, request, who="human"):
        return core.managed_action(self.root, self.cfg, "study", who, action, request)

    def status(self, who="human"):
        return core.managed_status(self.root, self.cfg, "study", who)

    def dest(self, thread):
        return {"activation": 1, "endpoint": "native-test", "thread": thread, "session": thread + "-session"}

    def effect(self, key, result, who="human"):
        def invoke():
            self.calls.append(key)
            return result

        return core.managed_effect(self.root, self.cfg, "study", who, key, invoke)

    def sub(self, thread="sub1", who="human"):
        key = "create-" + thread
        req = {"operation": key, "task": "Inspect " + thread, "endpoint": "native-test", "activation": 1}
        row = self.act("reserve", req, who)
        native = {"thread": thread, "session": thread + "-session"}
        self.effect(key, native, who)
        self.act("register", {"operation": key, **native}, who)
        return row

    def park(self):
        self.act(
            "park-begin",
            {
                "operation": "park1",
                "thread": "main",
                "activation": 1,
                "confirmation": "Park main",
                "ui_closure_requested": True,
            },
        )
        return self.act("inventory", {"operation": "park1"})

    def consent(self, inv, targets, approve=True):
        return self.act(
            "consent",
            {
                "operation": "park1",
                "revision": inv["revision"],
                "children": targets,
                "approved": approve,
                "confirmation": "I accept these targets" if approve else "Declined",
            },
        )

    def retirement(self, thread, row, begin=True):
        key = "retire-" + thread
        if begin:
            self.act(
                "retire-begin",
                dict(
                    operation=key,
                    shutdown="park1",
                    confirmation="Park this investigation",
                    **self.dest(thread)
                ),
            )
        completion = self.doc(
            row["work_dir"] + "/result.json", {"finding": "Synthetic local conclusion", "review": "pending"}
        )
        report = self.doc(
            key + ".json",
            {
                "schema": "wb.managed-retirement.v1",
                "profile_id": "stable-study",
                "activation": 1,
                "operation": key,
                "thread": thread,
                "session": thread + "-session",
                "endpoint": "native-test",
                "outstanding_jobs": [],
                "outstanding_assignments": [],
                "dirty_documents": [],
                "worker_disposition": "never-started",
                "writers_revoked": True,
                "completion": completion,
                "readbacks": [self.proof],
            },
        )
        return self.act("retire-finish", {"operation": key, "evidence": report})

    def final_request(self):
        checks = self.doc(
            "checks.json",
            {
                "schema": "wb.managed-parking-checks.v1",
                "profile_id": "stable-study",
                "activation": 1,
                "shutdown": "park1",
                "blocking_issues": [],
                "verification": {
                    "owner_links_checked": True,
                    "task_jobs_accounted_for": True,
                    "startup_guide_available": True,
                },
                "readbacks": [self.proof],
            },
        )
        return {
            "operation": "park1",
            "body": self.file("body.org"),
            "title": "Final handoff",
            "checks": checks,
        }

    def test_enrollment_archive_legacy_and_worker_boundary(self):
        status = self.status()
        self.assertTrue(status["valid_main"])
        self.assertEqual(["main"], [r["thread"] for r in status["activities"]])
        baseline = self.act("enroll", self.enroll)["result"]["baseline"]
        manifest = json.loads((self.root / baseline["path"]).read_text())
        backup = (self.root / baseline["path"]).parent / manifest["files"]["bindings.json"]
        self.assertEqual(self.pre, backup.read_bytes())
        for legacy in (
            lambda: core.save(self.root, self.cfg, "previous", "body.org", "overwrite"),
            lambda: core.bind(self.root, self.cfg, "new", "study", "choose"),
            lambda: core.prepare_switch(self.root, self.cfg, "main", "other", "switch", "study"),
            lambda: core.prepare_switch(self.root, self.cfg, "other", "study", "switch", "other"),
            lambda: core.selected_recovery(self.root, self.cfg, "study", "recover"),
        ):
            with self.assertRaisesRegex(ValueError, "managed"):
                legacy()
        self.assertEqual(
            "block",
            core.hook(
                {"cwd": str(self.root), "session_id": "previous", "hook_event_name": "UserPromptSubmit"}
            )["decision"],
        )
        self.assertEqual(
            "SAVED", core.save(self.root, self.cfg, "other", "body.org", "Other unaffected")["state"]
        )
        self.assertFalse(core.managed_status(self.root, self.cfg, "other", "human")["managed"])
        self.spec["qualification"] = self.doc(
            "invalid.json",
            dict(json.loads((self.root / "qual.json").read_text()), legacy_direct_writers=["old-helper"]),
        )
        self.policy()
        with self.assertRaisesRegex(ValueError, "unqualified"):
            self.sub()
        if (
            subprocess.run(
                ["sh", "-c", "command -v sudo >/dev/null && sudo -n -u nobody true"], capture_output=True
            ).returncode
            == 0
        ):
            run = subprocess.run(
                [
                    "sudo",
                    "-n",
                    "-u",
                    "nobody",
                    sys.executable,
                    "-c",
                    'import sys; open(sys.argv[1],"ab").write(b"stale")',
                    str(self.past),
                ],
                capture_output=True,
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(b"PermissionError", run.stderr)
            self.assertEqual(self.baseline, hash_file(self.past.with_name("HANDOFF.org")))

    def test_two_subs_and_scoped_writes_and_retirement(self):
        one, two = self.sub(), self.sub("sub2", "visitor")
        self.assertEqual(0, len(self.status("visitor")["activities"]) - 1)
        self.assertEqual(["sub2"], [b["thread"] for b in self.status("visitor")["activities"]])
        for name, row, who in [("sub1", one, "human"), ("sub2", two, "visitor")]:
            req = dict(
                self.dest(name),
                operation="write-" + name,
                path=row["work_dir"] + "/draft.txt",
                text=name,
                expected_sha256=None,
            )
            self.act("write", req, who)
            self.assertEqual(name, (self.root / req["path"]).read_text())
        with self.assertRaisesRegex(ValueError, "assignment"):
            self.act(
                "write",
                dict(
                    self.dest("sub1"),
                    operation="cross",
                    path=two["work_dir"] + "/draft.txt",
                    text="wrong",
                    expected_sha256=None,
                ),
            )
        self.park()
        retire = dict(self.dest("sub1"), operation="retire-sub1", shutdown="park1", confirmation="park")
        with self.assertRaisesRegex(ValueError, "consent"):
            self.act("retire-begin", retire)
        inv = self.act("inventory", {"operation": "park1"})
        self.consent(inv, ["create-sub1"])
        self.act("retire-begin", retire)
        self.retirement("sub1", one, False)
        with self.assertRaisesRegex(ValueError, "consent"):
            self.act(
                "retire-begin",
                dict(self.dest("sub2"), operation="retire-sub2", shutdown="park1", confirmation="park"),
            )
        with self.assertRaisesRegex(ValueError, "Outstanding"):
            self.act("finalize", self.final_request())
        self.act("cancel", {"operation": "park1", "confirmation": "resume surviving work"})
        with self.assertRaises(ValueError):
            self.act("attach", self.dest("sub1"))
        self.assertEqual("ACTIVE", self.act("attach", self.dest("sub2"), "visitor")["state"])
        self.assertEqual("sub1", (self.root / one["work_dir"] / "draft.txt").read_text())

    def test_crash_recover_actual_final_packet_and_fresh_main(self):
        one = self.sub()
        inv = self.park()
        self.consent(inv, ["create-sub1"])
        self.retirement("sub1", one)
        request = self.final_request()
        real = core.atomic

        for interrupted in ("HANDOFF.org", "PARKING.json", "INDEX.org", "SESSION_RECORDS.json"):

            def crash(path, text):
                real(path, text)
                if path.name == interrupted:
                    raise OSError("injected loss after " + interrupted)

            with mock.patch.object(core, "atomic", side_effect=crash):
                with self.assertRaisesRegex(OSError, interrupted):
                    self.act("finalize", request)
            self.assertEqual("FINALIZING", self.status()["phase"])
        result = self.act("finalize", request)
        self.assertEqual("PARKED", result["state"])
        self.assertEqual(result, self.act("finalize", request))
        receipt = self.root / result["receipt"]
        self.assertEqual("study", notice.checked_receipt(self.root, receipt)[0])
        self.assertEqual(
            2, len(json.loads((self.root / "profiles/study/SESSION_RECORDS.json").read_text())["records"])
        )
        self.act(
            "recover-main",
            {
                "operation": "recover1",
                "activation": 1,
                "thread": "fresh",
                "session": "fresh-session",
                "endpoint": "native-test",
                "confirmation": "Start fresh Main",
                "expected_handoff_sha256": hash_file(self.root / result["handoff_path"]),
            },
        )
        self.assertEqual(2, self.status()["activation"])
        with self.assertRaisesRegex(ValueError, "current checked"):
            notice.checked_receipt(self.root, receipt)
        with self.assertRaises(ValueError):
            self.act("attach", self.dest("sub1"))
        self.assertTrue(core.managed_protected(self.root, self.cfg, thread="sub1"))

    def test_queued_send_race_and_uncertain_create(self):
        self.sub()
        req = dict(self.dest("sub1"), operation="send", payload_sha256="0" * 64)
        self.act("submit", req)
        gate = threading.Event()
        release = threading.Event()

        def effect():
            gate.set()
            assert release.wait(5)
            self.calls.append("send")
            return {"turn": "turn1"}

        with ThreadPoolExecutor(2) as pool:
            sent = pool.submit(core.managed_effect, self.root, self.cfg, "study", "human", "send", effect)
            self.assertTrue(gate.wait(5))
            parked = pool.submit(self.park)
            release.set()
            self.assertEqual("ACCEPTED", sent.result()["state"])
            inv = parked.result()
        self.assertIn("send", [o["operation"] for o in inv["inventory"]["outstanding"]])
        self.effect("send", {"turn": "late"})
        self.assertEqual(self.calls.count("send"), 1)
        with self.assertRaises(ValueError):
            self.act("submit", dict(req, operation="later"))
        self.consent(inv, ["create-sub1"], False)
        self.act("submit", dict(req, operation="later"))
        turn = self.act("lookup", {"operation": "send"})["result"]
        evidence = self.doc(
            "settle.json",
            {
                "schema": "wb.managed-effect-settlement.v1",
                "profile_id": "stable-study",
                "activation": 1,
                "operation": "send",
                "endpoint": "native-test",
                "disposition": "completed",
                "result": turn,
                "readbacks": [self.proof],
            },
        )
        self.assertEqual("SETTLED", self.act("settle", {"operation": "send", "evidence": evidence})["state"])
        self.act(
            "reserve",
            {"operation": "unknown", "endpoint": "native-test", "activation": 1, "task": "disconnect case"},
        )

        def lost():
            self.calls.append("unknown")
            raise OSError("lost native acknowledgement")

        with self.assertRaises(OSError):
            core.managed_effect(self.root, self.cfg, "study", "human", "unknown", lost)
        self.assertEqual("EXECUTING", self.effect("unknown", {"thread": "new", "session": "s"})["state"])
        self.assertEqual(self.calls.count("unknown"), 1)

    def test_declined_replay_policy_loss_and_rolled_back_store(self):
        self.sub()
        inv = self.park()
        self.consent(inv, ["create-sub1"], False)
        self.assertEqual("OPEN", self.status()["phase"])
        with self.assertRaises(ValueError):
            self.consent(inv, ["create-sub1"])
        self.spec["grants"]["human"]["actions"].remove("submit")
        self.policy()
        with self.assertRaises(ValueError):
            self.act("submit", dict(self.dest("sub1"), operation="send", payload_sha256="1" * 64))
        (self.root / "policy.json").unlink()
        with self.assertRaises(ValueError):
            core.save(self.root, self.cfg, "main", "body.org", "bad")
        current = self.legacy_binding.read_bytes()
        self.legacy_binding.write_bytes(self.pre)
        with self.assertRaisesRegex(ValueError, "high-water"):
            core.save(self.root, self.cfg, "main", "body.org", "bad")
        self.legacy_binding.write_bytes(current)
        self.assertTrue(core.managed_protected(self.root, self.cfg, thread="main"))

    def test_manual_registration_and_recovery_of_original_control_turn(self):
        mod = core.component("managed_sessions")
        op = "manual1"
        work_dir = "work/managed-" + mod.digest(["stable-study", "human", op])
        req = dict(
            self.dest("previous"),
            operation=op,
            task="Manual classification",
            confirmation="Use this Thread as Sub",
        )
        evidence = dict(
            schema="wb.managed-manual-native.v1",
            workspace_id="ws-1",
            profile_id="stable-study",
            principal="human",
            work_dir=work_dir,
            history_eligible=True,
            writer_confined=True,
            dispatch_confined=True,
            unsettled_native_operations=[],
            readbacks=[self.proof],
            **{k: v for k, v in req.items() if k != "confirmation"}
        )
        ref = self.doc("manual.json", evidence)
        self.act("register-manual", dict(req, native_evidence=ref))
        self.assertEqual(0, len(self.calls))
        self.assertEqual("Sub", self.act("attach", self.dest("previous"))["role"])
        for name in ("control", "other-turn"):
            self.act("submit", dict(self.dest("main"), operation=name, payload_sha256="1" * 64))
            self.effect(name, {"turn": name})
        control = self.doc(
            "control.json",
            dict(
                schema="wb.managed-parking-control.v1",
                profile_id="stable-study",
                activation=1,
                shutdown="park1",
                operation="control",
                turn="control",
                thread="main",
                ordinary_writes_fenced=True,
                readbacks=[self.proof],
            ),
        )
        self.act(
            "park-begin",
            dict(
                operation="park1",
                thread="main",
                activation=1,
                confirmation="Park Main",
                ui_closure_requested=True,
                control_operation="control",
                control_evidence=control,
            ),
        )
        inv = self.act("inventory", {"operation": "park1"})
        self.assertEqual(["other-turn"], [r["operation"] for r in inv["inventory"]["outstanding"]])
        self.assertEqual(["manual1"], list(inv["inventory"]["children"]))
        self.consent(inv, ["manual1"], False)
        self.assertEqual("ACCEPTED", self.act("lookup", {"operation": "control"})["state"])

    def test_canonical_checkpoint_and_retained_rollback_cut(self):
        one = self.sub()
        write = dict(
            self.dest("sub1"),
            operation="write",
            path=one["work_dir"] + "/file.txt",
            text="observed draft",
            expected_sha256=None,
        )
        self.act("write", write)
        with self.assertRaisesRegex(ValueError, "separate writer"):
            self.act(
                "write", dict(write, operation="improper", path=one["work_dir"] + "/.broker/control.json")
            )
        req = dict(
            self.dest("main"), operation="checkpoint", body=self.file("body.org"), title="A Main checkpoint"
        )
        saved = self.act("checkpoint", req)
        self.assertEqual("SAVED", saved["state"])
        self.assertEqual(saved, self.act("checkpoint", req))
        # A partial archive and saved scientific outcomes remain recoverable.
        inv = self.park()
        self.consent(inv, ["create-sub1"])
        self.retirement("sub1", one)
        parked = self.act("finalize", self.final_request())
        cut = self.act("rollback-cut", dict(operation="cut", retained_files=[]))["result"]
        self.assertEqual("VERIFIED", self.act("verify-backup", dict(manifest=cut["manifest"]))["state"])
        manifest = json.loads((self.root / cut["manifest"]["path"]).read_text())
        for path in (write["path"], parked["receipt"], "bindings.json", "bindings.json.managed-head"):
            self.assertIn(path, manifest["files"])
        backup = (self.root / cut["manifest"]["path"]).parent
        (backup / manifest["files"][write["path"]]).write_text("interrupted restore")
        with self.assertRaisesRegex(ValueError, "Backup member"):
            self.act("verify-backup", dict(manifest=cut["manifest"]))

    def test_live_grant_change_and_hidden_metadata(self):
        sub = self.sub("sub1", "visitor")
        self.sub("sub2", "human")
        visible = self.status("visitor")
        self.assertEqual(["sub1"], [b["thread"] for b in visible["activities"]])
        self.assertNotIn("Inspect sub2", json.dumps(visible))
        self.spec["operators"].clear()
        self.policy()
        self.assertFalse(self.status("visitor")["valid_main"])
        with self.assertRaisesRegex(ValueError, "invalid"):
            self.act("attach", self.dest("sub1"), "visitor")

    def test_prepared_dispatch_revalidates_current_phase_and_scope(self):
        self.sub("sub1", "visitor")
        req = dict(self.dest("sub1"), operation="queued", payload_sha256="3" * 64)
        self.act("submit", req, "visitor")
        inv = self.park()
        with self.assertRaisesRegex(ValueError, "admission closed"):
            self.effect("queued", {"turn": "wrong"}, "visitor")
        self.assertNotIn("queued", self.calls)
        self.consent(inv, ["create-sub1"], False)
        self.spec["grants"]["visitor"]["history_revision"] = "narrower-audience"
        self.policy()
        with self.assertRaisesRegex(ValueError, "earlier disclosure"):
            self.effect("queued", {"turn": "wrong"}, "visitor")
        with self.assertRaisesRegex(ValueError, "earlier disclosure"):
            self.act("attach", self.dest("sub1"), "visitor")
        self.sub("fresh-history", "visitor")
        self.assertEqual("ACTIVE", self.act("attach", self.dest("fresh-history"), "visitor")["state"])

    def test_selected_records_are_scoped_bounded_metadata_in_admission_order(self):
        self.sub("sub1")
        self.sub("sub2", "visitor")
        target = self.dest("sub1")
        self.assertEqual({"records": []}, self.act("records", target))
        for i in range(24):
            self.act("submit", dict(target, operation=f"request-{i}", payload_sha256="b" * 64))
        self.effect("request-22", {"turn": "observed-turn"})
        self.act(
            "submit",
            dict(self.dest("sub2"), operation="hidden-operation", payload_sha256="a" * 64),
            "visitor",
        )
        self.act("submit", dict(self.dest("main"), operation="main-operation", payload_sha256="c" * 64))
        req = dict(target, limit=2)
        expected = {
            "records": [
                {"operation": "request-23", "kind": "submit", "state": "PREPARED"},
                {"operation": "request-22", "kind": "submit", "state": "ACCEPTED", "turn": "observed-turn"},
            ]
        }
        bindings = self.legacy_binding.read_bytes()
        owner = core.component("managed_sessions")
        with mock.patch.object(
            owner, "pinned", side_effect=AssertionError("opened artifact or native evidence")
        ), mock.patch.object(core, "write_json", side_effect=AssertionError("wrote owner state")):
            self.assertEqual(expected, core.managed_records(self.root, self.cfg, "study", "human", req))
            self.assertEqual(
                [f"request-{i}" for i in range(23, 3, -1)],
                [r["operation"] for r in self.act("records", target)["records"]],
            )
        cmd = [
            sys.executable,
            "-B",
            str(SCRIPTS / "session_protocols.py"),
            "--workspace",
            str(self.root),
            "managed-action",
            "--profile",
            "study",
            "--principal",
            "human",
            "--action",
            "records",
        ]
        result = subprocess.run(cmd, input=json.dumps(req), capture_output=True, text=True, check=True)
        self.assertEqual(expected, json.loads(result.stdout))
        self.assertEqual(bindings, self.legacy_binding.read_bytes())
        for limit in (True, 0, 33):
            with self.assertRaises(ValueError):
                self.act("records", dict(target, limit=limit))
        for wrong in (
            dict(target, activation=2),
            dict(target, session="other-session"),
            dict(target, endpoint="other-endpoint"),
            self.dest("main"),
            self.dest("sub2"),
        ):
            with self.assertRaises(ValueError):
                self.act("records", wrong)
        with self.assertRaises(ValueError):
            core.managed_records(self.root, self.cfg, "other", "human", target)
        with self.assertRaises(ValueError):
            self.act("records", target, "visitor")

    def test_retired_sub_handoff_reference_survives_successor_with_current_disclosure(self):
        child = self.sub()
        target = self.dest("sub1")
        inv = self.park()
        self.consent(inv, ["create-sub1"])
        self.retirement("sub1", child)
        expected = {"records": [{"operation": "retire-sub1", "kind": "retire-begin", "state": "RETIRED"}]}
        self.assertEqual(expected, self.act("records", target))
        receipt = self.act("finalize", self.final_request())
        self.act(
            "recover-main",
            dict(
                operation="successor",
                activation=1,
                thread="fresh",
                session="new-session",
                endpoint="native-test",
                confirmation="Use a fresh Main",
                expected_handoff_sha256=hash_file(self.root / receipt["handoff_path"]),
            ),
        )
        self.assertEqual(expected, self.act("records", target))
        with self.assertRaises(ValueError):
            self.act("records", dict(target, activation=2))
        with self.assertRaises(ValueError):
            self.act("attach", target)
        grant = self.spec["grants"]["human"]
        grant["history_revision"] = "revised"
        self.policy()
        with self.assertRaises(ValueError):
            self.act("records", target)
        with self.assertRaises(ValueError):
            self.act("lookup", {"operation": "retire-sub1"})
        grant.pop("history_revision")
        grant["actions"].remove("lookup")
        self.policy()
        with self.assertRaises(ValueError):
            self.act("records", target)
        grant["actions"].append("lookup")
        grant["endpoints"].clear()
        self.policy()
        with self.assertRaises(ValueError):
            self.act("records", target)

    def test_coordinator_receipt_withholds_other_researcher_handoff(self):
        child = self.sub("sub2", "visitor")
        inv = self.park()
        self.consent(inv, ["create-sub2"])
        self.retirement("sub2", child)
        with self.assertRaises(ValueError):
            self.act("records", self.dest("sub2"))
        self.assertEqual({"records": []}, self.act("records", self.dest("sub2"), "visitor"))
        op = "retire-sub2"
        self.assertEqual(
            {"kind": "retire-begin", "operation": op, "activation": 1, "state": "RETIRED"},
            self.act("lookup", {"operation": op}),
        )
        with self.assertRaises(ValueError):
            self.act("lookup", {"operation": op}, "visitor")

    def test_parent_intake_rechecks_release_and_requires_exact_turn_evidence(self):
        self.spec["parent_intake"] = "managed-main-v1"
        self.policy()
        with self.assertRaisesRegex(ValueError, "return grant"):
            self.sub("sub2", "visitor")
        guest = self.spec["grants"]["visitor"]
        guest["return_to_main"] = "human"
        self.policy()
        child = self.sub("sub2", "visitor")
        self.assertEqual(self.retirement("sub2", child)["state"], "AWAITING_PARENT")
        inspect = dict(self.dest("main"), retirement="retire-sub2")
        packet = self.act("inspect-return", inspect)
        self.assertIsNone(packet["recognition"])
        del guest["return_to_main"]
        self.policy()
        with self.assertRaises(ValueError):
            self.act("inspect-return", inspect)

        def send(key):
            self.act("submit", dict(self.dest("main"), operation=key, payload_sha256="b" * 64))
            batch = []
            def effect(values):
                batch.extend(values)
                return {"turn": key + "-turn"}
            core.managed_parent_effect(self.root, self.cfg, "study", "human", key, effect)
            return batch
        self.assertEqual([], send("revoked"))
        guest["return_to_main"] = "human"
        self.policy()
        self.assertEqual([packet["packet"]], [json.loads(v) for v in send("recognized")])
        self.assertEqual([], send("overlap"))
        readback = {"operation": "recognized", "turn": "recognized-turn", "state": "completed",
                    "input_evidence": {"state": "native_input_verified", "returns": ["e" * 64],
                                       "native_input_sha256": "b" * 64}}
        def settle():
            report = {"schema": "wb.managed-effect-settlement.v1", "profile_id": "stable-study",
                      "activation": 1, "operation": "recognized", "endpoint": "native-test",
                      "disposition": "completed", "result": {"turn": "recognized-turn"},
                      "readbacks": [self.doc("carrier-read.json", readback)]}
            return self.act("settle", {"operation": "recognized", "evidence": self.doc("carrier.json", report)})
        with self.assertRaisesRegex(ValueError, "matched Main Turn"):
            settle()
        self.assertEqual("AWAITING_PARENT", self.act("inspect-return", inspect)["state"])
        readback["input_evidence"]["returns"] = [packet["sha256"]]
        del guest["return_to_main"]
        self.policy()
        self.assertEqual("SETTLED", settle()["state"])
        self.assertEqual([], send("still-withdrawn"))
        guest["return_to_main"] = "human"
        self.policy()
        self.assertEqual([], send("reconcile-without-redelivery"))
        confirmed = self.act("inspect-return", inspect)
        self.assertEqual(("RETIRED", "recognized-turn"),
                         (confirmed["state"], confirmed["recognition"]["turn"]))
        self.assertEqual(confirmed, self.act("inspect-return", inspect))

    def test_interrupted_owner_commit_is_reconciled_without_reissuing_effects(self):
        original = core.atomic

        def interrupted(path, text):
            if path == self.legacy_binding:
                raise OSError("simulated binding write outage")
            original(path, text)

        req = {"operation": "r", "endpoint": "native-test", "activation": 1, "task": "new sub"}
        with mock.patch.object(core, "atomic", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.act("reserve", req)
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.status()
        with core.locked(self.root, self.cfg):
            core.component("managed_sessions").recover_store(core._api(), self.root, self.cfg)
        self.assertEqual("RESERVED", self.act("reserve", req)["state"])
        self.assertEqual([], self.calls)


if __name__ == "__main__":
    unittest.main()
