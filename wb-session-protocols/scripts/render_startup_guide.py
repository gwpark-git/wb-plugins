#!/usr/bin/env python3
"""Render the local Profile overview without opening owners or handoff bodies."""

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

from codex_loaded_threads import loaded_threads
from profile_activity import activity, live_pid, process_scope, read_metadata
from session_protocols import NAME, THREAD, configuration, local, owned_path, owner_record_index, visible_profiles


DEFAULT_GUIDE = ".session-protocols/startup-guide.json"
GUIDE_SCHEMA = "agent-plugins.startup-guide.v1"
CHECKPOINT_PACKET = re.compile(r"parking/(\d{8}T\d{12}Z)-[A-Za-z0-9_-]{1,8}/HANDOFF\.org")
RECENT_LIMIT = 5


def text(value, limit=2048):
    if not isinstance(value, str) or len(value) > limit or any(unicodedata.category(c) == "Cc" for c in value):
        raise ValueError("Guide text must be bounded plain text without terminal controls")
    return value


# Resolve bounded guide notes within configured local paths before presenting their routes.
def route(root, config, value):
    value = text(value, 1024)
    target = local(root, value, config)
    return value + (" [missing]" if not target.exists() else "")


def notes(root, config, values):
    if not isinstance(values, list) or len(values) > 12:
        raise ValueError("A guide section supports at most twelve notes")
    result = []
    for item in values:
        if not isinstance(item, dict):
            raise ValueError("Guide notes must have text and an optional local path/date")
        line = "  - "
        if item.get("date"):
            line += text(item["date"], 40) + ": "
        line += text(item["text"])
        if item.get("path"):
            line += " — " + route(root, config, item["path"])
        result.append(line)
    return result


def latest_checkpoint(root, config, entry):
    owner = local(root, entry["entry"], config, exists=True)
    index = owner_record_index(root, config, owner)
    try:
        records = read_metadata(index)["records"]
    except FileNotFoundError:
        return None
    if not isinstance(records, list):
        raise ValueError("Expected a list of checkpoints")
    if not records:
        return None
    latest = records[-1]
    handoff = local(root, latest["handoff_path"], config, exists=True)
    packet = handoff.relative_to(owner.parent).as_posix()
    match = CHECKPOINT_PACKET.fullmatch(packet)
    state = latest["state"]
    if (not match or state not in ("SAVED", "PARKED") or not handoff.is_file()
            or latest["handoff_path"] != handoff.relative_to(root).as_posix()
            or not owned_path(root, config, owner, packet.replace("HANDOFF.org", "PARKING.json")).is_file()):
        raise ValueError("Latest checkpoint metadata is unavailable")
    saved_at = dt.datetime.strptime(match[1], "%Y%m%dT%H%M%S%fZ").replace(tzinfo=dt.timezone.utc)
    return saved_at, state


def utc_timestamp(value):
    if isinstance(value, str) and len(value) <= 40:
        try:
            parsed = dt.datetime.fromisoformat(value)
            if parsed.utcoffset() == dt.timedelta(0):
                return parsed
        except ValueError:
            pass
    return None


def format_utc(value):
    return value.strftime("%Y-%m-%d %H:%M:%S UTC")


def overview_usage(root, config, known, recent):
    """Use bindings and live process observations as independent evidence."""
    binding_path = local(root, config["bindings"], config)
    try:
        data = read_metadata(binding_path)
    except FileNotFoundError:
        data = {"bindings": {}}
    if not isinstance(data.get("bindings"), dict):
        raise ValueError("Invalid Profile bindings metadata")
    confirmed = {}
    for thread, binding in data["bindings"].items():
        if not THREAD.fullmatch(thread) or not isinstance(binding, dict):
            continue
        name = binding.get("profile")
        confirmation = binding.get("confirmation")
        if not isinstance(name, str) or name not in known or not isinstance(confirmation, str) or not confirmation.strip():
            continue
        confirmed[thread] = name
        used = utc_timestamp(binding.get("confirmed_at_utc"))
        if used and (name not in recent or used > recent[name]):
            recent[name] = used

    active = {}
    complete = True
    if confirmed:
        try:
            active = {confirmed[thread]: None for thread in loaded_threads() if thread in confirmed}
        except (EOFError, OSError, ValueError, KeyError, TypeError, AttributeError):
            complete = False
    try:
        sessions, recorded_use = activity(root, config)
        scope = process_scope() if sessions else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return active, False
    for name, value in recorded_use.items():
        used = utc_timestamp(value)
        if used and name in known and (name not in recent or used > recent[name]):
            recent[name] = used
    for identity, session in sessions.items():
        if not isinstance(session, dict) or not live_pid(identity, scope):
            continue
        thread = session.get("thread_id")
        observed = utc_timestamp(session.get("observed_at_utc"))
        name = confirmed.get(thread) if isinstance(thread, str) else None
        if name and observed and (name not in active or (active[name] is not None and observed > active[name])):
            active[name] = observed
    return active, complete


