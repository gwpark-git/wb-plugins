#!/usr/bin/env python3
"""Render a local practice manifest as a Markdown worksheet."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import string
import sys
import unicodedata


SCHEMA = "wb-test-protocols.practice.v1"
MAX_MANIFEST_BYTES = 256 * 1024
CASE_FIELDS = {
    "id", "title", "mode", "evidence_kind", "prerequisites", "action", "reference",
    "oracle", "refusal_recovery",
}
EVIDENCE_KINDS = {"unit", "fixture", "native", "model", "user_report"}
OFFLINE_KINDS = {"unit", "fixture", "user_report"}
COPY = {
    "en": {
        "notice": "Dry worksheet. Rendering only displays planned actions and reference material. Every outcome below is blank.",
        "mode": "Mode",
        "evidence_kind": "Planned evidence kind",
        "offline": "Work with local reference material or fixtures without a live runtime.",
        "sandbox-local": "Carry out the action inside the selected Sandbox within its stated scope.",
        "host-read": "Use the named read-only Host path within its stated access scope.",
        "live-approved": "Confirm the stated scope and applicable approval before the live action.",
        "prerequisites": "Prerequisites",
        "approval": "Approval required for this action",
        "action": "Action",
        "reference": "Reference input or prompt",
        "oracle": "Expected observation and pass criterion",
        "refusal_recovery": "Refusal or recovery",
        "outcome": "Record after a run or review",
        "outcome_fields": (
            "Status (PASS, FAIL, ERROR, TIMEOUT, INCOMPLETE, NOT_RUN or SKIP)",
            "Tester and time", "Runtime and source edition", "Observed result", "Evidence location",
        ),
    },
    "ko": {
        "notice": "실행하지 않는 워크시트입니다. 계획한 동작과 참고 자료를 표시하며 결과란은 비워 둡니다.",
        "mode": "수행 모드",
        "evidence_kind": "수집할 근거 유형",
        "offline": "라이브 런타임 없이 로컬 참고 자료나 시험용 데이터로 확인합니다.",
        "sandbox-local": "명시된 범위 내에서 선택한 샌드박스(Sandbox)에서 수행합니다.",
        "host-read": "명시된 접근 범위 내에서 호스트(Host)의 읽기 전용 경로를 사용합니다.",
        "live-approved": "라이브 동작 전에 명시된 범위와 해당 승인을 확인합니다.",
        "prerequisites": "사전 조건",
        "approval": "이 동작에 필요한 승인",
        "action": "수행할 동작",
        "reference": "참고 입력 또는 프롬프트",
        "oracle": "예상 관찰 결과와 통과 기준",
        "refusal_recovery": "거부 또는 복구 절차",
        "outcome": "수행 또는 검토 후 기록",
        "outcome_fields": (
            "판정 (PASS, FAIL, ERROR, TIMEOUT, INCOMPLETE, NOT_RUN 또는 SKIP)",
            "수행자와 시각", "런타임과 소스 버전", "실제 관찰 결과", "근거 위치",
        ),
    },
}
MODES = {"offline", "sandbox-local", "host-read", "live-approved"}
CONTROL_FORMATS = "\u2028\u2029\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


# Reject duplicate JSON keys before validating an explicitly selected practice manifest.
def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def read_manifest(path):
    # A pipe can block on open. The final component must name a regular file.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as manifest:
            if not stat.S_ISREG(os.fstat(manifest.fileno()).st_mode):
                raise ValueError("Manifest must be a regular file")
            data = manifest.read(MAX_MANIFEST_BYTES + 1)
    except OSError as error:
        raise ValueError("Could not open and read the selected manifest") from error
    if len(data) > MAX_MANIFEST_BYTES:
        raise ValueError(f"Manifest exceeds {MAX_MANIFEST_BYTES} bytes")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)


def require_fields(value, required, optional, location):
    if not isinstance(value, dict):
        raise ValueError(f"{location} must be an object")
    missing = required - value.keys()
    if missing:
        raise ValueError(f"{location} is missing fields: {', '.join(sorted(missing))}")
    if value.keys() - required - optional:
        raise ValueError(f"{location} has unsupported fields")


def require_text(value, location, one_line=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location} must be a nonempty string")
    allowed_controls = "" if one_line else "\n\t"
    for character in value:
        if character in allowed_controls:
            continue
        if character in CONTROL_FORMATS or unicodedata.category(character) in {"Cc", "Cs"}:
            raise ValueError(f"{location} contains an unsupported control character")


# Require a bounded case description with its intended actions, expected observations and recovery boundaries.
def validate(manifest):
    require_fields(manifest, {"schema", "title", "cases"}, {"language"}, "manifest")
    if manifest["schema"] != SCHEMA:
        raise ValueError(f"manifest.schema must be {SCHEMA}")
    language = manifest.get("language", "en")
    if not isinstance(language, str) or language not in COPY:
        raise ValueError("manifest.language must be en or ko")
    require_text(manifest["title"], "manifest.title", one_line=True)
    cases = manifest["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("manifest.cases must be a nonempty array")

    seen_ids = set()
    for index, case in enumerate(cases, start=1):
        location = f"case {index}"
        require_fields(case, CASE_FIELDS, {"approval"}, location)
        case_id = case["id"]
        if not isinstance(case_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", case_id):
            raise ValueError(f"{location}.id must be a stable ASCII identifier")
        if case_id in seen_ids:
            raise ValueError(f"{location}.id duplicates an earlier case")
        seen_ids.add(case_id)
        require_text(case["title"], f"{location}.title", one_line=True)

        mode = case["mode"]
        if not isinstance(mode, str) or mode not in MODES:
            raise ValueError(f"{location}.mode must be one of: {', '.join(sorted(MODES))}")
        kind = case["evidence_kind"]
        if not isinstance(kind, str) or kind not in EVIDENCE_KINDS:
            raise ValueError(f"{location}.evidence_kind must be one of: {', '.join(sorted(EVIDENCE_KINDS))}")
        if mode == "offline" and kind not in OFFLINE_KINDS:
            raise ValueError(f"{location} cannot plan {kind} evidence in offline mode")
        if mode == "live-approved":
            require_text(case.get("approval"), f"{location}.approval")
        elif "approval" in case:
            raise ValueError(f"{location}.approval is only supported in live-approved mode")

        prerequisites = case["prerequisites"]
        if not isinstance(prerequisites, list) or not prerequisites:
            raise ValueError(f"{location}.prerequisites must be a nonempty array")
        for item_index, item in enumerate(prerequisites, start=1):
            require_text(item, f"{location}.prerequisites item {item_index}")
        for field in ("action", "reference", "oracle", "refusal_recovery"):
            require_text(case[field], f"{location}.{field}")


def heading(value):
    return "".join("\\" + char if char in string.punctuation else char for char in value.strip())


def literal(value):
    # Delimit with more tildes than any run in the input to keep its Markdown inert.
    longest_run = max((len(run) for run in re.findall(r"~+", value)), default=0)
    fence = "~" * max(3, longest_run + 1)
    return f"{fence}text\n{value}\n{fence}"


# Build the worksheet from inert strings; literal examples remain data for the reader.
def render(manifest):
    validate(manifest)
    labels = COPY[manifest.get("language", "en")]
    blocks = [f"# {heading(manifest['title'])}", labels["notice"]]
    for case in manifest["cases"]:
        mode = case["mode"]
        blocks.extend((
            f"## {heading(case['title'])}",
            f"`{case['id']}`  \n"
            f"**{labels['mode']}** `{mode}` · {labels[mode]}  \n"
            f"**{labels['evidence_kind']}** `{case['evidence_kind']}`",
        ))
        blocks.extend((f"### {labels['prerequisites']}", literal("\n\n".join(case["prerequisites"]))))
        if mode == "live-approved":
            blocks.extend((f"### {labels['approval']}", literal(case["approval"])))
        for field in ("action", "reference", "oracle", "refusal_recovery"):
            blocks.extend((f"### {labels[field]}", literal(case[field])))
        blocks.extend((f"### {labels['outcome']}", "\n".join(f"- {field} ____________________" for field in labels["outcome_fields"])))
    return "\n\n".join(blocks) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="UTF-8 JSON practice manifest to read")
    args = parser.parse_args(argv)
    try:
        worksheet = render(read_manifest(args.manifest))
    except (ValueError, RecursionError) as error:
        parser.error(str(error))
    sys.stdout.buffer.write(worksheet.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
