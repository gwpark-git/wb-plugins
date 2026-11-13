"""Behavior checks for source generation and destination ownership boundaries."""

import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scaffold.py"
MODULE_SPEC = importlib.util.spec_from_file_location("scaffold", SCRIPT)
scaffold = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(scaffold)


class ScaffoldChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.spec = {
            "name": "bounded-review", "version": "0.1.0",
            "description": "Review the named permitted source before using its rules.",
            "skill_body": "Use only the requested source; keep raw history consumer-owned.",
            "protocol_body": "#+title: Bounded review\n\nInspect the selected source and record limits.",
            "source_summary": "Newly authored from an explicit local packaging request.",
            "license_status": "Undecided; local-only pending owner review.",
            "dependencies": ["security-intake for adoption review"],
        }

    def tearDown(self):
        self.temporary.cleanup()

    def write_spec(self, spec):
        path = self.root / "spec.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        return path

    def test_copy_retains_manifests_skill_and_relative_reference(self):
        destination = self.root / self.spec["name"]
        receipt = scaffold.create(scaffold.read_spec(self.write_spec(self.spec)), destination)
        detached = self.root / "detached"
        shutil.copytree(destination, detached)
        shutil.rmtree(destination)
        portable = json.loads((detached / "plugin.json").read_text())
        compat = json.loads((detached / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(portable["name"], compat["name"])
        self.assertEqual(portable["version"], compat["version"])
        skill = detached / "skills" / self.spec["name"] / "SKILL.md"
        linked = (skill.parent / "../../references/protocol.org").resolve()
        self.assertTrue(linked.is_relative_to(detached))
        self.assertEqual(linked.read_text(), self.spec["protocol_body"] + "\n")
        self.assertEqual(receipt["state"], "SOURCE_AUTHORED")
        self.assertFalse(receipt["reviewed"])
        self.assertFalse(receipt["installed"])

    def test_existing_destination_and_owner_bytes_preserved(self):
        destination = self.root / self.spec["name"]
        destination.mkdir()
        owner = destination / "owner.txt"
        owner.write_text("keep me")
        with self.assertRaises(FileExistsError):
            scaffold.create(self.spec, destination)
        self.assertEqual(owner.read_text(), "keep me")

    def test_name_cannot_escape_destination(self):
        invalid = dict(self.spec, name="../escaped")
        with self.assertRaises(ValueError):
            scaffold.read_spec(self.write_spec(invalid))
        with self.assertRaises(ValueError):
            scaffold.create(self.spec, self.root / ".." / self.spec["name"])
        self.assertFalse((self.root.parent / self.spec["name"]).exists())

    def test_symlink_destination_parent_rejected(self):
        linked = self.root / "linked"
        real = self.root / "real"
        real.mkdir()
        linked.symlink_to(real, target_is_directory=True)
        with self.assertRaises(ValueError):
            scaffold.create(self.spec, linked / self.spec["name"])
        self.assertFalse((real / self.spec["name"]).exists())

    def test_invalid_schema_does_not_create_output(self):
        for change in ({"extra": "ignored?"}, {"dependencies": "shell command"},
                       {"description": "first\nname: other"}, {"version": "latest"}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    scaffold.read_spec(self.write_spec(dict(self.spec, **change)))
        self.assertFalse((self.root / self.spec["name"]).exists())


if __name__ == "__main__":
    unittest.main()
