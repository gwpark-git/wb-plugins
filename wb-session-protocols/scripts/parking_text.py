"""Terminal parking artwork and column-aware text; Python standard library only."""

import re
import unicodedata


PRESET_LANGUAGES = ("en", "de", "ko")
NOTICE_FIELDS = ("label", "heading", "body", "safe", "preview")


SIGN = (
    " .-------.",
    " |   P   |",
    " '---+---'",
    "     |",
    "     |",
    "     |",
    " ____|____",
)
CAR = (
    "       ______________",
    "  ____/_____|________\\____",
    " /  _       |         _  \\",
    " '=(O)===============(O)='",
)
COMPACT_CAR = (
    "      _______",
    "  ___/___|___\\___",
    " / _           _ \\",
    " '-(o)-------(o)-'",
)
TINY_CAR = ("    ____", " __/____\\__", "|_o______o_|")


def columns(text):
    """Display cells for ordinary Latin/CJK text, without terminal controls."""
    return sum(0 if unicodedata.combining(c) else
               2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in text)


def clean(text):
    # Consumer paths/profile names must never inject terminal control sequences.
    return "".join(c if not unicodedata.category(c).startswith("C") else " "
                   for c in str(text))


# Validate the declared display language before selecting an English or reviewed local translation.
def language_tag(value):
    if not isinstance(value, str):
        raise ValueError("Language must be a language tag string")
    tag = value.strip().lower().replace("_", "-")
    if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", tag):
        raise ValueError("Use a language tag such as en, de, ko or fr")
    return tag


def select_entries(presets, language="en", translation=None):
    """English plus the recent conversation language; translations are local data."""
    tag = language_tag(language)
    primary = tag.split("-", 1)[0]
    selected = {"en": dict(presets["en"])}
    if primary in PRESET_LANGUAGES:
        if translation is not None:
            raise ValueError("Preset languages use their bundled text, not a translation file")
        if primary != "en":
            selected[primary] = dict(presets[primary])
    else:
        if not isinstance(translation, dict) or language_tag(translation.get("language", "")) != tag:
            raise ValueError("This language requires a matching local AI translation file")
        if any(not isinstance(translation.get(key), str) or not clean(translation[key]).strip()
               for key in NOTICE_FIELDS):
            raise ValueError("Translation must include nonempty label, heading, body, safe and preview text")
        selected[tag] = {key: translation[key] for key in NOTICE_FIELDS}
        selected[tag]["label"] += " (AI-generated translation)"
    return {code: {key: clean(entry[key]) for key in NOTICE_FIELDS}
            for code, entry in selected.items()}


def wrap(text, width):
    """Wrap prose/long paths at terminal cells, preserving CJK combining marks."""
    result, line = [], ""
    for word in clean(text).split():
        candidate = (line + " " + word).strip()
        if columns(candidate) <= width:
            line = candidate
            continue
        if line:
            result.append(line)
        line = ""
        for character in word:
            if columns(line + character) > width:
                result.append(line)
                line = ""
            line += character
    if line:
        result.append(line)
    return result


# Fit the illustration into the declared terminal width alongside the recovery text.
def artwork(width):
    if width >= 54:
        car = ("",) * (len(SIGN) - len(CAR)) + CAR
        lines = [sign.ljust(10) + "    " + vehicle
                 for sign, vehicle in zip(SIGN, car)]
    else:
        vehicle = COMPACT_CAR if width >= 20 else TINY_CAR
        def centre(block):
            left = " " * ((width - max(map(len, block))) // 2)
            return [(left + line).rstrip() for line in block]
        # Align each whole drawing; centring individual rows bends the signpost.
        return centre(SIGN) + [""] + centre(vehicle)
    art_width = max(map(len, lines))
    left = " " * ((width - art_width) // 2)
    return [(left + line).rstrip() for line in lines]


def render(entries, record, profile, preview, width, *, language="en", translation=None):
    if not 16 <= width <= 240:
        raise ValueError("Terminal width must be between 16 and 240 columns")
    width = min(width, 96)  # Keep prose readable in very wide terminals.
    selected = select_entries(entries, language, translation)
    parts = []
    if preview:
        parts.append("\n".join(wrap("PREVIEW", width)))
    parts.append("\n".join(artwork(width)))
    status = "Preview only" if preview else "PARKED"
    parts.append("\n".join(wrap(status + " — " + profile, width)))
    # Put recovery information before the messages, so the safe-close line concludes.
    parts.append("\n".join(wrap("Read:", width) + wrap(record, width)))
    for entry in selected.values():
        message = [entry["label"], entry["heading"], entry["body"], entry["safe"]]
        if preview:
            message = [entry["label"], entry["preview"]]
        parts.append("\n".join(line for text in message for line in wrap(text, width)))
    return "\n\n".join(parts) + "\n"
