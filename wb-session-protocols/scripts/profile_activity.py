"""Identify local interactive CLI sessions observed by existing lifecycle hooks."""

import json
import os
from pathlib import Path
import re
import stat

from session_protocols import NAME, THREAD, local, locked, now, write_json


LAUNCH_PROCESS = "WB_SESSION_PROTOCOLS_LAUNCH_PROCESS"
SCHEMA = "agent-plugins.profile-launch-activity.v1"
IDENTITY = re.compile(r"([0-9a-f-]{36}):(\d{1,20}):(\d{1,10}):(\d{1,20})")
MAX_SESSIONS = 256


def read_metadata(path, limit=1024 * 1024):
    """Read bounded regular JSON metadata, without waiting on a FIFO."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Expected regular metadata")
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Metadata exceeds its size limit")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected a metadata object")
    return data


def process_scope():
    boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    namespace = Path("/proc/self/ns/pid").stat().st_ino
    return f"{boot}:{namespace}"


def process_stat(pid):
    # The Linux comm field can contain spaces and parentheses.
    fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()
    return fields[0], int(fields[1]), fields[19]


def process_identity(pid):
    try:
        _, _, start = process_stat(pid)
        return f"{process_scope()}:{pid}:{start}"
    except (IndexError, OSError, ValueError):
        return None


def launch_identity():
    return process_identity(os.getpid())


def process_observation(identity, scope):
    """Observe this Linux process lifetime in the current PID namespace."""
    match = IDENTITY.fullmatch(identity)
    if not match or f"{match[1]}:{match[2]}" != scope:
        return "UNKNOWN", None
    pid = int(match[3])
    try:
        state, _, start = process_stat(pid)
    except (FileNotFoundError, ProcessLookupError):
        return "STOPPED", None
    except (IndexError, OSError, ValueError):
        return "UNKNOWN", None
    if state in {"Z", "X", "x"} or start != match[4]:
        return "STOPPED", None
    return ("PAUSED" if state in {"T", "t"} else "RUNNING"), pid


def live_pid(identity, scope):
    return process_observation(identity, scope)[1]


def is_ancestor(pid):
    current = os.getppid()
    for _ in range(64):
        if current == pid:
            return True
        if current <= 1:
            break
        _, current, _ = process_stat(current)
    return False


def activity_path(root, config):
    relative = str(Path(config["state_root"]) / "startup-activity.json")
    path = local(root, relative, config)
    if path != root / relative:
        raise ValueError("Startup activity changed its canonical location")
    return path


def activity(root, config):
    try:
        data = read_metadata(activity_path(root, config))
    except FileNotFoundError:
        return {}, {}
    rows = data.get("sessions")
    recent = data.get("last_used")
    if (data.get("schema") != SCHEMA or not isinstance(rows, dict) or len(rows) > MAX_SESSIONS
            or not isinstance(recent, dict) or len(recent) > MAX_SESSIONS):
        raise ValueError("Invalid startup activity metadata")
    return rows, recent


def observe(root, config, thread, profile):
    identity = os.environ.get(LAUNCH_PROCESS)
    if not (profile or identity) or not THREAD.fullmatch(thread):
        return
    try:
        scope = process_scope() if identity else None
        pid = live_pid(identity, scope) if identity else None
        managed_cli = pid is not None and is_ancestor(pid)
        if not (profile or managed_cli):
            return
        # The activity write is optional. A busy workspace must still receive its hook context.
        with locked(root, config, blocking=False):
            rows, recent = activity(root, config)
            observed = now()
            if managed_cli:
                rows = {token: row for token, row in rows.items() if live_pid(token, scope)}
                if identity in rows or len(rows) < MAX_SESSIONS:
                    rows[identity] = {"thread_id": thread, "observed_at_utc": observed}
            if profile and NAME.fullmatch(profile) and (profile in recent or len(recent) < MAX_SESSIONS):
                recent[profile] = observed
            write_json(activity_path(root, config), {"schema": SCHEMA, "sessions": rows, "last_used": recent})
    except (IndexError, KeyError, OSError, TypeError, ValueError):
        # Loss of an activity observation must leave Profile selection and recovery available.
        return
