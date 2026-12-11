"""Transactional derived Profile creation and the trusted scoped source reader."""
import ctypes
import datetime as dt
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import uuid


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
HEX = re.compile(r"[0-9a-f]{64}")
RELATION = "wb.derived-profile.v1"
MAX_FILE = 2 ** 20
MAX_SELECTED = 32
KINDS = {"duplicate", "branch"}
TABLE = "* Derived Profiles v1"
ACTIONS = {"derived-preview", "derived-create", "derived-lookup", "derived-context", "derived-status", "derived-admission", "derived-cancel"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def key(data):
    return digest(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Invalid bounded identity")
    return value


def selected(values):
    if not isinstance(values, (list, tuple)) or len(values) > MAX_SELECTED:
        raise ValueError("Select at most 32 named sources")
    ids = [identifier(item) for item in values]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate source selector")
    return ids


def safe(api, root, config, value):
    """Refuse aliases, symlinks, excluded paths and noncanonical spellings."""
    relative = api.runtime_path(config, value)
    path = root / relative
    for part in (path, *path.parents):
        if part == root:
            break
        if part.is_symlink():
            raise ValueError("A derived route changed its canonical location")
    return path


def regular(path, limit=MAX_FILE):
    # Open every directory by handle. The filesystem object selected by the
    # trusted reader stays confined if a writable descendant is renamed.
    parts = path.absolute().parts
    flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(parts[0], flags | os.O_DIRECTORY)
    try:
        for part in parts[1:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as file:
            meta = os.fstat(file.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_size > limit:
                raise ValueError("Expected bounded regular file at the selected route")
            raw = file.read(limit + 1)
    finally:
        os.close(directory)
    if len(raw) > limit:
        raise ValueError("Source exceeded its byte boundary")
    return raw


def metadata(path):
    data = json.loads(regular(path))
    if not isinstance(data, dict):
        raise ValueError("Expected a metadata object")
    return data


def policy(api, root, config):
    if not config.get("derived_policy"):
        raise ValueError("Operator has not configured derived Profile authority")
    data = metadata(safe(api, root, config, config["derived_policy"]))
    if (data.get("schema") != "wb.derived-policy.v1" or not isinstance(data.get("principals"), dict)
            or not isinstance(data.get("destinations"), list) or not isinstance(data.get("grants"), list)
            or not isinstance(data.get("sources"), dict)):
        raise ValueError("Invalid operator derived Profile policy")
    identifier(data["workspace_id"])
    return data


def principal_for(data, thread, principal):
    threads = data["principals"].get(identifier(principal))
    if not isinstance(threads, list) or identifier(thread) not in threads:
        raise ValueError("No current operator authorization for this principal and Thread")
    return principal


def destination(data, principal, source, child, kind):
    match = {"principal": principal, "source": source, "child": child, "kind": kind}
    if match not in data["destinations"]:
        raise ValueError("This principal has no current permission for the chosen destination")


def validate_layout(api, config, name, row):
    directory = (PurePosixPath(config["profiles_root"]) / name).as_posix()
    if (not api.NAME.fullmatch(name) or not isinstance(row, dict) or row.get("kind") not in KINDS
            or row.get("entry") != directory + "/INDEX.org" or row.get("relation") != directory + "/relation.json"):
        raise ValueError("Invalid typed derived owner identity")
    return directory


def validate_record(api, root, config, name, row):
    directory = validate_layout(api, config, name, row)
    path = safe(api, root, config, row["relation"])
    record = metadata(path)
    if (record.get("schema") != RELATION or record.get("child") != name or record.get("kind") != row["kind"]
            or record.get("owner") != row["entry"] or record.get("work_root") != directory + "/work"
            or not api.NAME.fullmatch(record.get("source", "")) or record["source"] == name
            or not HEX.fullmatch(record.get("fingerprint", "")) or not isinstance(record.get("inventory"), list)):
        raise ValueError("Derived relation identity or edition is invalid")
    reserve = reservation(api, root, config, name)
    stamp = metadata(reserve)
    if (stamp.get("schema") != "wb.derived-reservation.v1" or stamp.get("relation_sha256") != key(record)
            or stamp.get("fingerprint") != record["fingerprint"] or stamp.get("child") != name):
        raise ValueError("Derived relation disagrees with its durable creation intent")
    if not safe(api, root, config, row["entry"]).is_file():
        raise ValueError("Registered derived owner is unavailable")
    return record


def validate_registry(api, root, config, ordinary, derived):
    for name, row in derived.items():
        if name in ordinary:
            raise ValueError("Duplicate Profile registry identity")
        validate_layout(api, config, name, row)


def relation(api, root, config, name):
    row = api.profiles(root, config).get(name, {})
    if not row.get("kind"):
        raise ValueError("Select a registered derived Profile")
    return validate_record(api, root, config, name, row)


def disposition(api, root, config, record):
    path = str(PurePosixPath(record["owner"]).with_name("disposition.json"))
    state = metadata(safe(api, root, config, path)).get("status")
    if state not in {"ACTIVE", "ARCHIVED", "REMOVED"}:
        raise ValueError("Unknown derived Profile disposition")
    return state


def status(api, root, config, name):
    record = relation(api, root, config, name)
    return {**{field: record[field] for field in ("child", "source", "kind", "work_root", "selectors", "operation")},
            "status": disposition(api, root, config, record)}


def authorized_names(data, thread, principal=None):
    names = set()
    for dest in data["destinations"]:
        actor = dest.get("principal")
        if principal is not None and principal != actor:
            continue
        threads = data["principals"].get(actor)
        if isinstance(threads, list) and thread in threads:
            names.add((dest["child"], dest["kind"], dest["source"]))
    return names


def visible(api, root, config, known, thread, principal=None):
    result = {name: row for name, row in known.items() if not row.get("kind")}
    if thread and config.get("derived_policy"):
        allowed = authorized_names(policy(api, root, config), thread, principal)
        for name, row in known.items():
            if any(name == child and row.get("kind") == kind for child, kind, _ in allowed):
                result[name] = row
        current = api.bindings(root, config).get("bindings", {}).get(thread, {}).get("profile")
        if known.get(current, {}).get("kind") == "branch":
            return {current: result[current]} if current in result else {}
    return result


def allowed_record(api, root, config, name, thread, data, principal=None):
    row = api.profiles(root, config).get(name, {})
    allowed = authorized_names(data, thread, principal)
    if not any((name, row.get("kind")) == (child, kind) for child, kind, source in allowed):
        raise ValueError("No current authorization for this derived destination")
    record = validate_record(api, root, config, name, row)
    if ((name, record["kind"], record["source"]) not in allowed or data["workspace_id"] != record["workspace_id"]):
        raise ValueError("Derived relation differs from the authorized destination")
    return record


def activation(api, root, config, name, thread):
    data = policy(api, root, config)
    record = allowed_record(api, root, config, name, thread, data)
    if disposition(api, root, config, record) != "ACTIVE":
        raise ValueError("The derived Profile is inactive")
    if record["kind"] == "branch":
        if api.component("branch_runtime").verify_admission(root, config, name, thread) is not True:
            raise ValueError("Branch research requires a current confined native Thread admission")


def work_file(api, root, config, name, relative):
    record = relation(api, root, config, name)
    path = safe(api, root, config, relative)
    if not path.is_relative_to(root / record["work_root"]) or not path.is_file():
        raise ValueError("A Branch handoff must use its own local work file")
    return path


def grant(data, principal, source, child, kind, selector):
    permitted = {"copy", "shared"} if kind == "duplicate" else {"live", "shared"}
    matches = [row for row in data["grants"] if isinstance(row, dict) and
               (row.get("principal"), row.get("source"), row.get("child"), row.get("selector"))
               == (principal, source, child, selector)]
    if len(matches) != 1 or matches[0].get("action") not in permitted:
        return None
    row = matches[0]
    # One-use/result/attachment permissions have separate consumption owners.
    if set(row) - {"principal", "source", "child", "selector", "action", "sha256", "expires_at"}:
        return None
    if "expires_at" in row:
        expires = dt.datetime.fromisoformat(row["expires_at"])
        if expires.tzinfo is None or expires <= dt.datetime.now(dt.timezone.utc):
            return None
    return row


def section_bytes(path, section):
    raw = regular(path)
    text = raw.decode("utf-8")
    if not section:
        return text
    if path.suffix.lower() != ".org" or not isinstance(section, str) or "\n" in section:
        raise ValueError("A selected section must be one exact Org heading")
    headings = list(re.finditer(r"^(\*+) +([^\r\n]+)\r?$", text, re.MULTILINE))
    matches = [i for i, head in enumerate(headings) if head[2].strip() == section]
    if len(matches) != 1:
        raise ValueError("Section is missing or ambiguous")
    idx = matches[0]
    start = headings[idx]
    end = next((h.start() for h in headings[idx + 1:] if len(h[1]) <= len(start[1])), len(text))
    return text[start.start():end]


def resolve(api, root, config, data, principal, source, child, kind, selector, source_owner):
    row = grant(data, principal, source, child, kind, selector)
    if not row:
        return {"selector": selector, "action": "omit", "reason": "No current destination grant"}, None
    target = data["sources"].get(selector, {})
    try:
        path = safe(api, root, config, target["path"])
        parent = (root / source_owner).parent
        control = [config["registry"], config["state_root"], config["bindings"], config["derived_policy"], ".codex"]
        profiles_root = root / config["profiles_root"]
        if (any(path.is_relative_to(root / route) for route in control)
                or any(part.startswith(".") for part in path.relative_to(root).parts
                       if part not in PurePosixPath(config["profiles_root"]).parts)
                or path.suffix.lower() not in {".org", ".txt", ".csv", ".tsv", ".md"}
                or path.name in {"SESSION_RECORDS.json", "INDEX.org"} and path != root / source_owner):
            raise ValueError("Source is outside scientific scope")
        if target.get("owner") == "shared":
            if path.is_relative_to(profiles_root) or row["action"] != "shared":
                raise ValueError("Shared reference owner mismatch")
        elif target.get("owner") == source:
            if not path.is_relative_to(parent) or row["action"] == "shared":
                raise ValueError("Source owner mismatch")
            if path.relative_to(parent).parts[0] in {"reconciliation", "lifecycle-events", "disclosures", "parking"}:
                raise ValueError("Control record is outside scientific scope")
        else:
            raise ValueError("Unknown scientific owner")
        if row["action"] == "copy" and path.suffix.lower() not in {".org", ".txt", ".csv", ".tsv"}:
            raise ValueError("This format does not have a qualified independent-copy link policy")
        section = target.get("section")
        text = section_bytes(path, section)
        sha = digest(text.encode())
        if "sha256" in row and sha != row["sha256"]:
            return {"selector": selector, "action": "omit", "reason": "Renew edition-specific access"}, None
        return {"selector": selector, "action": row["action"], "path": target["path"], "section": section,
                "sha256": sha, "bytes": len(text.encode())}, text
    except (ValueError, KeyError, TypeError, OSError):
        return {"selector": selector, "action": "unavailable", "reason": "Authorized source is unavailable"}, None


ORG_LINK = re.compile(
    r"\[\[([^]\n]+)\](?:\[([^]\n]*)\])?\]"
    r"|(?<![\w+.\-])((?:file(?:\+[a-z0-9_-]+)?|attachment|https?|ftp|doi|id|elisp|shell):[^\s<>\[\]]+)",
    re.IGNORECASE,
)


def copy_material(root, item, text, inventory):
    """Only copy granted link targets. Shared dependencies are logical selectors."""
    routes = {(root / other["path"], other.get("section")): other
              for other in inventory if other["action"] in {"copy", "shared"}}
    dependencies = []
    def repl(match):
        value = match[1] or match[3]
        other = None
        if value[:5].lower() == "file:":
            value, _, heading = value[5:].partition("::")
            normalized = Path(os.path.normpath((root / item["path"]).parent / value))
            other = routes.get((normalized, heading.lstrip("* ") or None))
        if other:
            dependencies.append({"selector": other["selector"], "action": other["action"]})
            if other["action"] == "shared":
                return "Shared reference =" + other["selector"] + "= (resolve current access)"
            return "[[file:" + other["selector"] + ".org][" + other["selector"] + "]]"
        dependencies.append({"action": "omit", "reason": "Dependency outside selected copy or shared scope"})
        return "[dependency omitted from this copy]"
    if Path(item["path"]).suffix.lower() not in {".org", ".csv", ".tsv", ".txt"}:
        raise ValueError("Independent copies support Org or plain data with reviewed links")
    text = ORG_LINK.sub(repl, text)
    # Includes, setup, macros and file-backed result forms can fetch unselected
    # bytes. For an independent copy keep their omission visible.
    def omit(match):
        dependencies.append({"action": "omit", "reason": "File-dependent Org directive"})
        return "# External directive omitted from this copy"
    text = re.sub(r"^#\+(?:include|setupfile|macro|bind|call|results|bibliography|link):[^\n]*", omit,
                  text, flags=re.MULTILINE | re.IGNORECASE)
    return text, dependencies


def input_identity(api, root, config, thread, principal, source, child, kind, selectors):
    if (kind not in KINDS or not api.NAME.fullmatch(source) or not api.NAME.fullmatch(child) or source == child):
        raise ValueError("Select a distinct source and derived name")
    api.require_legacy(root, config, source, thread)
    selectors = selected(selectors)
    data = policy(api, root, config)
    principal_for(data, thread, principal)
    destination(data, principal, source, child, kind)
    bound = api.bound(root, config, thread)
    if not bound or bound.get("profile") != source:
        raise ValueError("Source activation must match the confirmed authorizing Thread")
    source_row = api.profiles(root, config)[source]
    if source_row.get("kind") == "branch":
        raise ValueError("A Branch cannot be used as a source in this single-parent pilot")
    if source_row.get("kind"):
        activation(api, root, config, source, thread)
    return data, {"kind": kind, "source": source, "profile": child, "thread": thread, "principal": principal,
                  "selectors": selectors, "activation": api.binding_digest(bound), "workspace_id": data["workspace_id"]}


def plan(api, root, config, data, inputs):
    source, child = inputs["source"], inputs["profile"]
    rec = api.profile_recovery(root, config, source)
    source_owner = rec["owner_path"]
    inventory, material = [], {}
    for selector in inputs["selectors"]:
        item, text = resolve(api, root, config, data, inputs["principal"], source, child, inputs["kind"], selector, source_owner)
        inventory.append(item)
        if item["action"] == "copy":
            material[selector] = text
    for item in inventory:
        selector = item["selector"]
        if selector in material:
            text, links = copy_material(root, item, material[selector], inventory)
            item.update(copy="seed/" + selector + ".org", copy_sha256=digest(text.encode()), dependencies=links)
            material[selector] = text
    cutoff = {"owner": source_owner, "owner_sha256": digest(regular(safe(api, root, config, source_owner))),
              "handoff_sha256": rec.get("handoff_sha256"), "handoff_path": rec["handoff_path"]}
    if (len(json.dumps(inventory, ensure_ascii=False, indent=2).encode()) >= MAX_FILE // 2 or
            any(len(text.encode()) > MAX_FILE for text in material.values())):
        raise ValueError("Selected starting material exceeds the supported bounded manifest")
    fingerprint = key({"inputs": inputs, "inventory": inventory, "cutoff": cutoff})
    return {"state": "PREVIEW", "profile": child, "source": source, "kind": inputs["kind"],
            "fingerprint": fingerprint, "cutoff": cutoff, "items": inventory}, material


def reservation(api, root, config, child):
    return safe(api, root, config, config["state_root"] + "/derived-reservations/" + child + ".json")


def ticket(api, root, config, principal, operation):
    return safe(api, root, config, config["state_root"] + "/derived-operations/" +
                key([identifier(principal), identifier(operation)]) + ".json")


def preview(api, root, config, thread, principal, source, child, kind, selectors):
    with api.locked(root, config):
        data, inputs = input_identity(api, root, config, thread, principal, source, child, kind, selectors)
        if (child in api.profiles(root, config) or reservation(api, root, config, child).exists()
                or safe(api, root, config, config["profiles_root"] + "/" + child).exists()):
            raise ValueError("Requested derived name is occupied")
        return plan(api, root, config, data, inputs)[0]


def durable_dirs(api, path):
    if not path.exists():
        durable_dirs(api, path.parent)
        path.mkdir(mode=0o700, exist_ok=True)
        api.sync_directory(path.parent)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a trusted directory")


def install_new_directory(src, dst):
    """Publish without replacing even an empty unrelated directory."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        result = libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(os.fsencode(src), os.fsencode(dst), 4)
    else:
        raise ValueError("Atomic non-replacing directory publication is unavailable")
    if result:
        e = ctypes.get_errno()
        if e == errno.EEXIST:
            raise ValueError("Unrelated directory occupies the derived destination")
        raise OSError(e, os.strerror(e))


def publish_registry(api, root, config, child, row):
    registry = safe(api, root, config, config["registry"])
    if config.get("registry_format", "json") != "org":
        data = metadata(registry)
        data.setdefault("derived_profiles_v1", {})[child] = row
        api.write_json(registry, data)
        return
    original = regular(registry).decode()
    line = (f"| {row['kind'].title()} | ={child}= | [[file:{os.path.relpath(root / row['entry'], registry.parent)}][Owner]] | "
            f"{os.path.relpath(root / row['relation'], registry.parent)} |\n")
    matches = list(re.finditer(r"^\* Derived Profiles v1\n", original, re.MULTILINE))
    if not matches:
        api.atomic(registry, original.rstrip("\n") + "\n\n" + TABLE + "\n"
                   "| Kind | Registered name | Entry | Relation |\n|------+-----------------+-------+----------|\n" + line)
        return
    if len(matches) != 1:
        raise ValueError("Ambiguous typed derived registry table")
    header_end = original.find("\n", original.find("|---", matches[0].end()))
    if header_end < matches[0].end():
        raise ValueError("Invalid typed derived table")
    api.atomic(registry, original[:header_end + 1] + line + original[header_end + 1:])


def validate_stage(directory, intent, *, partial=False):
    wanted = intent["files"]
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError("Prepared derived owner contains an unexpected symlink")
        name = path.relative_to(directory).as_posix()
        if path.is_dir() and name in {"work", "seed"}:
            continue
        if name not in wanted or digest(regular(path)) != wanted[name]:
            raise ValueError("Prepared derived owner changed; reconcile the durable intent")
        actual.add(name)
    if not partial and (actual != set(wanted) or not (directory / "work").is_dir()):
        raise ValueError("Incomplete prepared derived owner")


def seed_files(record, material):
    inventory = record["inventory"]
    lines = [f"#+title: {record['child']} — Session Profile", "#+language: en", "",
             f"Created as a {record['kind']} from ={record['source']}= at {record['created_at']}.",
             "Local research directory: =work/=. Consult the relation for source editions.", "", "* Starting material"]
    files = {}
    for item in inventory:
        label = item["selector"]
        if item["action"] == "copy":
            lines.append(f"- [[file:{item['copy']}][{label}]]")
            files[item["copy"]] = material[label]
        else:
            lines.append(f"- ={label}= — {item['action']}")
    files["INDEX.org"] = "\n".join(lines) + "\n"
    for name, data in {"relation.json": record, "disposition.json": {"status": "ACTIVE"},
                       "SESSION_RECORDS.json": {"records": []}}.items():
        files[name] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return files


def public_receipt(intent):
    return {field: intent[field] for field in ("state", "operation", "profile", "source", "kind", "owner", "fingerprint")}


def lookup(api, root, config, principal, operation):
    data = policy(api, root, config)
    if principal not in data["principals"]:
        raise ValueError("Unknown operator principal")
    path = ticket(api, root, config, principal, operation)
    with api.locked(root, config):
        if not path.exists():
            return {"state": "UNKNOWN", "operation": operation}
        intent = metadata(path)
        api.require_legacy(root, config, intent["source"], intent["scope"][0])
        principal_for(data, intent["scope"][0], principal)
        destination(data, principal, intent["source"], intent["profile"], intent["kind"])
        known = api.profiles(root, config)
        if intent["state"] == "PREPARED" and intent["profile"] in known:
            record = relation(api, root, config, intent["profile"])
            if record["operation"] != operation or record["fingerprint"] != intent["fingerprint"]:
                raise ValueError("Registry visibility disagrees with prepared operation; reconcile its owner")
            intent["state"] = "COMMITTED"
            api.write_json(path, intent)
        return public_receipt(intent)


def create(api, root, config, thread, principal, source, child, kind, selectors, operation, fingerprint):
    identifier(operation)
    if not isinstance(fingerprint, str) or not HEX.fullmatch(fingerprint):
        raise ValueError("Supply the exact preview fingerprint")
    journal = ticket(api, root, config, principal, operation)
    with api.locked(root, config):
        api.require_legacy(root, config, source, thread)
        # A lost acknowledgement must be recoverable even after source retirement.
        if journal.exists():
            intent = metadata(journal)
            if (intent["fingerprint"] != fingerprint or intent["scope"] !=
                    [thread, principal, source, child, kind, selected(selectors)]):
                raise ValueError("Creation operation already has different inputs")
            if intent["state"] in {"CANCELLING", "CANCELLED"}:
                raise ValueError("This operation was cancelled; use a new preview and operation")
            if intent["state"] == "COMMITTED":
                authority = policy(api, root, config)
                principal_for(authority, thread, principal)
                destination(authority, principal, source, child, kind)
                relation(api, root, config, child)
                return public_receipt(intent)
        else:
            intent = None
        data, inputs = input_identity(api, root, config, thread, principal, source, child, kind, selectors)
        reserve = reservation(api, root, config, child)
        base = config["profiles_root"] + "/" + child
        final = safe(api, root, config, base)
        regrow = {"kind": kind, "entry": base + "/INDEX.org", "relation": base + "/relation.json"}
        known = api.profiles(root, config)
        if child in known:
            if not intent or known[child] != regrow or relation(api, root, config, child)["operation"] != operation:
                raise ValueError("Requested derived name already exists")
            intent["state"] = "COMMITTED"
            api.write_json(journal, intent)
            return public_receipt(intent)
        view, material = plan(api, root, config, data, inputs)
        if view["fingerprint"] != fingerprint:
            raise ValueError("Source, selection or grant changed; cancel any unpublished operation with derived-cancel, then obtain a fresh preview")
        if intent is None:
            if final.exists() or reserve.exists():
                raise ValueError("Requested derived name is occupied")
            intent = {"state": "RESERVED", "scope": [thread, principal, source, child, kind, list(selectors)],
                      "fingerprint": fingerprint, "operation": operation, "profile": child, "source": source,
                      "kind": kind, "owner": regrow["entry"], "created_at": api.now(), "stage_id": uuid.uuid4().hex}
        record = {"schema": RELATION, "workspace_id": data["workspace_id"], "child": child, "kind": kind,
                  "source": source, "source_owner": view["cutoff"]["owner"], "owner": regrow["entry"],
                  "work_root": base + "/work", "initial_status": "ACTIVE", "operation": operation,
                  "created_at": intent["created_at"], "cutoff": view["cutoff"], "fingerprint": fingerprint,
                  "policy": config["derived_policy"], "selectors": inputs["selectors"], "inventory": view["items"]}
        stamp = {"schema": "wb.derived-reservation.v1", "child": child, "operation": operation,
                 "principal": principal, "fingerprint": fingerprint, "stage_id": intent["stage_id"], "relation_sha256": key(record)}
        files = seed_files(record, material)
        wanted = {name: digest(raw.encode()) for name, raw in files.items()}
        if not journal.exists():
            intent["files"] = wanted
            durable_dirs(api, journal.parent)
            api.write_json(journal, intent)
        if intent["files"] != wanted:
            raise ValueError("Creation materials differ from the original durable intent")
        if reserve.exists() and metadata(reserve) != stamp:
            raise ValueError("A different operation reserved the derived name")
        durable_dirs(api, reserve.parent)
        api.write_json(reserve, stamp)
        stage = safe(api, root, config, config["profiles_root"] + "/.derived-stage-" + intent["stage_id"])
        if intent["state"] == "RESERVED":
            if final.exists():
                raise ValueError("Unrelated owner occupies the destination")
            durable_dirs(api, stage / "work")
            for name, raw in files.items():
                target = safe(api, root, config, (stage / name).relative_to(root).as_posix())
                durable_dirs(api, target.parent)
                if target.exists() and digest(regular(target)) != wanted[name]:
                    raise ValueError("Unexpected content in reserved stage")
                if not target.exists():
                    api.atomic(target, raw)
            intent.update(state="PREPARED", files=wanted)
            validate_stage(stage, intent)
            api.write_json(journal, intent)
        if intent["state"] != "PREPARED":
            raise ValueError("Unknown creation intent")
        # Revalidate the authorized edition immediately before publication.
        fresh = policy(api, root, config)
        principal_for(fresh, thread, principal)
        destination(fresh, principal, source, child, kind)
        if plan(api, root, config, fresh, inputs)[0]["fingerprint"] != fingerprint:
            raise ValueError("Source or grant changed during prepare; use derived-cancel, then reopen preview")
        if stage.exists():
            validate_stage(stage, intent)
            install_new_directory(stage, final)
            api.sync_directory(final.parent)
        validate_stage(final, intent)
        publish_registry(api, root, config, child, regrow)
        if relation(api, root, config, child) != record:
            raise ValueError("Published derived identity needs reconciliation")
        intent["state"] = "COMMITTED"
        api.write_json(journal, intent)
        return public_receipt(intent)


def cancel(api, root, config, thread, principal, operation, fingerprint):
    """Preserve exactly the unpublished operation's own files and free its name."""
    journal = ticket(api, root, config, principal, operation)
    with api.locked(root, config):
        data = policy(api, root, config)
        principal_for(data, thread, principal)
        intent = metadata(journal)
        child = intent["profile"]
        api.require_legacy(root, config, intent["source"], thread)
        destination(data, principal, intent["source"], child, intent["kind"])
        if (intent["scope"][:2] != [thread, principal] or intent["fingerprint"] != fingerprint or
                intent["operation"] != operation):
            raise ValueError("Cancellation requires the exact original principal, Thread and fingerprint")
        if intent["state"] == "CANCELLED":
            return public_receipt(intent)
        stage = safe(api, root, config, config["profiles_root"] + "/.derived-stage-" + intent["stage_id"])
        final = safe(api, root, config, config["profiles_root"] + "/" + child)
        retained = stage.with_name(".derived-cancelled-" + intent["stage_id"])
        reserve = reservation(api, root, config, child)
        if intent["state"] in {"RESERVED", "PREPARED"}:
            if child in api.profiles(root, config):
                raise ValueError("The name is registered; reconcile by exact operation lookup")
            own = metadata(reserve) if reserve.exists() else {}
            if own and (own.get("stage_id") != intent["stage_id"] or own.get("principal") != principal):
                raise ValueError("The name now belongs to a different reservation")
            if final.exists() and (stage.exists() or intent["state"] != "PREPARED" or not own):
                raise ValueError("An unrelated owner occupies the destination; manual reconciliation required")
            if retained.exists():
                raise ValueError("Unregistered content at the retention destination")
            source = final if final.exists() else stage
            origin = "none"
            if source.exists():
                validate_stage(source, intent, partial=intent["state"] == "RESERVED" and source == stage)
                origin = "owner" if source == final else "stage"
            intent.update(state="CANCELLING", cancel_origin=origin, cancel_partial=intent["state"] == "RESERVED")
            api.write_json(journal, intent)
        if intent["state"] != "CANCELLING":
            raise ValueError("Only an exact unpublished creation can be cancelled")
        if intent["cancel_origin"] != "none":
            source = final if intent["cancel_origin"] == "owner" else stage
            if not retained.exists():
                validate_stage(source, intent, partial=intent["cancel_partial"])
                install_new_directory(source, retained)
                api.sync_directory(retained.parent)
            validate_stage(retained, intent, partial=intent["cancel_partial"])
        if reserve.exists() and metadata(reserve).get("stage_id") == intent["stage_id"]:
            reserve.unlink()
            api.sync_directory(reserve.parent)
        intent.update(state="CANCELLED", cancelled_at=api.now())
        api.write_json(journal, intent)
        return public_receipt(intent)


def live_items(api, root, config, data, record, principal, selectors, budget):
    parent_ready = True
    if record["kind"] == "branch" and any(
            grant(data, principal, record["source"], record["child"], "branch", item)
            for item in selectors if item in record["selectors"]):
        try:
            parent = api.profile_recovery(root, config, record["source"])
            parent_ready = parent["owner_path"] == record["source_owner"]
        except (ValueError, KeyError, OSError, TypeError):
            parent_ready = False
    remaining = budget
    rows = []
    for selector in selectors:
        pending = {"selector": selector, "status": "withheld"}
        rows.append(pending)
        if selector not in record["selectors"]:
            continue
        if record["kind"] == "duplicate" and not any(
                entry["selector"] == selector and entry["action"] == "shared" for entry in record["inventory"]):
            pending["reason"] = "Open independent starting material from its owned copy"
            continue
        item, text = resolve(api, root, config, data, principal, record["source"], record["child"],
                             record["kind"], selector, record["source_owner"])
        if item["action"] not in {"live", "shared"}:
            pending.update(status="unavailable" if item["action"] == "unavailable" else "withheld",
                           reason=item.get("reason", "Independent starting material is available in its local copy"))
            continue
        if not parent_ready and item["action"] == "live":
            pending.update(status="unavailable", reason="The current parent recovery could not be verified")
        elif item["bytes"] > remaining:
            pending.update(status="over_budget", reason="Narrow the request to fit the effective byte budget")
        else:
            remaining -= item["bytes"]
            pending.update(status="delivered", section=item["section"], bytes=item["bytes"],
                           sha256=item["sha256"], text=text, native_read="unobserved", used="unobserved")
    return rows


def admission(api, root, config, thread, principal, profile, contents_pid, native_socket, session_id):
    data = policy(api, root, config)
    principal_for(data, thread, principal)
    record = allowed_record(api, root, config, profile, thread, data, principal)
    api.require_legacy(root, config, record["source"], thread)
    bound = api.bound(root, config, thread)
    if (not bound or bound["profile"] != profile or record["kind"] != "branch"
            or disposition(api, root, config, record) != "ACTIVE"
            or not api.component("branch_runtime").verify_admission(
                root, config, profile, thread, contents_pid=contents_pid, native_socket=native_socket, session_id=session_id)):
        raise ValueError("Current destination admission could not be verified")
    return {"state": "ADMITTED", "profile": profile, "thread": thread}


def context(api, root, config, thread, principal, profile, request, selectors, budget):
    identifier(request)
    selectors = selected(selectors)
    if type(budget) is not int or budget < 0:
        raise ValueError("Supply the available request byte budget")
    with api.locked(root, config):
        data = policy(api, root, config)
        principal_for(data, thread, principal)
        record = allowed_record(api, root, config, profile, thread, data, principal)
        api.require_legacy(root, config, record["source"], thread)
        if (api.bound(root, config, thread) or {}).get("profile") != profile:
            raise ValueError("Use the confirmed destination Thread for live context")
        api.startup(root, config, thread)
        limit = data.get("max_context_bytes", 65536)
        if type(limit) is not int or not 0 <= limit <= MAX_FILE:
            raise ValueError("Invalid operator context budget")
        limit = min(budget, limit)
        directory = safe(api, root, config, str(PurePosixPath(record["owner"]).parent / "disclosures"))
        durable_dirs(api, directory)
        # One atomic ledger couples the disclosed editions, request receipt and
        # replay key. It contains hashes and safe reasons, never source excerpts.
        ledger_path = directory / "ledger.json"
        if ledger_path.is_symlink():
            raise ValueError("Disclosure ledger changed owner")
        ledger = metadata(ledger_path) if ledger_path.exists() else {"requests": {}, "editions": {}, "threads": {}}
        token = key([thread, principal, request])
        old = ledger["requests"].get(token)
        scope = {"request": request, "profile": profile, "thread": thread, "principal": principal,
                 "selectors": selectors, "requested_budget": budget}
        if old and old["scope"] != scope:
            raise ValueError("Context request identity already has different inputs")
        prior = ledger["threads"].get(thread, {})
        rows = live_items(api, root, config, data, record, principal, selectors, limit)
        # Reopen policy, grant, source edition and confinement before returning
        # any bytes to this particular authenticated delivery caller.
        fresh = policy(api, root, config)
        principal_for(fresh, thread, principal)
        destination(fresh, principal, record["source"], profile, record["kind"])
        activation(api, root, config, profile, thread)
        if key(fresh) != key(data):
            raise ValueError("Authority changed during selection; retry with current policy")
        if rows != live_items(api, root, config, fresh, record, principal, selectors, limit):
            raise ValueError("Source changed during preparation; reselect its current edition")
        stale_thread = False
        for selector, disclosed in prior.items():
            current = grant(fresh, principal, record["source"], profile, record["kind"], selector)
            if (not current or current.get("action") != disclosed["action"]
                    or key(fresh["sources"].get(selector)) != disclosed["route"]
                    or ("sha256" in current and current["sha256"] != disclosed["sha256"])):
                stale_thread = True
                break
            if "sha256" in current:
                item, _ = resolve(api, root, config, fresh, principal, record["source"], profile,
                                  record["kind"], selector, record["source_owner"])
                if item.get("sha256") != current["sha256"]:
                    stale_thread = True
                    break
        if stale_thread:
            rows = [{"selector": row["selector"], "status": "withheld", "reason": "Fresh native context required"}
                    for row in rows]
        metadata_rows = [{k: v for k, v in row.items() if k != "text"} for row in rows]
        if old and (old["items"] != metadata_rows or old["budget"] != limit or old["fresh_context_required"] != stale_thread):
            # Preserve the old disclosure. A changed or revoked edition cannot
            # be redisclosed by replaying the old request.
            raise ValueError("Prior disclosure changed or was revoked; use a fresh request and eligible Thread")
        if not old:
            changes = []
            for row in rows:
                if row["status"] != "delivered":
                    continue
                selector = row["selector"]
                before = ledger["editions"].get(selector)
                if before and before["sha256"] != row["sha256"]:
                    changes.append({"selector": selector, "previous_sha256": before["sha256"],
                                    "current_sha256": row["sha256"], "previous_request": before["request"],
                                    "action": "Recheck dependent findings before reuse"})
                ledger["editions"][selector] = {"sha256": row["sha256"], "request": request}
                permission = grant(data, principal, record["source"], profile, record["kind"], selector)
                prior[selector] = {"sha256": row["sha256"], "action": permission["action"],
                                   "route": key(data["sources"][selector])}
            ledger["threads"][thread] = prior
            old = {"scope": scope, "items": metadata_rows, "at_utc": api.now(), "budget": limit,
                   "changed_editions": changes, "fresh_context_required": stale_thread}
            ledger["requests"][token] = old
            if len(json.dumps(ledger, ensure_ascii=False, indent=2).encode()) >= MAX_FILE:
                raise ValueError("Disclosure ledger reached its bounded capacity; retain and rotate under owner review")
            api.write_json(ledger_path, ledger)
        return {"state": "CONTEXT", "profile": profile, "thread": thread, "request": request, "items": rows,
                "complete": not stale_thread and all(row["status"] == "delivered" for row in rows), "budget": limit,
                "receipt": token, "changed_editions": old["changed_editions"], "fresh_context_required": stale_thread,
                "delivery": "Resolver output; provider delivery, native reading and use require separate evidence"}


def add_commands(sub):
    for action in ("derived-preview", "derived-create"):
        part = sub.add_parser(action)
        for field in ("thread", "principal", "source", "child"):
            part.add_argument("--" + field, required=True)
        part.add_argument("--kind", choices=("duplicate", "branch"), required=True)
        part.add_argument("--select", action="append", default=[], metavar="SELECTOR")
        if action == "derived-create":
            part.add_argument("--operation", required=True)
            part.add_argument("--fingerprint", required=True)
    part = sub.add_parser("derived-cancel")
    for field in ("thread", "principal", "operation", "fingerprint"):
        part.add_argument("--" + field, required=True)
    part = sub.add_parser("derived-lookup")
    part.add_argument("--principal", required=True)
    part.add_argument("--operation", required=True)
    for action in ("derived-context", "derived-status", "derived-admission"):
        part = sub.add_parser(action)
        for field in ("thread", "principal", "profile"):
            part.add_argument("--" + field, required=True)
        if action == "derived-admission":
            part.add_argument("--contents-pid", type=int, required=True)
            part.add_argument("--native-socket", required=True)
            part.add_argument("--session-id", required=True)
        if action == "derived-context":
            part.add_argument("--request", required=True)
            part.add_argument("--select", action="append", default=[], metavar="SELECTOR")
            part.add_argument("--budget", type=int, required=True)


def run(api, root, config, args):
    if args.action == "derived-cancel":
        return cancel(api, root, config, args.thread, args.principal, args.operation, args.fingerprint)
    if args.action == "derived-lookup":
        return lookup(api, root, config, args.principal, args.operation)
    if args.action == "derived-admission":
        return admission(api, root, config, args.thread, args.principal, args.profile, args.contents_pid,
                         args.native_socket, args.session_id)
    if args.action == "derived-status":
        data = policy(api, root, config)
        principal_for(data, args.thread, args.principal)
        allowed_record(api, root, config, args.profile, args.thread, data, args.principal)
        recovery = api.profile_recovery(root, config, args.profile)
        return {**recovery["relation"], "owner_path": recovery["owner_path"], "handoff_path": recovery["handoff_path"],
                "record_state": recovery["record_state"]}
    if args.action == "derived-context":
        return context(api, root, config, args.thread, args.principal, args.profile, args.request, args.select, args.budget)
    fields = (api, root, config, args.thread, args.principal, args.source, args.child, args.kind, args.select)
    if args.action == "derived-preview":
        return preview(*fields)
    return create(*fields, args.operation, args.fingerprint)
