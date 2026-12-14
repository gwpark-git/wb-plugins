#!/usr/bin/env python3
"""Prepare reviewed plugins or inspect a local collection. Only doctor --codex invokes a runtime."""

import argparse
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import unicodedata
import tempfile


LEGACY_PLAN = "agent-plugins.install-plan.v1"
LEGACY_RECEIPT = "agent-plugins.install-stage-receipt.v1"
PLAN = "agent-plugins.install-plan.v2"
RECEIPT = "agent-plugins.install-stage-receipt.v2"
REVIEW = "agent-plugins.security-intake-attestation.v2"
APPROVAL = "agent-plugins.install-authorization.v2"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?\Z")
MANIFESTS = ("plugin.json", ".codex-plugin/plugin.json")
ACTIVE = {"hooks", "hooks.json", "apps", ".app.json", ".mcp.json", "mcp.json", "mcpservers.json",
          ".lsp.json", "lsp.json", "commands", ".claude-plugin"}
ACTIONS = ["stage", "native-install"]


def require(condition, reason):
    """Stop the operation before acting on an inconsistent declaration."""
    if not condition:
        raise ValueError(reason)


def fields(row, *names):
    """Unknown fields cannot silently enlarge a reviewed action."""
    require(isinstance(row, dict) and set(row) == set(names), "Unexpected or missing record fields")


def stated(value):
    """Screen blanks and unfilled examples. Only a person can judge the substance."""
    return (isinstance(value, str) and value.strip() and
            not value.strip().upper().startswith(("ACTUAL_", "REPLACE_", "FROM_", "TODO", "TBD", "<")) and
            "DO_NOT_SUBMIT" not in value.upper())


def sha(data):
    """SHA-256 identifies observed bytes."""
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    """Sort keys for stable fingerprints while retaining list order."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def now():
    """Use UTC for evidence and validity comparisons."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def unique(rows):
    """Reject repeated keys at every JSON depth."""
    require(len(rows) == len(dict(rows)), "Repeated JSON key")
    return dict(rows)


def unsupported(_):
    """Reject non-JSON numeric values."""
    raise ValueError("Invalid JSON number")


