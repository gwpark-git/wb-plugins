#!/usr/bin/env python3
"""Single-account Workbench bootstrap and inspection, using consumer-owned files."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile


SCHEMA = "wb.user-profile.v1"
PACKAGE = Path(__file__).resolve().parents[1]
MAX_BYTES = 65536
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
DIGEST = re.compile(r"[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON field.")
        result[key] = value
    return result


def fields(value, expected):
    require(type(value) is dict and set(value) == set(expected.split()),
            f"Expected exactly these fields: {expected}.")


def identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def validate(document):
    fields(document, "schema account profile project_roles bootstrap")
    require(document["schema"] == SCHEMA, "Unsupported User Profile schema.")
    account = document["account"]
    fields(account, "user_id participant_type status administrative_authority")
    user_id = account["user_id"]
    require(isinstance(user_id, str) and user_id.startswith("user-") and identifier(user_id[5:]),
            "Choose a stable User ID using the user- prefix.")
    require(account["participant_type"] == "human", "The initial account must be human.")
    require(account["status"] == "enabled" and account["administrative_authority"] == "highest",
            "The initial human account must be enabled and explicitly assigned highest Admin authority.")

    profile = document["profile"]
    fields(profile, "personal_identifier annotation_prefix")
    person = profile["personal_identifier"]
    require(identifier(person), "Choose a bounded personal identifier.")
    require(profile["annotation_prefix"] == f"#{person}:", "The reserved annotation prefix must match the personal identifier.")

    roles = document["project_roles"]
    require(type(roles) is list and len(roles) <= 64, "Use a bounded list of project role assignments.")
    projects = set()
    for role in roles:
        fields(role, "project_id role")
        require(identifier(role["project_id"]), "Choose a valid project identity.")
        require(role["role"] == "project-director" and role["project_id"] not in projects,
                "The initial edition allows one Project Director assignment per named project.")
        projects.add(role["project_id"])

    bootstrap = document["bootstrap"]
    fields(bootstrap, "confirmed confirmed_by actor_type source_ref source_sha256")
    require(bootstrap["confirmed"] is True and bootstrap["actor_type"] == "human"
            and bootstrap["confirmed_by"] == user_id,
            "The initial authority requires explicit confirmation by the same identified human.")
    ref, source_hash = bootstrap["source_ref"], bootstrap["source_sha256"]
    require(isinstance(ref, str) and 0 < len(ref.strip()) <= 512
            and not any(ord(c) < 32 for c in ref)
            and isinstance(source_hash, str) and DIGEST.fullmatch(source_hash),
            "Provide the preserved human confirmation's locator and SHA-256.")
    return document


def relative(value):
    path = PurePosixPath(value)
    require(path.parts and not path.is_absolute() and path.as_posix() == value
            and ".." not in path.parts and "\\" not in value
            and not any(ord(c) < 32 for c in value),
            "Use a canonical Workspace-relative path.")
    return path


def no_links(path):
    for part in (*reversed(path.parents), path):
        require(not part.is_symlink(), "Symbolic links are outside this operation.")
    return path


def workspace_path(workspace, value, exclusions):
    path = relative(value)
    names = tuple(part.casefold() for part in path.parts)
    require("external_references" not in names, "An excluded path was selected.")
    for excluded in exclusions:
        require(names[:len(excluded)] != excluded, "An excluded path was selected.")
    return no_links(workspace / path)


def read_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        mode = os.fstat(stream.fileno())
        require(stat.S_ISREG(mode.st_mode) and mode.st_nlink == 1,
                "The selected source must be a single-link regular file.")
        raw = stream.read(MAX_BYTES + 1)
    require(0 < len(raw) <= MAX_BYTES, "The selected source is empty or exceeds the size limit.")
    return raw


def read_document(path):
    value = json.loads(read_regular(path).decode("utf-8"), object_pairs_hook=unique_object)
    return validate(value)


def verify_confirmation(document, source):
    raw = read_regular(source)
    require(bool(raw.strip()) and sha256(raw) == document["bootstrap"]["source_sha256"],
            "The selected human confirmation does not match its recorded digest.")


@contextmanager
def directory_lock(parent, *, exclusive):
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield fd
    finally:
        os.close(fd)


def initialize(record, definition, confirmation, confirmed_by):
    require(len({record, definition, confirmation}) == 3, "Use separate input, confirmation and record paths.")
    require(not record.is_relative_to(PACKAGE), "Keep consumer records outside the distributed plugin.")
    candidate = read_document(definition)
    require(confirmed_by == candidate["bootstrap"]["confirmed_by"],
            "Supply the initiating human's explicitly confirmed User ID.")
    verify_confirmation(candidate, confirmation)
    with directory_lock(record.parent, exclusive=True) as parent:
        if record.exists():
            require(read_document(record) == candidate,
                    "The existing User Profile differs. Its account and authority were preserved.")
            os.fsync(parent)
            return "already_initialized"
        fd, temporary = tempfile.mkstemp(prefix=".user-profile-", dir=record.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(candidate, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            # The link publishes complete bytes and refuses a pre-existing destination.
            os.link(temporary, record, follow_symlinks=False)
        finally:
            Path(temporary).unlink(missing_ok=True)
        os.fsync(parent)
        require(read_document(record) == candidate, "Initial record readback did not match.")
        return "initialized"


def match_comment(document, line):
    """Match only a caller-selected comment, with no inference about the writer."""
    require(isinstance(line, str) and len(line.encode("utf-8")) <= 8192
            and not any(c in line for c in "\r\n\x00"), "Supply one bounded comment line.")
    label = document["profile"]["personal_identifier"]
    hit = re.match(r"^[ \t]*#[ \t]*" + re.escape(label) + ":", line)
    if not hit:
        return {"match": False}
    # Keep existing account records valid. Never claim a Notebook directive as a personal note.
    if label.casefold() in {"request", "doc"}:
        return {"match": False, "reason": "reserved Notebook marker"}
    return {"match": True, "user_id": document["account"]["user_id"],
            "prefix": hit.group().lstrip(" \t"), "meaning": "candidate personal annotation",
            "authorship_verified": False, "request_submitted": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--record", required=True, help="Consumer-owned record relative to Workspace")
    parser.add_argument("--exclude", action="append", default=[])
    commands = parser.add_subparsers(dest="mode", required=True)
    bootstrap = commands.add_parser("initialize")
    bootstrap.add_argument("--definition", required=True)
    bootstrap.add_argument("--confirmation-source", required=True)
    bootstrap.add_argument("--confirmed-by", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("--confirmation-source")
    marker = commands.add_parser("match-comment", help="Match a selected personal comment on stdin")
    marker.add_argument("--confirmation-source")
    args = parser.parse_args(argv)
    try:
        root = args.workspace.absolute()
        require(".." not in root.parts and "external_references" not in
                {part.casefold() for part in root.parts}, "Use the approved Workspace root.")
        root = no_links(root)
        excluded = [tuple(part.casefold() for part in relative(value).parts) for value in args.exclude]
        record = workspace_path(root, args.record, excluded)
        source = workspace_path(root, args.confirmation_source, excluded) if args.confirmation_source else None
        if args.mode == "initialize":
            definition = workspace_path(root, args.definition, excluded)
            state = initialize(record, definition, source, args.confirmed_by)
        else:
            with directory_lock(record.parent, exclusive=False):
                document = read_document(record)
                if source is not None:
                    verify_confirmation(document, source)
            state = "verified" if source is not None else "inspected"
        result = {"state": state, "record": args.record}
        if args.mode == "match-comment":
            raw = sys.stdin.buffer.read(8195)
            require(len(raw) < 8195, "Select a single short comment.")
            result = match_comment(document, raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf-8"))
        if args.mode == "inspect":
            result["profile"] = document
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError) as error:
        print(f"User Profile {args.mode}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
