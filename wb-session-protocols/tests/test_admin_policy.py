"""Private operator fixture. Keys and all policy owners live only in TemporaryDirectory."""
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import admin_policy as admin


@unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH unavailable")
class AdminPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name).resolve()
        self.root = base / "workspace"
        self.root.mkdir(mode=0o700)
        self.policy = self.root / ".codex/session-admin/policy.json"
        self.policy.parent.mkdir(parents=True)
        self.affiliation = base / "affiliation.json"
        self.peer = {"subject": {"principal": "learner", "profile": "peer", "destination": "study"},
                     "grants": [], "required": [], "byte_limit": 512}
        self.save(self.affiliation, {"schema": "wb.affiliation-policy.v1", "workspace": "test",
                                    "subjects": [self.peer], "root": str(base/"catalog"),
                                    "catalogue": "test", "excluded": []})
        self.affiliation.with_suffix(".json.lock").touch(mode=0o600)
        self.save(self.root / ".codex/session-protocols.json", {
            "schema": "agent-plugins.session-protocols.config.v1", "bindings": "bindings.json",
            "registry": "registry.json", "managed_policy": ".codex/session-admin/policy.json"})
        self.save(self.root / "registry.json", {"profiles": {
            name: {"entry": name + "/INDEX.org"} for name in ("session_management", "learning")}})
        for name in ("session_management", "learning"):
            (self.root / name).mkdir()
            (self.root / name / "INDEX.org").write_text(name)
        (self.root / "check.json").write_text("{}")
        self.key = base / "test-key"
        self.keygen("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.key))
        signers = base / "signers"
        signers.write_text("user-Fixture " + self.key.with_suffix(".pub").read_text())
        user = base / "user.json"
        self.save(user, {"schema": "wb.user-profile.v1", "account": {"user_id": "user-Fixture",
                  "status": "enabled", "administrative_authority": "highest", "participant_type": "human"},
                  "bootstrap": {"actor_type": "human", "confirmed_by": "user-Fixture", "confirmed": True}})
        self.reg = {"schema": "wb.session-admin-registration.v1", "workspace_id": "test",
                    "workspace_root": str(self.root), "admin": "user-Fixture", "user_profile": str(user),
                    "user_profile_sha256": admin.sha(user.read_bytes()), "allowed_signers": str(signers),
                    "session_policy": str(self.policy), "affiliation_policy": str(self.affiliation)}
        self.registration_path = base / "registration.json"
        self.save(self.registration_path, self.reg)
        self.enterContext(mock.patch.object(admin, "REGISTRATION", self.registration_path))
        # Non-root installations cannot provision a system trust anchor. Keep the
        # real signature, file pins, private owner, locks and atomic writes in both runs.
        if os.geteuid() != 0:
            self.enterContext(mock.patch.object(admin, "checked_registration"))
        self.spec = {"profile_id": "learning-id", "operators": ["operator"],
                     "grants": {"operator": {"actions": ["status"], "endpoints": ["study"]}},
                     "qualification": {"path": "check.json", "sha256": admin.sha(b"{}")}}

    @staticmethod
    def save(path, data):
        path.write_text(json.dumps(data))
        path.chmod(0o600)

    @staticmethod
    def keygen(*args, raw=None):
        return subprocess.run(args, input=raw, capture_output=True, check=True).stdout

    def signed(self, owner="session", replace=None, op="first", before=None, **changes):
        request = {"schema": "wb.admin-policy-change.v1", "admin": "user-Fixture",
                   "workspace": "test", "workspace_root": str(self.root), "profile": "learning",
                   "owner": owner, "operation": op, "expected_sha256": before,
                   "replacement": self.spec if replace is None else replace, **changes}
        raw = json.dumps(request).encode()
        sig = self.keygen("ssh-keygen", "-Y", "sign", "-f", str(self.key), "-n", admin.NAMESPACE, raw=raw)
        return raw, sig

    def test_signed_changes_restore_receipt_and_distinguish_current_entitlement(self):
        first = self.signed()
        result = admin.administer(self.reg, *first)
        self.assertTrue(result["currently_effective"])
        self.assertFalse((self.root / "bindings.json").exists())
        self.assertEqual(result["receipt"], admin.administer(self.reg, *first)["receipt"])
        admin.administer(self.reg, *self.signed(op="revoke", before=result["current_sha256"],
                                              replace={**self.spec, "operators": [], "grants": {}}))
        self.assertFalse(admin.administer(self.reg, *first)["currently_effective"])
        with self.assertRaisesRegex(ValueError, "Stale"):
            admin.administer(self.reg, *self.signed(op="stale", before=result["current_sha256"]))

    def test_affiliation_after_session_and_peer_preservation(self):
        row = dict(self.peer, subject={**self.peer["subject"], "profile": "learning-id"})
        decision = self.signed(owner="affiliation", replace=[row], before=admin.sha(self.affiliation.read_bytes()))
        with self.assertRaises((ValueError, FileNotFoundError)):
            admin.administer(self.reg, *decision)
        admin.administer(self.reg, *self.signed())
        admin.administer(self.reg, *decision)
        before = self.affiliation.read_bytes()
        self.assertEqual([self.peer, row], json.loads(before)["subjects"])
        for invalid in ([self.peer], [row, row]):
            with self.assertRaises(ValueError):
                admin.administer(self.reg, *self.signed(owner="affiliation", replace=invalid, op="bad",
                                                      before=admin.sha(before)))
        self.assertEqual(before, self.affiliation.read_bytes())

    def test_invalid_signature_scope_identity_and_public_root_deny_writes(self):
        raw, sig = self.signed()
        with self.assertRaisesRegex(ValueError, "signature"):
            admin.administer(self.reg, raw + b" ", sig)
        with self.assertRaisesRegex(ValueError, "workspace"):
            admin.administer(self.reg, *self.signed(workspace="other"))
        with self.assertRaisesRegex(ValueError, "User Profile"):
            admin.administer(dict(self.reg, user_profile_sha256="0"*64), raw, sig)
        self.root.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "protected operator"):
            admin.administer(self.reg, raw, sig)
        self.assertFalse(self.policy.exists())

    def test_two_different_decisions_for_same_revision_apply_once(self):
        def run(pair):
            try:
                return admin.administer(self.reg, *pair)["receipt"]
            except ValueError as exc:
                self.assertIn("Stale", str(exc))
                return None
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            receipts = list(pool.map(run, [self.signed(op="one"), self.signed(op="two")]))
        self.assertEqual(1, sum(r is not None for r in receipts))

    @unittest.skipUnless(os.geteuid() == 0, "root-owned isolated trust anchor required")
    def test_real_system_file_rules_and_user_profile_route(self):
        reg = admin.read_registration()
        admin.administer(reg, *self.signed())
        self.registration_path.chmod(0o666)
        with self.assertRaises(ValueError):
            admin.read_registration()
