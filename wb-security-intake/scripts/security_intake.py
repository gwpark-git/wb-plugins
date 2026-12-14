#!/usr/bin/env python3
"""Compare consumer-supplied scope and evidence on stdin. Never open a named input or issue a grant."""

import datetime as dt
import json
import re
import sys


def require(condition, reason):
    """Report the failed condition without echoing private input values."""
    if not condition:
        raise ValueError(reason)


def fields(row, *names):
    """Reject additional effects and incomplete declarations."""
    require(isinstance(row, dict) and set(row) == set(names), "Unexpected or missing fields")


def unique(pairs):
    """A repeated JSON key has no unambiguous interpretation."""
    require(len(pairs) == len(dict(pairs)), "Repeated key")
    return dict(pairs)


def label(value):
    """Names are references from the caller, never paths to resolve."""
    return isinstance(value, str) and value.strip() == value and value and value.isprintable()


def digest(value):
    """Only complete SHA-256 values can identify supplied evidence."""
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def scope(row):
    """Normalize sets without changing the order or meaning of other fields."""
    fields(row, "action", "origin", "purpose", "recipient", "authority", "capabilities", "data", "inputs")
    require(row["action"] in ("adopt", "execute", "install", "transfer"), "Unknown use")
    for key in ("origin", "purpose", "recipient", "authority"):
        require(label(row[key]), "Name the origin, purpose, recipient and authority basis")
    result = dict(row)
    for key in ("capabilities", "data"):
        values = row[key]
        require(isinstance(values, list) and all(map(label, values)) and
                len(values) == len(set(values)), "Expected distinct labels")
        result[key] = sorted(values)
    pins = row["inputs"]
    require(isinstance(pins, dict) and "source" in pins and
            all(label(k) and (v is None or digest(v)) for k, v in pins.items()), "Check source and control pins")
    return result


def assess(request):
    """Triage one declared use. Even identical pins leave live grants and interpretation to the owner."""
    result = {"authority_granted": False, "runtime": "NOT_EXECUTED", "changes": []}
    require(isinstance(request, dict) and request.get("schema") == "wb.intake.use.v1", "Expected wb.intake.use.v1")
    if "prior" in request:
        fields(request, "schema", "current", "prior", "observed_record_sha256")
    else:
        fields(request, "schema", "current")
        if request["current"] == {"action": "read"}:
            return dict(result, route="INERT", reason="Keep the material as data under existing access")
    current = scope(request["current"])
    absent = [key for key, pin in current["inputs"].items() if pin is None]
    if "prior" not in request:
        if absent:
            return dict(result, route="HOLD", reason="Current evidence unavailable", changes=sorted(absent))
        return dict(result, route="REVIEW_REQUIRED", reason="No prior review for the proposed use")

    prior = request["prior"]
    fields(prior, "scope", "disposition", "limitations", "record_sha256", "valid_until")
    previous = scope(prior["scope"])
    require(all(previous["inputs"].values()), "Prior scope lacks a pin")
    require(digest(prior["record_sha256"]), "Missing prior review identity")
    observed = request["observed_record_sha256"]
    require(observed is None or digest(observed), "Invalid observed review identity")
    decision = prior["disposition"]
    limits = prior["limitations"]
    require(decision in ("ADOPT", "READY_WITH_LIMITS", "DEFERRED", "REJECTED_FOR_SCOPE"), "Unknown disposition")
    require(isinstance(limits, list) and all(map(label, limits)) and
            (decision != "READY_WITH_LIMITS" or limits), "Preserve actual limits")
    until = prior["valid_until"]
    if until is not None:
        require(isinstance(until, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", until),
                "Use UTC seconds or null")
        until = dt.datetime.strptime(until, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    if absent:
        return dict(result, route="HOLD", reason="Current evidence unavailable", changes=sorted(absent))
    changes = sorted(key for key in current if key != "inputs" and previous[key] != current[key])
    before, after = previous["inputs"], current["inputs"]
    changes += ["inputs." + k for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)]
    if not observed or observed != prior["record_sha256"]:
        return dict(result, route="HOLD", reason="Recover or review the original evidence", changes=changes)
    if decision in ("DEFERRED", "REJECTED_FOR_SCOPE"):
        return dict(result, route="HOLD", reason=decision, changes=changes)
    if until is not None and dt.datetime.now(dt.timezone.utc) >= until:
        changes.append("valid_until")
    if changes:
        return dict(result, route="REVIEW_REQUIRED", reason="Review the affected use and its dependencies", changes=changes)
    return dict(result, route="REUSE_CANDIDATE", reason="Confirm continued applicability, limits and live authority",
                disposition=decision, limitations=limits)


def main():
    """Return 3 for a review or hold, 1 for invalid input, 0 for inert reading or possible reuse."""
    try:
        raw = sys.stdin.buffer.read(262145)
        require(len(raw) <= 262144, "Input exceeds 256 KiB")
        result = assess(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except (ValueError, RecursionError, OverflowError):
        print(json.dumps({"error": "Check the intake comparison fields, limits and evidence types"}), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 3 if result["route"] in ("HOLD", "REVIEW_REQUIRED") else 0


if __name__ == "__main__":
    sys.exit(main())
