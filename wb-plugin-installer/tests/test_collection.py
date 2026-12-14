"""Inert collection fixtures. The native view is supplied as data."""
from argparse import Namespace
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
if sys.version_info >= (3, 11):
    import collection
    import collection_graph
    from collection_scan import CATALOG, ESSENTIAL, SCOPES, SESSION, selection


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@unittest.skipUnless(sys.version_info >= (3, 11), "collection commands require Python 3.11")
class CollectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.plugins, self.templates, self.apps = [self.base / k for k in SCOPES]
        self.home, self.space = self.base / "native", self.base / "project"
        self.home.mkdir()
        self.space.mkdir()
        plugins = []
        for name in (*ESSENTIAL, "wb-example"):
            base = self.plugins / name
            plugins.append(dict(name=name, source=dict(source="local", path="./" + name)))
            for key in ("plugin.json", ".codex-plugin/plugin.json"):
                put(base / key, dict(name=name, version="1.0.0"))
            put(base / "skills/folder/SKILL.md", "---\nname: " + name[3:] + "-task\n---\nTest")
            put(base / "scripts/never.py", "raise RuntimeError('Do not run candidates.')")
            if name == SESSION:
                put(base / "hooks/hooks.json", {"hooks": {}})
                for leaf in ("install", "session_protocols"):
                    put(base / ("scripts/" + leaf + ".py"), "raise RuntimeError")
        put(self.plugins / CATALOG, dict(name="wb-plugins", plugins=plugins))
        put(self.templates / "templates.json", dict(schema="wb.templates.catalog.v1", version="1.0.0",
            templates=[{"id": k, "path": k} for k in ("ontology", "other")]))
        put(self.templates / "ontology/practice.md", "Example")
        for name in ("ontology", "other"):
            put(self.templates / name / "README.md", "Example")
        put(self.apps / "applications.json", dict(schema="wb.public-applications.catalog.v1",
            applications=[{"id": "wb-client", "path": "wb-client", "documented_version": "1.0.0"}],
            local_candidates=[dict(id="wb-notebook", path="wb-notebook", required_client="1.0.0",
                                   templates_collection="1.0.0")]))
        for name in ("wb-notebook", "wb-client"):
            put(self.apps / name / "README.md", "Example")
        put(self.apps / "wb-client/pyproject.toml", '[project]\nversion = "1.0.0"')
        put(self.apps / "wb-notebook/interface-guide/examples/reading.html", "<p>Example</p>")
        self.args = Namespace(root=self.apps, scope=SCOPES[-1], mode="minimum", exclude=[], plugins=None,
                              templates=None, command="doctor", json=True, summary="unknown",
                              connection="unknown", codex_home=self.home, workspace=self.space,
                              codex=None, session_plan=None, graph=None)

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-IB", str(SCRIPTS / "plugin_installer.py"), *map(str, args)],
                              cwd=self.base, capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return json.loads(proc.stderr if expected == 1 else proc.stdout)

    def setup_receiver(self):
        lines = ['model = "private-fixture"', '[marketplaces.wb-plugins]', 'source_type = "local"',
                 "source = " + json.dumps(str(self.plugins))]
        self.observed = {}
        for name in ESSENTIAL:
            lines += [f'[plugins."{name}@wb-plugins"]', "enabled = true"]
            shutil.copytree(self.plugins / name, self.cache(name))
            skills = [name + ":" + name[3:] + "-task"]
            self.observed[name] = dict(version="1.0.0", installed=True, enabled=True,
                                       skills=skills, visible_skills=skills, hook_entries=0)
        put(self.home / "config.toml", "\n".join(lines))
        put(self.space / ".codex/session-protocols.json", dict(schema="agent-plugins.session-protocols.config.v1",
            enabled_features=collection.FEATURES, startup_guide=".codex/guide.json"))
        put(self.space / ".codex/guide.json", dict(schema="agent-plugins.startup-guide.v1",
                                                  profiles={"private-name": {}}))

    def cache(self, name):
        return self.home / "plugins/cache/wb-plugins" / name / "1.0.0"

    def report(self, rc=0, native=True):
        self.args.codex = self.base / "reviewed" if native else None
        with contextlib.redirect_stdout(io.StringIO()) as buf, patch("collection_native.observe",
                  return_value=getattr(self, "observed", {})) as observe:
            status = collection.run(self.args)
        out = buf.getvalue()
        self.assertNotIn("private-", out)
        self.assertEqual(status, rc, json.loads(out)["findings"])
        if not native:
            observe.assert_not_called()
        return json.loads(out)

    def test_all_scopes_and_modes_drive_the_real_inventory(self):
        for i, root in enumerate((self.plugins, self.templates, self.apps)):
            for mode in ("minimum", "normal"):
                args = ["--mode", mode, "--scope", SCOPES[i]]
                info = self.cli("start", "--root", root, *args, "--json")
                self.assertEqual(info["collections"], list(SCOPES[:i + 1]))
                self.assertEqual(len(info["plugins"]), 4 if mode == "minimum" else 5)
                for key in ("templates", "applications"):
                    if key in info:
                        self.assertEqual(len(info[key]), 1 if mode == "minimum" else 2)
                batch = self.cli("inventory", "--collection", root, *args)
                self.assertEqual([x["name"] for x in batch["packages"]], info["handoff"]["declarative"])
                self.assertNotIn(SESSION, info["handoff"]["declarative"])
        self.cli("inventory", "--source", self.plugins / SESSION, expected=1)
        self.cli("start", "--root", self.apps, "--scope", "wb-applications", expected=1)

    def test_requires_an_unambiguous_lower_scope(self):
        other = self.base / "wb-plugins-public"
        self.plugins.rename(other)
        self.assertEqual(selection(self.args)[1][SCOPES[0]], other)
        self.plugins.mkdir()
        with self.assertRaisesRegex(ValueError, "unique"):
            selection(self.args)
        self.args.plugins = other
        self.assertFalse(selection(self.args)[0]["findings"])
        self.templates.rename(self.base / "missing")
        with self.assertRaisesRegex(ValueError, "wb-templates"):
            selection(self.args)

    def test_wrong_version_unlisted_and_changed_selector(self):
        for name in ("wb-example", "wb-plugin-installer"):
            put(self.plugins / name / "plugin.json", dict(name=name, version="1.0.1"))
        self.assertEqual(len(selection(self.args)[0]["findings"]), 1)
        self.args.mode = "normal"
        put(self.plugins / "wb-local/plugin.json", {})
        put(self.plugins / "wb-user-profile/skills/folder/SKILL.md", "missing name")
        self.assertEqual(len(selection(self.args)[0]["findings"]), 4)
        self.cli("inventory", "--collection", self.apps, "--scope", self.args.scope, "--mode", "normal", expected=1)

    def test_block_incomplete_client_and_preserve_minimum(self):
        (self.apps / "wb-client/pyproject.toml").unlink()
        self.assertFalse(selection(self.args)[0]["findings"])
        self.args.mode = "normal"
        self.assertTrue(any(f["component"] == "wb-client" for f in selection(self.args)[0]["findings"]))

    def test_refuse_links_external_paths_and_explicit_exclusions(self):
        self.args.exclude = [self.templates]
        with self.assertRaises(ValueError):
            selection(self.args)
        self.args.exclude = []
        entry = self.templates / "ontology/practice.md"
        entry.unlink()
        entry.symlink_to(self.apps / "applications.json")
        self.assertTrue(selection(self.args)[0]["findings"])
        app = read(self.apps / "applications.json")
        app["local_candidates"][0]["path"] = "../outside"
        put(self.apps / "applications.json", app)
        self.assertEqual(len(selection(self.args)[0]["findings"]), 2)

    def test_manifest_membership_digest_and_missing_evidence(self):
        for leaf in ("new", "changed", "omitted"):
            with self.subTest(leaf=leaf):
                path = self.plugins / "wb-user-profile/scripts/never.py"
                pins = [{"path": f.relative_to(self.plugins).as_posix(), "bytes": f.stat().st_size,
                         "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
                        for f in self.plugins.rglob("*") if f.is_file() and f.name != "PUBLIC_MANIFEST.json"]
                manifest = dict(schema="wb.plugins.public-source.v1",
                                packages={x: "1.0.0" for x in (*ESSENTIAL, "wb-example")}, files=pins)
                put(self.plugins / "PUBLIC_MANIFEST.json", manifest)
                self.assertFalse(selection(self.args)[0]["findings"])
                if leaf == "new":
                    put(path.with_suffix(".extra"), "unexpected")
                elif leaf == "changed":
                    put(path, "changed")
                else:
                    path.unlink()
                self.assertTrue(selection(self.args)[0]["findings"])

    def test_offline_never_claims_discovery_or_reads_a_profile_into_the_report(self):
        self.setup_receiver()
        r = self.report(3, False)
        self.assertEqual(r["plugins"][SESSION]["state"], "unresolved")
        self.assertEqual(r["startup"]["summary"], "unknown")
        self.assertEqual(r["startup"]["guide"], "present")
        self.assertNotIn("native", r["plugins"][SESSION])

    def test_missing_guide_summary_and_unbound_workspace(self):
        self.assertTrue(self.report(2, False)["findings"])
        self.setup_receiver()
        (self.space / ".codex/guide.json").unlink()
        self.args.summary = "missing"
        r = self.report(2)
        self.assertTrue(any("startup --thread" in x["action"] for x in r["findings"]))
        self.assertEqual(r["startup"]["guide"], "unknown")

    def test_same_version_but_altered_entry_and_workspace_override(self):
        self.setup_receiver()
        self.assertEqual(self.report()["status"], "observed")
        put(self.cache(SESSION) / "skills/folder/SKILL.md", "---\nname: session-protocols-task\n---\nchanged")
        r = self.report(2)
        self.assertEqual(r["plugins"][SESSION]["cache"]["different"], ["skills/folder/SKILL.md"])
        put(self.space / ".codex/config.toml", '[plugins."wb-user-profile@wb-plugins"]\nenabled = false')
        self.assertEqual(self.report(2)["plugins"]["wb-user-profile"]["configured"], [])

    def test_optional_runtime_uses_operator_path_and_does_not_infer_displays(self):
        self.setup_receiver()
        self.args.codex = Path("codex")
        with patch("collection_native.observe") as run:
            with self.assertRaisesRegex(ValueError, "absolute path"):
                collection.run(self.args)
            run.assert_not_called()
        self.args.summary = "seen"
        observed = self.report()
        self.assertEqual(observed["startup"]["summary"], "seen")
        self.assertEqual(observed["startup"]["connection"], "unknown")
        self.assertEqual(observed["startup"]["trust"], "not tested")

    def test_registration_cache_and_runtime_can_have_different_editions(self):
        self.setup_receiver()
        name = "wb-user-profile"
        second = self.cache(name).parent / "1.1.0"
        self.cache(name).rename(second)
        for key in ("plugin.json", ".codex-plugin/plugin.json"):
            put(second / key, dict(name=name, version="1.1.0"))
        self.observed[name]["version"] = "1.1.0"
        report = self.report(2)
        row = report["plugins"][name]
        self.assertEqual(row["registered"]["version"], row["version"])
        self.assertEqual(row["cache"]["version"], row["native"]["version"])
        self.assertNotEqual(row["cache"]["version"], row["version"])
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            collection.render(report)
        self.assertIn("cache 1.1.0  Codex 1.1.0", buf.getvalue())
        self.assertNotIn("unavailable", buf.getvalue())

    def test_owner_checks_follow_the_application_mode(self):
        for mode, needs_client in (("normal", True), ("minimum", False)):
            self.args.mode = mode
            info = selection(self.args)[0]
            owners = [item["owner"] for item in collection.owner_checks(info)]
            self.assertEqual("wb-client" in owners, needs_client)
            self.assertIn("wb-notebook", owners)
            self.assertIn("wb-templates", owners)
            self.assertIn(SESSION, owners)

    def test_graph_keeps_equal_names_and_findings_with_their_own_collection(self):
        for folder, group in ((self.templates, "templates"), (self.apps, "applications")):
            catalog = folder / (group + ".json")
            data = read(catalog)
            data[group].append(dict(id="wb-studio", path="wb-studio"))
            put(catalog, data)
        put(self.templates / "wb-studio/README.md", "Example")
        (self.apps / "wb-studio").symlink_to(self.templates / "wb-studio", target_is_directory=True)
        self.args.mode = "normal"
        report = selection(self.args)[0]
        _, records = collection_graph.project(report)
        ids = [row["id"] for group in ("items", "links", "questions") for row in records[group]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([f["entry_scope"] for f in report["findings"]], ["wb-applications"])
        states = {row["id"]: row["state"] for row in records["items"]}
        links = {row["id"]: row["object"] for row in records["links"]}
        for group, result in (("templates", "observed"), ("applications", "unresolved")):
            target = "entry." + group + ".wb-studio"
            self.assertEqual(states[target], result)
            self.assertEqual(links["include." + group + ".wb-studio"], target)
        (self.apps / "wb-studio").unlink()
        _, records = collection_graph.project(selection(self.args)[0])
        states = {row["id"]: row["state"] for row in records["items"]}
        self.assertEqual(states["entry.templates.wb-studio"], "observed")
        self.assertEqual(states["entry.applications.wb-studio"], "unavailable")

    def test_graph_keeps_both_missing_and_unknown_skill_evidence(self):
        self.setup_receiver()
        self.observed[SESSION]["visible_skills"] = []
        del self.observed["wb-user-profile"]["visible_skills"]
        self.args.graph = self.base / "new"
        report = self.report(2)
        records = read(self.args.graph / "records.json")
        states = {row["label"]: row["state"] for row in records["items"]}
        self.assertEqual(states["wb-session-protocols:session-protocols-task"], "unavailable")
        self.assertEqual(states["wb-user-profile:user-profile-task"], "unresolved")
        self.assertEqual(len(records["questions"]), 3)
        with self.assertRaises(FileExistsError):
            collection_graph.export(report, self.args.graph, [])
        with self.assertRaises(ValueError):
            collection_graph.export(report, self.plugins / "new", [self.plugins])

    def test_stale_plan_and_multiple_enabled_entries(self):
        self.setup_receiver()
        self.args.session_plan = self.base / "invalid"
        put(self.args.session_plan, {"plan_sha256": "bad"})
        config = self.home / "config.toml"
        put(config, config.read_text() + '\n[plugins."wb-user-profile@other"]\nenabled = true')
        errors = [x["finding"] for x in self.report(2)["findings"]]
        self.assertIn("multiple enabled selectors", errors)
        self.assertIn("setup plan does not match", errors)
