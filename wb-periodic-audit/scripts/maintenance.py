#!/usr/bin/env python3
"""Compare a reviewed set of uses with an independent inventory. All input is inert JSON."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import platform
import re
import sys

LIMIT = 4 * 1024 * 1024
FRAME = "wb.audit.frame.v1"
OBSERVATION = "wb.audit.observation.v1"
RESULT = "wb.audit.triage.v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def fields(obj, names):
    require(isinstance(obj, dict) and obj.keys() == set(names.split()), "expected fields " + names)


def key(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/@+-]{0,255}", value),
            "expected opaque identifier")
    return value


def digest(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value), "expected SHA-256")
    return value


def instant(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value, re.ASCII),
            "expected UTC second")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def fingerprint(value):
    """Call only on validated data. Mapping order and insignificant JSON spacing do not count."""
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def mapping(data, minimum=0, maximum=10000):
    require(isinstance(data, dict) and minimum <= len(data) <= maximum, "unexpected membership")
    for item in data:
        key(item)


def names(values, domain=None):
    require(isinstance(values, list) and len(values) <= 10000, "expected bounded list")
    result = {key(v) for v in values}
    require(len(values) == len(result), "repeated member")
    if domain is not None:
        require(result <= domain.keys(), "unknown input")
    return result


def frame(data):
    fields(data, "schema scope at inputs controls checks")
    require(data["schema"] == FRAME, "frame schema")
    key(data["scope"])
    when = instant(data["at"])
    sources = data["inputs"]
    mapping(sources, minimum=1)
    for pin in sources.values():
        digest(pin)
    names(data["controls"], sources)
    mapping(data["checks"], minimum=1, maximum=2000)
    for row in data["checks"].values():
        fields(row, "owner uses evidence limits coverage issues expires")
        key(row["owner"])
        inputs, support, limits = (names(row[k], sources) for k in ("uses", "evidence", "limits"))
        require(inputs and not (inputs & support or inputs & limits or support & limits),
                "each check needs distinct inputs, evidence and limits")
        require(row["coverage"] in ("reviewed", "partial", "unknown"), "unknown prior coverage")
        require(row["coverage"] != "reviewed" or support, "reviewed use needs evidence")
        names(row["issues"])
        if row["expires"] is not None:
            instant(row["expires"])
    return when


def observation(data, base, expected):
    fields(data, "schema scope at inputs")
    require(data["schema"] == OBSERVATION and data["scope"] == base["scope"], "scope or schema changed")
    now = instant(data["at"])
    require(now >= expected, "observation predates frame")
    mapping(data["inputs"])
    # Empty observations represent loss of the complete population.
    for value in data["inputs"].values():
        if value is not None:
            digest(value)
    return now


def join(base, current):
    """Pin both observations before receiving a separate effect or a validity assessment."""
    observation(current, base, frame(base))
    return fingerprint([base, current])


def results(receipts, observation_id, base, current):
    """Receipts are recipient attestations. Never treat a hash as proof that an effect occurred."""
    mapping(receipts, maximum=2000)
    require(receipts.keys() <= base["checks"].keys(), "unknown check")
    supplied = set(base["inputs"].values()) | set(current["inputs"].values()) | {
        observation_id, fingerprint(base), fingerprint(current)}
    for check, row in receipts.items():
        fields(row, "comparison check receiver outcome validity witness")
        require(row["check"] == check, "wrong receipt target")
        require(row["comparison"] == observation_id, "stale receiver record")
        key(row["receiver"])
        require(row["outcome"] in ("changed", "unchanged", "failed", "unknown"), "unknown outcome")
        require(row["validity"] in ("reuse-candidate", "rerun", "unknown"), "unknown validity")
        require(digest(row["witness"]) not in supplied, "need separate evidence")
        require(row["outcome"] not in ("failed", "changed") or row["validity"] != "reuse-candidate",
                "recheck the contradictory receipt")


def compare(data, expected, mode):
    """Flag changes using a purpose-specific projection supplied by the responsible owner."""
    fields(data, "frame current receipts")
    require(mode in ("routine", "comprehensive"), "unknown mode")
    base, current, receipts = data["frame"], data["current"], data["receipts"]
    old_at = frame(base)
    require(fingerprint(base) == digest(expected), "frame changed")
    now = observation(current, base, old_at)
    identity = fingerprint([base, current])
    results(receipts, identity, base, current)
    old, seen = base["inputs"], current["inputs"]
    added = seen.keys() - old.keys()
    absent = old.keys() - seen.keys()
    unavailable = {s for s, pin in seen.items() if pin is None}
    modified = {s for s in seen.keys() & old.keys() if seen[s] is not None and seen[s] != old[s]}
    lost = absent | unavailable
    touched = modified | lost
    controls = set(base["controls"])
    stop = controls & touched
    covered = set(controls)
    selected, quiet, challenges, candidates, rows = [], [], [], [], {}
    for check, row in sorted(base["checks"].items()):
        # A local impact is a reason to inspect an existing path, even if an alternative survives.
        by_role = {}
        for role in ("uses", "evidence", "limits"):
            group = set(row[role])
            covered.update(group)
            by_role[role] = sorted(group & touched)
        reasons = [role for role in by_role if by_role[role]]
        reached = bool(reasons)
        if stop:
            reasons.append("control")
        if row["coverage"] != "reviewed":
            reasons.append(row["coverage"])
        if row["issues"]:
            reasons.append("open")
        if row["expires"] is not None and now >= instant(row["expires"]):
            reasons.append("expired")
        report = receipts.get(check)
        outcome = report["outcome"] if report else "unreported"
        validity = report["validity"] if report else "unknown"
        if outcome in ("changed", "failed"):
            reasons.append("receiver")
            if not reached and not stop:
                challenges.append(check)
        if validity == "rerun":
            reasons.append("rerun")
        if report and outcome == "unknown" and validity == "unknown":
            reasons.append("unresolved")
        if not reasons and validity == "reuse-candidate" and not added:
            candidates.append(check)
        if mode == "comprehensive":
            reasons.append("reconsider")
        (selected if reasons else quiet).append(check)
        rows[check] = dict(owner=row["owner"], reached=reached, changes=by_role, reasons=reasons,
                           issues=row["issues"], receipt=report)
    unassigned = old.keys() - covered
    # Newly surfaced or orphaned inputs cannot be silently assigned to an existing question.
    if unassigned:
        candidates = []
    finding = bool(stop or touched or selected or added or unassigned)
    return dict(schema=RESULT, mode=mode, scope=base["scope"], frame=expected, comparison=identity,
                since=base["at"], at=current["at"], control_stop=sorted(stop),
                delta=dict(added=sorted(added), omitted=sorted(absent), unavailable=sorted(unavailable),
                           modified=sorted(modified), unassigned=sorted(unassigned)),
                disposition="withhold" if stop else "investigate" if finding else "no-trigger-in-scope",
                selected=selected, quiet=quiet, candidates=candidates, outside_projection=challenges, checks=rows,
                limits="Supplied inventory and receipt evidence only. No semantic verdict, permission, test waiver or audit completion.",
                software=[["wb Periodic Audit 0.2.0", "Gunwoo Park. Comparison logic. Retain the MIT license and notices."],
                          [platform.python_implementation() + " " + platform.python_version(),
                           "Interpreter. Retain the distribution license and bundled notices."]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("pin", help="fingerprint a reviewed frame")
    commands.add_parser("bind", help="identify a frame and current observation for independent review")
    for mode in ("routine", "comprehensive"):
        p = commands.add_parser(mode, help="compare against a separately retained frame fingerprint")
        p.add_argument("--expect", required=True)
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "input exceeds 4 MiB")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if args.action == "pin":
            frame(data)
            print(fingerprint(data))
        elif args.action == "bind":
            fields(data, "frame current")
            print(join(data["frame"], data["current"]))
        else:
            report = compare(data, args.expect, args.action)
            print(json.dumps(report, separators=(",", ":")))
            return 0 if report["disposition"] == "no-trigger-in-scope" else 3
        return 0
    except (UnicodeError, RecursionError, ValueError, TypeError) as err:
        # Do not echo arbitrary bytes from an operator's input document.
        print(json.dumps({"status": "invalid", "reason": str(err) if type(err) == ValueError and
                          len(str(err)) < 90 and "'" not in str(err) else "check JSON, dates and schema"}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