def regular(path):
    """Require one ordinary file, including for evidence, baselines and binary pins."""
    info = path.stat(follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Only single-link regular files are supported")
    return info


def fingerprint(path):
    """Stream large files. Detect replacement or change while observing a local input."""
    before = regular(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    after = regular(path)
    require(os.path.samestat(before, after) and before.st_ctime_ns == after.st_ctime_ns, "File changed during read")
    return digest.hexdigest()


def parsed(raw):
    """Parse inert metadata only, never linked resources."""
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=unsupported)


def read_json(path):
    """Limit input records to the local declarative workflow."""
    path = Path(path)
    require(regular(path).st_size <= 16 * 1024 * 1024, "Metadata exceeds 16 MiB")
    return parsed(path.read_bytes())


def text_json(value):
    """Use UTF-8 JSON with a final newline for stored records."""
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


# Check lexical exclusions and resolve named children without accepting a symlink route.
def excluded_path(path, exclusions):
    """Match the named root as well as anything beneath it."""
    return any(path == item or path.is_relative_to(item) for item in exclusions)


def normalize_exclusions(values):
    """Deduplicate lexical paths without touching excluded names."""
    return sorted({Path(os.path.abspath(x)) for x in values}, key=str)


def no_symlinks(path, exclusions=()):
    """Check exclusions first and refuse aliases in every parent."""
    path = Path(os.path.abspath(path))
    if excluded_path(path, exclusions):
        raise ValueError("Path is within an explicit consumer exclusion")
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError(f"Symlink paths require separate integration: {part}")
    return path


def safe_child(root, relative, exclusions=()):
    """Resolve a local child without escaping the managed directory."""
    part = Path(relative)
    if part.is_absolute() or ".." in part.parts or not part.parts:
        raise ValueError("Managed path must be consumer-relative")
    target = no_symlinks(root / part, exclusions)
    if not target.is_relative_to(root):
        raise ValueError("Managed path escaped consumer")
    return target


def walk_error(error):
    """An incomplete inventory must never be treated as an empty directory."""
    raise error


# Hash the declared package contents for the immutable inventory, keeping native installation metadata in that identity.
def file_map(root, exclusions=(), *, snapshot=False, executable=None):
    """Hash local files. Prune excluded input first. In a received copy count even unexpected cache files."""
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        dirs[:] = [x for x in dirs if not excluded_path(Path(directory) / x, exclusions)]
        files = [x for x in files if not excluded_path(Path(directory) / x, exclusions)]
        keys = set()
        for name in sorted(dirs + files):
            path = Path(directory) / name
            key = unicodedata.normalize("NFC", name).casefold()
            require(key not in keys and name.isprintable() and "\\" not in name and name == name.rstrip(" ."),
                    "Ambiguous or unsupported filename")
            keys.add(key)
            require(not path.is_symlink(), "Package contains a symlink")
            require(key not in ACTIVE, "Known active integration surface requires package-specific setup")
        if not snapshot:
            dirs[:] = sorted(x for x in dirs if x not in (".git", "__pycache__"))
        for name in sorted(files):
            if not snapshot and (name == ".git" or name.endswith((".pyc", ".pyo"))):
                continue
            path = Path(directory) / name
            key = path.relative_to(root).as_posix()
            result[key] = fingerprint(path)
            if executable is not None and regular(path).st_mode & 0o111:
                executable.append(key)
    return result


def manifest(path, portable):
    """Admit local skill metadata only. Active installation has a different owner."""
    value = read_json(path)
    allowed = {"name", "version", "description"} | ({"$schema", "extensions"} if portable else {"skills", "interface"})
    require(isinstance(value, dict) and not set(value) - allowed, "Active or unsupported manifest fields")
    if portable:
        extensions = value.get("extensions", {})
        require(isinstance(extensions, dict) and not set(extensions) - {"com.openai"}, "Unsupported portable extension")
        display = extensions.get("com.openai", {})
        require(isinstance(display, dict) and not set(display) - {"interface"}, "Unsupported extension")
    else:
        require(value.get("skills", "./skills/") == "./skills/", "Only local skills/ entrypoints are supported")
        display = value
    interface = display.get("interface", {})
    require(isinstance(interface, dict) and not set(interface) - {"displayName", "shortDescription", "longDescription"}
            and all(isinstance(v, str) for v in interface.values()), "Unsupported interface metadata")
    require(all(isinstance(value.get(k, ""), str) for k in ("name", "version", "description", "$schema")),
            "Invalid manifest values")
    name, version = value.get("name", ""), value.get("version", "")
    require(NAME.fullmatch(name) and len(name) < 64 and VERSION.fullmatch(version), "Invalid package name or version")
    return name, version


def inventory(source, exclusions=()):
    """Identify a candidate without invoking it. Preserve all sources of discoverable instructions."""
    root = no_symlinks(source, exclusions)
    require(root.is_dir(), "Missing package directory")
    for exclusion in exclusions:
        if exclusion.is_relative_to(root):
            parts = {x.casefold() for x in exclusion.relative_to(root).parts}
            require(not parts.intersection(ACTIVE | {"plugin.json", ".codex-plugin", "skills", "agents.md"}),
                    "Exclusions cannot remove known integration or skill/manifest entrypoints")
    executable = []
    files = file_map(root, exclusions, executable=executable)
    identities = [manifest(root / m, m == "plugin.json") for m in MANIFESTS if m in files]
    require(identities and len(set(identities)) == 1, "Missing manifest or identity disagreement")
    name, version = identities[0]
    skills = sorted(x for x in files if x.startswith("skills/") and x.endswith("/SKILL.md"))
    require(skills, "No bundled skill entrypoint")
    required = set(skills).union(m for m in MANIFESTS if m in files)
    required.update(x for x in files if Path(x).name.casefold() in {"agents.md", "openai.yaml", "skill.md"})
    # These two packages participate in a subsequent bootstrap. Their review procedures travel with them.
    if name in {"wb-plugin-installer", "wb-security-intake"}:
        for folder in ("scripts", "references"):
            require(not any(path.is_relative_to(root / folder) for path in exclusions),
                    "A bootstrap procedure or helper cannot be removed by exclusion")
        required.update(x for x in files if x.startswith(("scripts/", "references/")))
    return {"source": str(root), "name": name, "version": version,
            "source_tree_sha256": sha(encoded(files)), "files": files, "executable_paths": sorted(executable),
            "skill_entrypoints": skills, "required_paths": sorted(required)}


# Collect the selected packages and reject an ambiguous portable or native install identity.
def inventories(sources, exclusions=()):
    """One unambiguous source and target per package identity."""
    values = [inventory(source, exclusions) for source in sources]
    names = [x["name"] for x in values]
    require(names and len(names) == len(set(names)), "Empty batch or duplicate package names")
    return values


def consumer_file(raw, exclusions, packages, home, workspace):
    """Keep operator evidence outside candidates, the native home and managed output."""
    path = no_symlinks(raw, exclusions)
    for folder in [home, workspace / ".codex/plugin-installer", *(Path(p["source"]) for p in packages)]:
        require(not path.is_relative_to(folder), "Keep consumer records outside package and managed directories")
    return path


def procedure(args, home, exclusions):
    """Pin the selected Intake procedure as data, including its independent bootstrap route."""
    require(bool(args.intake) != bool(args.bootstrap_intake), "Choose one Intake route")
    root = no_symlinks(args.intake or args.bootstrap_intake, exclusions)
    paths = (*MANIFESTS, "skills/security-intake/SKILL.md", "references/protocol.org")
    files = {name: safe_child(root, name, exclusions) for name in paths}
    name, version = manifest(files[MANIFESTS[0]], True)
    require(name == "wb-security-intake" and manifest(files[MANIFESTS[1]], False) == (name, version),
            "Intake manifest identity disagreement")
    if args.intake:
        require(root.parent.name == name and root.name == version and
                root.parent.parent.parent == home / "plugins/cache" and NAME.fullmatch(root.parent.parent.name),
                "Use the selected native cache path or explicitly reviewed inert bootstrap")
    require(all(regular(p).st_size for p in files.values()), "Missing Intake procedure")
    return {"route": "selected" if args.intake else "inert-bootstrap", "root": str(root), "version": version,
            "pins": {key: fingerprint(p) for key, p in files.items()}}


def review_subject(args, packages, exclusions):
    """Rebuild the trust boundary from operator arguments, never from paths proposed by a candidate."""
    root = no_symlinks(args.workspace, exclusions)
    home = no_symlinks(args.codex_home, exclusions)
    binary = no_symlinks(args.codex, exclusions)
    require(root.is_dir() and home.is_dir() and binary.is_file() and os.access(binary, os.X_OK),
            "Choose an existing workspace, native home and executable client")
    require(NAME.fullmatch(args.marketplace) and len(args.marketplace) < 64, "Use a lowercase marketplace identity")
    require(stated(args.recipient), "Name the receiving audience")
    for item in packages:
        source = Path(item["source"])
        require(not any(p.is_relative_to(source) for p in (root, home, binary)) and
                not source.is_relative_to(root / ".codex/plugin-installer"), "Source overlaps managed or native inputs")
    controls = [no_symlinks(path, exclusions) for path in args.control]
    require(len(controls) == len(set(controls)), "Duplicate control")
    record = consumer_file(args.review_record, exclusions, packages, home, root)
    # A received snapshot must be checked as a whole. Never descend into an excluded portion to do so.
    for package in packages:
        for directory in (root / locations(args.marketplace)[0] / "packages" / package["name"] / package["version"],
                          home / "plugins/cache" / args.marketplace / package["name"]):
            require(not excluded_path(directory, exclusions) and not any(p.is_relative_to(directory) for p in exclusions),
                    "A receiving directory overlaps a consumer exclusion")
    require(record not in controls, "Review record and controls must be separate")
    return {"workspace": str(root), "codex_home": str(home), "marketplace": args.marketplace,
            "recipient": args.recipient, "native_binary": str(binary), "native_binary_sha256": fingerprint(binary),
            "installer_sha256": fingerprint(no_symlinks(__file__)), "intake": procedure(args, home, exclusions),
            "review_record": str(record), "controls": {str(p): fingerprint(p) for p in controls},
            "excluded_paths": list(map(str, exclusions)), "proposed_effects": list(ACTIONS), "hooks": [],
            "active_integrations": [], "native_scope": "CODEX_HOME including other workspaces using it",
            "packages": [{k: p[k] for k in ("name", "version", "source", "source_tree_sha256",
                                              "required_paths", "executable_paths")} for p in packages]}


def request_review(args):
    """Prepare a pending handoff. No selection, inspection, consent or runtime success is inferred."""
    exclusions = normalize_exclusions(args.exclude)
    packages = inventories(args.source, exclusions)
    subject = review_subject(args, packages, exclusions)
    return {"schema": REVIEW, "protocol": "security-intake", "subject": subject,
            "reviewer": "", "review_record_sha256": "", "reviewed_effects": [], "valid_until": None,
            "packages": [{"name": p["name"], "origin": "", "inspected_paths": [],
                          "disposition": "PENDING", "limitations": []} for p in packages]}


def current_until(value):
    """Use an actual owner's deadline, without imposing an arbitrary review frequency."""
    if value is not None:
        require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
                "Use UTC seconds or null")
        until = datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        require(datetime.datetime.now(datetime.timezone.utc) < until, "Evidence expired")


