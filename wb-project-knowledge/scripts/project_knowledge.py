#!/usr/bin/env python3
"""Explicit offline knowledge handoffs. Never execute or activate imported records."""
import argparse
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from datetime import datetime, timezone

SCHEMA = "wb-project-knowledge.v1"
MAX_FILE = 32 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_ITEMS = 4096


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}", value), "Invalid stable identifier")
    return value


# Require relative POSIX paths, then check the selected source or destination route before access.
def relative(value):
    require(isinstance(value, str) and value and "\\" not in value and not value.startswith("/"), "Expected relative POSIX path")
    require(all(x not in ("", ".", "..") for x in value.split("/")), "Non-normalized path")
    require(not any(ord(c) < 32 or ord(c) == 127 for c in value), "Control character in path")
    return value


def checked(path):
    path = Path(os.path.abspath(path))
    for node in [*reversed(path.parents), path]:
        require(not node.is_symlink(), "Symlink boundary: " + str(node))
    return path


def local(root, rel):
    return checked(Path(root) / relative(rel))


def read(path, limit=MAX_FILE):
    path = checked(path)
    directory = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = following
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "Expected bounded regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(limit + 1)
        require(len(data) <= limit, "File exceeds limit")
        return data
    finally:
        os.close(fd)


# Read a bounded JSON record and reject duplicate object keys before interpreting its schema.
def document(path):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate JSON key")
            result[key] = value
        return result
    try:
        return json.loads(read(path), object_pairs_hook=pairs)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise Invalid("Invalid JSON") from exc


