#!/usr/bin/env python3
"""Record local handoff decisions and advisory claims. No dispatch or source edits."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import PurePosixPath
import re
from secrets import token_hex
import stat
import sys
from unicodedata import normalize


SCHEMA = "wb.multiagent.case.v1"
MODES = ("native", "direct-api", "independent", "user-mediated")
TOPICS = ("message", "question", "answer", "review", "resource", "decision", "availability")
FIELDS = {
    "offer": {"recipient", "environment", "mode", "handoff", "scope_ref", "write_paths"},
    "respond": {"decision", "note", "permission"},
    "message": {"topic", "note"},
    "claim": {"resources", "authority_ref"},
    "release": {"paths", "note"},
    "transfer": {"paths", "to_task", "authority_ref", "receipt_ref"},
    "return": {"result", "note"},
    "resolve": {"disposition", "integration", "note"},
}
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_NONBLOCK | os.O_NOFOLLOW
LOG = "coordination.json"
LOCK = "coordination.lock"
RECONCILE = "Case may have changed; inspect the current revision before retrying"


class AcceptanceUnknown(OSError):
    """Replacement succeeded, but its directory durability could not be confirmed."""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, keys):
    require(isinstance(value, dict) and set(value) == keys, "Unexpected or missing fields")


def text(value):
    require(isinstance(value, str) and value.strip() and len(value) <= 4096
            and "\x00" not in value, "Expected bounded nonblank text")


def identity(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}", value),
            "Expected an existing bounded identifier")


def digest(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "Expected a SHA-256 digest")


def pin(value):
    fields(value, {"ref", "sha256"})
    text(value["ref"])
    digest(value["sha256"])


def path(value, *, absolute=False):
    require(isinstance(value, str) and len(value) <= 1024 and "\\" not in value
            and all(ord(c) >= 32 for c in value), "Expected a bounded path")
    result = PurePosixPath(value)
    require(result.is_absolute() == absolute and result.root != "//" and result.as_posix() == value
            and result.name and ".." not in result.parts, "Expected a canonical POSIX path")
    return result


def path_key(pathname):
    return tuple(normalize("NFC", normalize("NFD", part).casefold()) for part in pathname.parts)


def overlaps(a, b):
    left, right = path_key(a), path_key(b)
    return left[:len(right)] == right or right[:len(left)] == left


def permitted(pathname, exclusions):
    require("external_references" not in (part.casefold() for part in pathname.parts)
            and not any(overlaps(pathname, denied) for denied in exclusions), "Excluded path")


def paths(values, exclusions, *, empty=False):
    require(isinstance(values, list) and (0 if empty else 1) <= len(values) <= 16,
            "Expected a bounded list of exact path roots")
    result = [path(value) for value in values]
    require(len(set(result)) == len(result), "Duplicate path")
    for one in result:
        permitted(one, exclusions)
    return result


def timestamp(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
            "Expected a UTC second timestamp")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def permission(data, offer, at):
    fields(data, {"environment", "mode", "technical", "policy", "policy_ref",
                  "authority_ref", "approval_ref", "checked_at", "valid_until"})
    require(data["environment"] == offer["environment"] and data["mode"] == offer["mode"],
            "Mode and receiving environment must match the offer")
    require(data["technical"] == "supported", "Technical support must be confirmed")
    require(data["policy"] in ("permitted", "approval-required"),
            "Policy does not admit this execution mode")
    for key in ("policy_ref", "authority_ref"):
        text(data[key])
    if data["policy"] == "approval-required" or data["approval_ref"] is not None:
        text(data["approval_ref"])
    require(timestamp(data["checked_at"]) <= at < timestamp(data["valid_until"]),
            "Mode evidence is stale or from the future")


def accepted(tasks, key, actor, *, fresh=None):
    task = tasks.get(key)
    require(task and task["state"] == "accepted" and task["offer"]["recipient"] == actor,
            "The accepted task must belong to this receiver")
    if fresh is not None:
        permission(task["response"]["permission"], task["offer"], fresh)
    return task


def record_offer(tasks, event, exclusions):
    require(event["task"] not in tasks, "Task already exists")
    identity(event["recipient"])
    identity(event["environment"])
    require(event["mode"] in MODES, "Use a permitted task mode or a message")
    pin(event["handoff"])
    text(event["scope_ref"])
    paths(event["write_paths"], exclusions, empty=True)
    tasks[event["task"]] = {"offer": event, "state": "offered"}


def record_response(task, event, at):
    require(task["state"] == "offered" and task["offer"]["recipient"] == event["actor"],
            "Only the recipient can respond once to this offer")
    decision = event["decision"]
    require(decision in ("accepted", "rejected", "needs-info", "scope-change"), "Invalid receiving decision")
    if decision == "accepted":
        permission(event["permission"], task["offer"], at)
    else:
        require(event["permission"] is None, "Only an acceptance records mode evidence")
    task.update(state=decision, response=event)


def record_claim(tasks, claims, event, at, exclusions):
    task = accepted(tasks, event["task"], event["actor"], fresh=at)
    text(event["authority_ref"])
    entries = event["resources"]
    require(isinstance(entries, list) and 1 <= len(entries) <= 16, "Expected a bounded resource set")
    for entry in entries:
        fields(entry, {"path", "kind", "base_sha256"})
        require(entry["kind"] in ("file", "tree"), "Expected file or tree scope")
        if entry["base_sha256"] is not None:
            digest(entry["base_sha256"])
    candidates = paths([entry["path"] for entry in entries], exclusions)
    current = [path(key) for key in claims]
    for index, candidate in enumerate(candidates):
        require(str(candidate) in task["offer"]["write_paths"], "Write root was not offered")
        require(not any(overlaps(candidate, other) for other in current + candidates[:index]),
                "Overlapping advisory claim")
    for entry in entries:
        claims[entry["path"]] = {**entry, "actor": event["actor"], "task": event["task"],
                                 "acquired_at": at.isoformat(), "authority_ref": event["authority_ref"]}


def change_claims(tasks, claims, event, at, exclusions):
    keys = [str(item) for item in paths(event["paths"], exclusions)]
    require(all(key in claims and claims[key]["actor"] == event["actor"]
                and claims[key]["task"] == event["task"] for key in keys),
            "Only the recorded claim holder can release or transfer")
    if event["kind"] == "release":
        for key in keys:
            del claims[key]
        return
    identity(event["to_task"])
    require(event["to_task"] != event["task"], "Transfer requires another task")
    text(event["authority_ref"])
    text(event["receipt_ref"])
    destination = tasks.get(event["to_task"])
    require(destination is not None, "Transfer destination is unknown")
    receiver = destination["offer"]["recipient"]
    accepted(tasks, event["to_task"], receiver, fresh=at)
    require(all(key in destination["offer"]["write_paths"] for key in keys),
            "Destination lacks a compatible write root")
    for key in keys:
        claims[key].update(actor=receiver, task=event["to_task"],
                           authority_ref=event["authority_ref"], transferred_at=at.isoformat())


def apply_event(tasks, claims, event, at, exclusions):
    require(isinstance(event, dict) and isinstance(event.get("kind"), str)
            and event["kind"] in FIELDS, "Unsupported event")
    kind = event["kind"]
    fields(event, {"kind", "actor", "task"} | FIELDS[kind])
    identity(event["actor"])
    if kind != "message" or event["task"] is not None:
        identity(event["task"])
    if "note" in event:
        text(event["note"])
    key = event["task"]
    if kind == "offer":
        record_offer(tasks, event, exclusions)
        return
    require(key in tasks or (kind == "message" and key is None), "Unknown task")
    task = tasks.get(key)
    if kind == "message":
        require(event["topic"] in TOPICS, "Unsupported message topic")
    elif kind == "respond":
        record_response(task, event, at)
    elif kind == "claim":
        record_claim(tasks, claims, event, at, exclusions)
    elif kind in ("release", "transfer"):
        change_claims(tasks, claims, event, at, exclusions)
    elif kind == "return":
        accepted(tasks, key, event["actor"])
        pin(event["result"])
        task.update(state="returned", return_record=event)
    else:
        require(task["state"] == "returned" and task["offer"]["actor"] == event["actor"],
                "Only the originating actor can resolve a returned task")
        require(not any(row["task"] == key for row in claims.values()), "Resolve held claims first")
        require(event["disposition"] in ("integrated", "rejected"), "Invalid integration disposition")
        pin(event["integration"])
        task.update(state=event["disposition"], resolution=event)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def strict_json(raw):
    def pairs(rows):
        value = dict(rows)
        require(len(value) == len(rows), "Duplicate JSON key")
        return value

    def reject(_):
        raise ValueError("Nonfinite JSON value")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=reject)


def read_json(stream):
    return strict_json(stream.read())


def checked_file(fd):
    metadata = os.fstat(fd)
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1,
            "Case record and lock require regular single-link files")


@contextmanager
def case_directory(workspace, relative, exclusions):
    permitted(relative, exclusions)
    target = workspace / relative
    require("external_references" not in (part.casefold() for part in target.parts), "Excluded path")
    fd = os.open("/", DIR_FLAGS)
    try:
        for part in target.parts[1:]:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_events(directory):
    try:
        fd = os.open(LOG, os.O_RDONLY | FILE_FLAGS, dir_fd=directory)
    except FileNotFoundError:
        return []
    with os.fdopen(fd, "rb") as stream:
        checked_file(stream.fileno())
        value = read_json(stream)
    fields(value, {"schema", "events"})
    require(value["schema"] == SCHEMA and isinstance(value["events"], list), "Unsupported case schema")
    return value["events"]


def project(events, exclusions):
    tasks, claims = {}, {}
    for row in events:
        fields(row, {"at", "event"})
        apply_event(tasks, claims, row["event"], timestamp(row["at"]), exclusions)
    return {"revision": sha256(encoded(events)).hexdigest(), "tasks": tasks, "claims": claims, "events": events}


def replace_events(directory, events):
    temporary = ".coordination-" + token_hex(16)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | FILE_FLAGS, 0o600, dir_fd=directory)
    with os.fdopen(fd, "wb") as stream:
        writer = json.JSONEncoder(sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        for chunk in writer.iterencode({"schema": SCHEMA, "events": events}):
            stream.write(chunk.encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, LOG, src_dir_fd=directory, dst_dir_fd=directory)
    try:
        os.fsync(directory)
    except OSError as error:
        raise AcceptanceUnknown(RECONCILE) from error


def record(directory, request, exclusions):
    fields(request, {"expected", "event"})
    digest(request["expected"])
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | FILE_FLAGS, 0o600, dir_fd=directory)
    committed = False
    try:
        checked_file(fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        events = read_events(directory)
        current = project(events, exclusions)
        require(request["expected"] == current["revision"], "Stale case revision; inspect before retry")
        at = datetime.now(timezone.utc).replace(microsecond=0)
        event = request["event"]
        apply_event(current["tasks"], current["claims"], event, at, exclusions)
        events.append({"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "event": event})
        try:
            replace_events(directory, events)
        except AcceptanceUnknown:
            committed = True
            raise
        committed = True
        current["revision"] = sha256(encoded(events)).hexdigest()
        return current
    finally:
        try:
            os.close(fd)
        except OSError as error:
            if committed:
                raise AcceptanceUnknown(RECONCILE) from error
            raise


def write_response(value):
    # Keep receipt I/O inside the exception boundary, including a broken pipe.
    data = memoryview(encoded(value) + b"\n")
    while data:
        written = os.write(1, data)
        if written <= 0:
            raise OSError("Could not write case receipt")
        data = data[written:]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, help="Exact absolute workspace directory")
    parser.add_argument("--case", required=True, help="Existing private workspace-relative directory")
    parser.add_argument("--exclude", action="append", default=[], help="Excluded workspace-relative root")
    parser.add_argument("command", choices=("snapshot", "record"))
    args = parser.parse_args(argv)
    committed = False
    try:
        workspace = path(args.workspace, absolute=True)
        exclusions = [path(value) for value in args.exclude]
        relative = path(args.case)
        request = read_json(sys.stdin.buffer) if args.command == "record" else None
        with case_directory(workspace, relative, exclusions) as directory:
            if args.command == "snapshot":
                result = project(read_events(directory), exclusions)
            else:
                try:
                    result = record(directory, request, exclusions)
                except AcceptanceUnknown:
                    committed = True
                    raise
                committed = True
        write_response(result)
    except (OSError, ValueError, TypeError, RecursionError) as error:
        if committed or isinstance(error, AcceptanceUnknown):
            print(json.dumps({"status": "acceptance-unknown", "reason": RECONCILE}), file=sys.stderr)
            return 3
        print(json.dumps({"status": "refused", "reason": str(error)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