# Require the supplied security review to cover the exact selected package and source pins.
def audit_check(path, packages, subject, exclusions):
    """Bind the reviewer declaration to independently observed inputs and the full receiving scope."""
    path = consumer_file(path, exclusions, packages, Path(subject["codex_home"]), Path(subject["workspace"]))
    require(str(path) != subject["review_record"] and str(path) not in subject["controls"],
            "Keep the attestation, control and substantive review separate")
    data = read_json(path)
    require(isinstance(data, dict) and data.get("schema") == REVIEW,
            "Complete a v2 Security Intake review for this receiver. Earlier records remain historical evidence")
    fields(data, "schema", "protocol", "subject", "reviewer", "review_record_sha256",
           "reviewed_effects", "valid_until", "packages")
    require(data["protocol"] == "security-intake" and stated(data["reviewer"]), "An actual reviewer is required")
    require(encoded(data["subject"]) == encoded(subject), "Review subject changed. Check inputs, controls and receiver")
    require(data["reviewed_effects"] in (["stage"], ACTIONS), "State which effects the review supports")
    current_until(data["valid_until"])
    record = Path(subject["review_record"])
    require(regular(record).st_size <= 16 * 1024 * 1024, "Keep a bounded review record")
    evidence = record.read_bytes()
    require(evidence.strip() and sha(evidence) == data["review_record_sha256"], "Review evidence is missing or changed")
    entries = data["packages"]
    require(isinstance(entries, list) and len(entries) == len(packages), "Review the complete package set")
    for item, package in zip(entries, packages):
        fields(item, "name", "origin", "disposition", "inspected_paths", "limitations")
        require(item["name"] == package["name"] and stated(item["origin"]), "Check package origin and order")
        decision = item["disposition"]
        require(decision in ("ADOPT", "READY_WITH_LIMITS"), "Audit did not permit this integration")
        coverage = item["inspected_paths"]
        require(isinstance(coverage, list) and all(isinstance(p, str) for p in coverage) and
                len(coverage) == len(set(coverage)) and
                set(package["required_paths"]) <= set(coverage) <= package["files"].keys(),
                "Include every manifest and instruction entrypoint in actual review coverage")
        limits = item["limitations"]
        require(isinstance(limits, list) and all(map(stated, limits)), "Record substantive limitations")
        if decision == "READY_WITH_LIMITS":
            require(limits, "State the actual limits")
        else:
            require(not limits and len(coverage) == len(package["files"]),
                    "Use READY_WITH_LIMITS for unread files or limited scope")
    return {"path": str(path), "sha256": fingerprint(path), "attestation": data}


