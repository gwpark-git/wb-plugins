"""Read the selected Main's recovery from its operator-provisioned Unix gateway."""

import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import socket
import stat
import struct
import uuid

from session_protocols import NAME, configuration, profiles, startup


MAX_REPLY = 32 * 1024


def canonical_absolute(value):
    if not isinstance(value, str) or not value.isprintable():
        raise ValueError("Invalid managed entry path")
    path = Path(value)
    if path.anchor != "/" or str(path) != value or ".." in path.parts:
        raise ValueError("Managed entry requires a canonical absolute path")
    return path


def protected_parents(path, owner_uids):
    # A root-owned sticky ancestor such as /tmp protects its operator-owned child.
    for directory in reversed(path.parents):
        status = directory.lstat()
        sticky_ancestor = directory != path.parent and status.st_uid == 0 and status.st_mode & stat.S_ISVTX
        if (not stat.S_ISDIR(status.st_mode) or status.st_uid not in owner_uids
                or (status.st_mode & 0o022 and not sticky_ancestor)):
            raise ValueError("Managed entry directory is not operator-protected")


def checked_registration(path, workspace):
    path = canonical_absolute(str(path))
    if path.is_relative_to(workspace):
        raise ValueError("Managed entry registration must be outside the workspace")
    protected_parents(path, {0})
    status = path.lstat()
    if not stat.S_ISREG(status.st_mode) or status.st_uid != 0 or status.st_mode & 0o022:
        raise ValueError("Managed entry registration must be a protected operator file")


def canonical_uuid(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError("Expected a canonical native UUID for the selected Main")
    return value


def recovery_path(value):
    if not isinstance(value, str) or not value or len(value) > 1024 or not value.isprintable():
        raise ValueError("Invalid Main recovery path")
    path = PurePosixPath(value)
    if not path.parts or path.anchor or ".." in path.parts or str(path) != value or "\\" in value:
        raise ValueError("Expected a canonical relative Main recovery path")
    return path


def registration_fields(registration):
    if not isinstance(registration, dict):
        raise ValueError("Invalid managed Main registration")
    profile = registration["profile"]
    thread = canonical_uuid(registration["thread"])
    uid = registration["peer_uid"]
    if (not isinstance(profile, str) or not NAME.fullmatch(profile)
            or type(uid) is not int or uid < 0 or uid >= 2**32 - 1):
        raise ValueError("Invalid managed Main Profile or gateway UID")
    path = canonical_absolute(registration["socket"])
    previous = registration.get("previous_threads", [])
    if not isinstance(previous, list):
        raise ValueError("Invalid managed Main previous Threads")
    for value in previous:
        canonical_uuid(value)
    return profile, thread, uid, path


def main_entry(registration):
    profile, thread, uid, path = registration_fields(registration)
    if os.geteuid() == uid:
        raise ValueError("Managed Main gateway must run outside the TUI client UID")
    protected_parents(path, {0, uid})
    status = path.lstat()
    if not stat.S_ISSOCK(status.st_mode) or status.st_uid not in {0, uid}:
        raise ValueError("Expected a protected Unix socket for the selected Main")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(4)
        connection.connect(str(path))
        if not hasattr(socket, "SO_PEERCRED"):
            raise ValueError("OS peer credentials unavailable for the selected Main")
        _, peer, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if peer != uid:
            raise ValueError("Unexpected managed Main gateway peer UID")
        connection.sendall(b"GET /main HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        with http.client.HTTPResponse(connection) as response:
            response.begin()
            if response.status != 200:
                raise ValueError(f"Managed Main gateway refused entry (HTTP {response.status})")
            length = response.length
            if length is not None and length > MAX_REPLY:
                raise ValueError("Oversized managed Main response")
            body = response.read(MAX_REPLY + 1)
            if length is not None and len(body) != length:
                raise ValueError("Incomplete managed Main response")
            if len(body) > MAX_REPLY:
                raise ValueError("Oversized managed Main response")
    entry = json.loads(body)
    if not isinstance(entry, dict) or entry.get("profile") != profile or entry.get("thread") != thread:
        raise ValueError("Gateway returned a different Main Profile or Thread")
    session = canonical_uuid(entry["session"])
    activation = entry["activation"]
    recovery = entry["recovery"]
    if (type(activation) is not int or activation < 1 or not isinstance(recovery, dict)
            or recovery.get("state") != "READY" or recovery.get("profile") != profile):
        raise ValueError("Selected managed Main recovery is unavailable or has a different identity")
    owner = recovery_path(recovery["owner_path"])
    handoff = recovery_path(recovery["handoff_path"])
    if handoff == owner or not handoff.is_relative_to(owner.parent):
        raise ValueError("Selected Main handoff is outside its Profile owner")
    if "receipt_path" in recovery and recovery_path(recovery["receipt_path"]) != handoff.parent / "PARKING.json":
        raise ValueError("Selected Main receipt is outside its handoff packet")
    summary = (f"Managed Main Profile: {profile} (activation {activation})\n"
               f"Thread: {thread}\nSession: {session}\n"
               f"Recovery owner: {owner}\nLatest verified handoff: {handoff}\n")
    return ["--no-alt-screen", "--remote", "unix://" + str(path), "resume", thread], summary


def selected_route(row):
    kinds = [key for key in ("ordinary_main", "managed_main") if key in row]
    if len(kinds) > 1:
        raise ValueError("Multiple Main startup routes are registered for this workspace")
    if not kinds:
        return None, None
    registration = row[kinds[0]]
    if not isinstance(registration, dict):
        raise ValueError("Invalid selected Main startup registration")
    return kinds[0], registration


def route_digest(row):
    return hashlib.sha256(json.dumps(selected_route(row), sort_keys=True).encode()).hexdigest()


def ordinary_record(workspace, registration, *, require_handoff=True):
    profile = registration["profile"]
    thread = canonical_uuid(registration["thread"])
    if not isinstance(profile, str) or not NAME.fullmatch(profile) or registration["session"] != thread:
        raise ValueError("Ordinary Codex resume requires an explicit Profile and matching native Thread and Session UUID")
    root, config = configuration(workspace)
    if root != workspace or "startup_summary" not in config.get("enabled_features", []):
        raise ValueError("Selected ordinary Main requires its configured workspace startup guide")
    if profiles(root, config).get(profile, {}).get("kind"):
        raise ValueError("Select an explicitly bound ordinary Profile for this native entry")
    record = startup(root, config, thread)
    if (record.get("state") != "READY" or record.get("profile") != profile
            or record.get("thread_id") != thread
            or (require_handoff and not record.get("handoff_sha256"))):
        raise ValueError("The selected Profile and Thread require confirmed binding and recovery")
    return record


def ordinary_summary(record):
    profile, thread = record["profile"], record["thread_id"]
    owner = recovery_path(record["owner_path"])
    handoff = recovery_path(record["handoff_path"]) if record["handoff_path"] else "None saved"
    return (f"Ordinary Main Profile: {profile}\nThread: {thread}\nSession: {thread}\n"
            f"Recovery owner: {owner}\nLatest verified handoff: {handoff}\n")


def ordinary_recovery(workspace, registration):
    return ordinary_summary(ordinary_record(workspace, registration))
