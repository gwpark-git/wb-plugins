"""Behavior of local Stage 2 placement against isolated grouped fixtures."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from ad_common import Refusal, encoded
import storage_grouped as grouped
import storage_quarantine as quarantine
import storage_stage2 as stage2
import test_storage_grouped as grouped_fixture


class Stage2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        grouped_fixture.Grouped.setUpClass()

    def setUp(self):
        self.fixture = grouped_fixture.Grouped("test_complete_information_and_scoped_subset_metadata_only")
        self.fixture._testMethodName = self._testMethodName
        self.fixture.setUp()
        self.workspace = self.fixture.w
        self.group = self.fixture.group
        self.first = self.group / "A/payload.tar.xz"
        self.sibling = self.group / "B/payload.tar.xz"
        (self.workspace / "preservation").mkdir(mode=0o700)
        self.fixture.packed()
        first_stage = self.fixture.isolate()
        self.assertEqual(first_stage["state"], "ISOLATED", first_stage)
        self.request = {"schema": stage2.REQUEST, "group": str(self.group),
                        "unit_id": "A", "preservation_root": "preservation"}
        self.sidecar = stage2.receipt_for(self.group, "A")
        self.old_group_pins = {path.name: self.sha(path) for path in [self.group / "group.json",
                                self.group / "state.json", self.group / "journal.jsonl"]}
        self.query = {"schema": stage2.REQUEST, "group": str(self.group),
                      "original_sha256": hashlib.sha256(b"\x00hidden\xff").hexdigest()}

    @staticmethod
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def cli(self, operation, request, *, execute=False, succeed=True):
        path = self.workspace / ("cli-" + operation + ".json")
        path.write_bytes(encoded(request))
        args = [sys.executable, str(Path(stage2.__file__)), operation, "--request", str(path)]
        if execute:
            args.append("--execute")
        result = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0 if succeed else 2, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def authorized(self):
        plan = self.cli("plan", self.request)
        provenance = self.workspace / "transition-source.txt"
        provenance.write_text("Synthetic explicit local A transition authority.")
        approval = self.workspace / "transition-approval.json"
        approval.write_bytes(encoded({**plan["approval"], "approval_source": {
            "path": provenance.name, "sha256": self.sha(provenance)}}))
        request = {**self.request, "expected_binding": plan["binding"], "transition_authority": {
            "path": approval.name, "sha256": self.sha(approval)}}
        return request, self.workspace / plan["binding"]["stage2_archive"]

    @contextmanager
    def no_payload(self):
        real = quarantine.file_fd

        @contextmanager
        def guarded(path, *args, **kwargs):
            if Path(path).name.endswith(".tar.xz"):
                raise AssertionError("Metadata/unauthorized path opened an archive")
            with real(path, *args, **kwargs) as opened:
                yield opened

        with patch.object(quarantine, "file_fd", side_effect=guarded):
            yield

    def test_cli_placement_multiorigin_and_legacy_sibling(self):
        request, target = self.authorized()
        inode = self.first.stat().st_ino
        sha = self.sha(self.first)
        original = grouped.run("lookup", {**self.query, "schema": grouped.REQUEST})
        refused = self.cli("relocate", request, succeed=False)
        self.assertIn("execute", refused["reason"])
        receipt = self.cli("relocate", request, execute=True)["receipt"]
        self.assertEqual(receipt["phase"], "COMMITTED")
        self.assertEqual([event["phase"] for event in receipt["events"]], list(stage2.PHASES))
        self.assertEqual(target.stat().st_ino, inode)
        self.assertEqual(target.stat().st_nlink, 1)
        self.assertEqual(self.sha(target), sha)
        self.assertFalse(self.first.exists())
        self.assertTrue(self.sibling.exists())
        self.assertEqual({name: self.sha(self.group / name) for name in self.old_group_pins}, self.old_group_pins)

        with self.no_payload():
            located = stage2.run("lookup", self.query)
            legacy = grouped.run("lookup", {**self.query, "schema": grouped.REQUEST})
        self.assertTrue(located["allowed"])
        self.assertTrue(located["complete"])
        self.assertEqual([entry["id"] for entry in located["matches"]], [entry["id"] for entry in original["matches"]])
        self.assertEqual(len(located["matches"]), 4)
        self.assertEqual([entry for entry in located["matches"] if entry["unit_id"] == "B"],
                         [entry for entry in original["matches"] if entry["unit_id"] == "B"])
        self.assertEqual([entry for entry in legacy["matches"] if entry["unit_id"] == "B"],
                         [entry for entry in original["matches"] if entry["unit_id"] == "B"])
        self.assertTrue(all(entry["quarantine_stage"] == stage2.STAGE for entry in located["matches"] if entry["unit_id"] == "A"))
        self.assertTrue(all(entry["archive_availability"] == "missing" for entry in legacy["matches"] if entry["unit_id"] == "A"))
        self.assertEqual(self.cli("relocate", request, execute=True)["receipt"], receipt)
        self.assertEqual(self.fixture.isolate()["state"], "ISOLATED")
        self.fixture.restore({"B:historical/b1/.hidden": "released/sibling"})
        self.assertEqual((self.workspace / "released/sibling").read_bytes(), b"\x00hidden\xff")

    def test_separate_stage2_permission_and_exact_member_restore(self):
        request, _ = self.authorized()
        receipt = self.cli("relocate", request, execute=True)["receipt"]
        selection = {"A:historical/a1/.hidden": "released/member"}
        release = self.fixture.permission(selection)
        restore = {"schema": stage2.REQUEST, "group": str(self.group),
                   "destinations": selection, "access_authority": release}
        with self.no_payload(), self.assertRaisesRegex(Refusal, "Wrong/stale"):
            stage2.run("restore", restore, True)
        release = self.fixture.permission(selection, {
            "quarantine_stage": stage2.STAGE, "stage2_placement_ids": {"A": receipt["placement_id"]}})
        with patch.object(grouped, "gate", side_effect=self.fixture.fake_gate):
            result = stage2.run("restore", {**restore, "access_authority": release}, True)
        self.assertEqual(result["published_members"], list(selection))
        self.assertEqual(list((self.workspace / "released").iterdir()), [self.workspace / "released/member"])
        self.assertEqual((self.workspace / "released/member").read_bytes(), b"\x00hidden\xff")

    def test_changed_authority_and_collision_refuse_before_reading_payload(self):
        request, target = self.authorized()
        provenance = self.workspace / "transition-source.txt"
        original = provenance.read_bytes()
        provenance.write_bytes(b"changed")
        with self.no_payload(), self.assertRaisesRegex(Refusal, "instruction"):
            stage2.run("relocate", request, True)
        provenance.write_bytes(original)
        target.write_text("preexisting collision")
        with self.no_payload(), self.assertRaisesRegex(Refusal, "collision"):
            stage2.run("relocate", request, True)
        self.assertEqual(target.read_text(), "preexisting collision")
        self.assertTrue(self.first.exists())
        self.assertFalse(self.sidecar.exists())

    def test_transition_and_protected_paths_cannot_supply_release_permission(self):
        request, _ = self.authorized()
        receipt = self.cli("relocate", request, execute=True)["receipt"]
        selection = {"A:historical/a1/.hidden": "released/member"}
        scope = {"quarantine_stage": stage2.STAGE, "stage2_placement_ids": {"A": receipt["placement_id"]}}
        for path, reason in [(self.workspace / "sentinel", "protected"),
                             (self.workspace / "transition-source.txt", "separate from release")]:
            permission = self.fixture.permission(selection, {**scope, "approval_source": {
                "path": path.name, "sha256": self.sha(path)}})
            with self.no_payload(), self.assertRaisesRegex(Refusal, reason):
                stage2.run("restore", {"schema": stage2.REQUEST, "group": str(self.group),
                                      "destinations": selection, "access_authority": permission}, True)
        self.assertEqual(list((self.workspace / "released").iterdir()), [])

    def test_changed_archive_or_first_stage_proof_holds_before_publication(self):
        request, target = self.authorized()
        verification = self.group / "A/verification.jsonl"
        original = verification.read_bytes()
        verification.write_bytes(original.replace(b'"file"', b'"void"', 1))
        refused = self.cli("relocate", request, execute=True, succeed=False)
        self.assertIn("verification record", refused["reason"])
        self.assertFalse(self.sidecar.exists())
        self.assertFalse(target.exists())
        verification.write_bytes(original)
        content = self.first.read_bytes()
        self.first.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
        refused = self.cli("relocate", request, execute=True, succeed=False)
        self.assertIn("Archive bytes", refused["reason"])
        self.assertTrue(self.first.exists())
        self.assertFalse(target.exists())

    def test_interruption_after_link_before_publication_receipt(self):
        request, target = self.authorized()
        real_publish = stage2.publish

        def stop(*args):
            real_publish(*args)
            raise RuntimeError("synthetic interruption after hard-link publication")

        with patch.object(stage2, "publish", side_effect=stop), self.assertRaisesRegex(RuntimeError, "interruption"):
            stage2.run("relocate", request, True)
        self.assertEqual(quarantine.read_json(self.sidecar)["phase"], "INTENT")
        self.assertEqual(self.first.stat().st_ino, target.stat().st_ino)
        with self.no_payload():
            status = stage2.run("lookup", self.query)
        self.assertFalse(status["allowed"])
        self.assertEqual({entry["quarantine_stage"] for entry in status["matches"] if entry["unit_id"] == "A"},
                         {"STAGE2_PLACEMENT_PENDING"})
        retried = self.cli("relocate", request, execute=True)
        self.assertEqual(retried["state"], "COMMITTED")
        self.assertFalse(self.first.exists())
        self.assertTrue(target.exists())

    def test_interruption_after_detachment_before_commit(self):
        request, target = self.authorized()
        real_save = stage2.save_phase

        def stop(path, receipt, phase, **details):
            if phase == "COMMITTED":
                raise RuntimeError("synthetic interruption before commit")
            return real_save(path, receipt, phase, **details)

        with patch.object(stage2, "save_phase", side_effect=stop), self.assertRaisesRegex(RuntimeError, "interruption"):
            stage2.run("relocate", request, True)
        self.assertEqual(quarantine.read_json(self.sidecar)["phase"], "PUBLISHED")
        self.assertFalse(self.first.exists())
        self.assertTrue(target.exists())
        self.assertEqual(self.cli("relocate", request, execute=True)["state"], "COMMITTED")

    def test_missing_local_copy_preserves_discovery_and_refuses_fake_custody(self):
        request, target = self.authorized()
        receipt = self.cli("relocate", request, execute=True)["receipt"]
        target.rename(target.with_suffix(".synthetic-held"))
        with self.no_payload():
            lookup = stage2.run("lookup", self.query)
        self.assertFalse(lookup["allowed"])
        self.assertTrue(lookup["found"])
        self.assertTrue(lookup["complete"])
        moved = [entry for entry in lookup["matches"] if entry["unit_id"] == "A"]
        self.assertEqual({entry["archive_availability"] for entry in moved}, {"missing"})
        self.assertEqual({entry["external_custody"] for entry in moved}, {stage2.EXTERNAL_PENDING})
        forged = {**receipt, "external_custody": "EXTERNAL_CONFIRMED"}
        self.sidecar.write_bytes(encoded(forged))
        with self.no_payload(), self.assertRaisesRegex(Refusal, "receipt has changed"):
            stage2.run("lookup", self.query)