def locations(marketplace):
    """Derive the only supported managed catalogue from its local name."""
    require(isinstance(marketplace, str) and NAME.fullmatch(marketplace), "Invalid catalogue name")
    folder = f".codex/plugin-installer/marketplaces/{marketplace}"
    return folder, folder + "/.agents/plugins/marketplace.json"


# Capture receiving bytes so a later write can reject intervening changes.
def baseline(path):
    """Retain recoverable catalogue bytes. Native configuration is hashed separately."""
    if not path.exists():
        return {"sha256": None, "bytes_base64": None}
    require(regular(path).st_size <= 2 * 1024 * 1024, "Catalogue exceeds 2 MiB")
    value = path.read_bytes()
    return {"sha256": sha(value), "bytes_base64": base64.b64encode(value).decode()}


def original_bytes(before):
    """Validate both absence and exact original bytes before writing or restoring."""
    fields(before, "sha256", "bytes_base64")
    if before["bytes_base64"] is None:
        require(before["sha256"] is None, "Invalid absent catalogue")
        return None
    value = base64.b64decode(before["bytes_base64"], validate=True)
    require(sha(value) == before["sha256"], "Original catalogue bytes changed")
    return value


def file_pin(path, exclusions):
    """Read a nullable baseline only at an admitted location."""
    target = no_symlinks(path, exclusions)
    return fingerprint(target) if target.exists() else None


def ensure_baseline(path, expected, exclusions=()):
    """Refuse the next step when an owner has changed the file."""
    require(file_pin(path, exclusions) == expected, f"File changed since planning/staging: {path}")


