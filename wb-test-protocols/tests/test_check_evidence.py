"""Evidence misuse regressions in disposable roots; no real tests/deployments run."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_evidence.py"
SPEC = importlib.util.spec_from_file_location("check_evidence", SCRIPT)
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


class EvidenceContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="wb-evidence-check-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "consumer"
        self.root.mkdir()
        code = b"raise AssertionError('This source must never be executed by the checker')\n"
        test = b"raise AssertionError('These tests must never be imported by the checker')\n"
        sources, snapshot = [], []
        for name, content in (("code.py", code), ("test_code.py", test)):
            src = self.put("source/" + name, content)
            executable = self.put("executed/" + name, content)
            sources.append(src)
            snapshot.append({"source_path": src["path"], **executable})
        log = self.put("logs/run.log", b"Synthetic fixture transcript; no actual execution is attested.\n")
        self.data = {"schema": checker.SCHEMA, "exclusions": ["private"],
            "sources": [{"id": "src", "edition": "0.1.0", "files": sources}],
            "runs": [{"id": "run", "kind": "fixture", "source": "src",
                "environment": {"os": "Linux", "runtime": "synthetic"}, "status": "PASS",
                "argv": ["DO_NOT_EXECUTE_THIS"], "log": log,
                "snapshot": {"before": copy.deepcopy(snapshot), "after": copy.deepcopy(snapshot)}}],
            "cases": [{"id": "case", "contract": "No source code is executed during evidence inspection",
                "oracle": "The selected log hash and immutable snapshot agree with the selected source map",
                "failure_example": "A changed source file or stale log must be rejected",
                "status": "PASS", "run_ids": ["run"]}],
            "claims": [{"id": "claim", "statement": "The fixture record matches its declared scope",
                "source": "src", "edition": "0.1.0", "environment": {"os": "Linux"},
                "status": "PASS", "requirements": [{"case": "case", "kind": "fixture"}]}]}

    def put(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return {"path": relative, "sha256": hashlib.sha256(data).hexdigest()}

    def check(self, data=None):
        (self.root / "evidence.json").write_text(json.dumps(self.data if data is None else data))
        return checker.check(self.root, "evidence.json")

    def rejected(self, code, data=None):
        result = self.check(data)
        self.assertEqual("INCONSISTENT", result["consistency"])
        self.assertEqual(code, result["errors"][0]["code"], result)
        return result

    def test_shadow_comparison_invalidates_changed_pins_and_requires_a_supported_claim(self):
        self.check()
        prior = dict(manifest_sha256=hashlib.sha256((self.root/"evidence.json").read_bytes()).hexdigest(),
                     claim="claim", requirement="contract-1", target="0.1.0", dependencies={"parser":"v1"},
                     config="cfg1", environment={"os":"Linux"}, oracle="oracle1", level="source",
                     verifier="qa1", audience="local", validity="reviewed-1", closure_complete=True)
        for changes, disposition in (({}, "reuse-candidate"), ({"closure_complete":False},"rerun"),
                                     ({"dependencies":{"parser":"v2"}},"rerun"), ({"level":"active"},"rerun"),
                                     ({"config":"cfg2"},"rerun"), ({"audience":"withdrawn"},"rerun")):
            with self.subTest(changes=changes):
                self.put("prior.json",json.dumps(prior).encode())
                self.put("current.json",json.dumps(dict(prior,**changes)).encode())
                report=checker.check(self.root,"evidence.json","prior.json","current.json")
                self.assertEqual(disposition, report["validity"]["disposition"])
        expired=dict(prior,valid_until="2000-01-01T00:00:00+00:00")
        for path in ("prior.json","current.json"):
            self.put(path,json.dumps(expired).encode())
        self.assertIn("expired-or-unzoned",checker.check(self.root,"evidence.json","prior.json","current.json")["validity"]["reasons"])
        self.put("source/code.py",b"changed")
        report=checker.check(self.root,"evidence.json","prior.json","current.json")
        self.assertNotIn("validity",report)
        self.assertEqual("INCONSISTENT",report["consistency"])

    def test_complete_declared_map_has_only_an_integrity_consistency_result(self):
        result = self.check()
        self.assertEqual("CONSISTENT", result["consistency"])
        self.assertEqual([], result["errors"])
        self.assertEqual([], result["gaps"])
        self.assertNotIn("product_status", result)
        self.assertNotIn("release_ready", result)
        self.assertIn("not independently observed facts", " ".join(result["limits"]))

    def test_fabricated_self_attestation_is_not_mistaken_for_independent_fact_checking(self):
        # This is an intentional capability-limit counterexample, not a product PASS.
        self.data["runs"][0]["kind"] = "native"
        self.data["claims"][0]["requirements"][0]["kind"] = "native"
        self.data["claims"][0]["statement"] = "A malicious author claims a native run that did not happen"
        result = self.check()
        self.assertEqual("CONSISTENT", result["consistency"])
        self.assertIn("does not execute tests", " ".join(result["limits"]))
        self.assertIn("reviewer attestations", " ".join(result["limits"]))
        self.assertEqual("PASS", result["declared_statuses"]["claims"][0]["status"])
        self.assertNotIn("verified_claims", result)

    def test_nonpass_terminal_outcomes_remain_nonpass_and_have_explicit_gaps(self):
        for state in sorted(checker.STATUSES - {"PASS"}):
            with self.subTest(state=state):
                data = copy.deepcopy(self.data)
                for section in ("runs", "cases", "claims"):
                    data[section][0]["status"] = state
                if state in ("NOT_RUN", "SKIP"):
                    for field in ("argv", "log", "snapshot"):
                        data["runs"][0].pop(field)
                    data["cases"][0]["run_ids"] = []
                result = self.check(data)
                self.assertEqual("CONSISTENT", result["consistency"], result)
                self.assertTrue(result["gaps"])
                for section in ("runs", "cases", "claims"):
                    self.assertEqual(state, result["declared_statuses"][section][0]["status"])

    def test_pass_case_cannot_include_a_failed_timed_out_or_unrun_support_record(self):
        for state in ("FAIL", "TIMEOUT", "NOT_RUN", "SKIP", "INCOMPLETE", "ERROR"):
            with self.subTest(state=state):
                data = copy.deepcopy(self.data)
                data["runs"][0]["status"] = state
                if state in ("NOT_RUN", "SKIP"):
                    for field in ("argv", "log", "snapshot"):
                        data["runs"][0].pop(field)
                self.rejected("unsupported_pass", data)

    def test_unattempted_status_cannot_masquerade_as_captured_execution(self):
        for state in ("NOT_RUN", "SKIP"):
            for field in ("argv", "log", "snapshot"):
                with self.subTest(state=state, field=field):
                    data = copy.deepcopy(self.data)
                    run = data["runs"][0]
                    run["status"] = state
                    saved = run[field]
                    for execution_field in ("argv", "log", "snapshot"):
                        run.pop(execution_field)
                    run[field] = saved
                    self.rejected("evidence", data)

    def test_user_confirmation_can_support_only_the_user_report_requirement(self):
        data = copy.deepcopy(self.data)
        run = data["runs"][0]
        run["kind"] = "user_report"
        run.pop("argv")
        run.pop("snapshot")
        for required in ("native", "model", "fixture"):
            with self.subTest(kind=required):
                data["claims"][0]["requirements"][0]["kind"] = required
                self.rejected("unsupported_pass", data)
        data["claims"][0]["requirements"][0]["kind"] = "user_report"
        self.assertEqual("CONSISTENT", self.check(data)["consistency"])
        run["argv"] = ["invented-agent-command"]
        self.rejected("kind", data)

    def test_native_record_for_an_unrelated_case_cannot_fill_another_cases_requirement(self):
        other = copy.deepcopy(self.data["runs"][0])
        other.update(id="other-run", kind="native")
        self.data["runs"].append(other)
        other_case = copy.deepcopy(self.data["cases"][0])
        other_case.update(id="other-case", run_ids=["other-run"])
        self.data["cases"].append(other_case)
        self.data["claims"][0]["requirements"][0]["kind"] = "native"
        self.rejected("unsupported_pass")

    def test_claim_requires_its_exact_declared_edition_and_environment(self):
        data = copy.deepcopy(self.data)
        data["claims"][0]["edition"] = "0.2.0"
        self.rejected("edition", data)
        data = copy.deepcopy(self.data)
        data["claims"][0]["environment"] = {"os": "Windows"}
        self.rejected("unsupported_pass", data)

    def test_an_equally_named_version_under_another_source_id_is_not_support(self):
        other = copy.deepcopy(self.data["sources"][0])
        other["id"] = "other-source"
        self.data["sources"].append(other)
        self.data["runs"][0]["source"] = "other-source"
        self.rejected("unsupported_pass")

    def test_empty_collections_environments_and_requirements_cannot_vacuously_pass(self):
        variants = []
        for field in ("sources", "runs", "cases", "claims"):
            data = copy.deepcopy(self.data)
            data[field] = []
            variants.append(data)
        for section in ("runs", "claims"):
            data = copy.deepcopy(self.data)
            data[section][0]["environment"] = {}
            variants.append(data)
        for section, field in (("sources", "files"), ("claims", "requirements"), ("cases", "run_ids")):
            data = copy.deepcopy(self.data)
            data[section][0][field] = []
            variants.append(data)
        for data in variants:
            with self.subTest(data=data):
                result = self.check(data)
                self.assertEqual("INCONSISTENT", result["consistency"])

    def test_duplicate_record_identifiers_are_not_silently_overwritten(self):
        for section in ("sources", "runs", "cases", "claims"):
            with self.subTest(section=section):
                data = copy.deepcopy(self.data)
                data[section].append(copy.deepcopy(data[section][0]))
                self.rejected("duplicate_id", data)

    def test_duplicate_json_keys_are_not_silently_overwritten(self):
        body = json.dumps(self.data)
        body = body.replace('"schema":', '"schema": "discarded", "schema":', 1)
        (self.root / "evidence.json").write_text(body)
        result = checker.check(self.root, "evidence.json")
        self.assertEqual("duplicate_key", result["errors"][0]["code"])

    def test_pathological_json_is_a_bounded_input_error_not_a_python_traceback(self):
        inputs = ["[" * 2000 + "0" + "]" * 2000, '{"n":' + "9" * 10000 + "}", '{"n":NaN}', "not JSON"]
        for body in inputs:
            with self.subTest(prefix=body[:20]):
                (self.root / "evidence.json").write_text(body)
                result = checker.check(self.root, "evidence.json")
                self.assertEqual("INCONSISTENT", result["consistency"])
                self.assertIn(result["errors"][0]["code"], {"json", "type"})

    def test_missing_references_fail_at_the_declared_record_boundary(self):
        variants = []
        for section, field, value in (("runs", "source", "missing"), ("cases", "run_ids", ["missing"]),
                                      ("claims", "source", "missing")):
            data = copy.deepcopy(self.data)
            data[section][0][field] = value
            variants.append(data)
        data = copy.deepcopy(self.data)
        data["claims"][0]["requirements"][0]["case"] = "missing"
        variants.append(data)
        for data in variants:
            with self.subTest(data=data):
                self.rejected("reference", data)

    def test_pass_execution_requires_argv_log_and_both_snapshot_phases(self):
        for field in ("argv", "log", "snapshot"):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data["runs"][0].pop(field)
                self.rejected("evidence", data)
        data = copy.deepcopy(self.data)
        data["runs"][0]["snapshot"].pop("after")
        self.rejected("fields", data)

    def test_source_and_log_byte_drift_are_rejected_even_if_labels_say_pass(self):
        for target in ("source/code.py", "logs/run.log"):
            with self.subTest(target=target):
                path = self.root / target
                original = path.read_bytes()
                path.write_bytes(original + b"changed after capture\n")
                self.rejected("hash")
                path.write_bytes(original)

    def test_missing_or_hash_malformed_artifacts_are_not_accepted(self):
        data = copy.deepcopy(self.data)
        data["runs"][0]["log"]["path"] = "logs/missing.log"
        self.rejected("file", data)
        data["runs"][0]["log"]["sha256"] = "not-a-sha256"
        self.rejected("hash", data)

    def test_snapshot_must_include_the_selected_test_file_before_and_after(self):
        for phase in ("before", "after"):
            with self.subTest(phase=phase):
                data = copy.deepcopy(self.data)
                data["runs"][0]["snapshot"][phase].pop()
                self.rejected("snapshot", data)

    def test_snapshot_source_mapping_cannot_add_duplicate_or_unselected_entries(self):
        for change in ("duplicate", "additional", "same-executed-path"):
            with self.subTest(change=change):
                data = copy.deepcopy(self.data)
                entries = data["runs"][0]["snapshot"]["before"]
                if change == "duplicate":
                    entries.append(copy.deepcopy(entries[0]))
                elif change == "additional":
                    extra = copy.deepcopy(entries[0])
                    extra["source_path"] = "source/undeclared.py"
                    entries.append(extra)
                else:
                    entries[1]["path"] = entries[0]["path"]
                    entries[1]["sha256"] = entries[0]["sha256"]
                self.rejected("snapshot", data)

    def test_snapshot_after_bytes_cannot_differ_from_the_pinned_source(self):
        changed = self.put("changed/code.py", b"A different but correctly hashed execution snapshot\n")
        self.data["runs"][0]["snapshot"]["after"][0].update(changed)
        self.rejected("snapshot")

    def test_traversal_absolute_and_noncanonical_file_paths_are_rejected(self):
        for path in ("../outside.log", "/etc/passwd", "logs/../run.log", "logs//run.log", "logs\\run.log"):
            with self.subTest(path=path):
                data = copy.deepcopy(self.data)
                data["runs"][0]["log"]["path"] = path
                self.rejected("path", data)
        self.assertEqual("path", checker.check(self.root, "../evidence.json")["errors"][0]["code"])

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "POSIX no-follow access is required")
    def test_final_and_ancestor_symlinks_cannot_read_an_external_log(self):
        external = self.base / "outside.log"
        external.write_text("must not be read through a symlink")
        (self.root / "linked.log").symlink_to(external)
        (self.root / "linked-dir").symlink_to(self.base, target_is_directory=True)
        for target in ("linked.log", "linked-dir/outside.log"):
            with self.subTest(target=target):
                data = copy.deepcopy(self.data)
                data["runs"][0]["log"]["path"] = target
                self.rejected("file", data)
        alias = self.base / "root-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.assertEqual("root", checker.check(alias, "evidence.json")["errors"][0]["code"])

    def test_exclusion_is_checked_before_opening_or_stating_the_referenced_path(self):
        files = checker.Files(self.root)
        files.exclusions = ["private"]
        with mock.patch.object(checker.os, "open", side_effect=AssertionError("Excluded path opened")), \
             mock.patch.object(checker.os, "stat", side_effect=AssertionError("Excluded path stated")):
            with self.assertRaises(checker.EvidenceError) as caught:
                files.read("private/does-not-need-to-exist.log")
        self.assertEqual("excluded", caught.exception.code)
        data = copy.deepcopy(self.data)
        data["runs"][0]["log"]["path"] = "private/never.log"
        self.rejected("excluded", data)

    def test_excluding_the_explicit_manifest_is_an_internal_scope_contradiction(self):
        self.data["exclusions"].append("evidence.json")
        self.rejected("excluded_manifest")

    def test_manifest_and_referenced_file_read_budgets_are_bounded(self):
        self.put("large.bin", b"1234")
        files = checker.Files(self.root)
        with self.assertRaises(checker.EvidenceError) as caught:
            files.read("large.bin", limit=3)
        self.assertEqual("size", caught.exception.code)
        self.check()
        with mock.patch.object(checker, "MAX_JSON", 4):
            result = checker.check(self.root, "evidence.json")
        self.assertEqual("size", result["errors"][0]["code"])

    def test_invalid_types_and_statuses_are_errors_instead_of_python_crashes(self):
        for section, field, value in (("runs", "status", True), ("runs", "kind", []),
                                      ("claims", "environment", {"os": 1}),
                                      ("runs", "argv", "sh -c do-not-execute")):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data[section][0][field] = value
                self.assertEqual("INCONSISTENT", self.check(data)["consistency"])

    def test_checker_reads_without_executing_manifest_commands_or_writing_files(self):
        self.check()
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        original_open = os.open
        def readonly_open(path, flags, *args, **kwargs):
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            return original_open(path, flags, *args, **kwargs)
        with mock.patch.object(checker.os, "open", side_effect=readonly_open), \
             mock.patch.object(checker.os, "supports_dir_fd", checker.os.supports_dir_fd | {checker.os.open}), \
             mock.patch.object(subprocess, "Popen", side_effect=AssertionError("Executed a child")), \
             mock.patch.object(checker.os, "write", side_effect=AssertionError("Wrote a file")):
            result = checker.check(self.root, "evidence.json")
        self.assertEqual("CONSISTENT", result["consistency"])
        after = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_cli_returns_json_and_distinct_exit_codes_for_consistency_results(self):
        self.check()
        args = [sys.executable, "-B", str(SCRIPT), "--root", str(self.root), "--manifest", "evidence.json"]
        process = subprocess.run(args, capture_output=True, text=True, check=True)
        self.assertEqual("CONSISTENT", json.loads(process.stdout)["consistency"])
        self.assertEqual("", process.stderr)
        (self.root / "logs/run.log").write_text("drifted")
        process = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(1, process.returncode)
        self.assertEqual("INCONSISTENT", json.loads(process.stdout)["consistency"])
        self.assertEqual("hash", json.loads(process.stdout)["errors"][0]["code"])


if __name__ == "__main__":
    unittest.main()
