"""Exercise managed selection, kernel peer credentials and real HTTP on a Unix socket."""

import http.server
import io
import json
import os
from pathlib import Path
import socket
import socketserver
import sys
import tempfile
import threading
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import codex_entrypoint
import launch_codex
import managed_main_entry
import session_protocols as core


THREAD = "00000000-0000-4000-8000-000000000001"
SESSION = "00000000-0000-4000-8000-000000000002"
OLD = "00000000-0000-4000-8000-000000000003"
OTHER = "00000000-0000-4000-8000-000000000004"


class ManagedMainTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.path = self.base / "gateway.sock"
        self.workspace = self.base / "research"
        self.workspace.mkdir()
        self.state = self.base / "entrypoint.json"
        self.registration = {"profile": "study", "thread": THREAD, "socket": str(self.path),
                             "peer_uid": os.getuid(), "previous_threads": [OLD]}
        self.recovery = {"state": "READY", "profile": "study", "owner_path": "profiles/study/INDEX.org",
                         "handoff_path": "profiles/study/packet/HANDOFF.org"}
        self.reply = {"profile": "study", "thread": THREAD, "session": SESSION,
                      "activation": 2, "recovery": self.recovery}
        self.requests = []
        self.status = 200
        # The unprivileged unit fixture uses its own real kernel peer credentials.
        # Distinct client and broker UIDs are exercised by the deployment PTY check.
        self.client_uid = mock.patch.object(managed_main_entry.os, "geteuid", return_value=os.getuid() + 1)
        self.client_uid.start()
        self.addCleanup(self.client_uid.stop)

    def start_gateway(self):
        fixture = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                fixture.requests.append(self.path)
                data = json.dumps(fixture.reply).encode()
                self.send_response(fixture.status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        server = socketserver.UnixStreamServer(str(self.path), Handler)
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

    def test_selects_only_normal_preselected_entry_and_explicit_matching_resume(self):
        def selects(args):
            return launch_codex.selects_main(launch_codex.interactive_arguments(args, self.workspace),
                                             "managed_main", self.registration)

        for args in ([], ["--dangerously-bypass-approvals-and-sandbox"], ["-C", ".", "resume", THREAD],
                     ["--no-daemon", "--no-alt-screen"]):
            self.assertTrue(selects(args))
        for args in (["resume"], ["resume", "--last"], ["resume", OTHER], ["fork", OTHER], ["my prompt"],
                     ["-m", "test"], ["--", "--wb-profile-choice"], ["--wb-profile-choice"]):
            self.assertFalse(selects(args))
        for args in (["resume", OLD], ["resume", THREAD, "prompt"], ["-m", "test", "resume", THREAD],
                     ["--wb-profile-choice", "resume", THREAD]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                selects(args)

    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED"), "Linux peer credentials")
    def test_reads_real_gateway_and_emits_only_validated_recovery_fields(self):
        self.start_gateway()
        self.recovery["next"] = "private semantic content"
        argv, summary = managed_main_entry.main_entry(self.registration)
        self.assertEqual(["/main"], self.requests)
        self.assertEqual(["--no-alt-screen", "--remote", "unix://" + str(self.path), "resume", THREAD], argv)
        for value in ("study", "activation 2", THREAD, SESSION, self.recovery["owner_path"], self.recovery["handoff_path"]):
            self.assertIn(value, summary)
        self.assertNotIn(self.recovery["next"], summary)
        self.status = 403
        with self.assertRaisesRegex(ValueError, "403"):
            managed_main_entry.main_entry(self.registration)

    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED"), "Linux peer credentials")
    def test_closed_mismatched_malformed_and_oversized_recovery_fail(self):
        self.start_gateway()
        for target, key, wrong in ((self.reply, "activation", True), (self.reply, "profile", "other"),
                                  (self.reply, "thread", OTHER), (self.reply, "session", "bad"),
                                  (self.recovery, "state", "PARKED"), (self.recovery, "profile", "other"),
                                  (self.recovery, "owner_path", "/secret"), (self.recovery, "handoff_path", "../outside"),
                                  (self.recovery, "handoff_path", "profiles/other/packet"),
                                  (self.recovery, "handoff_path", "profiles/study/esc\033"),
                                  (self.recovery, "receipt_path", "other/receipt.json"),
                                  (self.recovery, "extra", "x" * (managed_main_entry.MAX_REPLY + 1))):
            with self.subTest(key=key, size=len(str(wrong))), mock.patch.dict(target, {key: wrong}), self.assertRaises(ValueError):
                managed_main_entry.main_entry(self.registration)

    def test_gateway_must_use_a_different_uid_from_the_client(self):
        with mock.patch.object(os, "geteuid", return_value=os.getuid()), self.assertRaisesRegex(ValueError, "client UID"):
            managed_main_entry.main_entry(self.registration)

    def test_writable_socket_directory_and_symlink_refused_before_connect(self):
        self.start_gateway()
        link = self.base / "other.sock"
        link.symlink_to(self.path)
        with self.assertRaisesRegex(ValueError, "protected Unix socket"):
            managed_main_entry.main_entry({**self.registration, "socket": str(link)})
        self.base.chmod(0o777)
        self.addCleanup(self.base.chmod, 0o700)
        with self.assertRaisesRegex(ValueError, "operator-protected"):
            managed_main_entry.main_entry(self.registration)
        self.assertFalse(self.requests)

    def test_registration_requires_operator_storage_outside_workspace(self):
        path = self.workspace / "route.json"
        path.write_text("{}")
        with self.assertRaisesRegex(ValueError, "outside the workspace"):
            managed_main_entry.checked_registration(path, self.workspace)
        self.state.write_text("{}")
        self.state.chmod(0o666)
        with self.assertRaisesRegex(ValueError, "protected"):
            managed_main_entry.checked_registration(self.state, self.workspace)

    def test_unavailable_workspace_guide_never_falls_back_to_native(self):
        state = {"workspaces": {str(self.workspace): {"managed_main": self.registration}},
                 "sandbox_name": "fixture", "native_executable": str(Path(sys.executable).resolve())}
        self.state.write_text(json.dumps(state))
        with mock.patch.object(launch_codex, "checked_registration"), mock.patch.dict(os.environ, SANDBOX_NAME="fixture"), \
             mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(sys.stdout, "isatty", return_value=True), \
             mock.patch.object(launch_codex.os, "execve") as execute, self.assertRaisesRegex(ValueError, "startup guide"):
            launch_codex.launch(self.workspace, ["-C", str(self.workspace)], sys.executable, self.state,
                                managed_main_entry.route_digest(state["workspaces"][str(self.workspace)]))
        execute.assert_not_called()

    def ordinary_fixture(self, save=True):
        config = {"schema": "agent-plugins.session-protocols.config.v1", "registry": "records/profiles.json",
                  "bindings": "records/bindings.json", "profiles_root": "records/profiles", "state_root": ".state",
                  "enabled_features": ["profile_gate", "startup_summary"], "startup_guide": "guide.json"}
        core.write_json(self.workspace / core.CONFIG, config)
        core.write_json(self.workspace / "guide.json", {"schema": "agent-plugins.startup-guide.v1",
                                                      "title": "Client guide", "profiles": {}})
        core.bind(self.workspace, config, THREAD, "study", "Selected for this fixture", True)
        if save:
            (self.workspace / "notes.org").write_text("Checkpoint")
            core.save(self.workspace, config, THREAD, "notes.org", "Checked handoff")
        ordinary = {"profile": "study", "thread": THREAD, "session": THREAD}
        state = {"schema": codex_entrypoint.SCHEMA, "sandbox_name": "fixture", "native_executable": str(Path(sys.executable).resolve()),
                 "workspaces": {str(self.workspace): {"runtime": str(SCRIPTS), "ordinary_main": ordinary}}}
        self.state.write_text(json.dumps(state))
        return config, ordinary, state

    def test_ordinary_entry_checks_real_saved_handoff_and_preserves_native_bootstrap_flags(self):
        config, ordinary, state = self.ordinary_fixture()
        digest = managed_main_entry.route_digest(state["workspaces"][str(self.workspace)])
        output = io.StringIO()
        args = ["resume", THREAD, "--dangerously-bypass-approvals-and-sandbox", "-C", str(self.workspace)]
        with mock.patch.object(launch_codex, "checked_registration"), mock.patch.dict(os.environ, SANDBOX_NAME="fixture"),              mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(sys, "stdout", output),              mock.patch.object(output, "isatty", return_value=True), mock.patch.object(launch_codex.os, "execve") as execute:
            launch_codex.launch(self.workspace, args, sys.executable, self.state, digest)
            self.assertEqual(["--no-alt-screen", *args], execute.call_args.args[1][1:])
            self.assertIn("Client guide", output.getvalue())
            self.assertIn("Ordinary Main Profile: study", output.getvalue())
            self.assertIn(core.startup(self.workspace, config, THREAD)["handoff_path"], output.getvalue())
            execute.reset_mock()
            with self.assertRaisesRegex(ValueError, "registration changed"):
                launch_codex.launch(self.workspace, args, sys.executable, self.state, "obsolete")
            handoff = self.workspace / core.startup(self.workspace, config, THREAD)["handoff_path"]
            handoff.write_text("Changed after save")
            with self.assertRaisesRegex(ValueError, "Handoff changed"):
                launch_codex.launch(self.workspace, args, sys.executable, self.state, digest)
            execute.assert_not_called()

    def test_ordinary_dispatch_selects_main_only_on_explicit_matching_resume(self):
        _, _, state = self.ordinary_fixture()
        digest = managed_main_entry.route_digest(state["workspaces"][str(self.workspace)])
        opts = ["-C", str(self.workspace), "--dangerously-bypass-approvals-and-sandbox"]
        with mock.patch.object(codex_entrypoint, "checked_registration"), \
             mock.patch.dict(os.environ, SANDBOX_NAME="fixture"), \
             mock.patch.object(sys.stdin, "isatty", return_value=True), \
             mock.patch.object(sys.stdout, "isatty", return_value=True), \
             mock.patch.object(codex_entrypoint.os, "execv") as execute:
            for arguments in (opts, [*opts, "--wb-profile-choice"], ["resume", OTHER, *opts]):
                execute.reset_mock()
                codex_entrypoint.dispatch(self.state, arguments)
                forwarded = execute.call_args_list[0].args[1]
                self.assertNotIn("--selected-registration", forwarded)
                self.assertEqual(arguments, forwarded[forwarded.index("--") + 1:])
            args = ["resume", THREAD, *opts]
            execute.reset_mock()
            codex_entrypoint.dispatch(self.state, args)
            forwarded = execute.call_args_list[0].args[1]
            self.assertEqual(str(self.state), forwarded[forwarded.index("--selected-registration") + 1])
            self.assertEqual(digest, forwarded[forwarded.index("--expected-route") + 1])
            self.assertEqual(args, forwarded[forwarded.index("--") + 1:])

    def test_ordinary_requires_existing_exact_binding_verified_handoff_and_legacy_guard(self):
        config, ordinary, _ = self.ordinary_fixture(save=False)
        before = (self.workspace / config["bindings"]).read_bytes()
        for change in ({"thread": OTHER, "session": OTHER}, {"profile": "other"}, {"session": OTHER}, {}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                managed_main_entry.ordinary_recovery(self.workspace, {**ordinary, **change})
        with mock.patch.object(core, "managed_protected", return_value=True), self.assertRaisesRegex(ValueError, "managed Profile"):
            managed_main_entry.ordinary_recovery(self.workspace, ordinary)
        self.assertEqual(before, (self.workspace / config["bindings"]).read_bytes())

    def test_operator_clear_and_promotion_require_the_exact_previous_selection(self):
        _, ordinary, state = self.ordinary_fixture()
        row = state["workspaces"][str(self.workspace)]
        original = {"runtime": row["runtime"]}
        def update(kind, selection, expected=None, clear=False):
            return codex_entrypoint.update_selection(self.state, self.workspace, kind, selection, expected, clear)
        with mock.patch.object(codex_entrypoint, "checked_registration"):
            with self.assertRaisesRegex(ValueError, "differs"):
                update("ordinary_main", {**ordinary, "thread": OLD}, clear=True)
            update("ordinary_main", ordinary, clear=True)
            self.assertEqual(original, json.loads(self.state.read_text())["workspaces"][str(self.workspace)])
            update("ordinary_main", ordinary)
            managed = {k: v for k, v in self.registration.items() if k != "previous_threads"}
            with self.assertRaisesRegex(ValueError, "expected-thread"):
                update("managed_main", managed)
            with self.assertRaisesRegex(ValueError, "exact selected ordinary"):
                update("managed_main", {**managed, "profile": "another"}, THREAD)
            update("managed_main", managed, THREAD)
            self.assertEqual({**original, "managed_main": managed}, json.loads(self.state.read_text())["workspaces"][str(self.workspace)])
            with self.assertRaisesRegex(ValueError, "cannot be downgraded"):
                update("ordinary_main", ordinary, THREAD)

    def test_rotation_retains_history_and_other_workspace_registration(self):
        state = {"schema": codex_entrypoint.SCHEMA, "workspaces": {str(self.workspace): {"runtime": str(SCRIPTS)},
                                                                 "other": {"runtime": "other-runtime"}}}
        self.state.write_text(json.dumps(state))
        def register(thread, expected=None):
            selection = {"profile": "study", "thread": thread, "socket": str(self.path), "peer_uid": os.getuid()}
            return codex_entrypoint.update_selection(self.state, self.workspace, "managed_main", selection, expected)
        with mock.patch.object(codex_entrypoint, "checked_registration"):
            self.assertEqual(THREAD, register(THREAD)["thread"])
            with self.assertRaisesRegex(ValueError, "expected-thread"):
                register(OTHER, OLD)
            selected = register(OTHER, THREAD)
            self.assertEqual([THREAD], selected["previous_threads"])
            self.assertEqual(selected, register(OTHER, THREAD))
        self.assertEqual(state["workspaces"]["other"], json.loads(self.state.read_text())["workspaces"]["other"])


if __name__ == "__main__":
    unittest.main()