# Prepare the scope and receiving state for approval. Preparation does not perform the native installation.
def plan(args, earlier=None, phase="stage"):
    """Build the sole permitted plan or reproduce it before a transition. Never execute native commands."""
    exclusions = normalize_exclusions(args.exclude)
    packages = inventories(args.source, exclusions)
    if earlier:
        require(encoded(packages) == encoded([{k: v for k, v in p.items() if k not in ("selector", "destination")}
                                              for p in earlier["packages"]]), "Package changed after review/planning")
    subject = review_subject(args, packages, exclusions)
    root, home = Path(subject["workspace"]), Path(subject["codex_home"])
    audit = audit_check(args.audit, packages, subject, exclusions)
    folder, relative = locations(args.marketplace)
    catalog = safe_child(root, relative, exclusions)
    config = home / "config.toml"
    if earlier:
        before = earlier["catalog_before"]
        ensure_baseline(catalog, before["sha256"] if phase in ("stage", "publishing") else earlier["catalog_after_sha256"], exclusions)
        native = earlier["native_config_baseline_sha256"]
        if phase != "installed":
            ensure_baseline(config, native, exclusions)
    else:
        before = baseline(catalog)
        native = file_pin(config, exclusions)
    original = original_bytes(before)
    value = parsed(original) if original is not None else {"name": args.marketplace, "plugins": []}
    require(isinstance(value, dict) and value.get("name") == args.marketplace and
            isinstance(value.get("plugins"), list), "Existing catalog identity/schema conflicts")
    # Re-registering an existing catalogue can expose other entries. Leave active or remote catalogues to their owner.
    for entry in value["plugins"]:
        require(isinstance(entry, dict) and isinstance(entry.get("source"), dict), "Check existing catalog entry")
        origin, policy = entry["source"], entry.get("policy", {})
        require(isinstance(policy, dict) and policy.get("installation", "AVAILABLE") == "AVAILABLE" and
                origin.get("source") == "local" and isinstance(origin.get("path"), str) and
                origin["path"].startswith("./") and "\\" not in origin["path"], "Review existing catalog effects")
        safe_child(root / folder, origin["path"], exclusions)
    names = [entry["name"] for entry in value["plugins"]]
    require(all(isinstance(name, str) and NAME.fullmatch(name) for name in names) and len(names) == len(set(names)),
            "Ambiguous existing catalog")
    for package in packages:
        name, version = package["name"], package["version"]
        require(name not in names, "Existing package entry needs an explicit migration")
        destination = f"{folder}/packages/{name}/{version}"
        target = safe_child(root, destination, exclusions)
        if phase == "stage":
            require(not target.exists(), "Version already staged. Preserve it")
        package["destination"] = destination
        package["selector"] = name + "@" + args.marketplace
        value["plugins"].append({"name": name, "source": {"source": "local", "path": f"./packages/{name}/{version}"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}, "category": "Productivity"})
    binary = subject["native_binary"]
    commands = [[binary, "plugin", "marketplace", "add", str(root / folder), "--json"]]
    commands += [[binary, "plugin", "add", x["selector"], "--json"] for x in packages]
    native_reviewed = audit["attestation"]["reviewed_effects"] == ACTIONS
    result = {"schema": PLAN, "created_at_utc": earlier["created_at_utc"] if earlier else now(),
        "workspace": str(root), "codex_home": str(home), "native_binary": binary,
        "native_binary_sha256": subject["native_binary_sha256"], "marketplace": args.marketplace,
        "catalog_root": folder, "catalog_path": relative, "excluded_paths": subject["excluded_paths"],
        "catalog_before": before, "catalog_after_text": text_json(value),
        "catalog_after_sha256": sha(text_json(value).encode()), "packages": packages,
        "security_review": audit, "selected_hooks": [], "active_integrations": [],
        "native_config_baseline_sha256": native, "native_environment": {"CODEX_HOME": str(home)},
        "native_install_commands": commands if native_reviewed else [],
        "native_remove_commands": [[binary, "plugin", "remove", x["selector"]] for x in packages] if native_reviewed else [],
        "scope": "Stage writes the named workspace snapshots, catalogue and receipt. Native registration and "
                 "enablement affect other workspaces using this CODEX_HOME and require native-install scope.",
        "limits": ["The operator verifies the actual review, receiving authority and current grants.",
                   "Known active integrations are declined. Source executability is recorded and staged files are inert.",
                   "No candidate or native command is run. Installation and effective use need separate evidence.",
                   "Existing entries need a separately reviewed migration."]}
    result["plan_sha256"] = sha(encoded(result))
    if earlier:
        require(encoded(result) == encoded(earlier), "Plan differs from the independently reconstructed operation")
    return result


def validated_plan(data, schema=PLAN):
    """Validate the internal identity. The independent approval must still identify this plan."""
    core = dict(data)
    expected = core.pop("plan_sha256", None)
    require(core.get("schema") == schema and sha(encoded(core)) == expected, "Plan identity changed")
    return data


def recheck(data, phase):
    """Use only the operator plan pinned by approval to reopen the original inputs."""
    subject = data["security_review"]["attestation"]["subject"]
    procedure = subject["intake"]
    args = argparse.Namespace(workspace=data["workspace"], codex_home=data["codex_home"],
        codex=data["native_binary"], marketplace=data["marketplace"], exclude=data["excluded_paths"],
        source=[p["source"] for p in data["packages"]], audit=data["security_review"]["path"],
        recipient=subject["recipient"], review_record=subject["review_record"], control=list(subject["controls"]),
        intake=procedure["root"] if procedure["route"] == "selected" else None,
        bootstrap_intake=procedure["root"] if procedure["route"] == "inert-bootstrap" else None)
    plan(args, data, phase)


def operator_path(path, data):
    """Control records must come from the operator, outside the tree being adopted."""
    return consumer_file(path, normalize_exclusions(data["excluded_paths"]), data["packages"],
                         Path(data["codex_home"]), Path(data["workspace"]))


