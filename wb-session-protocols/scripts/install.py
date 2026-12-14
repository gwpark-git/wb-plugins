#!/usr/bin/env python3
"""Reviewable workspace installation; applying requires approval tied to a plan."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
import sys
import tomllib
import uuid

from session_protocols import atomic, local, locked, now, profiles, runtime_work_area, write_json
from render_startup_guide import DEFAULT_GUIDE, GUIDE_SCHEMA
from codex_entrypoint import plan_integration


SOURCE = Path(__file__).resolve().parents[1]
FEATURES = {"profile_gate", "startup_summary", "parking", "end_receipt"}
START = "# BEGIN session-protocols managed instructions"
END = "# END session-protocols managed instructions"
DEFAULT_PROFILE = "session_management"


def digest(data):
    return hashlib.sha256(data).hexdigest()


# Inventory the selected installable package files and hash their exact source bytes.
def files():
    result = {}
    for path in sorted(SOURCE.rglob("*")):
        relative = path.relative_to(SOURCE)
        if any(part in (".git", "__pycache__", "tests") for part in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError("The distributable package must not depend on external symlinks")
        if path.is_file():
            result[relative.as_posix()] = digest(path.read_bytes())
    return result


def package_manifest():
    for relative in ("plugin.json", ".codex-plugin/plugin.json"):
        path = SOURCE / relative
        if path.is_file():
            return json.loads(path.read_text())
    raise ValueError("Package has no supported manifest")


# Select the declared features from the hook template; hook preparation and activation have separate evidence.
def selected_hooks(features):
    template = SOURCE / "hooks/setup-hooks.json"
    if not template.is_file():
        template = SOURCE / "hooks/hooks.json"
    hooks = json.loads(template.read_text())
    if not {"profile_gate", "startup_summary", "parking"}.intersection(features):
        hooks["hooks"].pop("UserPromptSubmit", None)
    if not {"profile_gate", "startup_summary"}.intersection(features):
        hooks["hooks"].pop("SessionStart", None)
    if "end_receipt" not in features:
        hooks["hooks"].pop("SessionEnd", None)
    version = package_manifest()["version"]
    for groups in hooks["hooks"].values():
        for group in groups:
            for handler in group["hooks"]:
                handler["statusMessage"] += f" [v{version}]"
    return hooks


# Retain both prior and intended bytes for each selected installation change.
def changed(root, path, new):
    target = root / path
    before = target.read_bytes() if target.exists() else None
    return {"path": path, "before_sha256": digest(before) if before is not None else None,
            "before_base64": base64.b64encode(before).decode() if before is not None else None,
            "after_text": new, "after_sha256": digest(new.encode())}


def initial_profile_changes(root, settings):
    known = profiles(root, settings)
    current = known.get(DEFAULT_PROFILE)
    if current is not None:
        if current.get("kind") or not isinstance(current.get("entry"), str):
            raise ValueError("Registered management identity needs an ordinary Profile owner")
        owner = local(root, current["entry"], settings, exists=True)
        if owner != root / current["entry"] or not owner.is_file() or any(local(root, row["entry"], settings) == owner
                                      for name, row in known.items() if name != DEFAULT_PROFILE):
            raise ValueError("Conflicting management Profile owner; reconcile the registry before setup")
        return None, []
    directory = local(root, settings["profiles_root"] + "/" + DEFAULT_PROFILE, settings)
    if directory != root / settings["profiles_root"] / DEFAULT_PROFILE or directory.exists():
        raise ValueError("An unregistered default profile directory exists; preserve it for explicit integration")
    entry = directory / "INDEX.org"
    if any(local(root, row["entry"], settings) == entry for row in known.values()):
        raise ValueError("Conflicting management Profile owner; preserve the other registered identity")
    owner_path = entry.relative_to(root).as_posix()
    registry = local(root, settings["registry"], settings)
    if settings.get("registry_format", "json") == "org":
        original = registry.read_text(encoding="utf-8") if registry.exists() else ""
        link = os.path.relpath(entry, registry.parent)
        updated = original + ("\n" if original and not original.endswith("\n") else "")
        updated += ("\n* Installation default profile\n"
                    "| Name | Entry | State | Thread |\n"
                    "|------+-------+-------+--------|\n"
                    f"| ={DEFAULT_PROFILE}= | [[file:{link}][Profile]] | READY | Unbound |\n")
    else:
        data = json.loads(registry.read_text(encoding="utf-8")) if registry.exists() else {"profiles": {}}
        data.setdefault("profiles", {})[DEFAULT_PROFILE] = {"entry": owner_path}
        updated = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    guide = (f"#+title: {DEFAULT_PROFILE} — Profile\n#+date: {now()[:10]}\n#+language: en\n\n"
             "Registered by Workbench setup as the management Profile.\n\n"
             "* Scope and recovery\nProfile and plugin management for this workspace. Protected changes require the authenticated operator.\n"
             "No previous handoff exists. No conversation is bound by this initialization;\n"
             "an unbound conversation still selects a profile before work.\n\n"
             "* First selection\n"
             "Show the scope, prior work, open items, next step and this recovery path after selection.\n"
             "When bind returns first_use, suggest a User Profile only if it is still needed.\n"
             "Choosing user-JD and JD helps identify a comment such as =# JD: Check units.=\n"
             "Keep identity and Admin confirmation separate. If the summary is missing, ask to\n"
             "recover this selected Profile again in the same Conversation.\n")
    changes = [changed(root, owner_path, guide),
               changed(root, registry.relative_to(root).as_posix(), updated)]
    for item in changes:
        item["preserve_on_restore"] = True
    return {"name": DEFAULT_PROFILE, "owner_path": owner_path,
            "thread_binding_created": False}, changes


# Prepare human-readable startup routing when its feature is explicitly enabled.
def startup_display_changes(root, settings, destination, previous, initial_profile, native_command):
    if "startup_summary" not in settings["enabled_features"]:
        return None, []
    if native_command is None and previous:
        old_native = (previous.get("startup_launcher") or {}).get("native_codex", "")
        if os.path.isabs(old_native):
            native_command = old_native
    guide = local(root, settings["startup_guide"], settings)
    launcher = local(root, settings["state_root"] + "/launch.py", settings)
    reserved = [local(root, settings[key], settings) for key in ("registry", "bindings")]
    if initial_profile:
        reserved.append(local(root, initial_profile["owner_path"], settings))
    if guide in [launcher, *reserved]:
        raise ValueError("Startup guide path overlaps another installation output")
    old = next((item for item in previous["changes"] if item["path"] == launcher.relative_to(root).as_posix()), None) if previous else None
    if launcher.exists() or old:
        if not old or not launcher.is_file() or digest(launcher.read_bytes()) != old["after_sha256"]:
            raise ValueError("Existing startup launcher needs explicit integration; preserve later edits")
    if native_command:
        native_command = str(Path(native_command).expanduser().resolve())
        if not Path(native_command).is_file() or not os.access(native_command, os.X_OK) or Path(native_command) == launcher:
            raise ValueError("--native-codex must name an executable distinct from the project launcher")
    script = ("#!/usr/bin/env python3\nimport sys\n"
              f"sys.path.insert(0, {str(root / destination / 'scripts')!r})\n"
              "from launch_codex import launch\n"
              f"launch({str(root)!r}, sys.argv[1:], native_command={native_command!r})\n")
    changes = [changed(root, launcher.relative_to(root).as_posix(), script)]
    if not guide.exists():
        curated = {}
        if initial_profile:
            curated[initial_profile["name"]] = {"objectives": [
                {"text": "Workspace session and plugin setup/management", "path": initial_profile["owner_path"]}],
                "last_records": []}
        body = {"schema": GUIDE_SCHEMA, "title": "Profiles",
                "intro": "Choose a Profile in Codex. The first reply should summarize it. If missing, ask to show the selected Profile summary again.", "profiles": curated}
        item = changed(root, guide.relative_to(root).as_posix(), json.dumps(body, ensure_ascii=False, indent=2) + "\n")
        item["preserve_on_restore"] = True
        changes.append(item)
    return {"path": launcher.relative_to(root).as_posix(), "command": ["python3", str(launcher)],
            "native_codex": native_command or "Resolved from PATH when launched",
            "guide_path": settings["startup_guide"], "changes_global_entrypoint": False}, changes


# Build the requested workspace and package plan, protecting existing installation state and prior selections.
def plan(args):
    root = args.workspace.resolve()
    selected = sorted(set(args.features.split(",")))
    if not selected or not set(selected) <= FEATURES:
        raise ValueError("Choose explicit known installation features")
    manifest = package_manifest()
    version = manifest["version"]
    package_name = manifest["name"]
    previous = None
    if args.upgrade_from:
        previous = json.loads(args.upgrade_from.read_text())
        if previous.get("schema") != "agent-plugins.session-protocols.install-receipt.v1" or Path(previous["workspace"]).resolve() != root:
            raise ValueError("Upgrade receipt must belong to this workspace")
        if previous["features"] != selected:
            raise ValueError("An update must preserve selected features; feature changes require a separately reviewed installation")
    destination = f".codex/session-protocols/packages/{package_name}/{version}"
    if (root / destination).exists():
        raise ValueError("This package version is already staged; inspect it before reinstalling")
    catalog_path = ".agents/plugins/marketplace.json"
    catalog = json.loads((root / catalog_path).read_text()) if (root / catalog_path).exists() else {
        "name": "local-wb-session-protocols", "plugins": [],
    }
    entries = [p for p in catalog.get("plugins", []) if p.get("name") == package_name]
    if previous:
        if len(entries) != 1 or entries[0].get("source", {}).get("path") != "./" + previous["package_destination"]:
            raise ValueError("Marketplace entry changed since the previous installation")
        entries[0]["source"] = {"source": "local", "path": "./" + destination}
    elif entries:
        raise ValueError("Existing marketplace entry must be explicitly upgraded, not overwritten")
    else:
        catalog.setdefault("plugins", []).append({"name": package_name,
        "source": {"source": "local", "path": "./" + destination},
        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
        "category": "Productivity"})
    selector = package_name + "@" + catalog["name"]
    if previous and previous["plugin_selector"] != selector:
        raise ValueError("Upgrade must retain the installed plugin identity")
    config_path = ".codex/config.toml"
    text = (root / config_path).read_text() if (root / config_path).exists() else ""
    parsed = tomllib.loads(text)
    if selector in parsed.get("plugins", {}) and not previous:
        raise ValueError("Existing project plugin setting needs explicit upgrade")
    if selector not in parsed.get("plugins", {}):
        text += f"\n[plugins.{json.dumps(selector)}]\nenabled = true\n"
    tomllib.loads(text)
    settings = {"schema": "agent-plugins.session-protocols.config.v1",
        "registry": args.registry, "registry_format": args.registry_format,
        "bindings": args.bindings, "profiles_root": args.profiles_root,
        "state_root": ".codex/session-protocols", "enabled_features": selected,
        "excluded_paths": args.exclude, "single_main": True}
    if previous:
        settings = json.loads((root / ".codex/session-protocols.json").read_text())
        if sorted(settings["enabled_features"]) != selected:
            raise ValueError("Configured features changed since the installation receipt")
    if "startup_summary" in selected:
        settings.setdefault("startup_guide", args.startup_guide)
    if getattr(args, "enable_single_main", False):
        settings["single_main"] = True
    if getattr(args, "qualify_native_startup", False):
        if "startup_summary" not in selected:
            raise ValueError("Native startup qualification requires startup_summary")
        settings["qualify_native_startup"] = True
    requested_work_root = getattr(args, "runtime_work_root", None)
    if requested_work_root is not None:
        if settings.get("runtime_work_root") not in (None, requested_work_root):
            raise ValueError("Retain the existing runtime work root; moving it needs explicit reconciliation")
        settings["runtime_work_root"] = requested_work_root
        runtime_work_area(root, settings)
    for key in ("registry", "bindings", "profiles_root", "state_root"):
        local(root, settings[key], settings)
    initial_profile, profile_changes = initial_profile_changes(root, settings)
    if getattr(args, "enable_derived_profiles", False) and "derived_policy" not in settings:
        policy_path = settings["state_root"] + "/derived-policy.json"
        policy_target = local(root, policy_path, settings)
        if policy_target.exists() or policy_target != root / policy_path:
            raise ValueError("An existing object owns the proposed derived policy path")
        settings["derived_policy"] = policy_path
        policy = {"schema": "wb.derived-policy.v1", "workspace_id": str(uuid.uuid4()),
                  "principals": {}, "destinations": [], "sources": {}, "grants": []}
        profile_changes.append(changed(root, policy_path, json.dumps(policy, indent=2) + "\n"))
        profile_changes[-1]["preserve_on_restore"] = True
    entrypoint = plan_integration(root, args.startup_integration, args.codex_entrypoint, args.entrypoint_root,
                                  args.native_codex) if "startup_summary" in selected else None
    native_target = (entrypoint or {}).get("native_executable") or args.native_codex
    startup_launcher, display_changes = startup_display_changes(root, settings, destination, previous, initial_profile, native_target)
    modifications = [changed(root, catalog_path, json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"),
                     changed(root, config_path, text),
                     changed(root, ".codex/session-protocols.json", json.dumps(settings, ensure_ascii=False, indent=2) + "\n")]
    agents = (root / "AGENTS.md").read_text() if (root / "AGENTS.md").exists() else ""
    if (START in agents or END in agents) and not previous:
        raise ValueError("Existing managed instructions must be upgraded explicitly")
    lines = [START, f"Use the installed {package_name} plugin and .codex/session-protocols.json.",
             "Use Profile for persistent records, Connection session for sandbox access and Conversation/Thread for a chat. Include the English labels in other languages; preserve existing IDs and paths."]
    if "profile_gate" in selected:
        lines.append("Before any task work in every unbound chat, run the installed helper profiles command and show the existing profile names (or explicitly say none exist), then ask the user to select one or explicitly create a new named Profile; wait for the answer. Present this Profile entry before GitHub or other task guidance. Preserve confirmed thread bindings; do not read profile records before selection.")
    if "startup_summary" in selected:
        lines.append("After confirming a profile or resuming a bound chat, run the installed helper's startup --thread ID, read the named owner guide/latest handoff and begin the first task-related response with a concise startup summary (scope, prior work/decisions, open items, next action and recovery path) in the user's language before proceeding. Show once per confirmed Profile activation, including an explicit same-Thread transition; do not repeat within that activation. A binding acknowledgement alone is incomplete. Report unavailable/invalid recovery explicitly. Keep historical tasks inactive until requested.")
    if "parking" in selected:
        lines.append("On a live session-closing request, always save and verify the confirmed profile's current handoff, show its completion notice/recovery path, then close the relevant task when supported. Quoted examples do not close this chat.")
    if {"profile_gate", "startup_summary", "parking"}.intersection(selected):
        lines.append("For an explicit same-Thread Profile switch, read the installed package's PROFILE_SWITCH.org: prepare the actual request, save/check/park the source with no UI closure, then switch and load the target. Transition Parking keeps this Conversation open; do not render the closing notice or archive it.")
    lines.append(END)
    block = "\n".join(lines)
    if previous:
        old_agents = next(item["after_text"] for item in previous["changes"] if item["path"] == "AGENTS.md")
        old_block = old_agents[old_agents.index(START):old_agents.index(END) + len(END)]
        if agents.count(old_block) != 1 or agents.count(START) != 1 or agents.count(END) != 1:
            raise ValueError("Managed instructions changed; preserve them for explicit integration")
        if agents.startswith(old_block):
            agents = block + agents[len(old_block):]
        else:
            agents = block + "\n\n" + agents.replace(old_block, "", 1)
    else:
        agents = block + "\n\n" + agents
    modifications.append(changed(root, "AGENTS.md", agents))
    replacements = 0
    selected = sorted(selected)
    effective_hooks = selected_hooks(selected)
    project_command = None
    old_project_command = previous.get("project_hook_command") if previous else None
    if args.replace_hook_command or old_project_command or args.hook_delivery == "project":
        hook_path = ".codex/hooks.json"
        hooks = json.loads((root / hook_path).read_text()) if (root / hook_path).exists() else {"hooks": {}}
        old_project_count = 0
        for groups in hooks.get("hooks", {}).values():
            for group in groups:
                previous_handlers = group.get("hooks", [])
                replacements += sum(item.get("command") == args.replace_hook_command for item in previous_handlers) if args.replace_hook_command else 0
                old_project_count += sum(item.get("command") == old_project_command for item in previous_handlers) if old_project_command else 0
                remove = {command for command in (args.replace_hook_command, old_project_command) if command}
                group["hooks"] = [item for item in previous_handlers if item.get("command") not in remove]
        hooks["hooks"] = {event: [group for group in groups if group.get("hooks")]
                          for event, groups in hooks["hooks"].items()}
        hooks["hooks"] = {event: groups for event, groups in hooks["hooks"].items() if groups}
        if args.replace_hook_command and replacements != 1:
            raise ValueError("Expected exactly one explicitly named legacy hook to migrate")
        previous_events = set()
        if previous:
            for item in previous["changes"]:
                if item["path"] == hook_path:
                    previous_hooks = json.loads(item["after_text"])
                    previous_events = {event for event, groups in previous_hooks.get("hooks", {}).items()
                                       if any(handler.get("command") == old_project_command
                                              for group in groups for handler in group.get("hooks", []))}
        if old_project_command and old_project_count != len(previous_events):
            raise ValueError("Previously installed project handlers changed; preserve them for explicit integration")
        if args.hook_delivery == "project":
            project_command = "python3 " + shlex.quote(str(root / destination / "scripts/session_protocols.py")) + " hook"
            for event, groups in effective_hooks["hooks"].items():
                for group in groups:
                    for handler in group["hooks"]:
                        handler["command"] = project_command
                hooks["hooks"].setdefault(event, []).extend(groups)
        modifications.append(changed(root, hook_path, json.dumps(hooks, ensure_ascii=False, indent=2) + "\n"))
    modifications.extend(profile_changes)
    modifications.extend(display_changes)
    result = {"schema": "agent-plugins.session-protocols.install-plan.v1", "created_at_utc": now(),
        "workspace": str(root), "plugin_selector": selector, "features": selected,
        "initial_profile": initial_profile,
        "startup_launcher": startup_launcher,
        "entrypoint_integration": entrypoint,
        "upgrade_from": str(args.upgrade_from.resolve()) if args.upgrade_from else None,
        "previous_package_destination": previous["package_destination"] if previous else None,
        "hook_delivery": args.hook_delivery, "project_hook_command": project_command,
        "installed_hook_configuration": {"hooks": {}} if args.hook_delivery == "project" else effective_hooks,
        "native_manifest_format": args.native_manifest,
        "package_omitted_paths": ["plugin.json"] if args.native_manifest == "codex-compat" else [],
        "package_destination": destination, "package_source_hashes": files(),
        "changes": modifications, "legacy_hooks_replaced": replacements,
        "native_install_commands": [
            ["codex", "plugin", "marketplace", "add", str(root), "--json"],
            ["codex", "plugin", "add", selector, "--json"]],
        "native_trust": "Review/trust only the selected installed handlers in /hooks; verify the planned project/plugin source and fresh runtime trust state. No automatic trust or bypass.",
        "completion_checks": ["Native plugin is installed at the planned version",
                              "Configured features exactly match the user's choice",
                              "Each selected event is discovered, enabled and individually trusted in a fresh runtime",
                              "An unbound chat receives profile guidance before work",
                              "A confirmed profile receives a visible startup summary when startup_summary is selected",
                              "For startup_summary, activate and test the actual normal codex entrypoint before claiming connection-session setup complete",
                              "Report discovery-only installation separately from active session automation"],
        "scope": "Profile/parking behavior applies under this configured workspace. Native marketplace registration, plugin cache and trust use the current CODEX_HOME; the handler is inactive outside configured workspaces."}
    local(root, destination, settings)
    for item in modifications:
        local(root, item["path"], settings)
    if len({item["path"] for item in modifications}) != len(modifications):
        raise ValueError("Named installation outputs overlap; choose distinct paths")
    result["plan_sha256"] = digest(json.dumps(result, sort_keys=True, ensure_ascii=False).encode())
    return result


# Require approval for the exact plan hash and recheck the recorded receiving baseline before installation.
def apply(plan_path, approval_path):
    data = json.loads(plan_path.read_text()); approval = json.loads(approval_path.read_text())
    expected = data.pop("plan_sha256")
    if digest(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()) != expected:
        raise ValueError("Installation plan changed")
    if approval.get("approved") is not True or approval.get("plan_sha256") != expected or sorted(approval.get("features", [])) != data["features"] or not approval.get("user_decision"):
        raise ValueError("Explicit user approval for this exact plan/features is required")
    root = Path(data["workspace"]).resolve()
    settings = json.loads(next(item["after_text"] for item in data["changes"]
                               if item["path"] == ".codex/session-protocols.json"))
    if settings.get("runtime_work_root"):
        runtime_work_area(root, settings)
    with locked(root, settings):
        return apply_checked(root, settings, data, expected, approval)


def apply_checked(root, settings, data, expected, approval):
    destination = local(root, data["package_destination"], settings)
    if destination.exists() or files() != data["package_source_hashes"]:
        raise ValueError("Package source or destination changed; prepare a new plan")
    if data.get("initial_profile"):
        planned_owner = data["initial_profile"]["owner_path"]
        owner = local(root, planned_owner, settings)
        if owner != root / planned_owner or owner.parent.exists():
            raise ValueError("Default profile directory appeared after planning; re-plan without overwriting it")
    for item in data["changes"]:
        path = local(root, item["path"], settings)
        current = digest(path.read_bytes()) if path.exists() else None
        if current != item["before_sha256"]:
            raise ValueError(f"Concurrent change to {item['path']}; re-plan without overwriting it")
    snapshot = root / ".codex/session-protocols/installations" / expected[:16]
    snapshot.mkdir(parents=True, exist_ok=False)
    write_json(snapshot / "approval.json", approval)
    write_json(snapshot / "plan.json", {**data, "plan_sha256": expected})
    # Package-only copy: no profile records, credentials, runtime stores or symlinks.
    for relative in data["package_source_hashes"]:
        if relative in data["package_omitted_paths"]:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE / relative, target)
    write_json(destination / "hooks/hooks.json", data["installed_hook_configuration"])
    applied = []
    try:
        for item in data["changes"]:
            atomic(root / item["path"], item["after_text"])
            applied.append(item)
    except OSError as exc:
        recovery = []
        for item in reversed(applied):
            path = root / item["path"]
            try:
                if digest(path.read_bytes()) != item["after_sha256"]:
                    recovery.append({"path": item["path"], "state": "LATER_EDIT_PRESERVED"})
                    continue
                if item["before_base64"] is None:
                    path.unlink()
                else:
                    atomic(path, base64.b64decode(item["before_base64"]).decode("utf-8"))
                recovery.append({"path": item["path"], "state": "RESTORED"})
            except OSError as restore_error:
                recovery.append({"path": item["path"], "state": "MANUAL_RECOVERY_REQUIRED",
                                 "error": str(restore_error)})
        write_json(snapshot / "failure.json", {"state": "APPLY_FAILED", "error": str(exc),
                   "recovery": recovery, "package_snapshot_retained": True,
                   "original_bytes": str(snapshot / "plan.json")})
        raise
    result = {"schema": "agent-plugins.session-protocols.install-receipt.v1", "installed_at_utc": now(),
        "plan_sha256": expected, "workspace": str(root), "features": data["features"],
        "package_destination": data["package_destination"], "plugin_selector": data["plugin_selector"],
        "native_manifest_format": data["native_manifest_format"],
        "hook_delivery": data["hook_delivery"], "project_hook_command": data["project_hook_command"],
        "package_omitted_paths": data["package_omitted_paths"],
        "startup_launcher": data.get("startup_launcher"),
        "entrypoint_integration": data.get("entrypoint_integration"),
        "native_install_completed": False, "native_hook_trust_completed": False,
        "next_native_install_commands": data["native_install_commands"],
        "rollback_plan": str(snapshot / "plan.json"), "changes": data["changes"]}
    write_json(snapshot / "receipt.json", result)
    entrypoint_commands = []
    integration = data.get("entrypoint_integration") or {}
    if integration.get("mode") == "sandbox":
        command = ["python3", str(destination / "scripts/codex_entrypoint.py"), "apply",
                   "--plan", str(snapshot / "plan.json"), "--approval", str(snapshot / "approval.json")]
        if not os.access(Path(integration["entrypoint"]).parent, os.W_OK):
            command = ["sudo", "-n", *command]
        entrypoint_commands.append(command)
    return {"state": "STAGED", "receipt": str(snapshot / "receipt.json"),
            "next": data["native_install_commands"], "trust": data["native_trust"],
            "startup_launcher": data.get("startup_launcher"),
            "next_entrypoint_commands": entrypoint_commands,
            "connection_session_setup": "PENDING_ENTRYPOINT_AND_PTY_VERIFICATION" if integration else "NOT_SELECTED"}


# Use the saved receipt to restore owned configuration while preserving records declared persistent.
def restore(receipt_path):
    receipt = json.loads(receipt_path.read_text()); root = Path(receipt["workspace"])
    configuration_changes = [item for item in receipt["changes"] if not item.get("preserve_on_restore")]
    for item in configuration_changes:
        path = root / item["path"]
        if not path.is_file() or digest(path.read_bytes()) != item["after_sha256"]:
            raise ValueError(f"Preserve later edits to {item['path']}; manual merge required")
    for item in reversed(configuration_changes):
        path = root / item["path"]
        if item["before_base64"] is None:
            path.unlink()
        else:
            content = base64.b64decode(item["before_base64"]).decode("utf-8")
            atomic(path, content)
    return {"state": "CONFIGURATION_RESTORED", "profile_data_deleted": False,
            "package_snapshot_retained": True,
            "entrypoint_restore_receipt": str(receipt_path.parent / "entrypoint-receipt.json") if (receipt_path.parent / "entrypoint-receipt.json").exists() else None,
            "native_remove_argv": ["codex", "plugin", "remove", receipt["plugin_selector"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    part = sub.add_parser("plan")
    part.add_argument("--workspace", type=Path, required=True)
    part.add_argument("--features", required=True)
    part.add_argument("--native-manifest", choices=("codex-compat", "portable"), default="codex-compat")
    part.add_argument("--upgrade-from", type=Path, help="Previous installation receipt; preserve settings/features and older snapshots")
    part.add_argument("--hook-delivery", choices=("project", "plugin"), default="project")
    part.add_argument("--registry", default=".session-protocols/profiles.json")
    part.add_argument("--registry-format", choices=("json", "org"), default="json")
    part.add_argument("--bindings", default=".session-protocols/bindings.json")
    part.add_argument("--profiles-root", default=".session-protocols/profiles")
    part.add_argument("--startup-guide", default=DEFAULT_GUIDE, help="Curated local overview for startup_summary's project launcher")
    part.add_argument("--runtime-work-root", help="Existing operator-selected workspace-relative directory for independent Sessions")
    part.add_argument("--enable-derived-profiles", action="store_true",
                      help="Initialize a workspace-local Duplicate/Branch policy with no grants")
    part.add_argument("--enable-single-main", action="store_true",
                      help="Enable single-Main authority on an existing installation")
    part.add_argument("--qualify-native-startup", action="store_true",
                      help="Requalify inline startup on changes to the chosen native executable")
    part.add_argument("--native-codex", help="Explicit native CLI executable for the project launcher; default resolves codex from PATH")
    part.add_argument("--startup-integration", choices=("auto", "sandbox", "project"), default="auto",
                      help="Default auto connects normal codex in recognized Docker sandboxes; project is an explicit manual-launch opt-out")
    part.add_argument("--codex-entrypoint", type=Path, help="Inspected codex symlink used by the actual startup route")
    part.add_argument("--entrypoint-root", type=Path, help="Dispatcher storage; default /usr/local/lib/wb-session-protocols")
    part.add_argument("--exclude", action="append", default=[])
    part.add_argument("--replace-hook-command")
    part = sub.add_parser("apply")
    part.add_argument("--plan", type=Path, required=True)
    part.add_argument("--approval", type=Path, required=True)
    part = sub.add_parser("restore")
    part.add_argument("--receipt", type=Path, required=True)
    part.add_argument("--confirm", action="store_true", required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan": result = plan(args)
        elif args.action == "apply": result = apply(args.plan, args.approval)
        else: result = restore(args.receipt)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Installation not completed: {exc}\n")


if __name__ == "__main__":
    main()
