#!/usr/bin/env python3
"""Reviewable, reversible Codex entrypoint registration inside a Docker sandbox."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from managed_main_entry import checked_registration, ordinary_recovery, registration_fields, route_digest, selected_route
from session_protocols import atomic, now, write_json


RUNTIME_FILES = ("codex_entrypoint.py", "launch_codex.py", "render_startup_guide.py", "session_protocols.py",
                 "profile_activity.py", "codex_loaded_threads.py", "managed_main_entry.py",
                 "managed_sessions.py", "derived_profiles.py", "resume_display.py",
                 "main_authority.py", "native_startup.py")
SCHEMA = "agent-plugins.codex-entrypoint.v1"


def sha(value):
    return hashlib.sha256(value).hexdigest()


def bytes_hash(path):
    return sha(path.read_bytes()) if path.is_file() else None


# Choose the explicit project launcher or inspect a selected command route before preparing any changes.
def plan_integration(workspace, mode="auto", entry=None, storage=None, native=None):
    if mode == "project":
        return {"mode": "project", "status": "EXPLICIT_PROJECT_LAUNCHER_ONLY"}
    supported = bool(os.environ.get("SANDBOX_NAME")) and Path("/usr/local/bin/sbx-codex-hook").is_file()
    if mode == "auto" and not supported:
        return {"mode": "unresolved", "status": "INCOMPLETE",
                "reason": "Identify the actual startup entrypoint for this environment before claiming connection-session setup complete."}
    entry = Path(entry or shutil.which("codex") or "").absolute()
    storage = Path(storage or "/usr/local/lib/wb-session-protocols").absolute()
    state_path, wrapper = storage / "entrypoint.json", storage / "codex"
    if not entry.is_symlink():
        raise ValueError("Codex entrypoint must be an inspected symlink; preserve regular executables for explicit integration")
    link = os.readlink(entry)
    state = json.loads(state_path.read_text()) if state_path.exists() else None
    if state:
        if state.get("schema") != SCHEMA or state.get("entrypoint") != str(entry):
            raise ValueError("Existing entrypoint registration has another owner or schema")
        dormant = not state["workspaces"] and link == state["original_link_target"]
        if bytes_hash(wrapper) != state["dispatcher_sha256"] or (entry.resolve() != wrapper and not dormant):
            raise ValueError("Codex entrypoint/dispatcher changed; preserve it for explicit integration")
        if native and str(Path(native).resolve()) != state["native_executable"]:
            raise ValueError("Preserve the registered native executable; a shared target change requires explicit migration")
        native = native or state["native_executable"]
    else:
        if wrapper.exists():
            raise ValueError("An unregistered Codex dispatcher already exists")
        native = native or str(entry.resolve())
    native = str(Path(native).resolve())
    if not Path(native).is_file() or not os.access(native, os.X_OK) or Path(native) == wrapper:
        raise ValueError("The original native executable must remain available outside the dispatcher")
    runtime_hashes = {name: sha((Path(__file__).parent / name).read_bytes()) for name in RUNTIME_FILES}
    identity = sha(json.dumps(runtime_hashes, sort_keys=True).encode())[:20]
    runtime = storage / "runtimes" / identity
    dispatcher = ("#!/usr/bin/env python3\nimport sys\n"
                  f"sys.path.insert(0, {str(runtime)!r})\n"
                  "from codex_entrypoint import dispatch\n"
                  f"dispatch({str(state_path)!r}, sys.argv[1:])\n")
    before = (state or {}).get("workspaces", {}).get(str(workspace))
    updated = dict(state or {"schema": SCHEMA, "entrypoint": str(entry), "original_link_target": link,
                            "native_executable": native, "sandbox_name": os.environ.get("SANDBOX_NAME", ""), "workspaces": {}})
    updated["workspaces"] = {**updated["workspaces"], str(workspace): {**(before or {}), "runtime": str(runtime)}}
    updated["dispatcher_sha256"] = sha(dispatcher.encode())
    return {"mode": "sandbox", "status": "PENDING_ACTIVATION", "entrypoint": str(entry),
            "entry_before_link": link, "storage": str(storage), "native_executable": native,
            "state_before_sha256": bytes_hash(state_path), "dispatcher_before_sha256": bytes_hash(wrapper),
            "dispatcher_after_text": dispatcher, "state_after": updated, "workspace_before": before,
            "runtime_files": runtime_hashes, "runtime": str(runtime),
            "scope": "Register this workspace for normal codex startup in this sandbox; other workspaces pass through."}


# Stage an integration link in the same directory before replacing the approved entry.
def replace_link(path, target):
    descriptor, temporary = tempfile.mkstemp(prefix=".wb-codex-", dir=path.parent)
    os.close(descriptor)
    Path(temporary).unlink()
    try:
        os.symlink(target, temporary)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


# Reconcile approved plan and entrypoint identity before changing the selected command route.
def activate(plan_path, approval_path):
    data = json.loads(plan_path.read_text())
    approval = json.loads(approval_path.read_text())
    expected = data.pop("plan_sha256")
    if sha(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()) != expected:
        raise ValueError("Installation plan changed")
    if (approval.get("approved") is not True or approval.get("plan_sha256") != expected
            or sorted(approval.get("features", [])) != data["features"] or not approval.get("user_decision")):
        raise ValueError("Actual approval for this exact installation plan is required")
    integration = data["entrypoint_integration"]
    if integration["mode"] != "sandbox":
        raise ValueError("This plan does not authorize a sandbox entrypoint")
    entry, storage = Path(integration["entrypoint"]), Path(integration["storage"])
    source = Path(data["workspace"]) / data["package_destination"] / "scripts"
    for name, expected_hash in integration["runtime_files"].items():
        if bytes_hash(source / name) != expected_hash:
            raise ValueError("Staged runtime changed; do not activate unreviewed code")
    storage.mkdir(parents=True, exist_ok=True)
    with (storage / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state_path, wrapper = storage / "entrypoint.json", storage / "codex"
        if (not entry.is_symlink() or os.readlink(entry) != integration["entry_before_link"]
                or bytes_hash(state_path) != integration["state_before_sha256"]
                or bytes_hash(wrapper) != integration["dispatcher_before_sha256"]):
            raise ValueError("Entrypoint changed since planning; re-plan without overwriting it")
        runtime = Path(integration["runtime"])
        runtime.mkdir(parents=True, exist_ok=True)
        for name, expected_hash in integration["runtime_files"].items():
            target = runtime / name
            if target.exists() and bytes_hash(target) != expected_hash:
                raise ValueError("Immutable dispatcher runtime has later edits")
            if not target.exists():
                atomic(target, (source / name).read_text())
                target.chmod(0o644)
        originals = {p: p.read_bytes() if p.exists() else None for p in (state_path, wrapper)}
        try:
            atomic(wrapper, integration["dispatcher_after_text"])
            wrapper.chmod(0o755)
            write_json(state_path, integration["state_after"])
            state_path.chmod(0o644)
            replace_link(entry, str(wrapper))
        except OSError:
            for p, value in originals.items():
                if value is None:
                    p.unlink(missing_ok=True)
                else:
                    atomic(p, value.decode())
                    p.chmod(0o755 if p == wrapper else 0o644)
            raise
    receipt = {"schema": SCHEMA, "state": "ACTIVATED", "activated_at_utc": now(),
               "workspace": data["workspace"], "plan_sha256": expected, "integration": integration}
    receipt_path = plan_path.parent / "entrypoint-receipt.json"
    write_json(receipt_path, receipt)
    receipt_path.chmod(0o644)
    return {"state": "ACTIVATED", "entrypoint": str(entry), "receipt": str(receipt_path)}


# Check the actual installed integration against its receipt before preserving or restoring it.
def restore(receipt_path):
    receipt = json.loads(receipt_path.read_text())
    integration = receipt["integration"]
    storage, entry = Path(integration["storage"]), Path(integration["entrypoint"])
    with (storage / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state_path, wrapper = storage / "entrypoint.json", storage / "codex"
        state = json.loads(state_path.read_text())
        current = state["workspaces"].get(receipt["workspace"])
        if (current != integration["state_after"]["workspaces"][receipt["workspace"]]
                or not entry.is_symlink() or entry.resolve() != wrapper
                or bytes_hash(wrapper) != state["dispatcher_sha256"]):
            raise ValueError("Preserve later entrypoint/workspace edits; explicit integration required")
        if integration["workspace_before"] is None:
            del state["workspaces"][receipt["workspace"]]
        else:
            state["workspaces"][receipt["workspace"]] = integration["workspace_before"]
        write_json(state_path, state)
        state_path.chmod(0o644)
        if not state["workspaces"]:
            replace_link(entry, state["original_link_target"])
    return {"state": "WORKSPACE_DEREGISTERED", "original_entry_restored": not state["workspaces"], "runtime_copies_retained": True}


# Pass the recognized interactive workspace to the reviewed native launcher and preserve other command forms.
def dispatch(state_path, arguments):
    from launch_codex import interactive_arguments, selects_main
    state = json.loads(Path(state_path).read_text())
    native = state["native_executable"]
    parsed = interactive_arguments(arguments, Path.cwd())
    target = parsed[0] if parsed else None
    candidates = []
    if target and os.environ.get("SANDBOX_NAME", "") == state["sandbox_name"]:
        candidates = [root for root in state["workspaces"] if target.is_relative_to(Path(root))]
    if candidates:
        workspace = max(candidates, key=len)
        row = state["workspaces"][workspace]
        runtime = row["runtime"]
        managed_args = []
        if sys.stdin.isatty() and sys.stdout.isatty():
            try:
                kind, registration = selected_route(row)
                if kind and selects_main(parsed, kind, registration):
                    checked_registration(state_path, Path(workspace))
                    managed_args = ["--selected-registration", str(state_path), "--expected-route", route_digest(row)]
            except (OSError, TypeError, ValueError) as exc:
                raise SystemExit(f"Codex startup refused: {exc}") from None
        os.execv(sys.executable, [sys.executable, str(Path(runtime) / "launch_codex.py"),
                 "--workspace", workspace, "--native-codex", native, *managed_args, "--", *arguments])
    os.execv(native, [native, *arguments])


def update_selection(state_path, workspace, kind, selection, expected_thread=None, clear=False):
    workspace = Path(workspace).resolve()
    state_path = Path(state_path)
    checked_registration(state_path, workspace)
    if kind == "managed_main":
        registration_fields(selection)
    with (state_path.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("schema") != SCHEMA:
            raise ValueError("Unexpected operator entrypoint registration schema")
        row = state["workspaces"][str(workspace)]
        if not (Path(row["runtime"]) / "managed_main_entry.py").is_file():
            raise ValueError("Activate the selected-entry launcher for this workspace first")
        old_kind, previous = selected_route(row)
        previous_thread = previous.get("thread") if previous is not None else None
        if clear:
            if kind != "ordinary_main" or old_kind != kind or previous != selection:
                raise ValueError("The current ordinary Main differs from the selection to clear")
            del row[kind]
        else:
            if kind == "ordinary_main":
                if old_kind == "managed_main":
                    raise ValueError("A managed Main cannot be downgraded to ordinary entry")
                ordinary_recovery(workspace, selection)
            if old_kind == kind and all(previous.get(key) == value for key, value in selection.items()):
                return previous
            if expected_thread != previous_thread:
                raise ValueError("The registered Main differs from --expected-thread")
            if old_kind == "managed_main":
                registration_fields(previous)
                history = set(previous.get("previous_threads", [])) | {previous_thread}
                history.discard(selection["thread"])
                if history:
                    selection["previous_threads"] = sorted(history)
            if old_kind == "ordinary_main" and kind == "managed_main":
                if previous_thread != selection["thread"] or previous["profile"] != selection["profile"]:
                    raise ValueError("Promote only the exact selected ordinary Main Profile and Thread")
                del row[old_kind]
            row[kind] = selection
        write_json(state_path, state)
        state_path.chmod(0o644)
        return {"state": "ORDINARY_SELECTION_CLEARED"} if clear else selection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    part = sub.add_parser("apply")
    part.add_argument("--plan", type=Path, required=True)
    part.add_argument("--approval", type=Path, required=True)
    part = sub.add_parser("restore")
    part.add_argument("--receipt", type=Path, required=True)
    for action in ("select-main", "select-ordinary-main", "clear-ordinary-main"):
        part = sub.add_parser(action)
        part.add_argument("--state", type=Path, required=True)
        part.add_argument("--workspace", type=Path, required=True)
        part.add_argument("--profile", required=True)
        part.add_argument("--thread", required=True)
        if action == "select-main":
            part.add_argument("--socket", required=True)
            part.add_argument("--peer-uid", type=int, required=True)
        else:
            part.add_argument("--session", required=True)
        if action != "clear-ordinary-main":
            part.add_argument("--expected-thread", help="Previous selected UUID when updating a registration")
    args = parser.parse_args()
    try:
        if args.action == "select-main":
            selection = {"profile": args.profile, "thread": args.thread, "socket": args.socket, "peer_uid": args.peer_uid}
            result = update_selection(args.state, args.workspace, "managed_main", selection, args.expected_thread)
        elif args.action in ("select-ordinary-main", "clear-ordinary-main"):
            selection = {"profile": args.profile, "thread": args.thread, "session": args.session}
            result = update_selection(args.state, args.workspace, "ordinary_main", selection,
                                      getattr(args, "expected_thread", None), clear=args.action == "clear-ordinary-main")
        elif args.action == "apply":
            result = activate(args.plan, args.approval)
        else:
            result = restore(args.receipt)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Entrypoint setup incomplete: {exc}\n")


if __name__ == "__main__":
    main()
