"""Section and retention regressions in disposable Profiles; admission is a test double."""

import json
from pathlib import Path
import sys
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import branch_reconciliation as reconciler
import session_protocols as core


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = {"registry": "record/profiles.json", "bindings": "record/bindings.json",
                       "state_root": "record/state", "profiles_root": "record/owners",
                       "derived_policy": "operator/policy.json", "excluded_paths": ["external_references"]}
        self.parent = self.root / "record/owners/Parent"
        self.child = self.root / "record/owners/Child"
        self.target = self.parent / "research/method.org"
        self.work = self.child / "work"
        self.base = "Method one.\n"
        self.document = "* Method\n" + self.base + "* Separate\nIndependent text.\n"
        core.bind(self.root, self.config, "parent-t", "Parent", "create test parent", True)
        core.bind(self.root, self.config, "review-t", "Parent", "review in test parent")
        core.atomic(self.target, self.document)
        self.policy = {"schema": "wb.derived-policy.v1", "workspace_id": "test-space",
                       "principals": {"worker": ["child-t"], "writer": ["parent-t"],
                                      "researcher": ["review-t"]},
                       "destinations": [{"principal": p, "source": "Parent", "child": "Child", "kind": "branch"}
                                        for p in ("writer", "worker", "researcher")],
                       "sources": {"method": {"owner": "Parent", "path": str(self.target.relative_to(self.root)),
                                              "section": "Method", "coordination": "session-protocols-lock"}},
                       "grants": [{"principal": "writer", "source": "Parent", "child": "Child",
                                   "selector": "method", "action": "live"}],
                       "reconciliation": {"parents": {"Parent": {"writers": ["writer"], "reviewers": ["researcher"],
                                                                "targets": ["method"]}}}}
        self.write_policy()
        component = core.component
        admission = SimpleNamespace(verify_admission=lambda *args: args[-2:] == ("Child", "child-t"))
        patch = mock.patch.object(core, "component", side_effect=lambda name:
                                  admission if name == "branch_runtime" else component(name))
        patch.start()
        self.addCleanup(patch.stop)
        inputs = (self.root, self.config, "parent-t", "writer", "Parent", "Child", "branch", ["method"])
        preview = core.derived_preview(*inputs)
        core.derived_create(*inputs, "create-branch", preview["fingerprint"])
        core.bind(self.root, self.config, "child-t", "Child", "use disposable child")

    def write_policy(self):
        core.write_json(self.root / self.config["derived_policy"], self.policy)

    def act(self, action, thread=None, principal=None, **request):
        principals = {"child-t": "worker", "parent-t": "writer", "review-t": "researcher"}
        if thread is None:
            thread = {"finalize": "child-t", "propose": "child-t", "review": "review-t"}.get(action, "parent-t")
        return reconciler.execute(self.root, self.config, "branch-" + action, thread, "Child",
                                  dict(request, principal=principal or principals[thread]))

    def finding(self, name="diagnostic", body="Test the raw anchor.\n", classification="addition"):
        file = self.work / (name + ".org")
        file.write_text(body)
        return {"id": name, "local_file": file.name, "local_sha256": reconciler.digest(file.read_bytes()),
                "target": "method", "base": self.base, "classification": classification,
                "assumptions": "Fixed synthetic inputs", "applicability": "This fixture only",
                "evidence_sha256": reconciler.digest(b"independent synthetic evidence"), "author": "Researcher"}

    def offer(self, *items):
        cut = self.act("finalize", items=list(items))["cut"]
        return self.act("propose", cut=cut, items=[item["id"] for item in items])["proposal"]

    def decide(self, proposal, name="diagnostic", decision="approve", **options):
        view = self.act("review", proposal=proposal, item=name)
        return self.act("review", proposal=proposal, item=name, fingerprint=view["fingerprint"],
                        decision=decision, reason="Exact synthetic decision", **options)["review"]

    def integrate(self, reviews, operation="apply"):
        return self.act("integrate", operation=operation, reviews=reviews)

    def test_normal_parent_cli_preserves_child_binding_and_uses_stdin(self):
        proposal = self.offer(self.finding())
        core.write_json(self.root / core.CONFIG, dict(self.config, schema="agent-plugins.session-protocols.config.v1"))
        command = [sys.executable, "-B", str(SCRIPTS / "session_protocols.py"), "--workspace", str(self.root)]
        def invoke(action, thread, request):
            result = subprocess.run(command + [action, "--thread", thread, "--branch", "Child"],
                                    text=True, input=json.dumps(request), capture_output=True, timeout=5)
            self.assertEqual(0, result.returncode, result.stderr)
            return json.loads(result.stdout)
        request = {"principal": "researcher", "proposal": proposal, "item": "diagnostic"}
        view = invoke("branch-review", "review-t", request)
        approved = invoke("branch-review", "review-t", dict(request, decision="approve",
                          fingerprint=view["fingerprint"], reason="Test researcher's exact approval"))
        response = invoke("branch-integrate", "parent-t", {"principal": "writer", "operation": "cli",
                                                           "reviews": [approved["review"]]})
        self.assertEqual("INTEGRATED", response["state"])
        self.assertEqual("Child", core.bound(self.root, self.config, "child-t")["profile"])
        self.assertEqual(1, self.target.read_text().count("Test the raw anchor."))

    def test_scoped_freeze_selective_decision_and_continuation(self):
        method = self.finding()
        provisional = self.finding("cause", "Assume a physical cause.\n", "contradiction")
        redundant = self.finding("copy", self.base, "redundant")
        local = self.finding("private", "Unsubmitted.\n")
        cut = self.act("finalize", items=[method, provisional, redundant, local])["cut"]
        self.assertEqual(self.document, self.target.read_text())
        self.act("disposition", choice="retain", reason="Continue")
        self.finding(body="Unreviewed later revision.\n")
        proposal = self.act("propose", cut=cut, items=["diagnostic", "cause", "copy"])["proposal"]
        with self.assertRaisesRegex(ValueError, "explicitly proposed"):
            self.act("review", proposal=proposal, item="private")
        with self.assertRaisesRegex(ValueError, "resolved revision"):
            self.decide(proposal, "cause")
        approved = self.decide(proposal)
        declined = self.decide(proposal, "cause", "decline")
        self.decide(proposal, "copy", "defer")
        self.target.write_text(self.document.replace("Independent text.", "Separate current change."))
        out = self.integrate([approved, declined])
        self.assertEqual(["ACCEPTED", "DECLINED"], [item["state"] for item in out["items"]])
        after = self.target.read_text()
        self.assertIn("Test the raw anchor.", after)
        self.assertIn("Separate current change.", after)
        for hidden in ["Unreviewed later revision", "physical cause", "Unsubmitted"]:
            self.assertNotIn(hidden, after)
        self.assertEqual({"diagnostic": "ACCEPTED", "cause": "DECLINED", "copy": "DEFERRED"},
                         self.act("propose", proposal=proposal)["items"])
        self.assertEqual("ACTIVE", self.act("disposition", choice="integrate-retain", reason="Continue")["state"])
        self.offer(self.finding("next", "Another finding.\n"))
        self.assertEqual(after, self.target.read_text())

    def test_changed_relevant_section_and_superseded_decision(self):
        offer = self.offer(self.finding())
        old = self.decide(offer)
        self.target.write_text(self.document.replace(self.base, "New convention.\n"))
        self.assertEqual("STALE", self.integrate([old])["items"][0]["state"])
        with self.assertRaisesRegex(ValueError, "Recheck"):
            self.decide(offer)
        approved = self.decide(offer, acknowledge_changed_base=True)
        self.decide(offer, decision="decline")
        self.assertEqual("SUPERSEDED", self.integrate([approved], "second")["items"][0]["state"])
        self.assertNotIn("raw anchor", self.target.read_text())

    def test_changed_policy_relevant_section_and_duplicate_submission(self):
        proposal = self.offer(self.finding())
        review = self.decide(proposal)
        with self.assertRaisesRegex(ValueError, "currently bound"):
            self.act("integrate", thread="child-t", operation="cross", reviews=[review])
        with self.assertRaisesRegex(ValueError, "designated"):
            self.act("review", thread="parent-t", proposal=proposal, item="diagnostic")
        self.policy["reconciliation"]["parents"]["Parent"]["reviewers"] = []
        self.write_policy()
        self.assertEqual("APPROVAL_WITHDRAWN", self.integrate([review])["items"][0]["state"])
        self.policy["reconciliation"]["parents"]["Parent"]["reviewers"] = ["researcher"]
        self.write_policy()
        first = self.integrate([review], "valid")
        self.assertEqual("ACCEPTED", first["items"][0]["state"])
        self.target.write_text(self.target.read_text().replace("Test the raw anchor.", "A later legitimate edit."))
        after = self.target.read_bytes()
        repeat = self.offer(self.finding("other-id"))
        duplicate_review = self.decide(repeat, "other-id", acknowledge_changed_base=True)
        repeated = self.integrate([duplicate_review], "another-op")
        self.assertEqual(first["items"][0]["receipt"], repeated["items"][0]["receipt"])
        self.assertEqual(first, self.integrate([review], "valid"))
        self.assertEqual(after, self.target.read_bytes())
        with self.assertRaisesRegex(ValueError, "different request"):
            self.integrate([duplicate_review], "valid")

    def test_branch_cannot_supply_a_path_or_control_record(self):
        item = self.finding()
        item["local_file"] = "../../Parent/INDEX.org"
        with self.assertRaises(ValueError):
            self.offer(item)
        (self.work / "escape.org").symlink_to(self.target)
        item["local_file"] = "escape.org"
        with self.assertRaises((ValueError, OSError)):
            self.offer(item)
        item = self.finding()
        offer = self.offer(item)
        for path in ["record/owners/Parent/INDEX.org", "record/owners/Child/INDEX.org", "record/bindings.json"]:
            self.policy["sources"]["method"]["path"] = path
            self.write_policy()
            with self.assertRaises(ValueError):
                self.act("review", proposal=offer, item="diagnostic")
        self.assertEqual(self.document, self.target.read_text())
        (self.work / item["local_file"]).write_text("different bytes\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.offer(item)
        self.policy["destinations"] = self.policy["destinations"][:1]
        self.write_policy()
        with self.assertRaisesRegex(ValueError, "permission was withdrawn"):
            self.offer(self.finding())

    def test_durable_item_intent_and_lost_acknowledgement(self):
        proposal = self.offer(self.finding())
        review = self.decide(proposal)
        durable = reconciler.durable

        def before_target(path, data):
            if path == self.target:
                raise OSError("test interrupted before parent commit")
            durable(path, data)

        with mock.patch.object(reconciler, "durable", side_effect=before_target), self.assertRaises(OSError):
            self.integrate([review])
        self.assertEqual(self.document, self.target.read_text())

        def before_ack(path, data):
            if path.parent.name == "accepted":
                raise OSError("test interrupted after parent replacement")
            durable(path, data)

        with mock.patch.object(reconciler, "durable", side_effect=before_ack), self.assertRaises(OSError):
            self.integrate([review])
        self.assertEqual(1, self.target.read_text().count("Test the raw anchor."))
        after = self.target.read_bytes()
        self.assertEqual("ACCEPTED", self.integrate([review])["items"][0]["state"])
        self.assertEqual(after, self.target.read_bytes())

    def test_lost_ack_reports_committed_effect_after_later_withdrawal(self):
        proposal = self.offer(self.finding())
        review = self.decide(proposal)
        save = reconciler.save

        def before_ack(path, value):
            if path.parent.name == "accepted":
                raise OSError("lost ACK")
            save(path, value)

        with mock.patch.object(reconciler, "save", side_effect=before_ack), self.assertRaises(OSError):
            self.integrate([review])
        committed = self.target.read_bytes()
        self.policy["reconciliation"]["parents"]["Parent"]["reviewers"] = []
        self.write_policy()
        self.assertEqual("ACCEPTED", self.integrate([review])["items"][0]["state"])
        self.assertEqual(committed, self.target.read_bytes())

    def test_lost_ack_with_divergent_receiving_edit_requires_review(self):
        p = self.offer(self.finding())
        review = self.decide(p)
        save = reconciler.save

        def before_ack(path, value):
            if path.parent.name == "accepted":
                raise OSError("lost ACK")
            save(path, value)

        with mock.patch.object(reconciler, "save", side_effect=before_ack), self.assertRaises(OSError):
            self.integrate([review])
        self.target.write_text(self.target.read_text().replace("Test the raw anchor.", "Later revised content."))
        after = self.target.read_bytes()
        self.assertEqual("STALE", self.integrate([review])["items"][0]["state"])
        self.assertEqual(after, self.target.read_bytes())

    def test_multi_item_partial_interruption_preserves_first_effect(self):
        self.policy["sources"]["separate"] = dict(self.policy["sources"]["method"], section="Separate")
        self.policy["reconciliation"]["parents"]["Parent"]["targets"].append("separate")
        self.write_policy()
        first, second = self.finding(), self.finding("second", "Another item.\n")
        second.update(target="separate", base="Independent text.\n")
        offer = self.offer(first, second)
        reviews = [self.decide(offer), self.decide(offer, "second")]
        apply = reconciler.Reconciliation.apply_one

        def interrupted(instance, review, operation):
            if review == reviews[1]:
                raise OSError("interrupted between items")
            return apply(instance, review, operation)

        with mock.patch.object(reconciler.Reconciliation, "apply_one", interrupted), self.assertRaises(OSError):
            self.integrate(reviews)
        self.assertIn("Test the raw anchor.", self.target.read_text())
        self.assertNotIn("Another item.", self.target.read_text())
        self.assertEqual(["ACCEPTED", "ACCEPTED"], [r["state"] for r in self.integrate(reviews)["items"]])
        self.assertEqual(1, self.target.read_text().count("Test the raw anchor."))

    def test_explicit_removal_validates_scope_backup_provenance_and_retry(self):
        finding = self.finding()
        self.integrate([self.decide(self.offer(finding))])
        nested = self.work / "data"
        nested.mkdir()
        (nested / "sample.bin").write_bytes(b"synthetic\x00evidence")
        self.assertEqual("ARCHIVED", self.act("disposition", choice="integrate-archive", reason="Archive cut")["state"])
        with self.assertRaises(ValueError):
            self.offer(finding)
        preview = self.act("disposition", choice="preview-remove", reason="Inspect disposable work")
        request = {"choice": "integrate-remove", "operation": "remove-1", "reason": "Remove verified fixture"}
        with self.assertRaisesRegex(ValueError, "Separate operator"):
            self.act("disposition", **request)
        clearance = {"branch": "Child", "principal": "writer", "operation": request["operation"],
                     "work_root": self.work.relative_to(self.root).as_posix(), "jobs_closed": True,
                     "writers_revoked": True, "outstanding_references": ["consumer"],
                     "retention_review": "test-retention", "replay_review": "test-replay",
                     "inventory_sha256": preview["inventory_sha256"]}
        self.policy["reconciliation"]["removals"] = [clearance]
        self.write_policy()
        with self.assertRaisesRegex(ValueError, "Outstanding"):
            self.act("disposition", **request)
        clearance["outstanding_references"] = []
        self.write_policy()
        accepted = self.target.read_text()
        self.target.write_text(self.document)
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.act("disposition", **request)
        self.target.write_text(accepted)
        original_unlink = reconciler.os.unlink
        count = []

        def loss(path, *args, **kwargs):
            if "dir_fd" in kwargs:
                count.append(path)
                if len(count) == 2:
                    raise OSError("simulated partial deletion")
            return original_unlink(path, *args, **kwargs)

        with mock.patch.object(reconciler.os, "unlink", loss), self.assertRaises(OSError):
            self.act("disposition", **request)
        self.assertEqual("ARCHIVED", json.loads((self.child / "disposition.json").read_text())["status"])
        result = self.act("disposition", **request)
        self.assertEqual("REMOVED", result["state"])
        self.assertEqual(result, self.act("disposition", **request))
        self.assertEqual([], list(self.work.iterdir()))
        self.assertTrue((self.child / "relation.json").exists())
        self.assertEqual(accepted, self.target.read_text())
        backup, = (self.child / "reconciliation/backups").glob("*.zip")
        with zipfile.ZipFile(backup) as archive:
            self.assertEqual(b"synthetic\x00evidence", archive.read("data/sample.bin"))


if __name__ == "__main__":
    unittest.main()
