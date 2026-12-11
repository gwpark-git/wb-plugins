"""Transactional publication and current-grant checks in disposable workspaces."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import session_protocols as core


class DerivedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = {"schema": "agent-plugins.session-protocols.config.v1", "registry": "profiles/registry.json",
                       "bindings": "profiles/bindings.json", "profiles_root": "profiles", "state_root": "control",
                       "derived_policy": "control/policy.json", "excluded_paths": ["excluded"]}
        self.source = "Parent"
        self.thread = "source-thread"
        self.child = "Child"
        self.actor = "Researcher"
        self.seed = "profiles/Parent/research/method.org"
        self.child_thread = "child-thread"
        self.kind = "duplicate"
        self.selectors = ["method", "appendix", "reference", "withheld"]
        self.data = {"schema": "wb.derived-policy.v1", "workspace_id": "test-space",
                     "principals": {self.actor: [self.thread, self.child_thread, "fresh"]},
                     "destinations": [], "sources": {
                         "method": {"owner": self.source, "path": self.seed, "section": "Method"},
                         "appendix": {"owner": self.source, "path": "profiles/Parent/research/appendix.org"},
                         "reference": {"owner": "shared", "path": "shared/reference.org"}}, "grants": []}
        core.write_json(self.root / core.CONFIG, self.config)
        core.bind(self.root, self.config, self.thread, self.source, "new", True)
        core.atomic(self.root / self.seed, "* Method\nRule\n[[file:appendix.org]]\n"
                    "[[file:private.org][private label]]\nPlain file:private.org and file:appendix.org\n[[file:../../../shared/reference.org]]\n* Private\nprivate body\n")
        core.atomic(self.root / "profiles/Parent/research/appendix.org", "An appendix")
        core.atomic(self.root / "shared/reference.org", "A separately owned reference")
        self.helper = core.component("derived_profiles")
        self.permissions()

    def permissions(self):
        destination = {"principal": self.actor, "source": self.source, "child": self.child}
        self.data["destinations"] = [{**destination, "kind": self.kind}]
        permitted = "copy" if self.kind == "duplicate" else "live"
        self.data["grants"] = [{**destination, "selector": selector, "action": action}
                               for selector, action in [("method", permitted), ("appendix", permitted), ("reference", "shared")]]
        self.save_policy()

    def save_policy(self):
        core.write_json(self.root / self.config["derived_policy"], self.data)

    @property
    def fields(self):
        return (self.root, self.config, self.thread, self.actor, self.source, self.child, self.kind, self.selectors)

    def commit(self):
        view = core.derived_preview(*self.fields)
        return core.derived_create(*self.fields, "op", view["fingerprint"])

    def test_published_operator_guide_policy_and_workflow(self):
        guide = (SCRIPTS.parent / "DERIVED_PROFILES.org").read_text()
        block = guide.split("#+name: synthetic-derived-policy\n#+begin_src json\n", 1)[1].split("#+end_src", 1)[0]
        self.data = json.loads(block)
        self.save_policy()
        self.selectors = ["method", "units"]
        core.atomic(self.root / "shared/units.org", "* Units\nFictional convention\n")
        for self.kind, self.child in (("duplicate", "Copy"), ("branch", "Trial")):
            view = core.derived_preview(*self.fields)
            self.assertEqual(["copy" if self.kind == "duplicate" else "live", "shared"],
                             [row["action"] for row in view["items"]])
            op = self.kind + "-1"
            receipt = core.derived_create(*self.fields, op, view["fingerprint"])
            self.assertEqual(receipt, core.derived_lookup(self.root, self.config, self.actor, op))
        core.bind(self.root, self.config, "copy-thread", "Copy", "Select Copy")
        self.assertEqual("Copy", core.startup(self.root, self.config, "copy-thread")["profile"])
        self.assertIn("Copy", core.visible_profiles(self.root, self.config, "copy-thread", self.actor))
        self.assertNotIn("Copy", core.visible_profiles(self.root, self.config, "copy-thread", "Other"))

    def test_independent_copy_rebinds_links_without_disclosing_unselected_material(self):
        receipt = self.commit()
        self.assertEqual(receipt["state"], "COMMITTED")
        out = (self.root / "profiles/Child/seed/method.org").read_text()
        self.assertEqual(2, out.count("[[file:appendix.org][appendix]]"))
        self.assertIn("Shared reference =reference=", out)
        self.assertNotIn("private", out)
        self.assertEqual(self.source, core.bound(self.root, self.config, self.thread)["profile"])
        with self.assertRaisesRegex(ValueError, "fresh authorized Thread"):
            core.prepare_switch(self.root, self.config, self.thread, self.child, "switch", self.source)
        self.assertNotIn(self.child, core.visible_profiles(self.root, self.config))
        self.assertIn(self.child, core.visible_profiles(self.root, self.config, self.child_thread))
        registry_file = self.root / self.config["registry"]
        legacy = json.loads(registry_file.read_text())
        self.assertNotIn(self.child, legacy["profiles"])
        del legacy["profiles"][self.source]
        core.write_json(registry_file, legacy)
        (self.root / self.seed).unlink()
        core.bind(self.root, self.config, self.child_thread, self.child, "select")
        recovered = core.startup(self.root, self.config, self.child_thread)
        self.assertEqual(recovered["profile"], self.child)
        self.assertEqual(recovered["record_state"], None)
        self.assertEqual(out, (self.root / "profiles/Child/seed/method.org").read_text())
        self.assertEqual(receipt, core.derived_create(*self.fields, "op", receipt["fingerprint"]))
        self.data["grants"].pop()
        self.save_policy()
        self.assertEqual("withheld", self.context("check", ["reference"])["items"][0]["status"])

    def test_partial_prepare_publication_and_unknown_ack(self):
        view = core.derived_preview(*self.fields)
        with mock.patch.object(self.helper, "install_new_directory", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                core.derived_create(*self.fields, "op", view["fingerprint"])
        self.assertNotIn(self.child, core.profiles(self.root, self.config))
        self.assertEqual("PREPARED", core.derived_lookup(self.root, self.config, self.actor, "op")["state"])
        with self.assertRaises(ValueError):
            core.bind(self.root, self.config, "other", self.child, "ordinary", True)
        with mock.patch.object(self.helper, "publish_registry", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                core.derived_create(*self.fields, "op", view["fingerprint"])
        self.assertTrue((self.root / "profiles/Child/INDEX.org").is_file())
        self.assertNotIn(self.child, core.profiles(self.root, self.config))
        receipt = core.derived_create(*self.fields, "op", view["fingerprint"])
        self.assertEqual(receipt, core.derived_lookup(self.root, self.config, self.actor, "op"))
        fields = (*self.fields[:-1], ["method"])
        with self.assertRaises(ValueError):
            core.derived_create(*fields, "op", view["fingerprint"])

    def test_org_registry_preserves_old_table_and_new_reader_checks_identity(self):
        path = self.root / "profiles/registry.org"
        original = "* Ordinary\n| =Parent= | [[file:Parent/INDEX.org][Owner]] |\n"
        core.atomic(path, original)
        self.config.update(registry="profiles/registry.org", registry_format="org")
        self.commit()
        self.assertTrue(path.read_text().startswith(original))
        self.assertIn("| Duplicate | =Child= |", path.read_text())
        self.assertNotIn("| =Child= | [[file:Child/INDEX.org][Profile]]", path.read_text())
        relation = self.root / "profiles/Child/relation.json"
        value = json.loads(relation.read_text())
        value["source"] = "Unrelated"
        core.write_json(relation, value)
        with self.assertRaisesRegex(ValueError, "durable"):
            core.profile_recovery(self.root, self.config, self.child)
        # Registration metadata stays usable without reading another Profile's
        # records. Exact selected recovery reports the corrupt relation.
        self.assertIn(self.source, core.visible_profiles(self.root, self.config))

    def test_cancel_stale_prepared_preserves_owned_bytes_and_reopens_name(self):
        view = core.derived_preview(*self.fields)
        with mock.patch.object(self.helper, "publish_registry", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                core.derived_create(*self.fields, "op", view["fingerprint"])
        core.atomic(self.root / self.seed, "* Method\nCurrent rule")
        with self.assertRaisesRegex(ValueError, "derived-cancel"):
            core.derived_create(*self.fields, "op", view["fingerprint"])
        fields = (core._api(), self.root, self.config, self.thread, self.actor, "op", view["fingerprint"])
        receipt = self.helper.cancel(*fields)
        self.assertEqual("CANCELLED", receipt["state"])
        self.assertEqual(receipt, self.helper.cancel(*fields))
        new_view = core.derived_preview(*self.fields)
        result = core.derived_create(*self.fields, "replacement", new_view["fingerprint"])
        self.assertEqual("COMMITTED", result["state"])
        self.assertEqual("CANCELLED", core.derived_lookup(self.root, self.config, self.actor, "op")["state"])
        self.assertIn("Current rule", (self.root / "profiles/Child/seed/method.org").read_text())

    def test_changed_preview_and_preexisting_name(self):
        view = core.derived_preview(*self.fields)
        core.atomic(self.root / self.seed, "* Method\nDifferent rule")
        with self.assertRaisesRegex(ValueError, "fresh preview"):
            core.derived_create(*self.fields, "op", view["fingerprint"])
        view = core.derived_preview(*self.fields)
        (self.root / "profiles/Child").mkdir()
        with self.assertRaises(ValueError):
            core.derived_create(*self.fields, "op", view["fingerprint"])
        self.assertEqual([], list((self.root / "profiles/Child").iterdir()))

    def context(self, request, choices, thread=None, budget=8192):
        return core.derived_context(self.root, self.config, thread or self.child_thread, self.actor,
                                    self.child, request, choices, budget)

    def test_live_context_budget_changed_edition_revocation_and_archive(self):
        self.kind = "branch"
        self.permissions()
        self.commit()
        real_component = core.component
        projection = mock.Mock()
        projection.verify_admission.return_value = True
        def admitted(name):
            return projection if name == "branch_runtime" else real_component(name)
        with mock.patch.object(core, "component", side_effect=admitted):
            core.bind(self.root, self.config, self.child_thread, self.child, "select")
            self.assertEqual("over_budget", self.context("small", ["method"], budget=1)["items"][0]["status"])
            first = self.context("one", ["method", "withheld"])
            self.assertFalse(first["complete"])
            self.assertNotIn("private body", first["items"][0]["text"])
            self.assertEqual("withheld", first["items"][1]["status"])
            core.atomic(self.root / self.seed, "* Method\nNew rule\n")
            next_result = self.context("two", ["method"])
            self.assertEqual("one", next_result["changed_editions"][0]["previous_request"])
            self.assertIn("New rule", next_result["items"][0]["text"])
            self.assertEqual(next_result, self.context("two", ["method"]))
            self.data["grants"].pop(0)
            self.save_policy()
            self.assertTrue(self.context("three", ["reference"])["fresh_context_required"])
            core.bind(self.root, self.config, "fresh", self.child, "select")
            self.assertTrue(self.context("four", ["reference"], thread="fresh")["complete"])
            core.write_json(self.root / "profiles/Child/disposition.json", {"status": "ARCHIVED"})
            with self.assertRaises(ValueError):
                self.context("five", ["reference"], thread="fresh")
            self.assertEqual("ARCHIVED", core.profile_recovery(self.root, self.config, self.child)["relation"]["status"])
            self.assertTrue(projection.verify_admission.called)

    def test_cli_separate_process_race_and_source_binding(self):
        command = [sys.executable, "-B", str(SCRIPTS / "session_protocols.py"), "--workspace", str(self.root)]
        scope = ["--thread", self.thread, "--principal", self.actor, "--source", self.source, "--child", self.child,
                 "--kind", self.kind, "--select", "method"]
        view = json.loads(subprocess.check_output([*command, "derived-preview", *scope]))
        attempts = [subprocess.Popen([*command, "derived-create", *scope, "--operation", op, "--fingerprint",
                                      view["fingerprint"]], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    for op in ("op-1", "op-2")]
        results = [(p.communicate(timeout=10), p.returncode) for p in attempts]
        self.assertEqual([0, 3], sorted(code for _, code in results), results)
        self.assertEqual(self.source, core.bound(self.root, self.config, self.thread)["profile"])

    def test_one_use_not_inherited_and_unscoped_runtime_does_not_bind(self):
        self.kind = "branch"
        self.permissions()
        self.data["grants"][0]["one_use"] = True
        self.save_policy()
        self.assertEqual("omit", core.derived_preview(*self.fields)["items"][0]["action"])
        self.commit()
        with self.assertRaises((ValueError, OSError)):
            core.bind(self.root, self.config, self.child_thread, self.child, "select")
        self.assertIsNone(core.bound(self.root, self.config, self.child_thread))
        with self.assertRaises(ValueError):
            core.selected_recovery(self.root, self.config, self.child, "select")


if __name__ == "__main__":
    unittest.main()