def write(path, data):
    path = checked(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


# Validate explicit scope and per-item selection before walking named sources.
def selection(path):
    value = document(path)
    require(set(value) == {"schema", "source", "destination", "subspace", "mode", "items", "gaps"}, "Selection fields differ from v1 contract")
    require(value["schema"] == SCHEMA, "Unsupported schema")
    identity(value["source"])
    identity(value["destination"])
    relative(value["subspace"])
    require(value["mode"] in ("copy", "link"), "Only copy and reference-only link are supported; transfer is not implemented")
    require(isinstance(value["items"], list) and 0 < len(value["items"]) <= MAX_ITEMS, "Empty or excessive selection")
    require(isinstance(value["gaps"], list) and all(isinstance(x, str) for x in value["gaps"]), "Invalid gaps")
    ids, targets = set(), set()
    fields = {"id", "path", "target", "category", "scope", "certainty", "visibility"}
    for item in value["items"]:
        require(set(item) == fields, "Invalid item contract")
        identity(item["id"])
        relative(item["path"])
        relative(item["target"])
        require(item["id"] not in ids and item["target"] not in targets, "Duplicate item ID or target")
        require(item["certainty"] in ("confirmed", "incomplete", "uncertain", "historical"), "Invalid certainty")
        require(item["visibility"] in ("private", "public"), "Explicit visibility required")
        require(all(isinstance(item[x], str) and item[x].strip() for x in ("category", "scope")), "Category/scope required")
        ids.add(item["id"])
        targets.add(item["target"])
    return value


# Observe selected source bytes and capture read/disclosure disposition as a finite inventory.
def inventory(root, selected):
    root = checked(root)
    require(root.is_dir(), "Source root unavailable")
    items, total = {}, 0
    for original in selected["items"]:
        item = dict(original)
        path = local(root, item["path"])
        if not path.exists():
            item.update(status="missing", sha256=None, bytes=0)
        else:
            data = read(path)
            total += len(data)
            require(total <= MAX_TOTAL, "Selection exceeds total byte limit")
            item.update(status="available", sha256=digest(data), bytes=len(data))
        items[item["id"]] = item
    return {"schema": SCHEMA, "source": selected["source"], "destination": selected["destination"],
            "subspace": selected["subspace"], "mode": selected["mode"], "items": items, "gaps": selected["gaps"]}


# Validate schema and matching selection before reusing a previous inventory as a baseline.
def receipt(value):
    require(isinstance(value, dict) and value.get("schema") == SCHEMA and value.get("kind") == "receipt", "Invalid baseline receipt")
    claimed = value.get("revision")
    body = {k: v for k, v in value.items() if k != "revision"}
    require(claimed == digest(encoded(body)), "Baseline receipt digest mismatch")
    require(isinstance(value.get("items"), dict) and len(value["items"]) <= MAX_ITEMS, "Invalid receipt items")
    require(value.get("mode") in ("copy", "link"), "Invalid receipt mode")
    identity(value["source"])
    identity(value["destination"])
    relative(value["subspace"])
    for key, item in value["items"].items():
        identity(key)
        require(set(item) == {"payload", "accepted_hash", "source", "disposition", "resolution", "historical"}, "Invalid receipt entry")
        require(isinstance(item["historical"], bool), "Invalid historical state")
        src = item["source"]
        if src is not None:
            validate_item(key, src)
        require(item["historical"] == (src is None or src["status"] == "missing"), "Inconsistent historical state")
        if value["mode"] == "link":
            require(item["payload"] is None and item["accepted_hash"] is None, "Link receipt contains copied bytes")
        elif src and src["status"] == "available":
            require(item["payload"] is not None and item["accepted_hash"] is not None, "Available copy has no accepted payload")
        require((item["payload"] is None) == (item["accepted_hash"] is None), "Payload/hash pair mismatch")
        if item["payload"] is not None:
            relative(item["payload"])
            require(re.fullmatch(r"generations/[a-f0-9]{64}/records/" + re.escape(key) + r"\.record", item["payload"]), "Unexpected receipt payload path")
            require(isinstance(item["accepted_hash"], str) and re.fullmatch(r"[a-f0-9]{64}", item["accepted_hash"]), "Invalid accepted hash")
        if src and src["status"] == "available" and value["mode"] == "copy" and item["accepted_hash"] != src["sha256"]:
            require(isinstance(item["resolution"], dict) and item["resolution"].get("action") == "retain-destination" and item["resolution"].get("rationale"), "Unexplained accepted/source divergence")
    return value


def validate_item(key, item):
    require(set(item) == {"id", "path", "target", "category", "scope", "certainty", "visibility", "status", "sha256", "bytes"}, "Invalid inventory item fields")
    require(key == identity(item["id"]), "Item identity mismatch")
    relative(item["path"])
    relative(item["target"])
    require(item["status"] in ("available", "missing"), "Invalid item status")
    require(item["certainty"] in ("confirmed", "incomplete", "uncertain", "historical") and item["visibility"] in ("private", "public"), "Invalid item certainty/visibility")
    require(all(isinstance(item[x], str) and item[x].strip() for x in ("category", "scope")), "Category/scope required")
    require(type(item["bytes"]) is int and 0 <= item["bytes"] <= MAX_FILE, "Invalid item size")
    if item["status"] == "available":
        require(isinstance(item["sha256"], str) and re.fullmatch(r"[a-f0-9]{64}", item["sha256"]), "Invalid source hash")
    else:
        require(item["sha256"] is None and item["bytes"] == 0, "Invalid missing item")


def matching(a, b):
    require(all(a[k] == b[k] for k in ("source", "destination", "subspace", "mode")), "Source/destination/subspace/mode differs from baseline")


# Prepare a new bundle from the declared selection and baseline, preserving the recorded content hashes.
def pack(root, selected, output, baseline=None, full=False):
    snap = inventory(root, selected)
    if baseline:
        receipt(baseline)
        matching(snap, baseline)
    manifest = dict(snap, kind="bundle", materialization="full" if full else "delta", baseline=baseline["revision"] if baseline else None, payloads={})
    for key, item in snap["items"].items():
        previous = baseline["items"].get(key, {}).get("source") if baseline else None
        if snap["mode"] == "copy" and item["status"] == "available" and (full or not previous or previous["sha256"] != item["sha256"]):
            manifest["payloads"][key] = "records/" + key + ".record"
    bundle_id = digest(encoded(manifest))
    manifest["bundle_id"] = bundle_id
    output = checked(output)
    require(not output.exists(), "Output already exists; choose a new bundle directory")
    # Do not let the selection include generated output, or accidentally package itself.
    for item in snap["items"].values():
        require(not local(root, item["path"]).is_relative_to(output), "Output overlaps selected input")
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".knowledge-pack-", dir=output.parent))
    try:
        for key, rel in manifest["payloads"].items():
            data = read(local(root, snap["items"][key]["path"]))
            require(digest(data) == snap["items"][key]["sha256"], "Source changed while packing")
            write(stage / rel, data)
        write(stage / "bundle.json", encoded(manifest))
        write(stage / "BASELINE.json", encoded(baseline))
        write(stage / "PREPARATION.json", encoded({"prepared_at_utc": datetime.now(timezone.utc).isoformat(), "state": "PREPARED_FOR_HANDOFF", "destination_updated": False}))
        # Full metadata is portable; only changed bytes are copied after the first bundle.
        os.rename(stage, output)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"state": "PREPARED_FOR_HANDOFF", "bundle_id": bundle_id, "payloads": len(manifest["payloads"]),
            "destination_updated": False, "missing": [k for k, v in snap["items"].items() if v["status"] == "missing"]}


