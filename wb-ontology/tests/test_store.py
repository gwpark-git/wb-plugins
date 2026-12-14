"""Installed-style CLI and filesystem boundary checks. No extra dependencies."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/ontology.py"
TEMPLATE = ROOT / "examples/template.json"
DATA = ROOT / "examples/records.json"


def files(directory):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}


class StoreTests(unittest.TestCase):
    def call(self, *args, status=0):
        trial = subprocess.run([sys.executable, "-IB", SCRIPT, *args],
                               capture_output=True, text=True, cwd=self.folder, timeout=10)
        self.assertEqual(trial.returncode, status, trial.stderr)
        if status:
            self.assertFalse(trial.stdout)
            self.assertNotIn("Traceback", trial.stderr)
            return trial.stderr
        self.assertFalse(trial.stderr)
        reply = json.loads(trial.stdout)
        self.assertTrue(reply["license_summary"])
        return reply

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.first = self.folder / "edition"
        self.receipt = self.call("init", TEMPLATE, "edition", "--records", DATA)["receipt"]
        self.before = files(self.first)
        self.records = json.loads(DATA.read_text())

    def write(self, data):
        path = self.folder / "proposed.json"
        path.write_text(json.dumps(data))
        return path

    def test_revision_and_original_readback(self):
        self.records["items"][1]["state"] = "withdrawn"
        reply = self.call("revise", "edition", "second", "--records", self.write(self.records))
        self.assertEqual(reply["receipt"]["parent"], self.receipt["edition"])
        self.assertEqual(reply["result"]["changed"], ["index"])
        self.assertEqual(reply["result"]["current"]["outcomes"], {"unresolved": 1})
        self.assertEqual(self.call("diff", "edition", "second"), reply)
        self.call("diff", "second", "edition", status=2)
        self.assertEqual(self.before, files(self.first))
        self.assertEqual(self.call("check", "edition", "--expect", self.receipt["edition"])["receipt"], self.receipt)
        self.call("check", "second", "--expect", self.receipt["edition"], status=2)

    def test_initialization_and_collision(self):
        self.call("init", TEMPLATE, "edition", "--records", DATA, status=2)
        self.call("revise", "edition", "edition", "--records", DATA, status=2)
        self.assertEqual(files(self.first), self.before)
        result = self.call("init", TEMPLATE, "new", "--project", "work", "--audience", "readers")
        self.assertEqual(result["result"]["entries"], 0)
        self.assertEqual((self.folder / "new").stat().st_mode & 0o077, 0)
        self.call("init", TEMPLATE, "oops", "--records", DATA, "--project", "work", status=2)

    def test_edition_drift(self):
        with (self.first / "records.json").open("a") as out:
            out.write("\n")
        self.call("check", "edition", status=2)
        self.call("revise", "edition", "next", "--records", DATA, status=2)
        self.assertFalse((self.folder / "next").exists())

    def test_same_version_and_cross_project_changes_refused(self):
        t = json.loads(TEMPLATE.read_bytes())
        t.update(title="Revised")
        self.call("revise", "edition", "other", "--template", self.write(t), "--records", DATA, status=2)
        for override in (dict(project="different"), dict(audience="another group")):
            self.call("revise", "edition", "other", "--records", self.write(dict(self.records, **override)), status=2)
        self.records["items"][1]["owner"] = "new issuer"
        self.call("revise", "edition", "other", "--records", self.write(self.records), status=2)
        self.assertFalse((self.folder / "other").exists())

    def test_history_correction_and_recovery(self):
        event = dict(identity="caption", scope="project", recorded=2, effective=1, state="available",
                     item="map", meaning="First reading", limit="Local")
        self.records["history"].append(event)
        self.call("revise", "edition", "two", "--records", self.write(self.records))
        self.call("revise", "two", "three", "--records", DATA, status=2)
        self.records["history"].append(dict(event, recorded=1, state="withdrawn"))
        self.call("revise", "two", "three", "--records", self.write(self.records), status=2)
        self.records["history"][1].update(recorded=3)
        self.call("revise", "two", "three", "--records", self.write(self.records))
        def history(cutoff):
            return self.call("history", "three", "project", "--known", cutoff, "--effective", "1")["result"]
        self.assertEqual(history("2")["visible"], [dict(event, availability="observed")])
        self.assertEqual(history("3")["visible"], [])
        self.assertEqual(len(history("3")["withdrawn"]), 1)

    def test_no_implicit_source_access(self):
        self.records["items"][1]["source"] = "never/opened"
        self.call("revise", "edition", "two", "--records", self.write(self.records))
        out = self.call("impact", "two", "--source", "never/opened")
        self.assertIn("inspect", out["result"]["changes"])
        self.assertFalse((self.folder / "never").exists())
        self.call("impact", "two", "--source", "not a source", status=2)

    def test_links_and_special_files(self):
        (self.folder / "alias").symlink_to(self.first, target_is_directory=True)
        self.call("check", "alias", status=2)
        self.call("init", TEMPLATE, "alias/new", "--records", DATA, status=2)
        (self.folder / "link").symlink_to(DATA)
        self.call("validate", TEMPLATE, "--records", "link", status=2)
        os.mkfifo(self.folder / "pipe")
        self.call("validate", "pipe", status=2)
        self.call("validate", "../absent", status=2)
        os.link(self.first / "records.json", self.folder / "duplicate")
        self.call("check", "edition", status=2)
        self.assertEqual(self.before, files(self.first))

    def test_invalid_or_oversize_inputs_make_no_edition(self):
        for raw in (b"[", b" " * (8388608 + 1), b'{"a":1,"a":2}'):
            (self.folder / "bad").write_bytes(raw)
            self.call("init", TEMPLATE, "other", "--records", "bad", status=2)
            self.assertFalse((self.folder / "other").exists())


if __name__ == "__main__":
    unittest.main()