# Render declared startup guide sections and local notes for the selected workspace.
def render(workspace, color=False):
    workspace = Path(workspace).resolve()
    root, config = configuration(workspace)
    if root != workspace:
        raise ValueError("The requested workspace has no local Session Protocols configuration")
    guide_path = local(root, config.get("startup_guide", DEFAULT_GUIDE), config, exists=True)
    if guide_path.stat().st_size > 262144:
        raise ValueError("Startup guide exceeds 256 KiB")
    guide = json.loads(guide_path.read_text(encoding="utf-8"))
    if not isinstance(guide, dict) or guide.get("schema") != GUIDE_SCHEMA:
        raise ValueError("Unsupported startup guide schema")
    curated = guide.get("profiles", {})
    if not isinstance(curated, dict):
        raise ValueError("Guide profiles must be an object keyed by registered names")
    lines = [text(guide.get("title", "Profiles"), 160),
             text(guide.get("intro", "Select a profile in the chat to continue.")), ""]
    known = visible_profiles(root, config)
    if len(known) > 100:
        raise ValueError("Startup overview supports at most one hundred registered profiles")
    lines.extend(["All Profiles", ""])
    recent = {}
    for name, entry in sorted(known.items()):
        if not NAME.fullmatch(name):
            raise ValueError("Invalid registered profile name")
        item = curated.get(name, {})
        if not isinstance(item, dict):
            raise ValueError("A curated profile must be an object")
        heading = f"\033[1;34m{name}\033[0m" if color else name
        lines.append(heading + " — " + route(root, config, entry["entry"]))
        try:
            checkpoint = latest_checkpoint(root, config, entry)
            if checkpoint:
                saved_at, state = checkpoint
                recent[name] = saved_at
                suffix = "" if config.get("hide_replayed_parking_notice") is True else f" ({state})"
                lines.append(f"  Latest indexed checkpoint: {format_utc(saved_at)}{suffix}")
            else:
                lines.append("  Latest indexed checkpoint: none.")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            lines.append("  Latest indexed checkpoint: metadata unavailable.")
        objectives = notes(root, config, item.get("objectives", []))
        if objectives:
            lines.extend(["  Objectives:", *objectives])
        records = notes(root, config, item.get("last_records", []))
        if records:
            lines.extend(["  Saved-record notes (curated):", *records])
        else:
            lines.append("  Saved-record notes: not configured.")
        lines.append("  " + text(item.get("notification", "Select this profile to load its latest saved context.")))
        lines.append("")
    if not known:
        lines.extend(["No Profiles registered. Create a new named Profile in the conversation.", ""])
    try:
        active, complete = overview_usage(root, config, known, recent)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        active, complete = {}, False
    lines.append("Recently used Profiles" if complete else "Recently used Profiles (activity incomplete)")
    ordered_recent = sorted(recent, key=lambda name: (recent[name], name), reverse=True)
    recent_rows = [f"  {name} — {format_utc(recent[name])}" for name in ordered_recent if name not in active]
    lines.extend(recent_rows[:RECENT_LIMIT] or ["  None recorded."])
    lines.extend(["", "Active Profiles (local Codex runtime)"])
    ordered_active = sorted(active, key=lambda name: (recent.get(name, dt.datetime.min.replace(tzinfo=dt.timezone.utc)), name),
                            reverse=True)
    for name in ordered_active:
        source = f"last observed {format_utc(active[name])}" if active[name] else "loaded by local Codex"
        lines.append(f"  {name} — {source}")
    if not complete:
        lines.append("  Activity status incomplete.")
    elif not active:
        lines.append("  No observed open Profiles.")
    guidance = guide.get("connection_guidance", [])
    if not isinstance(guidance, list) or len(guidance) > 4:
        raise ValueError("Connection guidance supports up to four plain-text lines")
    if guidance:
        lines.extend(["", *(text(line, 240) for line in guidance)])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    args = parser.parse_args()
    color = args.color == "always" or (args.color == "auto" and sys.stdout.isatty() and "NO_COLOR" not in os.environ)
    try:
        sys.stdout.write(render(args.workspace, color))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Startup guide unavailable: {exc}\n")


if __name__ == "__main__":
    main()