# Verify incoming bundle shape and payload bytes before computing receiving changes.
def bundle(path):
    value = document(local(path, "bundle.json"))
    body = {k: v for k, v in value.items() if k != "bundle_id"}
    require(value.get("kind") == "bundle" and value.get("schema") == SCHEMA and value.get("bundle_id") == digest(encoded(body)), "Invalid bundle digest/schema")
    # Validate the selection portion and every path before reading record bytes.
    require(isinstance(value.get("items"), dict) and 0 < len(value["items"]) <= MAX_ITEMS, "Invalid bundle items")
    identity(value["source"])
    identity(value["destination"])
    relative(value["subspace"])
    require(value["mode"] in ("copy", "link"), "Invalid mode")
    require(value["materialization"] in ("delta", "full"), "Invalid materialization")
    total, targets = 0, set()
    for key, item in value["items"].items():
        validate_item(key, item)
        require(item["target"] not in targets, "Duplicate target")
        targets.add(item["target"])
        require(item["status"] in ("available", "missing"), "Invalid item status")
        if key in value["payloads"]:
            require(value["payloads"][key] == "records/" + key + ".record", "Unexpected record location")
            data = read(local(path, value["payloads"][key]))
            total += len(data)
            require(digest(data) == item["sha256"] and len(data) == item["bytes"], "Bundle payload mismatch")
    require(total <= MAX_TOTAL and set(value["payloads"]) <= set(value["items"]), "Invalid/excessive bundle payloads")
    baseline = document(local(path, "BASELINE.json"))
    if value["baseline"] is None:
        require(baseline is None, "Unexpected baseline")
    else:
        receipt(baseline)
        matching(value, baseline)
        require(value["baseline"] == baseline["revision"], "Bundle baseline mismatch")
    for key, item in value["items"].items():
        old = baseline["items"].get(key, {}).get("source") if baseline else None
        needs = value["mode"] == "copy" and item["status"] == "available" and (value["materialization"] == "full" or not old or old["sha256"] != item["sha256"])
        require((key in value["payloads"]) == needs, "Missing or redundant incremental payload")
    return value


def current(store):
    path = local(store, "HEAD.json")
    return receipt(document(path)) if path.exists() else None


def actual_hash(store, item):
    if item["payload"] is None:
        return None
    path = local(store, item["payload"])
    return digest(read(path)) if path.exists() else "MISSING"


