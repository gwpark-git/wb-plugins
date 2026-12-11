"""Selected v1 Stage 2 placement, mixed batches and exact recovery."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest
from unittest.mock import patch

from ad_common import Refusal, digest, encoded
import storage_quarantine as quarantine
import storage_stage2 as stage2
import storage_stage2_single as single
import test_storage_quarantine as fixtures


# The installer and the public package contain no consumer history.
FROZEN = os.environ.get("WB_LEGACY_READER_DIR")


class SingleStage2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.Quarantine.setUpClass()

    def setUp(self):
        fixture = fixtures.Quarantine("test_full_archive_and_plain_roundtrip_metadata")
        fixture._testMethodName = self._testMethodName
        fixture.setUp()
        self.fixture = fixture
        self.workspace, self.batch = fixture.w, fixture.batch
        fixture.b = fixture.a
        (self.workspace / "old/b.bin").write_bytes(fixture.b)
        (self.workspace / "preservation").mkdir(mode=0o700)
        (self.workspace / "recovery").mkdir(mode=0o700)
        self.old_archive = self.batch / "archives/a.tar.xz"
        self.sibling = self.batch / "archives/b.tar.xz"
        self.marker = self.batch / "stage2-a.json"
        self.base_request = {"schema": stage2.SINGLE_REQUEST, "batch": str(self.batch)}
        self.lookup = {**self.base_request, "original_sha256": digest(fixture.a)}

    def isolate(self):
        self.fixture.packed()
        self.fixture.workload("baseline")
        self.assertEqual(self.fixture.transition("isolate")["state"], "ISOLATED")
        self.fixture.workload("after")

    def command(self, operation, request, *, execute=False, succeeds=True):
        path = self.workspace / ("stage2-" + operation + "-request.json")
        path.write_bytes(encoded(request))
        cmd = [sys.executable, "-B", stage2.__file__, operation, "--request", str(path)]
        if execute:
            cmd.append("--execute")
        done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0 if succeeds else 2, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def authorization(self):
        request = {**self.base_request, "item_id": "a", "preservation_root": "preservation"}
        plan = self.command("plan", request)
        source = self.workspace / "placement-source.txt"
        source.write_text("Exact synthetic local Stage 2 placement authorization.")
        approval = self.workspace / "placement-approval.json"
        approval.write_bytes(encoded({**plan["approval"],
            "approval_source": {"path": source.name, "sha256": digest(source.read_bytes())}}))
        return {**request, "expected_binding": plan["binding"],
                "transition_authority": {"path": approval.name, "sha256": digest(approval.read_bytes())}}

    def release(self, receipt, selection, *, source=None):
        binding = receipt["binding"]
        if source is None:
            source = self.workspace / "stage2-release-original.txt"
            source.write_text("Synthetic separate Stage 2 release for exact A destination.")
        approval = self.workspace / "stage2-release.json"
        approval.write_bytes(encoded({
            "schema": single.RELEASE, "purpose": "explicit-item-release", "operations": ["restore"],
            "quarantine_stage": stage2.STAGE, "batch_id": self.fixture.m["batch_id"],
            "input_sha256": binding["input_sha256"], "manifest_sha256": digest(encoded(self.fixture.m)),
            "destinations": selection, "stage2_placement_ids": {"a": receipt["placement_id"]},
            "archive_sha256_by_id": {"a": binding["archive_sha256"]},
            "original_sha256_by_id": {"a": binding["original_sha256"]},
            "approval_source": {"path": source.name, "sha256": digest(source.read_bytes())},
        }))
        return {"path": approval.name, "sha256": digest(approval.read_bytes())}

    @contextmanager
    def no_archive_open(self):
        real = quarantine.file_fd

        @contextmanager
        def guarded(path, *args, **kwargs):
            if str(path).endswith(".tar.xz"):
                raise AssertionError("Unapproved archive payload opened")
            with real(path, *args, **kwargs) as file:
                yield file

        with patch.object(quarantine, "file_fd", side_effect=guarded):
            yield

    def test_mixed_batch_lookup_integrity_and_sibling_recovery(self):
        self.isolate()
        request = self.authorization()
        old_edition = {name: (self.batch / name).read_bytes() for name in
                       ("batch.json", "state.json", "verification.json", "index.json", "journal.jsonl")}
        with self.no_archive_open():
            before = stage2.run("lookup", self.lookup)
        self.assertTrue(before["allowed"])
        self.assertEqual(len(before["matches"]), 2)
        self.assertFalse(self.command("relocate", request, succeeds=False)["allowed"])
        inode = self.old_archive.stat().st_ino
        receipt = self.command("relocate", request, execute=True)["receipt"]
        new = self.workspace / receipt["binding"]["stage2_archive"]
        self.assertEqual(new.stat().st_ino, inode)
        self.assertFalse(self.old_archive.exists())
        self.assertEqual(new.stat().st_nlink, 1)
        self.assertTrue(self.sibling.exists())
        self.assertEqual({name: (self.batch / name).read_bytes() for name in old_edition}, old_edition)
        self.assertEqual(self.command("relocate", request, execute=True)["receipt"], receipt)
        with self.no_archive_open():
            result = stage2.run("lookup", self.lookup)
        self.assertTrue(result["allowed"] and result["found"] and result["complete"])
        self.assertEqual(result["matches"][0]["quarantine_stage"], stage2.STAGE)
        self.assertEqual(result["matches"][1], before["matches"][1])
        archive_pins = {item["id"]: item["archive_sha256"] for item in before["matches"]}
        evaluate = {**self.base_request, "item_ids": ["a", "b"], "expected_archive_sha256_by_id": archive_pins}
        with patch.object(quarantine, "resource_gate", side_effect=self.fixture.gate):
            integrity = stage2.run("evaluate", evaluate, True)
        self.assertEqual({row["quarantine_stage"] for row in integrity["verified"]},
                         {stage2.STAGE, "FIRST_STAGE_QUARANTINE"})
        self.assertEqual(integrity["decoded_payload_bytes"], 0)
        self.fixture.transition("rollback", item_ids=["b"])
        self.assertEqual((self.workspace / "old/b.bin").read_bytes(), self.fixture.b)
        lookup_after_sibling_use = self.command("lookup", self.lookup)
        self.assertEqual({entry["quarantine_stage"] for entry in lookup_after_sibling_use["matches"]},
                         {stage2.STAGE, "RECORDED_ACTIVE_RESTORED"})

    def test_selective_release_refuses_legacy_authority_and_restores_original_to_exact_target(self):
        self.isolate()
        legacy_permission = self.fixture.permission(["a"])
        request = self.authorization()
        receipt = self.command("relocate", request, execute=True)["receipt"]
        selection = {"a": "recovery/a.sqlite3"}
        attempt = {**self.base_request, "destinations": selection, "access_authority": legacy_permission}
        with self.no_archive_open(), self.assertRaisesRegex(Refusal, "separate|Separate"):
            stage2.run("restore", attempt, True)
        legacy = self.workspace / "placement-source.txt"
        reused = self.release(receipt, selection, source=legacy)
        with self.no_archive_open(), self.assertRaisesRegex(Refusal, "transition evidence"):
            stage2.run("restore", {**attempt, "access_authority": reused}, True)
        valid = self.release(receipt, selection)
        release = {**attempt, "access_authority": valid}
        target = self.workspace / selection["a"]
        target.write_bytes(b"new current destination")
        with self.no_archive_open(), self.assertRaisesRegex(Refusal, "collision"):
            stage2.run("restore", release, True)
        self.assertEqual(target.read_bytes(), b"new current destination")
        target.rename(self.workspace / "recovery/held-destination")
        with patch.object(quarantine, "resource_gate", side_effect=self.fixture.gate):
            result = stage2.run("restore", release, True)
        self.assertEqual(result["published_items"], ["a"])
        self.assertEqual(target.read_bytes(), self.fixture.a)
        self.assertFalse((self.workspace / "old/a.sqlite3").exists())
        self.assertEqual(stage2.run("restore", release, True)["published_items"], ["a"])
        self.assertEqual([row["event"] for row in quarantine.logs(self.batch, single.RELEASE_JOURNAL)],
                         ["authorized", "verified", "complete"])

    def test_changed_approval_archive_and_collision_hold(self):
        self.isolate()
        request = self.authorization()
        target = self.workspace / request["expected_binding"]["stage2_archive"]
        approval = self.workspace / "placement-approval.json"
        original = approval.read_bytes()
        approval.write_bytes(original + b"\n")
        with self.no_archive_open(), self.assertRaisesRegex(Refusal, "approval"):
            stage2.run("relocate", request, True)
        approval.write_bytes(original)
        target.write_bytes(b"persistent collision")
        with self.no_archive_open(), self.assertRaisesRegex(Refusal, "collision"):
            stage2.run("relocate", request, True)
        self.assertEqual(target.read_bytes(), b"persistent collision")
        target.rename(self.workspace / "preservation/held-collision")
        content = self.old_archive.read_bytes()
        self.old_archive.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
        no = self.command("relocate", request, execute=True, succeeds=False)
        self.assertIn("Archive bytes", no["reason"])
        self.assertFalse(self.marker.exists())

    def test_archive_native_attributes_survive_stage2_release(self):
        original = self.workspace / "old/a.sqlite3"
        os.setxattr(original, "user.wb-origin", b"synthetic provenance\x00")
        expected = quarantine.raw_hash(original, capture_supplementary=True)["metadata"]["xattrs"]
        self.fixture.m["supplementary_metadata"] = quarantine.SUPPLEMENTARY_METADATA
        self.fixture.save()
        self.isolate()
        receipt = self.command("relocate", self.authorization(), execute=True)["receipt"]
        selection = {"a": "recovery/a.sqlite3"}
        release = {**self.base_request, "destinations": selection, "access_authority": self.release(receipt, selection)}
        with patch.object(quarantine, "resource_gate", side_effect=self.fixture.gate):
            result = stage2.run("restore", release, True)
        self.assertEqual(result["published_items"], ["a"])
        output = self.workspace / selection["a"]
        self.assertEqual(quarantine.raw_hash(output, capture_supplementary=True)["metadata"]["xattrs"], expected)

    def test_interrupt_after_link_and_before_commit_reconciles_same_receipt(self):
        self.isolate()
        request = self.authorization()
        target = self.workspace / request["expected_binding"]["stage2_archive"]
        real_publish = stage2.publish

        def interrupt_publication(*args):
            real_publish(*args)
            raise RuntimeError("after publish before PUBLISHED")

        with patch.object(stage2, "publish", side_effect=interrupt_publication), self.assertRaisesRegex(RuntimeError, "after publish"):
            stage2.run("relocate", request, True)
        self.assertEqual(quarantine.read_json(self.marker)["phase"], "INTENT")
        self.assertEqual(self.old_archive.stat().st_ino, target.stat().st_ino)
        with self.no_archive_open():
            result = stage2.run("lookup", self.lookup)
        self.assertIn("STAGE2_PLACEMENT_PENDING", {row["quarantine_stage"] for row in result["matches"]})
        real_save = stage2.save_phase

        def interrupt_commit(path, receipt, phase, **fields):
            if phase == "COMMITTED":
                raise RuntimeError("after detachment before COMMITTED")
            return real_save(path, receipt, phase, **fields)

        with patch.object(stage2, "save_phase", side_effect=interrupt_commit), self.assertRaisesRegex(RuntimeError, "after detachment"):
            stage2.run("relocate", request, True)
        self.assertEqual(quarantine.read_json(self.marker)["phase"], "PUBLISHED")
        self.assertFalse(self.old_archive.exists())
        self.assertEqual(self.command("relocate", request, execute=True)["state"], "COMMITTED")

    def test_missing_archive_keeps_match_but_does_not_imply_custody(self):
        self.isolate()
        request = self.authorization()
        receipt = self.command("relocate", request, execute=True)["receipt"]
        target = self.workspace / receipt["binding"]["stage2_archive"]
        target.rename(target.with_suffix(".held"))
        with self.no_archive_open():
            result = stage2.run("lookup", self.lookup)
        self.assertTrue(result["found"] and result["complete"])
        self.assertFalse(result["allowed"])
        moved = next(row for row in result["matches"] if row["id"] == "a")
        self.assertEqual(moved["archive_availability"], "missing")
        self.assertEqual(moved["external_custody"], stage2.EXTERNAL_PENDING)
        self.marker.write_bytes(encoded({**receipt, "external_custody": "EXTERNAL_CONFIRMED"}))
        with self.no_archive_open(), self.assertRaisesRegex(Refusal, "receipt has changed"):
            stage2.run("lookup", self.lookup)

    def test_exact_frozen_reader_can_restore_unmoved_sibling_with_present_stage2_receipt(self):
        if not FROZEN:
            self.skipTest("Set WB_LEGACY_READER_DIR to the reviewed historical reader directory")
        setup = textwrap.dedent("""
            import sys
            from pathlib import Path
            from unittest.mock import patch
            sys.path.insert(0, sys.argv[1])
            import storage_quarantine as q
            from ad_common import digest, encoded
            def gate(m,w,c,ex,total,phase):
                return {'tar_decoded_bound':total+32768*len(m['entries'])+20480,
                        'archive_bound':total*2+q.MIB,
                        'own_process':{},'dispatch':{'allowed':True,'reasons':[]}}
            manifest=Path(sys.argv[2])
            w=manifest.parent
            batch=w/'control/test-batch'
            request={'schema':q.REQUEST,'batch':str(batch)}
            with patch.object(q,'resource_gate',side_effect=gate):
                if sys.argv[3]=='isolate':
                    packing={'schema':q.REQUEST,'manifest':str(manifest)}
                    plan=q.run('plan',packing)
                    q.run('pack',{**packing,'expected_input_sha256':plan['plan']['input_sha256']},True)
                    assert q.run('isolate',request,True)['state']=='ISOLATED'
                else:
                    _,core,state=q.load_batch(batch)
                    verified,index=q.index_records(batch,core,state)
                    src=w/'frozen-release.txt'
                    src.write_text('Synthetic exact sibling legacy rollback permission.')
                    record=w/'frozen-release.json'
                    record.write_bytes(encoded({'schema':'wb.storage-quarantine.access-authority.v1',
                        'purpose':'explicit-item-release','batch_id':core['manifest']['batch_id'],
                        'manifest_sha256':digest(encoded(core['manifest'])),'input_sha256':core['input_sha256'],
                        'item_ids':['b'],'operations':['rollback'],
                        'archive_sha256_by_id':{'b':verified['units']['b']['receipt']['archive_sha256']},
                        'approval_source':{'path':src.name,'sha256':digest(src.read_bytes())}}))
                    result=q.run('rollback',{**request,'item_ids':['b'],
                        'access_authority':{'path':record.name,'sha256':digest(record.read_bytes())}},True)
                    assert result['allowed']
        """)

        def frozen(operation):
            run = subprocess.run([sys.executable, "-B", "-c", setup, str(FROZEN), str(self.fixture.mp), operation],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

        frozen("isolate")
        request = self.authorization()
        self.assertEqual(request["expected_binding"]["first_stage_reader_pins"], {
            key: value for key, value in stage2.FROZEN_022_PINS.items() if key != "storage_grouped.py"})
        self.command("relocate", request, execute=True)
        frozen("restore-sibling")
        self.assertEqual((self.workspace / "old/b.bin").read_bytes(), self.fixture.b)
        self.assertEqual(self.command("lookup", self.lookup)["matches"][0]["quarantine_stage"], stage2.STAGE)
