#!/usr/bin/env python3
"""Print the workspace guide before an interactive native Codex CLI starts."""

import argparse
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from managed_main_entry import checked_registration, main_entry, ordinary_record, ordinary_summary, route_digest, selected_route
from session_protocols import NAME, configuration, local, main_target, managed_legacy_guard
from profile_activity import LAUNCH_PROCESS, launch_identity


VALUE_OPTIONS = {"-C", "--cd", "-c", "--config", "-m", "--model", "-p", "--profile",
                 "-s", "--sandbox", "-a", "--ask-for-approval", "--add-dir", "--enable",
                 "--disable", "--local-provider"}
SWITCHES = {"--no-daemon", "--no-alt-screen", "--search", "--oss", "--strict-config",
            "--dangerously-bypass-approvals-and-sandbox", "--approve-for-me", "--last"}
COMMANDS = {"agents", "exec", "e", "review", "login", "logout", "mcp", "plugin", "app-server",
            "remote-control", "completion", "update", "doctor", "sandbox", "debug", "apply", "a",
            "queue", "archive", "delete", "migrate-rollouts", "migrate-nfs-db", "unarchive",
            "cloud", "exec-server", "features", "help"}


PROFILE_CHOICE = "--wb-profile-choice"
PROFILE_TARGET = "--wb-profile"
MAIN_OPTIONS = {"--cd", "-C", "--no-daemon", "--no-alt-screen", "--dangerously-bypass-approvals-and-sandbox"}


def interactive_arguments(arguments, cwd):
    """Return the workspace, positionals and option names of recognized native syntax."""
    target = Path(cwd)
    positionals = []
    options = []
    index = 0
    while index < len(arguments):
        arg = arguments[index]
        if arg == "--":
            positionals.extend(arguments[index + 1:])
            break
        if arg in ("-h", "--help", "-V", "--version"):
            return None
        key, separator, value = arg.partition("=")
        if key in VALUE_OPTIONS or key == PROFILE_TARGET:
            if not separator:
                index += 1
                if index >= len(arguments):
                    return None
                value = arguments[index]
        elif arg[:2] in ("-C", "-c", "-m", "-p", "-s", "-a") and len(arg) > 2:
            key, value = arg[:2], arg[2:]
        elif arg in SWITCHES or arg == PROFILE_CHOICE:
            pass
        elif arg.startswith("-"):
            return None
        else:
            if not positionals and arg in COMMANDS:
                return None
            positionals.append(arg)
            index += 1
            continue
        options.append(key)
        if key in ("-C", "--cd"):
            target = Path(value) if Path(value).is_absolute() else Path(cwd) / value
        index += 1
    return target.resolve(), positionals, options


def interactive_target(arguments, cwd):
    parsed = interactive_arguments(arguments, cwd)
    return parsed[0] if parsed else None


def selects_main(parsed, kind, registration):
    _, positionals, options = parsed
    if PROFILE_TARGET in options:
        return kind == "managed_main"
    if PROFILE_CHOICE in options:
        if positionals or options.count(PROFILE_CHOICE) != 1 or set(options) - MAIN_OPTIONS - {PROFILE_CHOICE}:
            raise ValueError("Use --wb-profile-choice for a fresh interactive selection")
        return False
    if positionals and (positionals[0] != "resume" or len(positionals) < 2):
        return False
    if kind == "ordinary_main" and not positionals:
        return False
    if not isinstance(registration, dict) or not registration.get("thread"):
        raise ValueError("Invalid selected Main registration")
    if not positionals and set(options) - MAIN_OPTIONS:
        return False
    if positionals:
        try:
            requested = str(uuid.UUID(positionals[1]))
        except ValueError:
            return False
        if requested != registration["thread"]:
            if requested in registration.get("previous_threads", []):
                raise ValueError("This previously selected managed Main Thread requires operator selection")
            return False
    if len(positionals) > 2 or set(options) - MAIN_OPTIONS:
        raise ValueError("Resume the registered Main Thread without overrides")
    return True