# Compare the incoming bundle with current local content and account for explicit conflict decisions.
def plan(bundle_root, destination, store_rel, decisions=None):
    incoming = bundle(bundle_root)
    destination = checked(destination)
    require(destination.is_dir(), "DESTINATION_UNAVAILABLE: only handoff preparation is possible")
    store = local(destination, store_rel)
    head = current(store)
    if head:
        matching(incoming, head)
    replay = bool(head and head["bundle_id"] == incoming["bundle_id"])
    require(replay or incoming["baseline"] == (head["revision"] if head else None), "Stale or missing destination baseline")
    old_items = head["items"] if head else {}
    decisions = decisions or {}
    require(isinstance(decisions, dict), "Decisions must be an object")
    rows = {}
    for key in sorted(set(old_items) | set(incoming["items"])):
        old = old_items.get(key)
        src = incoming["items"].get(key)
        observed = actual_hash(store, old) if old else None
        changed_target = bool(old and observed != old["accepted_hash"])
        changed_source = not old or src != old["source"]
        if src is None or src["status"] == "missing":
            classification = "superseded" if old else "incomplete"
            action = "preserve-history"
        elif not old:
            classification, action = "new", "accept-source"
        elif not changed_source:
            classification, action = "unchanged", "preserve-history"
        else:
            classification, action = "updated", "accept-source"
        divergent = bool(old and old["source"] and old["source"]["status"] == "available" and old["accepted_hash"] != old["source"]["sha256"] and incoming["mode"] == "copy")
        conflict = changed_target or bool(old and src and (old["source"] or {}).get("target") != src["target"]) or (changed_source and divergent)
        resolution = decisions.get(key)
        if conflict:
            classification, action = "conflicting", "blocked"
            if resolution:
                require(set(resolution) == {"action", "rationale"} and resolution["action"] in ("retain-destination", "accept-source") and isinstance(resolution["rationale"], str) and resolution["rationale"].strip(), "Invalid conflict decision")
                action = resolution["action"]
                require(action != "accept-source" or src and src["status"] == "available", "Cannot accept missing source")
                require(action != "retain-destination" or observed != "MISSING", "Cannot retain absent destination bytes")
        else:
            require(resolution is None, "Decision supplied for non-conflict")
        if action == "accept-source" and incoming["mode"] == "copy" and key not in incoming["payloads"]:
            require(observed == src["sha256"], "Source bytes unavailable for this resolution; repack with --full")
        if replay:
            require(not changed_target, "Replay cannot hide destination edits")
        rows[key] = {"classification": classification, "action": action, "observed_hash": observed, "decision": resolution}
    require(set(decisions) <= set(rows), "Decision names unknown item")
    return {"schema": SCHEMA, "kind": "plan", "bundle_id": incoming["bundle_id"], "head": head["revision"] if head else None,
            "destination": incoming["destination"], "destination_root": str(destination), "store_root": str(store), "store": relative(store_rel), "replay": replay, "items": rows,
            "gaps": incoming["gaps"], "decisions": decisions,
            "no_changes": bool(head and incoming["gaps"] == head["gaps"] and all(incoming["items"].get(k) == v["source"] and actual_hash(store, v) == v["accepted_hash"] for k, v in old_items.items()) and set(incoming["items"]) <= set(old_items)),
            "state": "BLOCKED" if any(v["action"] == "blocked" for v in rows.values()) else "READY"}