def authorization(path, data):
    """An explicit stage decision need not permit native activation."""
    path = operator_path(path, data)
    approval = read_json(path)
    fields(approval, "schema", "approved", "plan_sha256", "user_decision", "authorization_source",
           "effects", "valid_until")
    require(approval["schema"] == APPROVAL and approval["approved"] is True and
            approval["plan_sha256"] == data["plan_sha256"] and stated(approval["user_decision"]) and
            stated(approval["authorization_source"]) and approval["effects"] in (["stage"], ACTIONS),
            "Actual authorization for this exact plan and effects is required")
    require(approval["effects"] == ["stage"] or data["security_review"]["attestation"]["reviewed_effects"] == ACTIONS,
            "The review covers staging only. Reconcile native scope with the review owner")
    current_until(approval["valid_until"])
    return approval


def atomic(path, value):
    """Replace one file atomically. This does not make the entire installation transactional."""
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


def verify_copy(target, package):
    """Count all received files. A byte match cannot justify newly executable files."""
    executable = []
    require(target.is_dir() and file_map(target, snapshot=True, executable=executable) == package["files"]
            and not executable, "Received snapshot contents or executable modes differ")


# Reconcile the approved plan, security evidence and receiving baseline before an explicit stage write.
def stage(args):
    """Prepare inert copies only. Revalidate source, receiving state and authorization before publication."""
    path = no_symlinks(args.plan)
    data = validated_plan(read_json(path))
    operator_path(path, data)
    approval = authorization(args.approval, data)
    recheck(data, "stage")
    exclusions = normalize_exclusions(data["excluded_paths"])
    root = Path(data["workspace"])
    catalog = safe_child(root, data["catalog_path"], exclusions)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    receipt_path = safe_child(root, f".codex/plugin-installer/installations/{stamp}-{data['plan_sha256'][:12]}/receipt.json",
                              exclusions)
    receipt = {"schema": RECEIPT, "created_at_utc": now(), "status": "STAGING",
               "plan": data, "authorization": approval,
               "native_state": "NOT_EXECUTED", "receipt_path": str(receipt_path)}
    require(len(text_json(receipt).encode()) < 16 * 1024 * 1024 - 65536,
            "Receipt too large for safe readback. Split the batch")
    receipt_path.parent.mkdir(parents=True, mode=0o700, exist_ok=False)
    atomic(receipt_path, text_json(receipt).encode())
    args.stage_receipt = str(receipt_path)  # Point the operator to a partial write on a handled failure.
    try:
        for package in data["packages"]:
            destination = safe_child(root, package["destination"], exclusions)
            destination.mkdir(parents=True, mode=0o700, exist_ok=False)
            for relative, expected in package["files"].items():
                source = safe_child(Path(package["source"]), relative, exclusions)
                regular(source)
                target = safe_child(destination, relative, exclusions)
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open("rb") as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                require(fingerprint(target) == expected, "Source changed during staging")
        recheck(data, "publishing")
        for package in data["packages"]:
            verify_copy(safe_child(root, package["destination"], exclusions), package)
        require(approval == authorization(args.approval, data), "Authorization changed during staging")
        ensure_baseline(catalog, data["catalog_before"]["sha256"], exclusions)
        atomic(catalog, data["catalog_after_text"].encode())
        receipt["status"] = "STAGED"
        receipt["completed_at_utc"] = now()
        atomic(receipt_path, text_json(receipt).encode())
    except Exception as error:
        receipt["status"] = "FAILED"
        receipt["error"] = str(error)
        receipt["recovery"] = ("Keep partial snapshots. Inspect the catalogue before guarded restoration. "
                               "The helper did not run native commands.")
        atomic(receipt_path, text_json(receipt).encode())
        raise
    return {"status": "STAGED", "receipt": str(receipt_path), "native_state": "NOT_EXECUTED",
            "next": "Run check --phase staged. Stop there unless review and permission both cover native use."}


def read_receipt(path, *, recovery=False):
    """Accept an original managed receipt only. Keep earlier records usable for restoration alone."""
    path = no_symlinks(path)
    receipt = read_json(path)
    legacy = recovery and receipt["schema"] == LEGACY_RECEIPT
    require(legacy or receipt["schema"] == RECEIPT, "Unknown receipt edition")
    require(receipt["status"] in (("STAGED", "FAILED", "STAGING") if recovery else ("STAGED",)),
            "Choose an applicable unrestored receipt")
    data = validated_plan(receipt["plan"], LEGACY_PLAN if legacy else PLAN)
    exclusions = normalize_exclusions(data["excluded_paths"])
    root = no_symlinks(data["workspace"], exclusions)
    folder, relative = locations(data["marketplace"])
    require(data["catalog_root"] == folder and data["catalog_path"] == relative and
            sha(data["catalog_after_text"].encode()) == data["catalog_after_sha256"], "Unexpected catalogue route or bytes")
    home = safe_child(root, ".codex/plugin-installer/installations", exclusions)
    require(path.parent.parent == home and str(path) == receipt["receipt_path"] and path.name == "receipt.json" and
            re.fullmatch(r"[0-9]{8}T[0-9]{12}Z-" + data["plan_sha256"][:12], path.parent.name),
            "Use the original managed receipt location")
    return receipt