def launch(workspace, arguments, native_command=None, registration_path=None, expected_route=None):
    workspace = Path(workspace).resolve()
    native = shutil.which(native_command or "codex")
    if not native:
        raise SystemExit("Native Codex executable not found; configure the launcher with --native-codex.")
    native = str(Path(native).resolve())
    if Path(native) == Path(sys.argv[0]).resolve():
        raise SystemExit("The native Codex target resolves to this launcher; set --native-codex to the original executable.")
    parsed = interactive_arguments(arguments, Path.cwd())
    target = parsed[0] if parsed else None
    eligible = sys.stdin.isatty() and sys.stdout.isatty() and target is not None and target.is_relative_to(workspace)
    kind = None
    if registration_path is not None:
        checked_registration(registration_path, workspace)
        state = json.loads(Path(registration_path).read_text(encoding="utf-8"))
        row = state["workspaces"][str(workspace)]
        kind, registration = selected_route(row)
        if kind is None or expected_route != route_digest(row):
            raise ValueError("Selected Main registration changed before startup")
        if (not eligible or state["sandbox_name"] != os.environ.get("SANDBOX_NAME", "")
                or state["native_executable"] != native or not selects_main(parsed, kind, registration)):
            raise ValueError("Selected Main registration changed or no longer applies")
    if eligible:
        try:
            root, config = configuration(target)
            eligible = root == workspace and "startup_summary" in config.get("enabled_features", [])
            if eligible:
                local(root, target.relative_to(root).as_posix(), config)
        except (OSError, ValueError):
            eligible = False
    if kind and not eligible:
        raise ValueError("Selected Main requires its configured workspace startup guide")
    forwarded = list(arguments)
    summary = ""
    requested = None
    if parsed and PROFILE_TARGET in parsed[2]:
        _, positionals, options = parsed
        if (not eligible or positionals or options.count(PROFILE_TARGET) != 1
                or set(options) - MAIN_OPTIONS - {PROFILE_TARGET}):
            raise ValueError("Select one Profile in an interactive configured workspace without overrides")
        index = next(i for i, arg in enumerate(forwarded) if arg.partition("=")[0] == PROFILE_TARGET)
        flag = forwarded.pop(index)
        requested = flag.partition("=")[2] if "=" in flag else forwarded.pop(index)
        if not NAME.fullmatch(requested):
            raise ValueError("Invalid selected Profile")
        if kind == "managed_main" and registration["profile"] != requested:
            raise ValueError("This launcher is registered for a different managed Main Profile")
        if kind is None:
            selected = main_target(workspace, config, requested)
            if selected["state"] != "MAIN":
                raise ValueError("Select or designate the Profile's first Main before resuming by Profile")
            kind = "ordinary_main"
            registration = {"profile": requested, "thread": selected["thread"], "session": selected["session"]}
            forwarded += ["resume", selected["thread"]]
    if kind == "managed_main":
        forwarded, summary = main_entry(registration)
    elif kind == "ordinary_main":
        record = ordinary_record(workspace, registration, require_handoff=requested is None)
        summary = ordinary_summary(record)
    elif eligible and PROFILE_CHOICE in parsed[2]:
        selects_main(parsed, None, None)  # Validate the explicit fresh-selection form.
        forwarded.remove(PROFILE_CHOICE)
    if eligible:
        try:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("render_startup_guide.py")),
                 "--workspace", str(workspace), "--color", "never" if "NO_COLOR" in os.environ else "always"],
                capture_output=True, text=True, timeout=5, check=True,
            )
            if not result.stdout.strip():
                raise ValueError("Empty guide")
            guide = summary + result.stdout if kind == "ordinary_main" else result.stdout + summary
            sys.stdout.write(guide)
            sys.stdout.flush()
            if "--no-alt-screen" not in forwarded:
                forwarded.insert(0, "--no-alt-screen")
        except (OSError, ValueError, subprocess.SubprocessError):
            if kind:
                raise ValueError("Startup guide unavailable for the selected Main") from None
            print("Startup guide unavailable; continuing to Codex.", file=sys.stderr)
        if config.get("qualify_native_startup") is True:
            from native_startup import qualified
            if not qualified(workspace, config, native):
                if kind or (parsed[1] and parsed[1][0] == "resume"):
                    raise ValueError("Native Codex inline resume requires startup requalification")
                input("Read the Connection session guide above, then press Enter for native display. ")
                forwarded = [arg for arg in forwarded if arg != "--no-alt-screen"]
    # Existing SessionStart/profile/parking handlers and persisted trust stay active.
    environment = os.environ.copy()
    environment.pop(LAUNCH_PROCESS, None)
    if eligible and (identity := launch_identity()):
        environment[LAUNCH_PROCESS] = identity
    if kind == "ordinary_main":
        # The existing enrollment writer takes this same lock. Its close-on-exec
        # descriptor releases the fence as the verified native resume begins.
        with managed_legacy_guard(workspace, config, registration["profile"], registration["thread"]):
            if requested is not None and main_target(workspace, config, requested) != selected:
                raise ValueError("Main authority changed during startup")
            if record != ordinary_record(workspace, registration, require_handoff=requested is None):
                raise ValueError("Ordinary Main recovery changed during startup")
            if config.get("hide_replayed_parking_notice") is True:
                from resume_display import attach, saved_notice
                try:
                    notice = saved_notice(workspace, config, record)
                except (KeyError, OSError, TypeError, ValueError, AttributeError):
                    # An optional older notice must not invalidate a checked Main.
                    notice = b""
                attach(guide, notice)
            return os.execve(native, [native, *forwarded], environment)
    os.execve(native, [native, *forwarded], environment)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--native-codex", required=True)
    parser.add_argument("--selected-registration", type=Path)
    parser.add_argument("--expected-route")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    forwarded = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    try:
        launch(args.workspace, forwarded, args.native_codex, args.selected_registration, args.expected_route)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
        parser.exit(1, f"Codex startup refused: {exc}\n")
