#!/usr/bin/env python3
"""Plan and stage reviewed skill plugins; never execute candidate/native code."""

import argparse
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


PLAN = "agent-plugins.install-plan.v1"
RECEIPT = "agent-plugins.install-stage-receipt.v1"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?\Z")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def text_json(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


# Check lexical exclusions and resolve named children without accepting a symlink route.
def excluded_path(path, exclusions):
    return any(path == item or path.is_relative_to(item) for item in exclusions)


def normalize_exclusions(values):
    return sorted({Path(os.path.abspath(x)) for x in values}, key=str)


def no_symlinks(path, exclusions=()):
    path = Path(os.path.abspath(path))
    if excluded_path(path, exclusions):
        raise ValueError("Path is within an explicit consumer exclusion")
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError(f"Symlink paths require separate integration: {part}")
    return path


def safe_child(root, relative, exclusions=()):
    part = Path(relative)
    if part.is_absolute() or ".." in part.parts or not part.parts:
        raise ValueError("Managed path must be consumer-relative")
    target = no_symlinks(root / part, exclusions)
    if not target.is_relative_to(root):
        raise ValueError("Managed path escaped consumer")
    return target


# Hash the declared package contents for the immutable inventory, keeping native installation metadata in that identity.
def file_map(root, exclusions=()):
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [x for x in dirs if not excluded_path(Path(directory) / x, exclusions)]
        files = [x for x in files if not excluded_path(Path(directory) / x, exclusions)]
        for name in sorted(dirs + files):
            path = Path(directory) / name
            if path.is_symlink():
                raise ValueError(f"Package contains a symlink: {path.relative_to(root)}")
        dirs[:] = sorted(x for x in dirs if x not in (".git", "__pycache__"))
        for name in sorted(files):
            if name == ".git" or name.endswith((".pyc", ".pyo")):
                continue
            path = Path(directory) / name
            if not path.is_file():
                raise ValueError("Only regular package files are supported")
            result[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    return result


def inventory(source, exclusions=()):
    root = no_symlinks(source, exclusions)
    if not root.is_dir():
        raise ValueError(f"Missing package directory: {root}")
    for exclusion in exclusions:
        if exclusion.is_relative_to(root):
            parts = exclusion.relative_to(root).parts
            if any(x in ("hooks", "apps", ".mcp.json", "mcp.json", "mcpServers.json", "plugin.json", ".codex-plugin", "skills") for x in parts):
                raise ValueError("Exclusions cannot remove known integration or skill/manifest entrypoints; prepare a separately reviewed adaptation")
    files = file_map(root, exclusions)
    manifests = []
    for name, allowed in (
        ("plugin.json", {"$schema", "name", "version", "description", "extensions"}),
        (".codex-plugin/plugin.json", {"name", "version", "description", "skills", "interface"}),
    ):
        if name not in files:
            continue
        value = read_json(root / name)
        if set(value) - allowed:
            raise ValueError(f"Active or unsupported manifest fields in {name}; use reviewed package setup")
        if name == "plugin.json":
            extensions = value.get("extensions", {})
            if set(extensions) - {"com.openai"} or set(extensions.get("com.openai", {})) - {"interface"}:
                raise ValueError("Unsupported portable extension; use reviewed package setup")
        elif value.get("skills", "./skills/") != "./skills/":
            raise ValueError("Only the package-local skills/ entrypoint is supported")
        manifests.append(value)
    if not manifests:
        raise ValueError("Missing plugin manifest")
    name, version = manifests[0].get("name", ""), manifests[0].get("version", "")
    if not NAME.fullmatch(name) or len(name) >= 64 or not VERSION.fullmatch(version):
        raise ValueError("Invalid package name or version")
    if any((x.get("name"), x.get("version")) != (name, version) for x in manifests):
        raise ValueError("Manifest identity disagreement")
    for relative in files:
        parts = Path(relative).parts
        if any(x in ("hooks", "apps", ".mcp.json", "mcp.json", "mcpServers.json") for x in parts):
            raise ValueError("Known active integration surface; use reviewed package-specific setup")
    skills = sorted(x for x in files if x.startswith("skills/") and x.endswith("/SKILL.md"))
    if not skills:
        raise ValueError("No bundled skill entrypoint")
    return {"source": str(root), "name": name, "version": version,
            "source_tree_sha256": sha(encoded(files)), "files": files,
            "skill_entrypoints": skills}


# Collect the selected packages and reject an ambiguous portable or native install identity.
def inventories(sources, exclusions=()):
    values = [inventory(source, exclusions) for source in sources]
    names = [x["name"] for x in values]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate package names in one plan")
    return values


# Require the supplied security review to cover the exact selected package and source pins.
def audit_check(path, packages, exclusions=()):
    path = no_symlinks(path, exclusions)
    data = read_json(path)
    if data.get("schema") != "agent-plugins.security-intake-attestation.v1" or data.get("protocol") != "security-intake":
        raise ValueError("An actual security-intake review attestation is required")
    for key in ("reviewer", "protocol_edition"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"Missing audit {key}")
    for field in ("protocol", "review_record"):
        raw = data["protocol_path"] if field == "protocol" else data[field]
        target = no_symlinks(Path(raw) if Path(raw).is_absolute() else path.parent / raw, exclusions)
        expected = data["protocol_sha256"] if field == "protocol" else data["review_record_sha256"]
        if not target.is_file() or sha(target.read_bytes()) != expected:
            raise ValueError(f"Audit {field} evidence is missing or changed")
    entries = data.get("packages", [])
    if len(entries) != len(packages):
        raise ValueError("Audit package set must equal planned package set")
    for package in packages:
        matching = [x for x in entries if x.get("name") == package["name"]]
        if len(matching) != 1:
            raise ValueError("Audit package identities must be unique")
        item = matching[0]
        if item.get("version") != package["version"] or item.get("source_tree_sha256") != package["source_tree_sha256"]:
            raise ValueError("Audit belongs to different package bytes")
        if item.get("disposition") not in ("ADOPT", "READY_WITH_LIMITS"):
            raise ValueError("Audit did not permit this integration")
        coverage = item.get("inspected_paths")
        if not isinstance(coverage, list) or not coverage or any(x not in package["files"] for x in coverage):
            raise ValueError("Audit must name actual inspected package paths")
        if not isinstance(item.get("limitations"), list):
            raise ValueError("Audit must preserve actual limitations, including an empty list if appropriate")
    return {"path": str(path), "sha256": sha(path.read_bytes()), "attestation": data}


# Capture receiving bytes so a later write can reject intervening changes.
def baseline(path, exclusions=()):
    path = no_symlinks(path, exclusions)
    value = path.read_bytes() if path.exists() else None
    return {"sha256": sha(value) if value is not None else None,
            "bytes_base64": base64.b64encode(value).decode() if value is not None else None}


def ensure_baseline(path, expected, exclusions=()):
    path = no_symlinks(path, exclusions)
    actual = sha(path.read_bytes()) if path.exists() else None
    if actual != expected:
        raise ValueError(f"File changed since planning/staging: {path}")


# Prepare the scope and receiving state for approval. Preparation does not perform the native installation.
def plan(args):
    exclusions = normalize_exclusions(args.exclude)
    root = no_symlinks(args.workspace, exclusions)
    native_home = no_symlinks(args.codex_home, exclusions)
    binary = no_symlinks(args.codex, exclusions)
    if not root.is_dir() or not native_home.is_dir() or not binary.is_file():
        raise ValueError("Choose existing consumer, CODEX_HOME and native binary paths")
    if not NAME.fullmatch(args.marketplace):
        raise ValueError("Use a lowercase marketplace identity")
    packages = inventories(args.source, exclusions)
    audit = audit_check(args.audit, packages, exclusions)
    catalog_root = f".codex/plugin-installer/marketplaces/{args.marketplace}"
    catalog_relative = catalog_root + "/.agents/plugins/marketplace.json"
    catalog_path = safe_child(root, catalog_relative, exclusions)
    before = baseline(catalog_path)
    catalog = read_json(catalog_path) if catalog_path.exists() else {"name": args.marketplace, "plugins": []}
    if catalog.get("name") != args.marketplace or not isinstance(catalog.get("plugins"), list):
        raise ValueError("Existing catalog identity/schema conflicts")
    for package in packages:
        destination = catalog_root + f"/packages/{package['name']}/{package['version']}"
        target = safe_child(root, destination, exclusions)
        if target.exists():
            raise ValueError("Version already staged; inspect it instead of overwriting")
        source = Path(package["source"])
        if target.is_relative_to(source) or source.is_relative_to(target):
            raise ValueError("Source and destination must not contain each other")
        package["destination"] = destination
        package["selector"] = package["name"] + "@" + args.marketplace
        entries = [x for x in catalog["plugins"] if x.get("name") == package["name"]]
        if entries:
            raise ValueError("Existing package entry needs an explicit migration; use a distinct reviewed catalog or package setup")
        catalog["plugins"].append({"name": package["name"],
            "source": {"source": "local", "path": f"./packages/{package['name']}/{package['version']}"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity"})
    commands = [[str(binary), "plugin", "marketplace", "add", str(root / catalog_root), "--json"]]
    commands += [[str(binary), "plugin", "add", x["selector"], "--json"] for x in packages]
    result = {"schema": PLAN, "created_at_utc": now(), "workspace": str(root),
        "codex_home": str(native_home), "native_binary": str(binary),
        "native_binary_sha256": sha(binary.read_bytes()), "marketplace": args.marketplace,
        "catalog_root": catalog_root, "catalog_path": catalog_relative,
        "excluded_paths": [str(x) for x in exclusions],
        "catalog_before": before, "catalog_after_text": text_json(catalog),
        "catalog_after_sha256": sha(text_json(catalog).encode()), "packages": packages,
        "security_review": audit, "selected_hooks": [], "active_integrations": [],
        "native_config_baseline_sha256": baseline(native_home / "config.toml", exclusions)["sha256"],
        "native_environment": {"CODEX_HOME": str(native_home)},
        "native_install_commands": commands,
        "native_remove_commands": [[str(binary), "plugin", "remove", x["selector"]] for x in packages],
        "scope": "Staging writes only the named consumer catalog/snapshots and receipt. Native commands separately register/install/enable in the explicit CODEX_HOME; discovery is user-scoped, not guaranteed workspace-only.",
        "limits": ["Audit and authorization are external attestations, not machine-proven judgments.",
                   "Known active integration surfaces are declined; this is not a complete malicious-content detector.",
                   "Stage does not execute native commands, establish trust or verify model behavior.",
                   "Generic automation adds new catalog entries only; updates use a separately reviewed migration/package setup."]}
    result["plan_sha256"] = sha(encoded(result))
    return result


def load_plan(path):
    data = read_json(no_symlinks(path))
    expected = data.pop("plan_sha256", None)
    if data.get("schema") != PLAN or sha(encoded(data)) != expected:
        raise ValueError("Plan identity changed")
    data["plan_sha256"] = expected
    return data


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".plugin-installer-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


# Reconcile the approved plan, security evidence and receiving baseline before an explicit stage write.
def stage(args):
    data = load_plan(args.plan)
    exclusions = normalize_exclusions(data["excluded_paths"])
    approval = read_json(no_symlinks(args.approval, exclusions))
    if (approval.get("schema") != "agent-plugins.install-authorization.v1" or
        approval.get("approved") is not True or approval.get("plan_sha256") != data["plan_sha256"] or
        not isinstance(approval.get("user_decision"), str) or not approval["user_decision"].strip() or
        not isinstance(approval.get("authorization_source"), str) or not approval["authorization_source"].strip()):
        raise ValueError("Actual authorization for this exact plan is required")
    root = no_symlinks(data["workspace"], exclusions)
    native_home = no_symlinks(data["codex_home"], exclusions)
    binary = no_symlinks(data["native_binary"], exclusions)
    if sha(binary.read_bytes()) != data["native_binary_sha256"]:
        raise ValueError("Native binary changed; review/re-plan")
    ensure_baseline(native_home / "config.toml", data["native_config_baseline_sha256"], exclusions)
    if data["selected_hooks"] or data["active_integrations"]:
        raise ValueError("This helper does not stage active integrations")
    packages = inventories([x["source"] for x in data["packages"]], exclusions)
    if any((x["files"], x["name"], x["version"]) != (y["files"], y["name"], y["version"])
           for x, y in zip(packages, data["packages"])):
        raise ValueError("Package changed after review/planning")
    audit = audit_check(data["security_review"]["path"], packages, exclusions)
    if audit != data["security_review"]:
        raise ValueError("Review attestation changed; re-plan")
    catalog = safe_child(root, data["catalog_path"], exclusions)
    ensure_baseline(catalog, data["catalog_before"]["sha256"])
    destinations = [safe_child(root, x["destination"], exclusions) for x in data["packages"]]
    if any(path.exists() for path in destinations):
        raise ValueError("A package version already exists; preserve it")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    receipt_path = safe_child(root, f".codex/plugin-installer/installations/{stamp}-{data['plan_sha256'][:12]}/receipt.json", exclusions)
    receipt = {"schema": RECEIPT, "created_at_utc": now(), "status": "STAGING",
               "plan": data, "authorization": approval,
               "native_state": "NOT_EXECUTED", "receipt_path": str(receipt_path)}
    atomic(receipt_path, text_json(receipt).encode())
    try:
        for package, destination in zip(data["packages"], destinations):
            destination.mkdir(parents=True, exist_ok=False)
            for relative, expected in package["files"].items():
                value = safe_child(Path(package["source"]), relative, exclusions).read_bytes()
                if sha(value) != expected:
                    raise ValueError("Source changed during staging")
                target = safe_child(destination, relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(value)
            if file_map(destination) != package["files"]:
                raise ValueError("Staged snapshot verification failed")
        ensure_baseline(catalog, data["catalog_before"]["sha256"])
        atomic(catalog, data["catalog_after_text"].encode())
        receipt["status"] = "STAGED"
        receipt["completed_at_utc"] = now()
        atomic(receipt_path, text_json(receipt).encode())
    except Exception as error:
        receipt["status"] = "FAILED"
        receipt["error"] = str(error)
        receipt["recovery"] = "Retained snapshots/plan are inert. Inspect the catalog and use guarded restoration if it matches this plan; native commands were not run."
        atomic(receipt_path, text_json(receipt).encode())
        raise
    return {"status": "STAGED", "receipt": str(receipt_path),
            "native_state": "NOT_EXECUTED", "native_environment": data["native_environment"],
            "native_install_commands": data["native_install_commands"],
            "native_remove_commands": data["native_remove_commands"]}


# Restore only receipt-owned files after explicit confirmation and baseline verification.
def restore(args):
    if not args.confirm:
        raise ValueError("Explicit restoration confirmation required")
    receipt_path = no_symlinks(args.receipt)
    receipt = read_json(receipt_path)
    if receipt.get("schema") != RECEIPT or receipt.get("status") not in ("STAGED", "FAILED"):
        raise ValueError("Choose an unrestored stage receipt")
    data = receipt["plan"]
    core = dict(data)
    expected = core.pop("plan_sha256", None)
    if core.get("schema") != PLAN or sha(encoded(core)) != expected:
        raise ValueError("Receipt plan changed")
    exclusions = normalize_exclusions(data["excluded_paths"])
    root = no_symlinks(data["workspace"], exclusions)
    target = safe_child(root, data["catalog_path"], exclusions)
    current = sha(target.read_bytes()) if target.exists() else None
    if current not in (data["catalog_before"]["sha256"], data["catalog_after_sha256"]):
        raise ValueError("Catalog changed later; refuse to overwrite")
    original = data["catalog_before"]["bytes_base64"]
    if original is None:
        if target.exists():
            target.unlink()
    else:
        value = base64.b64decode(original, validate=True)
        if sha(value) != data["catalog_before"]["sha256"]:
            raise ValueError("Original catalog bytes changed")
        atomic(target, value)
    receipt["status"] = "STAGE_RESTORED"
    receipt["restored_at_utc"] = now()
    atomic(receipt_path, text_json(receipt).encode())
    return {"status": "STAGE_RESTORED", "snapshots": "RETAINED", "native_state": "NOT_UNDONE",
            "native_remove_commands": data["native_remove_commands"],
            "limit": "Native remove/marketplace removal requires separately authorized, scoped execution. Owner records are retained."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inv = sub.add_parser("inventory")
    inv.add_argument("--source", type=Path, action="append", required=True)
    inv.add_argument("--exclude", type=Path, action="append", default=[])
    p = sub.add_parser("plan")
    p.add_argument("--workspace", type=Path, required=True)
    p.add_argument("--source", type=Path, action="append", required=True)
    p.add_argument("--marketplace", required=True)
    p.add_argument("--codex", type=Path, required=True)
    p.add_argument("--codex-home", type=Path, required=True)
    p.add_argument("--audit", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--exclude", type=Path, action="append", default=[])
    s = sub.add_parser("stage")
    s.add_argument("--plan", type=Path, required=True)
    s.add_argument("--approval", type=Path, required=True)
    r = sub.add_parser("restore")
    r.add_argument("--receipt", type=Path, required=True)
    r.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "inventory":
            exclusions = normalize_exclusions(args.exclude)
            result = {"packages": inventories(args.source, exclusions),
                      "excluded_paths": [str(x) for x in exclusions]}
        elif args.command == "plan":
            result = plan(args)
            output = no_symlinks(args.output, normalize_exclusions(args.exclude))
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf-8") as stream:
                stream.write(text_json(result))
        elif args.command == "stage":
            result = stage(args)
        else:
            result = restore(args)
        print(text_json(result), end="")
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(text_json({"error": str(error)}), file=sys.stderr, end="")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
