import concurrent.futures
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "coordinate.py"
SPEC = importlib.util.spec_from_file_location("coordinate", SCRIPT)
coordinate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(coordinate)
PIN = {"ref": "synthetic handoff", "sha256": "a" * 64}


class CaseTest(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.workspace = Path(fixture.name).resolve()
        (self.workspace / "case").mkdir()
        self.argv = [sys.executable, "-B", str(SCRIPT), "--workspace", str(self.workspace), "--case", "case"]

    def snapshot(self):
        return json.loads(subprocess.check_output([*self.argv, "snapshot"], text=True, timeout=5))

    def event(self, kind, task, actor, **kwargs):
        return {"kind": kind, "task": task, "actor": actor, **kwargs}

    def send(self, event, *, expect_refusal=False, revision=None):
        request = {"expected": revision or self.snapshot()["revision"], "event": event}
        result = subprocess.run([*self.argv, "record"], input=json.dumps(request),
                                capture_output=True, text=True, timeout=5)
        if expect_refusal:
            self.assertEqual(2, result.returncode, result.stdout + result.stderr)
            return json.loads(result.stderr)["reason"]
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)

    def offer(self, task="work", recipient="receiver", write_paths=None, mode="independent"):
        return self.send(self.event("offer", task, "manager", recipient=recipient,
                                    environment="receiver-env", mode=mode, handoff=PIN,
                                    scope_ref="existing scope", write_paths=write_paths or []))

    def test_case_accepts_events_after_both_former_store_limits(self):
        initial = self.offer()
        at = initial["events"][0]["at"]
        message = self.event("message", "work", "manager", topic="message", note="x" * 900)
        initial["events"].extend({"at": at, "event": message} for _ in range(2400))
        storage = self.workspace / "case" / coordinate.LOG
        storage.write_bytes(coordinate.encoded({"schema": coordinate.SCHEMA, "events": initial["events"]}))
        self.assertGreater(storage.stat().st_size, 2_000_000)
        before = self.snapshot()
        after = self.send(message, revision=before["revision"])
        self.assertEqual(2402, len(after["events"]))
        self.assertEqual(after["revision"], self.snapshot()["revision"])

    def approval(self, **kwargs):
        now = datetime.now(timezone.utc)
        return {"environment": "receiver-env", "mode": "independent", "technical": "supported",
                "policy": "permitted", "authority_ref": "existing scope", "policy_ref": "local review",
                "approval_ref": None,
                "checked_at": (now - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "valid_until": (now + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")} | kwargs

    def accept_event(self, task="work", actor="receiver", **permissions):
        return self.event("respond", task, actor, decision="accepted", note="Reviewed scope",
                          permission=self.approval(**permissions))

    def claim(self, task, actor, *names):
        return self.event("claim", task, actor, resources=[
            {"path": name, "kind": "tree", "base_sha256": "b" * 64} for name in names],
            authority_ref="existing shared-write permission")

    def test_queued_message_and_handoff_cycle(self):
        self.assertFalse((self.workspace / "case" / coordinate.LOCK).exists())
        self.assertEqual({}, self.snapshot()["tasks"])
        queued = self.offer()
        self.assertEqual("offered", queued["tasks"]["work"]["state"])
        self.send(self.event("message", "work", "manager", topic="question", note="A question for later"))
        self.assertEqual("offered", self.snapshot()["tasks"]["work"]["state"])
        self.send(self.accept_event())
        self.send(self.event("return", "work", "receiver", result=PIN, note="Bounded result"))
        resolved = self.event("resolve", "work", "manager", disposition="integrated",
                              integration=PIN, note="Compared base and result")
        self.assertEqual("integrated", self.send(resolved)["tasks"]["work"]["state"])
        self.assertEqual(PIN, self.snapshot()["tasks"]["work"]["offer"]["handoff"])

    def test_refuse_nonadmitted_modes_and_unconfirmed_authority(self):
        self.offer()
        prior = self.snapshot()
        restrictions = (
            {"policy": "prohibited"}, {"policy": "service-unsupported"}, {"policy": "unknown"},
            {"technical": "unsupported"}, {"technical": "unknown"},
            {"policy": "approval-required"}, {"environment": "other"}, {"mode": "direct-api"},
            {"valid_until": "2020-01-01T00:00:00Z"},
        )
        for restriction in restrictions:
            with self.subTest(restriction=restriction):
                self.send(self.accept_event(**restriction), expect_refusal=True)
                self.assertEqual(prior, self.snapshot())
        with self.subTest("different receiver"):
            self.send(self.accept_event(actor="different"), expect_refusal=True)
            self.assertEqual(prior, self.snapshot())

    def test_one_concurrent_accept_and_no_replay(self):
        revision = self.offer()["revision"]
        data = json.dumps({"expected": revision, "event": self.accept_event()})

        def attempt(_):
            return subprocess.run([*self.argv, "record"], input=data, capture_output=True, text=True, timeout=5)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, (1, 2)))
        self.assertEqual([0, 2], sorted(r.returncode for r in results))
        self.assertEqual(2, len(self.snapshot()["events"]))
        self.assertIn("respond once", self.send(self.accept_event(), expect_refusal=True))
        self.assertIn("Stale", self.send(self.accept_event(), revision=revision, expect_refusal=True))

    def test_overlap_blocks_whole_claim_and_transfer_is_owner_bound(self):
        self.offer("a", "first", ["study"])
        self.offer("b", "second", ["study", "study/paper.org", "another"])
        self.send(self.accept_event("a", "first"))
        self.send(self.accept_event("b", "second"))
        self.send(self.claim("a", "first", "study"))
        snapshot = self.snapshot()
        self.assertIn("Overlapping", self.send(self.claim("b", "second", "another", "study/paper.org"), expect_refusal=True))
        self.assertEqual(snapshot, self.snapshot())
        bad = self.event("release", "a", "second", paths=["study"], note="Unverified liveness")
        self.assertIn("holder", self.send(bad, expect_refusal=True))
        transfer = self.event("transfer", "a", "first", paths=["study"], to_task="b",
                              authority_ref="recorded owner decision", receipt_ref="receiving acknowledgement")
        self.assertEqual("second", self.send(transfer)["claims"]["study"]["actor"])
        self.assertEqual({}, self.send(self.event("release", "b", "second", paths=["study"],
                                                note="Verified close"))["claims"])

    def test_competing_writes_from_different_accepted_tasks(self):
        for task in ("one", "two"):
            self.offer(task, task + "-manager", ["shared"])
            self.send(self.accept_event(task, task + "-manager"))
        revision = self.snapshot()["revision"]

        def acquire(task):
            event = self.claim(task, task + "-manager", "shared")
            return subprocess.run([*self.argv, "record"], capture_output=True, text=True, timeout=5,
                                  input=json.dumps({"expected": revision, "event": event}))

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(acquire, ("one", "two")))
        self.assertEqual([0, 2], sorted(r.returncode for r in results))
        self.assertEqual(["shared"], list(self.snapshot()["claims"]))

    def test_excluded_paths_and_symlinks_refuse_before_access(self):
        (self.workspace / "alias").symlink_to(self.workspace / "case", target_is_directory=True)
        alias = subprocess.run([*self.argv[:-1], "alias", "snapshot"], capture_output=True, text=True, timeout=5)
        self.assertEqual(2, alias.returncode)
        excluded = subprocess.run([*self.argv[:-1], "External_References/example", "snapshot"],
                                  capture_output=True, text=True, timeout=5)
        self.assertIn("Excluded path", excluded.stderr)
        offer = self.event("offer", "work", "manager", recipient="receiver",
                           environment="receiver-env", mode="independent", handoff=PIN,
                           scope_ref="existing scope", write_paths=["External_References/read"])
        self.assertIn("Excluded path", self.send(offer, expect_refusal=True))
        source = self.workspace / "unrelated"
        source.write_text("inert")
        os.link(source, self.workspace / "case" / coordinate.LOG)
        linked = subprocess.run([*self.argv, "snapshot"], capture_output=True, text=True, timeout=5)
        self.assertIn("regular single-link", linked.stderr)
        self.assertEqual("inert", source.read_text())

    def test_case_and_unicode_equivalent_paths_preserve_exclusions_and_claims(self):
        excluded = subprocess.run([*self.argv, "--exclude", "CASE", "snapshot"],
                                  capture_output=True, text=True, timeout=5)
        self.assertIn("Excluded path", excluded.stderr)
        first, second = "RÉSUMÉ", "re\u0301sume\u0301"
        self.offer("a", "first", [first])
        self.offer("b", "second", [second])
        self.send(self.accept_event("a", "first"))
        self.send(self.accept_event("b", "second"))
        snapshot = self.send(self.claim("a", "first", first))
        self.assertIn("Overlapping", self.send(self.claim("b", "second", second), expect_refusal=True))
        self.assertEqual(snapshot, self.snapshot())

    def test_canonical_order_before_casefold_avoids_a_path_alias(self):
        composed_order, swapped_order = "α\u0345\u0301", "α\u0301\u0345"
        self.offer("a", "first", [composed_order])
        self.offer("b", "second", [swapped_order])
        self.send(self.accept_event("a", "first"))
        self.send(self.accept_event("b", "second"))
        self.send(self.claim("a", "first", composed_order))
        self.assertIn("Overlapping", self.send(self.claim("b", "second", swapped_order), expect_refusal=True))

    def test_failed_cli_receipt_requires_reconciliation_after_write(self):
        message = self.event("message", None, "manager", topic="message", note="Case observation")
        request = {"expected": self.snapshot()["revision"], "event": message}
        with subprocess.Popen([*self.argv, "record"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            process.stdout.close()
            process.stdout = None
            _, receipt = process.communicate(json.dumps(request), timeout=5)
        self.assertEqual(3, process.returncode, receipt)
        self.assertEqual("acceptance-unknown", json.loads(receipt)["status"])
        self.assertEqual(1, len(self.snapshot()["events"]))

    def test_closed_stdout_fd_reports_unknown_without_retrying(self):
        message = self.event("message", None, "manager", topic="message", note="Case observation")
        request = {"expected": self.snapshot()["revision"], "event": message}
        shell = ["/bin/sh", "-c", 'exec 1>&-\nexec "$@"', "test-closed-stdout"]
        process = subprocess.run([*shell, *self.argv, "record"], capture_output=True, text=True, timeout=5,
                                 input=json.dumps(request))
        self.assertEqual(3, process.returncode, process.stderr)
        self.assertEqual("acceptance-unknown", json.loads(process.stderr)["status"])
        self.assertEqual(1, len(self.snapshot()["events"]))

    def test_case_replacement_must_reconcile_durability_error(self):
        directory = os.open(self.workspace / "case", os.O_DIRECTORY)
        self.addCleanup(os.close, directory)
        real_sync = os.fsync

        def sync(fd):
            if fd == directory:
                raise OSError("synthetic directory sync failure")
            real_sync(fd)

        message = self.event("message", None, "manager", topic="message", note="Case observation")
        request = {"expected": self.snapshot()["revision"], "event": message}
        with patch.object(coordinate.os, "fsync", side_effect=sync):
            with self.assertRaisesRegex(coordinate.AcceptanceUnknown, "inspect the current revision"):
                coordinate.record(directory, request, [])
        self.assertEqual(1, len(self.snapshot()["events"]))


if __name__ == "__main__":
    unittest.main()
