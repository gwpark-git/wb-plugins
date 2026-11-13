#!/usr/bin/env python3
"""Render a curated local profile overview without reading profile records."""

import argparse
import json
import os
from pathlib import Path
import sys
import unicodedata

from session_protocols import NAME, configuration, local, profiles


DEFAULT_GUIDE = ".session-protocols/startup-guide.json"
GUIDE_SCHEMA = "agent-plugins.startup-guide.v1"


def text(value, limit=2048):
    if not isinstance(value, str) or len(value) > limit or any(unicodedata.category(c) == "Cc" for c in value):
        raise ValueError("Guide text must be bounded plain text without terminal controls")
    return value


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
    known = profiles(root, config)
    if len(known) > 100:
        raise ValueError("Startup overview supports at most one hundred registered profiles")
    for name, entry in sorted(known.items()):
        if not NAME.fullmatch(name):
            raise ValueError("Invalid registered profile name")
        item = curated.get(name, {})
        if not isinstance(item, dict):
            raise ValueError("A curated profile must be an object")
        heading = f"\033[1;34m{name}\033[0m" if color else name
        lines.append(heading + " — " + route(root, config, entry["entry"]))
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
