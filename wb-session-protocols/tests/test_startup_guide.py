"""Local guide/launcher behavior; native model requests are never submitted."""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock


PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
import session_protocols as core
import launch_codex as launcher
import profile_activity
import render_startup_guide as guide
from codex_loaded_threads import loaded_threads


class Tty(io.StringIO):
    def isatty(self):
        return True


class StartupGuideTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(guide, "loaded_threads", return_value=set()))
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

    def test_connection_guidance_is_last_and_rejects_terminal_controls(self):
        notice = "This connection opens the current workspace."
        cue = "Enter the Profile name you want to open."
        self.data["connection_guidance"] = [notice, cue]
        core.write_json(self.root / "overview.json", self.data)
        result = guide.render(self.root)
        self.assertEqual(result.splitlines()[-2:], [notice, cue])
        self.assertLess(result.index("Active Profiles"), result.index(notice))
        for invalid in ("not a list", [cue] * 5, [cue + "\x1b[2J"]):
            with self.subTest(invalid=invalid):
                self.data["connection_guidance"] = invalid
                core.write_json(self.root / "overview.json", self.data)
                with self.assertRaises(ValueError):
                    guide.render(self.root)

    def test_guide_reads_metadata_and_curated_notes_without_opening_owner_or_handoff(self):
        for item in core.profiles(self.root, self.config).values():
            owner = self.root / item["entry"]
            owner.write_text("Private handoff contents MUST NOT DISPLAY")
            (owner.parent / "SESSION_RECORDS.json").write_text("Invalid JSON; must not be opened")
        with mock.patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as reads, \
             mock.patch.object(profile_activity.os, "open", wraps=os.open) as opens, \
             mock.patch.object(guide, "process_scope", return_value="scope"):
            result = guide.render(self.root)
        self.assertEqual({self.root / core.CONFIG, self.root / self.config["registry"], self.root / "overview.json"},
                         {call.args[0] for call in reads.call_args_list})
        allowed_metadata = {"SESSION_RECORDS.json", "bindings.json", "startup-activity.json"}
        self.assertEqual(allowed_metadata, {call.args[0].name for call in opens.call_args_list})
        self.assertLess(result.index("alpha —"), result.index("beta —"))
        self.assertIn("Parser work", result)
        self.assertIn("2026-11-11: Curated decision", result)
        self.assertIn("Latest indexed checkpoint: metadata unavailable.", result)
        self.assertNotIn("MUST NOT DISPLAY", result)

    def test_newer_save_updates_guide_and_recovery_without_parking(self):
        def save(title):
            return core.save(self.root, self.config, "alpha-thread", "body.org", title)

        (self.root / "body.org").write_text("* Next actions\nPrivate decision body")
        first = save("A private title")
        checks = self.root / "checks.json"
        core.write_json(checks, {
            "verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
                             "startup_guide_available": True},
            "blocking_issues": [], "evidence_paths": ["body.org"], "ui_closure_requested": False,
        })
        core.park(self.root, self.config, "alpha-thread", first["receipt"], checks.name)
        parked = guide.render(self.root)
        self.assertRegex(parked, r"Latest indexed checkpoint: .* UTC \(PARKED\)")
        core.write_json(self.root / core.CONFIG, {**self.config, "hide_replayed_parking_notice": True})
        dates_only = guide.render(self.root)
        self.assertRegex(dates_only, r"Latest indexed checkpoint: .* UTC\n")
        self.assertNotIn("(PARKED)", dates_only)
        core.write_json(self.root / core.CONFIG, self.config)
        saved = save("Another private title")
        visible = guide.render(self.root)
        self.assertRegex(visible, r"Latest indexed checkpoint: .* UTC \(SAVED\)")
        self.assertNotIn("(PARKED)", visible)
        self.assertNotIn("private title", visible)
        self.assertNotIn("Private decision body", visible)
        self.assertEqual(saved["handoff_path"], core.startup(self.root, self.config, "alpha-thread")["handoff_path"])
        self.assertEqual("SAVED", core.startup(self.root, self.config, "alpha-thread")["record_state"])

    def test_recent_and_active_sections_deduplicate_and_drop_ended_views(self):
        for thread in ("alpha-second", "alpha-ended"):
            core.bind(self.root, self.config, thread, "alpha", "Explicit synthetic selection")
        bind_path = self.root / self.config["bindings"]
        bindings = core.bindings(self.root, self.config)
        for binding in bindings["bindings"].values():
            binding["confirmed_at_utc"] = "2026-11-24T17:40:00+00:00"
        core.write_json(bind_path, bindings)
        activity_file = profile_activity.activity_path(self.root, self.config)
        core.write_json(activity_file, {"schema": profile_activity.SCHEMA,
                        "sessions": {"open-1": {"thread_id": "alpha-thread", "observed_at_utc": "2026-11-25T16:30:00Z"},
                                     "open-2": {"thread_id": "alpha-second", "observed_at_utc": "2026-11-25T16:40:00Z"},
                                     "closed": {"thread_id": "alpha-ended", "observed_at_utc": "2026-11-25T17:30:00Z"}},
                        "last_used": {"alpha": "2026-11-25T17:30:00Z"}})
        with mock.patch.object(guide, "process_scope", return_value="scope"), \
             mock.patch.object(guide, "live_pid", side_effect=lambda identity, _: identity.startswith("open")):
            all_rows, rest = guide.render(self.root).split("Recently used Profiles")
        recent, active = rest.split("Active Profiles")
        self.assertIn("alpha —", all_rows)
        self.assertIn("beta — 2026-11-24 17:40:00 UTC", recent)
        self.assertNotIn("alpha", recent)
        self.assertEqual(1, active.count("alpha"))
        self.assertIn("alpha — last observed 2026-11-25 16:40:00 UTC", active)
        with mock.patch.object(guide, "process_scope", return_value="scope"), \
             mock.patch.object(guide, "live_pid", return_value=None):
            visible = guide.render(self.root)
        self.assertIn("alpha — 2026-11-25 17:30:00 UTC", visible)
        self.assertIn("No observed open Profiles.", visible)

    def test_local_server_activity_is_filtered_by_confirmed_binding(self):
        core.bind(self.root, self.config, "alpha-second", "alpha", "Explicit synthetic selection")
        bindings = core.bindings(self.root, self.config)
        bindings["schema"] = "consumer.custom-bindings.v1"
        core.write_json(self.root / self.config["bindings"], bindings)
        with mock.patch.object(guide, "loaded_threads", return_value={"alpha-thread", "alpha-second", "unrelated"}):
            _, rest = guide.render(self.root).split("Recently used Profiles")
        recent, active = rest.split("Active Profiles")
        self.assertIn("beta —", recent)
        self.assertNotIn("alpha", recent)
        self.assertEqual(1, active.count("alpha — loaded by local Codex"))
        self.assertNotIn("unrelated", active)
        with mock.patch.object(guide, "loaded_threads", side_effect=TimeoutError):
            visible = guide.render(self.root)
        self.assertIn("Activity status incomplete.", visible)
        self.assertNotIn("loaded by local Codex", visible)

    def test_local_server_query_uses_only_loaded_ids_and_paginates(self):
        home = self.root / "codex"
        endpoint = home / "app-server-control" / "app-server-control.sock"
        endpoint.parent.mkdir(parents=True)
        seen = []
        errors = []

        def serve(listener):
            try:
                with listener.accept()[0] as connection, connection.makefile("rb") as incoming:
                    connection.settimeout(2)
                    headers = {}
                    incoming.readline()
                    while (line := incoming.readline()) != b"\r\n":
                        name, value = line.split(b":", 1)
                        headers[name.lower()] = value.strip()
                    accept = base64.b64encode(hashlib.sha1(
                        headers[b"sec-websocket-key"] + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
                    connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: "
                                       + accept + b"\r\n\r\n")
                    replies = (
                        ("initialize", {}),
                        ("initialized", None),
                        ("thread/loaded/list", {"data": ["alpha-thread"], "nextCursor": "page-two"}),
                        ("thread/loaded/list", {"data": ["beta-thread"], "nextCursor": None}),
                    )
                    for method, data in replies:
                        opcode, length = incoming.read(2)
                        self.assertEqual(0x81, opcode)
                        self.assertTrue(length & 0x80)
                        length &= 0x7f
                        if length == 126:
                            length = int.from_bytes(incoming.read(2), "big")
                        mask = incoming.read(4)
                        payload = incoming.read(length)
                        message = json.loads(bytes(value ^ mask[i % 4] for i, value in enumerate(payload)))
                        self.assertEqual(method, message["method"])
                        seen.append(message)
                        if data is not None:
                            response = json.dumps({"id": message["id"], "result": data}).encode()
                            connection.sendall(bytes((0x81, len(response))) + response)
            except Exception as error:
                errors.append(error)

        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(endpoint))
            listener.listen(1)
            listener.settimeout(2)
            worker = threading.Thread(target=serve, args=(listener,))
            worker.start()
            try:
                with mock.patch.dict(os.environ, {"CODEX_HOME": str(home)}):
                    self.assertEqual({"alpha-thread", "beta-thread"}, loaded_threads())
            finally:
                worker.join(timeout=3)
        self.assertFalse(errors)
        self.assertEqual({"limit": 256}, seen[2]["params"])
        self.assertEqual({"limit": 256, "cursor": "page-two"}, seen[3]["params"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Requires Linux process identity")
    def test_hook_activity_requires_live_launcher_ancestry_and_expires_on_exit(self):
        script = """
import os, subprocess, sys
from profile_activity import LAUNCH_PROCESS, launch_identity
env = dict(os.environ, **{LAUNCH_PROCESS: launch_identity()})
subprocess.run([sys.executable, sys.argv[1], "hook"], input=sys.argv[2], text=True,
               env=env, check=True, capture_output=True)
print("ready", flush=True)
sys.stdin.read()
"""
        hook = {"cwd": str(self.root), "hook_event_name": "SessionStart", "session_id": "alpha-thread"}
        environment = dict(os.environ, PYTHONPATH=str(PACKAGE / "scripts"))
        with subprocess.Popen([sys.executable, "-c", script, str(PACKAGE / "scripts/session_protocols.py"),
                               json.dumps(hook)], env=environment, stdout=subprocess.PIPE, stdin=subprocess.PIPE,
                              text=True) as process:
            try:
                self.assertEqual("ready\n", process.stdout.readline())
                self.assertRegex(guide.render(self.root), r"alpha — last observed .* UTC")
            finally:
                process.communicate(timeout=5)
        self.assertEqual(0, process.returncode)
        self.assertIn("No observed open Profiles.", guide.render(self.root))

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
             mock.patch.object(launcher.os, "execve", side_effect=exec_side_effect) as execute:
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

        def enter_native(_native, _argv, _environment):
            output.events.append("exec")
            self.assertEqual(output.write_revision, output.flush_revision,
                             "The last guide write must be flushed before native execution")
            self.assertIn("Synthetic session guide", output.flushed_text,
                          "The guide must be visible before native execution")
            raise NativeEntered()

        with self.assertRaises(NativeEntered):
            self.run_launcher([], stream=output, exec_side_effect=enter_native)
        self.assertEqual("exec", output.events[-1])

    def test_explicit_fresh_profile_choice_consumes_only_the_launcher_option(self):
        args = ["--dangerously-bypass-approvals-and-sandbox", "--wb-profile-choice"]
        output, errors, forwarded = self.run_launcher(args)
        self.assertIn("Synthetic session guide", output)
        self.assertFalse(errors)
        self.assertEqual(["--no-alt-screen", args[0]], forwarded)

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