def check(args):
    """Report one observed phase. Native execution, configuration review and discovery remain independent."""
    phase = args.phase
    require(phase in ("staged", "before-native", "installed"), "Unknown receiving phase")
    receipt = read_receipt(args.receipt)
    data = receipt["plan"]
    approval = authorization(args.approval, data)
    if phase != "staged":
        require(approval["effects"] == ACTIONS, "Native installation needs explicit authorization")
    recheck(data, phase)
    exclusions = normalize_exclusions(data["excluded_paths"])
    home = Path(data["codex_home"])
    for package in data["packages"]:
        verify_copy(safe_child(Path(data["workspace"]), package["destination"], exclusions), package)
        if phase != "staged":
            relative = f"plugins/cache/{data['marketplace']}/{package['name']}/{package['version']}"
            cache = safe_child(home, relative, exclusions)
            if phase == "before-native":
                require(not cache.parent.exists(), "Existing native version needs owner reconciliation")
            else:
                verify_copy(cache, package)
    result = {"phase": phase, "plan_sha256": data["plan_sha256"], "staged_files": "MATCH",
              "native_cache": "MATCH" if phase == "installed" else "NOT_VERIFIED",
              "native_state": "NOT_EXECUTED_BY_HELPER", "effective_use": "UNVERIFIED",
              "reviewed_effects": data["security_review"]["attestation"]["reviewed_effects"],
              "authorized_effects": approval["effects"],
              "reviews": [{"name": p["name"], "disposition": p["disposition"], "limitations": p["limitations"],
                           "uninspected_paths": sorted(item["files"].keys() - set(p["inspected_paths"]))}
                          for p, item in zip(data["security_review"]["attestation"]["packages"], data["packages"])]}
    if phase == "before-native":
        result.update(native_install_commands=data["native_install_commands"], native_environment=data["native_environment"])
    if phase == "installed":
        result.update(config_before=data["native_config_baseline_sha256"],
                      config_observed=file_pin(home / "config.toml", exclusions),
                      next="Check the actual configuration delta, native selection, discovery and application separately.")
    return result


# Restore only receipt-owned files after explicit confirmation and baseline verification.
def restore(args):
    """Guard the sole managed catalogue even if the earlier source or review has expired."""
    require(args.confirm, "Explicit restoration confirmation required")
    receipt = read_receipt(args.receipt, recovery=True)
    data = receipt["plan"]
    exclusions = normalize_exclusions(data["excluded_paths"])
    target = safe_child(Path(data["workspace"]), data["catalog_path"], exclusions)
    current = file_pin(target, exclusions)
    require(current in (data["catalog_before"]["sha256"], data["catalog_after_sha256"]),
            "Catalog changed later. Refuse to overwrite")
    original = original_bytes(data["catalog_before"])
    if current != data["catalog_before"]["sha256"]:
        if original is None:
            target.unlink()
        else:
            atomic(target, original)
    ensure_baseline(target, data["catalog_before"]["sha256"], exclusions)
    receipt["status"] = "STAGE_RESTORED"
    receipt["restored_at_utc"] = now()
    atomic(no_symlinks(args.receipt, exclusions), text_json(receipt).encode())
    return {"status": "STAGE_RESTORED", "snapshots": "RETAINED", "native_state": "NOT_UNDONE",
            "limit": "Native removal needs its own authority and operator readback. Owner records are retained."}


