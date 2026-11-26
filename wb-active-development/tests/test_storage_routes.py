"""Exact AST route-function oracles only; no storage operation/module import.

Source text is read only from the explicitly selected package scripts directory.
Only named, already reviewed pure functions are compiled in a controlled namespace.
No real forbidden-named directory/file or storage fixture is created/accessed.
Adapted from the independent pre-fix AST oracle; included MIT license.
"""
import ast
import os
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(os.environ.get("WB_STORAGE_SOURCE_ROOT", str(Path(__file__).resolve().parents[1] / "scripts")))


class Refusal(ValueError):
    pass


def lexical(path):
    return Path(os.path.abspath(os.path.normpath(os.fspath(path))))


def below(path, root):
    return path == root or root in path.parents


def function(file, names, namespace):
    path = SCRIPTS / file
    parsed = ast.parse(path.read_text())
    nodes = [node for node in parsed.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes} == set(names)
    selected = ast.Module(body=nodes, type_ignores=[])
    exec(compile(selected, str(path), "exec"), namespace)
    return namespace


storage = function("ad_storage.py", ["route"], {"Path": Path, "Refusal": Refusal, "lexical": lexical, "below": below})
quarantine = function("storage_quarantine.py", ["text", "rel"], {"PurePosixPath": PurePosixPath, "Refusal": Refusal})
grouped = function("storage_grouped.py", ["path"], {"Path": Path, "q": SimpleNamespace(rel=quarantine["rel"]), "route": storage["route"]})
ALIASES = ["external_references", "External_References", "EXTERNAL_REFERENCES"]
WORKSPACE = "/ordinary-mocked-workspace"


class StorageRouteQA(unittest.TestCase):
    def no_probes(self):
        return patch.multiple(os, stat=unittest.mock.Mock(side_effect=AssertionError("unexpected stat")),
                              open=unittest.mock.Mock(side_effect=AssertionError("unexpected open")))

    def test_ad_storage_route_refuses_all_case_variants_before_probe(self):
        for alias in ALIASES:
            with self.subTest(alias=alias), self.no_probes(), patch.object(Path, "lstat", side_effect=AssertionError("unexpected lstat")):
                with self.assertRaises(Refusal):
                    storage["route"](WORKSPACE + "/nested/" + alias + "/member", [], WORKSPACE)

    def test_quarantine_relative_payload_route_refuses_all_case_variants(self):
        for alias in ALIASES:
            with self.subTest(alias=alias), self.no_probes(), patch.object(Path, "lstat", side_effect=AssertionError("unexpected lstat")):
                with self.assertRaises(Refusal):
                    quarantine["rel"]("nested/" + alias + "/member", "payload")

    def test_grouped_member_path_shared_routes_refuse_all_case_variants(self):
        manifest = {"workspace": WORKSPACE, "excluded_paths": []}
        for alias in ALIASES:
            with self.subTest(alias=alias), self.no_probes(), patch.object(Path, "lstat", side_effect=AssertionError("unexpected lstat")):
                with self.assertRaises(Refusal):
                    grouped["path"](manifest, "nested/" + alias + "/member")

    def test_ordinary_routes_and_declared_exclusion_metadata_remain_pure(self):
        with self.no_probes(), patch.object(Path, "lstat", side_effect=AssertionError("unexpected lstat")):
            self.assertEqual(storage["route"](WORKSPACE + "/nested/member", [], WORKSPACE), Path(WORKSPACE + "/nested/member"))
            self.assertEqual(quarantine["rel"]("nested/member", "payload"), "nested/member")
            self.assertEqual(grouped["path"]({"workspace": WORKSPACE, "excluded_paths": []}, "nested/member"), Path(WORKSPACE + "/nested/member"))
            for alias in ALIASES:
                self.assertEqual(quarantine["rel"]("nested/" + alias, "declared exclusion", True), "nested/" + alias)
            with self.assertRaises(Refusal):
                storage["route"](WORKSPACE + "/omit/member", [WORKSPACE + "/omit"], WORKSPACE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
