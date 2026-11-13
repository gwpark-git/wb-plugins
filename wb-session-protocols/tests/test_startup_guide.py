"""Local guide/launcher behavior; native model requests are never submitted."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
import session_protocols as core
import launch_codex as launcher
import render_startup_guide as guide


class Tty(io.StringIO):
    def isatty(self):
        return True


class StartupGuideTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="startup-guide-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = {"schema": "agent-plugins.session-protocols.config.v1",
                       "registry": "records/profiles.json", "bindings": "records/bindings.json",
                       "profiles_root": "records/profiles", "state_root": ".codex/session-protocols",
                       "enabled_features": ["profile_gate", "startup_summary"],
                       "excluded_paths": ["excluded"], "startup_guide": "overview.json"}
        core.write_json(self.root / core.CONFIG, self.config)
        for name in ("beta", "alpha"):
            core.bind(self.root, self.config, name + "-thread", name, "Synthetic new " + name, True)
        self.data = {"schema": guide.GUIDE_SCHEMA, "title": "Synthetic session guide",
                     "profiles": {"alpha": {"objectives": [{"text": "Parser work", "path": "records"}],
                         "last_records": [{"date": "2026-11-11", "text": "Curated decision", "path": "records"}]},
                         "unregistered_private_profile": {"notification": "MUST NOT DISPLAY"}}}
        core.write_json(self.root / "overview.json", self.data)

    def test_guide_lists_live_registry_and_curated_notes_without_reading_owner_records(self):
        for item in core.profiles(self.root, self.config).values():
            owner = self.root / item["entry"]
            owner.write_text("Private handoff contents MUST NOT DISPLAY")
            (owner.parent / "SESSION_RECORDS.json").write_text("Invalid JSON; must not be opened")
        allowed = {self.root / core.CONFIG, self.root / self.config["registry"], self.root / "overview.json"}
        original = Path.read_text
        def restricted(path, *args, **kwargs):
            self.assertIn(path, allowed)
            return original(path, *args, **kwargs)
        with mock.patch.object(Path, "read_text", restricted):
            result = guide.render(self.root)
        self.assertLess(result.index("alpha —"), result.index("beta —"))
        self.assertIn("Parser work", result)
        self.assertIn("2026-11-11: Curated decision", result)
        self.assertNotIn("MUST NOT DISPLAY", result)

    def test_new_profile_is_listed_without_regenerating_curated_data(self):
        original = (self.root / "overview.json").read_bytes()
        core.bind(self.root, self.config, "gamma-thread", "gamma", "Synthetic gamma", True)
        self.assertIn("gamma —", guide.render(self.root))
        self.assertEqual(original, (self.root / "overview.json").read_bytes())

    def test_missing_route_is_explicit_instead_of_inventing_recovery(self):
        entry = self.root / core.profiles(self.root, self.config)["alpha"]["entry"]
        entry.unlink()
        self.assertIn("alpha/INDEX.org [missing]", guide.render(self.root))

    def test_excluded_and_escaping_curated_paths_are_rejected(self):
        for route in ("excluded/private.org", "../outside.org"):
            with self.subTest(route=route):
                self.data["profiles"]["alpha"]["objectives"][0]["path"] = route
                core.write_json(self.root / "overview.json", self.data)
                with self.assertRaises(ValueError):
                    guide.render(self.root)

    def test_terminal_controls_and_oversized_data_are_rejected(self):
        for title in ("Bad\033[2J", "Bad\x9b2J", "x" * 161):
            with self.subTest(title=repr(title)):
                self.data["title"] = title
                core.write_json(self.root / "overview.json", self.data)
                with self.assertRaises(ValueError):
                    guide.render(self.root)
        (self.root / "overview.json").write_text(" " * 262145)
        with self.assertRaisesRegex(ValueError, "256 KiB"):
            guide.render(self.root)

    def run_launcher(self, args, *, tty=True, renderer=None, stream=None, exec_side_effect=None):
        output = stream if stream is not None else Tty() if tty else io.StringIO()
        errors = io.StringIO()
        target = str(Path(sys.executable).resolve())
        with mock.patch.object(launcher.Path, "cwd", return_value=self.root), \
             mock.patch.object(launcher.sys, "stdin", Tty() if tty else io.StringIO()), \
             mock.patch.object(launcher.sys, "stdout", output), \
             mock.patch.object(launcher.sys, "stderr", errors), \
             mock.patch.object(launcher.os, "execv", side_effect=exec_side_effect) as execute:
            if renderer:
                with mock.patch.object(launcher.subprocess, "run", side_effect=renderer):
                    launcher.launch(self.root, args, target)
            else:
                launcher.launch(self.root, args, target)
        return output.getvalue(), errors.getvalue(), execute.call_args.args[1][1:]

    def test_guide_is_written_and_flushed_before_nonreturning_native_exec(self):
        class NativeEntered(BaseException):
            """A successful exec replaces the caller rather than returning."""

        class BufferedTty(Tty):
            def __init__(self):
                super().__init__()
                self.write_revision = 0
                self.flush_revision = 0
                self.flushed_text = ""
                self.events = []

            def write(self, text):
                if text:
                    self.write_revision += 1
                    self.events.append("write")
                return super().write(text)

            def flush(self):
                self.flush_revision = self.write_revision
                self.flushed_text = self.getvalue()
                self.events.append("flush")
                return super().flush()

        output = BufferedTty()

        def enter_native(_native, _argv):
            output.events.append("exec")
            self.assertEqual(output.write_revision, output.flush_revision,
                             "The last guide write must be flushed before native execution")
            self.assertIn("Synthetic session guide", output.flushed_text,
                          "The guide must be visible before native execution")
            raise NativeEntered()

        with self.assertRaises(NativeEntered):
            self.run_launcher([], stream=output, exec_side_effect=enter_native)
        self.assertEqual("exec", output.events[-1])

    def test_guide_preserves_native_arguments_without_duplicate_inline_option(self):
        args = ["-c", "features.example=true", "--no-daemon"]
        output, errors, forwarded = self.run_launcher(args)
        self.assertIn("Synthetic session guide", output)
        self.assertFalse(errors)
        self.assertEqual(["--no-alt-screen", *args], forwarded)
        self.assertFalse(any("hooks.state" in arg for arg in forwarded))
        output, _, forwarded = self.run_launcher(["--no-alt-screen"])
        self.assertTrue(output)
        self.assertEqual(["--no-alt-screen"], forwarded)

    def test_piped_noninteractive_unknown_and_unrelated_invocations_pass_unchanged(self):
        cases = [["--help"], ["--version"], ["exec", "task"], ["-c", "x=true", "plugin", "list"],
                 ["--new-unknown-option"], ["--remote", "ws://localhost:1"], ["--worktree"],
                 ["-C", str(self.root.parent)]]
        for args in cases:
            with self.subTest(args=args):
                output, errors, forwarded = self.run_launcher(args)
                self.assertFalse(output)
                self.assertFalse(errors)
                self.assertEqual(args, forwarded)
        output, errors, forwarded = self.run_launcher([], tty=False)
        self.assertFalse(output)
        self.assertFalse(errors)
        self.assertEqual([], forwarded)

    def test_nested_configured_workspace_does_not_get_parent_guide(self):
        nested = self.root / "nested"
        core.write_json(nested / core.CONFIG, self.config)
        output, errors, forwarded = self.run_launcher(["-C", str(nested)])
        self.assertFalse(output)
        self.assertFalse(errors)
        self.assertEqual(["-C", str(nested)], forwarded)

    def test_excluded_subtree_does_not_get_parent_profile_guide(self):
        excluded = self.root / "excluded"
        excluded.mkdir()
        args = ["-C", str(excluded)]
        output, errors, forwarded = self.run_launcher(args)
        self.assertFalse(output)
        self.assertFalse(errors)
        self.assertEqual(args, forwarded)

    def test_missing_invalid_and_timed_out_guide_fall_back_without_inline_override(self):
        for body in (None, "not JSON"):
            with self.subTest(guide=body):
                path = self.root / "overview.json"
                path.unlink(missing_ok=True)
                if body:
                    path.write_text(body)
                output, errors, forwarded = self.run_launcher(["--no-daemon"])
                self.assertFalse(output)
                self.assertIn("continuing to Codex", errors)
                self.assertEqual(["--no-daemon"], forwarded)
        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("renderer", 5)
        output, errors, forwarded = self.run_launcher([], renderer=timeout)
        self.assertFalse(output)
        self.assertIn("continuing to Codex", errors)
        self.assertEqual([], forwarded)

    def test_explicit_cd_and_interactive_resume_fork_are_recognized(self):
        sub = self.root / "sub"
        sub.mkdir()
        for args in (["-C", "sub"], ["--cd=sub"], ["-Csub"], ["resume", "--last"], ["fork", "id"]):
            with self.subTest(args=args):
                expected = sub if "sub" in " ".join(args) else self.root
                self.assertEqual(expected, launcher.interactive_target(args, self.root))
        self.assertEqual(self.root, launcher.interactive_target(["-c", "exec", "--", "prompt"], self.root))

    def test_recursion_is_an_explicit_error(self):
        with mock.patch.object(launcher.sys, "argv", [sys.executable]), self.assertRaisesRegex(SystemExit, "resolves to this launcher"):
            launcher.launch(self.root, [], sys.executable)


if __name__ == "__main__":
    unittest.main()
