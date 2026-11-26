#!/usr/bin/env python3
"""Print the workspace guide before an interactive native Codex CLI starts."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from session_protocols import configuration, local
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


def interactive_target(arguments, cwd):
    """Recognize tested interactive syntax; pass unknown option forms through."""
    target = Path(cwd)
    first_positional = True
    index = 0
    while index < len(arguments):
        arg = arguments[index]
        if arg == "--":
            break
        if arg in ("-h", "--help", "-V", "--version"):
            return None
        key, separator, value = arg.partition("=")
        if key in VALUE_OPTIONS:
            if not separator:
                index += 1
                if index >= len(arguments):
                    return None
                value = arguments[index]
            if key in ("-C", "--cd"):
                target = Path(value) if Path(value).is_absolute() else Path(cwd) / value
        elif arg[:2] in ("-C", "-c", "-m", "-p", "-s", "-a") and len(arg) > 2:
            if arg.startswith("-C"):
                value = arg[2:]
                target = Path(value) if Path(value).is_absolute() else Path(cwd) / value
        elif arg in SWITCHES:
            pass
        elif arg.startswith("-"):
            return None
        elif first_positional:
            first_positional = False
            if arg in COMMANDS:
                return None
        index += 1
    return target.resolve()


# Use the tested interactive route for the selected workspace and keep native argument handling intact.
def launch(workspace, arguments, native_command=None):
    workspace = Path(workspace).resolve()
    native = shutil.which(native_command or "codex")
    if not native:
        raise SystemExit("Native Codex executable not found; configure the launcher with --native-codex.")
    native = str(Path(native).resolve())
    if Path(native) == Path(sys.argv[0]).resolve():
        raise SystemExit("The native Codex target resolves to this launcher; set --native-codex to the original executable.")
    target = interactive_target(arguments, Path.cwd())
    eligible = sys.stdin.isatty() and sys.stdout.isatty() and target is not None and target.is_relative_to(workspace)
    if eligible:
        try:
            root, config = configuration(target)
            eligible = root == workspace and "startup_summary" in config.get("enabled_features", [])
            if eligible:
                local(root, target.relative_to(root).as_posix(), config)
        except (OSError, ValueError):
            eligible = False
    forwarded = list(arguments)
    if eligible:
        try:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("render_startup_guide.py")),
                 "--workspace", str(workspace), "--color", "never" if "NO_COLOR" in os.environ else "always"],
                capture_output=True, text=True, timeout=5, check=True,
            )
            if not result.stdout.strip():
                raise ValueError("Empty guide")
            sys.stdout.write(result.stdout)
            sys.stdout.flush()
            if "--no-alt-screen" not in forwarded:
                forwarded.insert(0, "--no-alt-screen")
        except (OSError, ValueError, subprocess.SubprocessError):
            print("Startup guide unavailable; continuing to Codex.", file=sys.stderr)
    # Existing SessionStart/profile/parking handlers and persisted trust stay active.
    environment = os.environ.copy()
    environment.pop(LAUNCH_PROCESS, None)
    if eligible and (identity := launch_identity()):
        environment[LAUNCH_PROCESS] = identity
    os.execve(native, [native, *forwarded], environment)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--native-codex", required=True)
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    forwarded = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    launch(args.workspace, forwarded, args.native_codex)
