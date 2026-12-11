"""Writer admission checks on synthetic records and an actual isolated Linux worker."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import branch_runtime as runtime


class BranchRuntime(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = {"profiles_root": "profiles", "state_root": "control", "excluded_paths": ["excluded"]}
        self.work = self.root / "profiles/Child/work"
        self.work.mkdir(parents=True)
        (self.work.parent / "relation.json").write_text(json.dumps({
            "kind": "branch", "child": "Child", "work_root": "profiles/Child/work"}))
        (self.work.parent / "disposition.json").write_text('{"status":"ACTIVE"}')
        self.evidence = self.root / "observation"
        self.evidence.write_bytes(b"synthetic test")
        self.files = [{"path": "observation", "sha256": hashlib.sha256(self.evidence.read_bytes()).hexdigest()}]

    def command(self, *args):
        return runtime.sandbox_argv(self.root, self.config, "Child", list(args))

    def test_scoped_evidence_and_dependency_checks_precede_source_access(self):
        with patch.object(Path, "is_symlink", side_effect=AssertionError("accessed excluded path")):
            with self.assertRaisesRegex(ValueError, "Excluded"):
                runtime.evidence_files(self.root, self.config, [{"path": "excluded/secret"}])
        self.config["branch_runtime_dependencies"] = [{"source": str(self.root / "excluded"), "target": "/opt/suite"}]
        with self.assertRaisesRegex(ValueError, "dedicated"):
            runtime.runtime_mounts(self.root, self.config)
        self.config["excluded_paths"].append("profiles/Child/work/private")
        with self.assertRaisesRegex(ValueError, "Excluded"):
            self.command("/usr/bin/true")

    def test_unscoped_or_missing_proof_cannot_qualify(self):
        self.assertFalse(runtime.verify_admission(self.root, self.config, "Child", "thread"))
        with self.assertRaisesRegex(ValueError, "native tools"):
            runtime.admit(self.root, self.config, "Child", "thread", "s", {"contents": os.getpid()}, {})
        with self.assertRaisesRegex(ValueError, "writer evidence"):
            runtime.admit(self.root, self.config, "Child", "thread", "s",
                          {"contents": 10, "native": 11}, {"kernel_enabled": False})

    @unittest.skipUnless(sys.platform.startswith("linux") and Path(runtime.BWRAP).is_file(),
                         "requires Linux bubblewrap")
    def test_actual_worker_refuses_protected_writes_and_stale_identity(self):
        peers = [self.root / "profiles" / name / "proof" for name in ("Parent", "Sibling")]
        for path in peers:
            path.parent.mkdir()
            path.write_text("unchanged")
        script = """from pathlib import Path
import sys
allowed, *protected = map(Path, sys.argv[1:])
allowed.write_text('local')
for path in protected:
    try:
        path.write_text('unexpected')
    except OSError:
        continue
    raise RuntimeError('protected write succeeded')
print('ready', flush=True)
sys.stdin.readline()
"""
        proc = subprocess.Popen(self.command("/usr/bin/python3", "-c", script, str(self.work / "sample"),
                                             *map(str, peers)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        try:
            if proc.stdout.readline().strip() != "ready":
                error = proc.stderr.read()
                if "No permissions to create" in error or "Operation not permitted" in error:
                    self.skipTest("bubblewrap namespaces unavailable: " + error.strip())
                self.fail(error)
            # bubblewrap supervisor -> namespace init -> Python.
            pid = proc.pid
            for _ in range(2):
                pid = int(Path(f"/proc/{pid}/task/{pid}/children").read_text().split()[0])
            identity = runtime.worker_identity(self.root, self.config, self.work, pid)
            self.assertEqual(self.work.joinpath("sample").read_text(), "local")
            self.assertEqual([path.read_text() for path in peers], ["unchanged"] * 2)
            receipt = runtime.receipt_path(self.root, self.config, "thread")
            receipt.parent.mkdir(parents=True)
            receipt.write_text(json.dumps({"schema": "wb.branch-admission.v1", "profile": "Child", "thread": "thread",
                                          "native_socket": "/operator/synthetic.sock", "session_id": "session",
                                          "writers": {"native": identity, "contents": identity}, "evidence": self.files}))
            # The socket is a transport double; the namespace/mount checks above are real.
            with patch.object(runtime, "socket_owner", return_value=pid):
                self.assertTrue(runtime.verify_admission(self.root, self.config, "Child", "thread",
                                                         contents_pid=pid, session_id="session"))
                self.assertFalse(runtime.verify_admission(self.root, self.config, "Child", "thread",
                                                          contents_pid=os.getpid()))
                self.evidence.write_text("different")
                self.assertFalse(runtime.verify_admission(self.root, self.config, "Child", "thread"))
        finally:
            proc.communicate(input="done\n", timeout=10)
        self.assertFalse(runtime.verify_admission(self.root, self.config, "Child", "thread"))

    @unittest.skipUnless(sys.platform.startswith("linux") and Path(runtime.BWRAP).is_file(), "Linux worker")
    def test_preexisting_work_aliases_are_refused(self):
        os.link(self.evidence, self.work / "alias")
        with self.assertRaisesRegex(ValueError, "indirect or special"):
            self.command("/usr/bin/true")
        (self.work / "alias").unlink()
        os.mkfifo(self.work / "fifo")
        with self.assertRaisesRegex(ValueError, "indirect or special"):
            self.command("/usr/bin/true")