def main():
    """The CLI writes only explicit new records, authorized staging and a confirmed guarded restore."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    def collection_args(command):
        command.add_argument("--scope", choices=("wb-plugins", "wb-templates", "wb-applications"),
                             help="Required for a collection. Plugins alone, Templates with Plugins, or the full Workbench")
        command.add_argument("--mode", choices=("minimum", "normal"),
                             help="Required for a collection. Essential first task or full selected collection."
                                  " Use one mode for all included scopes.")
        command.add_argument("--plugins", type=Path, help="Local wb-plugins if no unique sibling exists")
        command.add_argument("--templates", type=Path, help="Local wb-templates for full installation")
        command.add_argument("--exclude", type=Path, action="append", default=[])

    for name in ("start", "doctor"):
        command = sub.add_parser(name, allow_abbrev=False,
                                 help="Plan first use" if name == "start" else "Check source, registration and discovery")
        collection_args(command)
        command.add_argument("--root", type=Path, required=True, help="Local directory of the selected scope")
        command.add_argument("--json", action="store_true", help="Include version, Skill and recovery detail")
        if name == "doctor":
            command.add_argument("--workspace", type=Path, required=True)
            command.add_argument("--codex-home", type=Path, required=True)
            command.add_argument("--codex", type=Path, help="Opt in to discovery using this reviewed local executable")
            command.add_argument("--graph", type=Path, help="New directory for an optional wb Ontology projection")
            command.add_argument("--session-plan", type=Path, help="Selected plan for checking transformed Session files")
            for flag in ("--summary", "--connection"):
                command.add_argument(flag, choices=("seen", "missing", "unknown"), default="unknown",
                                     help="Report an actual observation, independent of configured features")

    for name in ("inventory", "request-review", "plan"):
        command = sub.add_parser(name, allow_abbrev=False)
        inputs = command.add_mutually_exclusive_group(required=True)
        inputs.add_argument("--source", type=Path, action="append")
        inputs.add_argument("--collection", type=Path, help="Select the declarative batch from a local collection")
        collection_args(command)
        if name == "inventory":
            continue
        command.add_argument("--workspace", type=Path, required=True)
        command.add_argument("--marketplace", required=True)
        command.add_argument("--recipient", required=True)
        command.add_argument("--codex", type=Path, required=True)
        command.add_argument("--codex-home", type=Path, required=True)
        route = command.add_mutually_exclusive_group(required=True)
        route.add_argument("--intake", type=Path, help="Selected wb-security-intake cache directory")
        route.add_argument("--bootstrap-intake", type=Path, help="Separately reviewed inert procedure root")
        command.add_argument("--review-record", type=Path, required=True)
        command.add_argument("--control", type=Path, action="append", default=[], help="Additional approved input file")
        if name == "plan":
            command.add_argument("--audit", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
    stage_cmd = sub.add_parser("stage", allow_abbrev=False)
    stage_cmd.add_argument("--plan", type=Path, required=True)
    stage_cmd.add_argument("--approval", type=Path, required=True)
    verify = sub.add_parser("check", allow_abbrev=False)
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--approval", type=Path, required=True)
    verify.add_argument("--phase", choices=("staged", "before-native", "installed"), required=True)
    recovery = sub.add_parser("restore", allow_abbrev=False)
    recovery.add_argument("--receipt", type=Path, required=True)
    recovery.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    try:
        if args.command in ("start", "doctor") or getattr(args, "collection", None):
            require(sys.version_info >= (3, 11), "Collection commands require Python 3.11 or later.")
            require(args.scope and args.mode, "Choose --scope and --mode for a collection.")
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from collection import batch, run
            if args.command in ("start", "doctor"):
                raise SystemExit(run(args))
            args.source = batch(args)
        elif getattr(args, "source", None):
            require(not (args.scope or args.mode or args.plugins or args.templates),
                    "Use collection options only with --collection.")
        if args.command == "inventory":
            exclusions = normalize_exclusions(args.exclude)
            result = {"packages": inventories(args.source, exclusions), "excluded_paths": list(map(str, exclusions))}
        elif args.command in ("request-review", "plan"):
            result = plan(args) if args.command == "plan" else request_review(args)
            subject = result["subject"] if args.command == "request-review" else result["security_review"]["attestation"]["subject"]
            output = consumer_file(args.output, normalize_exclusions(args.exclude), subject["packages"],
                                   Path(subject["codex_home"]), Path(subject["workspace"]))
            require(str(output) != subject["review_record"], "Keep the review record separate")
            raw = text_json(result).encode()
            require(len(raw) < 15 * 1024 * 1024, "Split a large batch before staging")
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with output.open("xb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(raw)
            result = {"output": str(output), "status": "REVIEW_REQUIRED" if args.command == "request-review" else "PLANNED"}
            if args.command == "request-review":
                result.update(skill="wb-security-intake:security-intake", procedure=subject["intake"],
                              next="Perform the review. The draft is pending and no candidate has run.")
            else:
                result["plan_sha256"] = read_json(output)["plan_sha256"]
        else:
            result = {"stage": stage, "check": check, "restore": restore}[args.command](args)
        print(text_json(result), end="")
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError, IndexError, OverflowError) as error:
        if args.command in ("start", "doctor") or getattr(args, "collection", None):
            # Avoid printing arbitrary metadata, configuration lines or private paths.
            message = str(error) if type(error) is ValueError else "Unreadable collection, setup or output directory."
            failure = {"error": message}
        else:
            failure = {"error": str(error)}
        if getattr(args, "stage_receipt", None):
            failure["receipt"] = args.stage_receipt
        print(text_json(failure), file=sys.stderr, end="")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