# Recompute the approved plan against the receiving state before writing staged, verified entries.
def receive(bundle_root, destination, store_rel, approved_plan):
    fresh = plan(bundle_root, destination, store_rel, approved_plan.get("decisions"))
    require(fresh == approved_plan and fresh["state"] == "READY", "Stale/blocked plan; review a new plan")
    store = local(checked(destination), store_rel)
    store.mkdir(parents=True, exist_ok=True)
    lock = local(store, ".receive.lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        require(plan(bundle_root, destination, store_rel, fresh["decisions"]) == fresh, "Destination changed while waiting for lock")
        if fresh["replay"]:
            return {"state": "ALREADY_APPLIED", "revision": fresh["head"], "destination_updated": False}
        if fresh["no_changes"]:
            return {"state": "NO_CHANGES", "revision": fresh["head"], "destination_updated": False}
        incoming = bundle(bundle_root)
        old = current(store)
        generation = digest(encoded(fresh))
        generation_rel = "generations/" + generation
        final = local(store, generation_rel)
        require(not final.exists(), "Orphan generation exists; inspect it before retry")
        stage = Path(tempfile.mkdtemp(prefix=".pending-", dir=store))
        result = {"schema": SCHEMA, "kind": "receipt", **{k: incoming[k] for k in ("source", "destination", "subspace", "mode", "bundle_id")},
                  "previous": old["revision"] if old else None, "items": {}, "gaps": incoming["gaps"]}
        result["received_at_utc"] = datetime.now(timezone.utc).isoformat()
        try:
            for key, row in fresh["items"].items():
                prior = old["items"].get(key) if old else None
                src = incoming["items"].get(key)
                entry = copy.deepcopy(prior) if prior else {"payload": None, "accepted_hash": None}
                data = None
                if row["action"] == "accept-source" and incoming["mode"] == "copy":
                    if key in incoming["payloads"]:
                        data = read(local(bundle_root, incoming["payloads"][key]))
                    elif prior and prior["payload"]:
                        data = read(local(store, prior["payload"]))
                        require(digest(data) == src["sha256"], "Source bytes absent from incremental bundle; repack with a fresh/full baseline")
                    else:
                        raise Invalid("Source bytes unavailable")
                elif row["action"] == "retain-destination" and prior and prior["payload"]:
                    data = read(local(store, prior["payload"]))
                if data is not None:
                    expected = src["sha256"] if row["action"] == "accept-source" else row["observed_hash"]
                    require(digest(data) == expected, "Payload changed after plan validation")
                    rel = "records/" + key + ".record"
                    write(stage / rel, data)
                    entry.update(payload=generation_rel + "/" + rel, accepted_hash=digest(data))
                entry.update(source=src, disposition=row["classification"], resolution=row["decision"] or (prior["resolution"] if prior and row["action"] == "preserve-history" else None),
                             historical=src is None or src["status"] == "missing")
                result["items"][key] = entry
            result["revision"] = digest(encoded(result))
            write(stage / "receipt.json", encoded(result))
            write(stage / "bundle.json", encoded(incoming))
            write(stage / "plan.json", encoded(fresh))
            lines = ["#+title: Imported knowledge generation", "", "Historical data; no imported instructions are activated.", ""]
            for key, entry in result["items"].items():
                src = entry["source"]
                lines.append("* " + key)
                lines.append("Original: " + (src["path"] if src else "removed from selection; see prior receipt"))
                lines.append("Mapped topic: " + (src["target"] if src else "historical"))
                lines.append("Store-relative payload: " + str(entry["payload"]))
            lines.extend(["", "This index inventories files. Semantic reconciliation requires its own evidence."])
            write(stage / "INDEX.org", ("\n".join(lines) + "\n").encode())
            final.parent.mkdir(parents=True, exist_ok=True)
            os.rename(stage, final)
            temporary = store / (".HEAD-" + generation)
            write(temporary, encoded(result))
            os.replace(temporary, store / "HEAD.json")
        except BaseException:
            # Before HEAD replacement this operation is uncommitted; preserve the
            # pending/orphan directory for inspection, never rewrite the old HEAD.
            raise
        return {"state": "APPLIED_WITH_GAPS" if result["gaps"] or any(x["historical"] for x in result["items"].values()) else "APPLIED",
                "revision": result["revision"], "destination_updated": True,
                "verification": "REQUIRED: run verify and perform semantic review", "generation": generation_rel}
    finally:
        os.close(fd)


# Read the stored receipt and verify actual receiving bytes without changing the store.
def verify(destination, store_rel):
    store = local(checked(destination), store_rel)
    head = current(store)
    require(head is not None, "No received baseline")
    for key, item in head["items"].items():
        require(actual_hash(store, item) == item["accepted_hash"], "Destination payload changed: " + key)
    # Compare the committed receipt with its retained generation copy.
    matches = []
    generations = local(store, "generations")
    for path in generations.iterdir():
        checked(path)
        saved = document(local(path, "receipt.json"))
        if saved.get("revision") == head["revision"]:
            matches.append(saved)
    require(matches == [head], "HEAD does not match exactly one retained generation receipt")
    return {"state": "BYTES_VERIFIED", "revision": head["revision"], "items": len(head["items"]),
            "semantic_reconciliation": "NOT_AUTOMATED", "profile_activation": "NOT_PERFORMED"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inventory", "pack"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--source", required=True)
        cmd.add_argument("--selection", required=True)
        if name == "pack":
            cmd.add_argument("--out", required=True)
            cmd.add_argument("--baseline")
            cmd.add_argument("--full", action="store_true", help="Include unchanged source bytes for explicitly reviewed repair decisions")
    for name in ("plan", "receive", "verify"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--destination", required=True)
        cmd.add_argument("--store", required=True)
        if name != "verify":
            cmd.add_argument("--bundle", required=True)
        if name == "plan":
            cmd.add_argument("--decisions")
        if name == "receive":
            cmd.add_argument("--plan", required=True)
    args = parser.parse_args()
    try:
        if args.command in ("inventory", "pack"):
            selected = selection(args.selection)
            result = inventory(args.source, selected) if args.command == "inventory" else pack(args.source, selected, args.out, document(args.baseline) if args.baseline else None, args.full)
        elif args.command == "plan":
            result = plan(args.bundle, args.destination, args.store, document(args.decisions) if args.decisions else None)
        elif args.command == "receive":
            result = receive(args.bundle, args.destination, args.store, document(args.plan))
        else:
            result = verify(args.destination, args.store)
        print(encoded(result).decode(), end="")
    except (Invalid, OSError, KeyError, TypeError, AttributeError) as exc:
        print(encoded({"state": "ERROR", "error": str(exc), "instruction": "Inspect pending/orphan data and HEAD; do not infer migration completion."}).decode(), end="")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
