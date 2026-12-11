#!/usr/bin/env python3
"""Render English and the recent conversation language from a checked receipt, or preview."""

import argparse
import datetime as dt
import json
from pathlib import Path, PurePosixPath
import re
import shutil

from parking_text import render as render_text, select_entries, clean

from session_protocols import configuration, NotConfigured, profiles, bound, local, checked_record, bindings, component, _api, locked


SKILL = Path(__file__).resolve().parents[1]
ROOT = Path.cwd()
REGULAR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
REQUIRED_CHECKS = (
    "profile_confirmed", "records_read_back", "owner_links_checked",
    "task_jobs_accounted_for", "startup_guide_available",
)


def workspace_config(root):
    try:
        actual, config = configuration(root)
        if actual != root:
            raise ValueError("Use the configured workspace root")
        return config
    except NotConfigured:
        return {}


def local_path(root, value):
    return local(root, value, workspace_config(root), exists=True)


# Require a saved and checked parking receipt from the selected workspace before rendering its completion notice.
def checked_receipt(root, path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "agent-plugins.session-parking.v1":
        raise ValueError("Unsupported parking receipt")
    if data.get("state") != "PARKED" or data.get("blocking_issues") != []:
        raise ValueError("Parking must be complete with no blocking issues")
    closure = data.get("ui_closure")
    if not isinstance(closure, dict) or closure.get("requested") is not True:
        raise ValueError("Parking receipt requires explicit Conversation closing intent")
    if any(data.get("verification", {}).get(key) is not True for key in REQUIRED_CHECKS):
        raise ValueError("Parking verification is incomplete")
    profile = data.get("profile", "")
    config = workspace_config(root)
    store = bindings(root, config)
    if any(k.startswith("managed_sessions") for k in store):
        managed = component("managed_sessions")
        enrolled = managed.table(store).get(profile)
        if enrolled:
            current = enrolled["operations"].get(enrolled["shutdown"], {})
            if (enrolled["phase"] != "PARKED" or current.get("state") != "PARKED"
                    or data.get("managed_activation") != enrolled["activation"]
                    or data.get("managed_operation") != enrolled["shutdown"]
                    or path != root / current["receipt"]
                    or managed.current_head(_api(), root, config, profile) != enrolled["head"]):
                raise ValueError("Managed closing notice requires the current checked canonical Parking")
            children = [row for row in enrolled["threads"].values()
                        if row["role"] == "Sub" and row["activation"] == enrolled["activation"]]
            if data.get("managed_children_sha256") != managed.digest(children):
                raise ValueError("Managed closing notice child manifest differs")
            for child in children:
                retirement = enrolled["operations"][child["retirement"]]
                if child["state"] != "RETIRED" or retirement["state"] != "RETIRED":
                    raise ValueError("Managed closing notice has unsettled child work")
                managed.settled_artifact(_api(), root, config, enrolled, child, retirement, retirement["evidence"])
    checked_record(root, config, data)
    selected = profiles(root, config)
    binding = bound(root, config, data.get("thread_id", ""))
    if profile not in selected or not binding or binding["profile"] != profile:
        raise ValueError("An explicitly confirmed registered profile is required")
    saved = dt.datetime.fromisoformat(data["saved_at_utc"].replace("Z", "+00:00"))
    if saved.utcoffset() != dt.timedelta(0):
        raise ValueError("Parking capture time must include UTC")
    handoff = data["handoff_path"]
    owner = local(root, selected[profile]["entry"], config, exists=True)
    if not local_path(root, handoff).is_relative_to(owner.parent):
        raise ValueError("The recovery record must belong to the selected profile")
    if not local_path(root, handoff).is_file():
        raise ValueError("The handoff must be a saved file")
    paths = data.get("verified_paths", [])
    if not isinstance(paths, list) or handoff not in paths:
        raise ValueError("The saved handoff must be in verified_paths")
    for value in paths:
        local_path(root, value)
    # These are performed-check attestations, not a semantic content audit.
    return profile, handoff


def wrap(text, font, width):
    lines, current = [], ""
    for word in text.split(" "):
        candidate = (current + " " + word).strip()
        if font.getlength(candidate) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = ""
        for character in word:
            if current and font.getlength(current + character) > width:
                lines.append(current)
                current = ""
            current += character
    if current:
        lines.append(current)
    return lines


# Compose an optional image using local fonts and the same verified notice content.
def render(output, record, profile, preview, entries):
    from PIL import Image, ImageDraw, ImageFont
    text = {code: dict(entry) for code, entry in entries.items()}
    record, profile = clean(record), clean(profile)
    if preview:
        for entry in text.values():
            entry.update(heading=entry["label"], body=entry["preview"], safe="")
    font = lambda size, bold=False: ImageFont.truetype(BOLD if bold else REGULAR, size, index=1)
    small, body, heading, strong = font(16), font(21), font(25, True), font(21, True)
    mono = ImageFont.truetype(MONO, 17)
    width, margin = 1024, 56
    usable = width - 2 * margin
    blocks = []
    for entry in text.values():
        lines = wrap(entry["body"], body, usable)
        safe_lines = wrap(entry["safe"], strong, usable)
        height = 24 + 42 + 31 * len(lines) + 12 + 32 * len(safe_lines) + 30
        blocks.append((entry, lines, safe_lines, height))
    path_lines = wrap(record, mono, usable)
    height = 152 + sum(item[3] for item in blocks) + 65 + 25 * len(path_lines) + 40
    canvas = Image.new("RGB", (width, height), "#F6F8FA")
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((20, 20, width - 21, height - 21), radius=18,
                           fill="#FFFFFF", outline="#DCE3E8", width=1)
    draw.rounded_rectangle((margin, 46, margin + 47, 93), radius=9,
                           fill="#EDF3F8", outline="#A8BECE", width=1)
    draw.text((margin + 14, 49), "P", font=font(27, True), fill="#315E7B")
    title = "NOTICE PREVIEW" if preview else "PARKED"
    draw.text((margin + 65, 43), title, font=font(30, True), fill="#183548")
    subtitle = "Layout preview — not a closure notice." if preview else "Records saved"
    draw.text((margin, 108), subtitle, font=small, fill="#617482")
    y = 152
    for entry, lines, safe_lines, block_height in blocks:
        draw.text((margin, y), entry["label"], font=small, fill="#6B7E8D")
        draw.text((margin, y + 26), entry["heading"], font=heading, fill="#183548")
        text_y = y + 68
        for line in lines:
            draw.text((margin, text_y), line, font=body, fill="#435765")
            text_y += 31
        text_y += 12
        for line in safe_lines:
            draw.text((margin, text_y), line, font=strong, fill="#286552")
            text_y += 32
        y += block_height
        draw.line((margin, y - 13, width - margin, y - 13), fill="#E8EDF0", width=1)
    draw.text((margin, y + 6), "Read", font=small, fill="#617482")
    for index, line in enumerate(path_lines):
        draw.text((margin, y + 35 + index * 25), line, font=mono, fill="#315E7B")
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output)
    sections = ["PREVIEW" if preview else f"PARKED — {profile}"]
    for entry in text.values():
        sections.append("\n".join((entry["label"], entry["heading"], entry["body"], entry["safe"])))
    sections.append(f"Read: {record}")
    output.with_suffix(".txt").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    return {"image": str(output), "text": str(output.with_suffix('.txt')),
            "width": width, "height": height, "preview": preview}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--receipt", type=Path)
    mode.add_argument("--preview", action="store_true")
    parser.add_argument("--record-path", default="README.org")
    parser.add_argument("--language", default="en",
                        help="Recent conversation language tag; en/de/ko use bundled presets")
    parser.add_argument("--translation-file", type=Path,
                        help="Local AI-authored notice JSON for a language outside en/de/ko")
    parser.add_argument("--workspace", type=Path, default=ROOT)
    parser.add_argument("--format", choices=("text", "png"),
                        help="Text is the default; a legacy .png output selects PNG")
    parser.add_argument("--columns", type=int,
                        help="Text width, 16–240 columns; otherwise use terminal width")
    parser.add_argument("--output", type=Path,
                        help="Optional new .txt output, or .png for the legacy image")
    args = parser.parse_args()
    try:
        root = args.workspace.resolve()
        output = args.output.resolve() if args.output else None
        form = args.format or ("png" if output and output.suffix.lower() == ".png" else "text")
        width = args.columns if args.columns is not None else min(240, max(16, shutil.get_terminal_size((80, 24)).columns))
        if form == "text" and not 16 <= width <= 240:
            raise ValueError("Terminal width must be between 16 and 240 columns")
        if form == "png" and output is None:
            raise ValueError("PNG output requires --output")
        if output:
            if not output.is_relative_to(root):
                raise ValueError("Write the notice inside the permitted workspace")
            local(root, output.relative_to(root).as_posix(), workspace_config(root))
            if output.suffix.lower() != (".txt" if form == "text" else ".png"):
                raise ValueError("Output suffix must match the selected format")
            if output.exists() or (form == "png" and output.with_suffix('.txt').exists()):
                raise ValueError("Preserve existing notices; choose a new output path")
        from contextlib import nullcontext
        guard = nullcontext() if args.preview else locked(root, workspace_config(root))
        with guard:
            if args.preview:
                local_path(root, args.record_path)
                profile, record = "preview", args.record_path
            else:
                receipt = args.receipt.resolve()
                if not receipt.is_relative_to(root):
                    raise ValueError("Receipt must stay in the permitted workspace")
                local(root, receipt.relative_to(root).as_posix(), workspace_config(root), exists=True)
                profile, record = checked_receipt(root, receipt)
            entries = json.loads((SKILL / "assets/notice-text.json").read_text(encoding="utf-8"))
            translation = None
            if args.translation_file is not None:
                translation_path = args.translation_file.resolve()
                if not translation_path.is_relative_to(root):
                    raise ValueError("Translation file must stay in the permitted workspace")
                local(root, translation_path.relative_to(root).as_posix(), workspace_config(root), exists=True)
                translation = json.loads(translation_path.read_text(encoding="utf-8"))
            selected = select_entries(entries, args.language, translation)
            if form == "text":
                notice = render_text(entries, record, profile, args.preview, width,
                                     language=args.language, translation=translation)
                if output:
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with output.open("x", encoding="utf-8") as handle:
                        handle.write(notice)
                print(notice, end="")
            else:
                print(json.dumps(render(output, record, profile, args.preview, selected), ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Parking notice not issued: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
