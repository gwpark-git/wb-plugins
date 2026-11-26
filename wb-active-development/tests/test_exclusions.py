"""Independent all-depth exclusion oracles; forbidden entries are mock text only.

No real forbidden-named directory/file is created or touched. Import only the
explicitly selected, statically reviewed pure ad_common module.
Adapted from the independent pre-fix four-scenario oracle; included MIT license.
"""
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(os.environ.get("WB_GUARD_SOURCE", str(Path(__file__).resolve().parents[1] / "scripts" / "ad_common.py")))
spec = importlib.util.spec_from_file_location("qa_selected_ad_common", SOURCE)
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)
FORBIDDEN = "external_references"


def forbidden(path):
    return FORBIDDEN in Path(path).parts


class ExclusionGuardQA(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ordinary-core-fixture-")
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def config(self, project=None):
        return {"project": str(project or self.root), "exclusions": [], "source_file_bytes": 4096, "source_file_limit": 20}

    def test_checked_all_depth_refuses_before_any_lstat(self):
        for route in (self.root / FORBIDDEN, self.root / "component" / FORBIDDEN / "payload.txt", self.root / "component" / "deep" / FORBIDDEN):
            with self.subTest(route=str(route)), patch.object(common.Path, "lstat", side_effect=AssertionError("lstat occurred before forbidden-route refusal")) as probe:
                with self.assertRaises(common.Refusal):
                    common.checked(route, [], self.root)
                probe.assert_not_called()

    def test_inventory_prunes_nested_directory_before_checked_read_and_descent(self):
        inspected, read_paths = [], []
        real_checked = common.checked
        def guarded_checked(path, *args, **kwargs):
            inspected.append(str(path))
            if forbidden(path):
                raise AssertionError("forbidden nested child reached checked() before pruning")
            return real_checked(path, *args, **kwargs)
        def fake_lstat(path):
            if forbidden(path):
                raise AssertionError("forbidden child reached filesystem probe")
            return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700)
        def fake_read(path, *args):
            read_paths.append(str(path))
            if forbidden(path):
                raise AssertionError("forbidden payload reached read")
            return b"ordinary synthetic source"
        def fake_walk(root, **kwargs):
            self.assertEqual(root, self.root)
            dirs = ["component"]
            yield str(root), dirs, ["safe.py"]
            nested = [FORBIDDEN, "ordinary"]
            yield str(root / "component"), nested, ["small.py"]
            if FORBIDDEN in nested:
                raise AssertionError("forbidden nested directory remained eligible for os.walk descent")
            yield str(root / "component" / "ordinary"), [], ["leaf.py"]
        with patch.object(common.os, "walk", side_effect=fake_walk), patch.object(common, "checked", side_effect=guarded_checked), patch.object(common.Path, "lstat", fake_lstat), patch.object(common, "read", side_effect=fake_read):
            result = common.inventory(self.config())
        self.assertEqual(set(result), {"safe.py", "component/small.py", "component/ordinary/leaf.py"})
        self.assertFalse(any(forbidden(path) for path in inspected + read_paths))

    def test_explicit_forbidden_project_root_refuses_before_walk_or_probe(self):
        textual_only_project = self.root / "component" / FORBIDDEN
        with patch.object(common.os, "walk", side_effect=AssertionError("walk invoked before forbidden-root refusal")) as walk, patch.object(common.Path, "lstat", side_effect=AssertionError("probe invoked before forbidden-root refusal")) as probe:
            with self.assertRaises(common.Refusal):
                common.inventory(self.config(textual_only_project))
            walk.assert_not_called()
            probe.assert_not_called()

    def test_inventory_skips_exact_forbidden_file_entry_before_probe_or_read(self):
        def fake_lstat(path):
            if forbidden(path):
                raise AssertionError("forbidden file entry reached lstat")
            return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700)
        def fake_read(path, *args):
            if forbidden(path):
                raise AssertionError("forbidden file entry reached read")
            return b"ordinary synthetic source"
        rows = [(str(self.root), [], ["safe.py", FORBIDDEN])]
        with patch.object(common.os, "walk", return_value=iter(rows)), patch.object(common.Path, "lstat", fake_lstat), patch.object(common, "read", side_effect=fake_read):
            result = common.inventory(self.config())
        self.assertEqual(set(result), {"safe.py"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
