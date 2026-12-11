"""Validate named qualification reports and print a comparison. No test execution."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def required_text(record, key):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing text for {key}")
    return value


def read_report(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"expected a named regular report file: {path}")
    raw = path.read_bytes()
    report = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(report, dict) or report.get("schema") != "wb.environment-qualification.v1":
        raise ValueError("unrecognized report schema")
    if report.get("phase") not in ("pre", "post"):
        raise ValueError("phase must be pre or post")
    required_text(report, "run_id")
    if not re.fullmatch(r"[a-f0-9]{64}", required_text(report, "suite_sha256")):
        raise ValueError("suite_sha256 must be a lowercase SHA-256 digest")
    rows = report.get("results")
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected at least one capability result")
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected a result object")
        for field in ("id", "procedure", "fixture", "detail"):
            required_text(row, field)
        name = row["id"]
        if name in ids:
            raise ValueError(f"duplicate capability: {name}")
        ids.add(name)
        if row.get("status") not in ("pass", "fail", "blocked", "untested"):
            raise ValueError(f"{name}: unknown status")
        if row.get("kind") not in ("deterministic", "component", "integration", "provider", "operator"):
            raise ValueError(f"{name}: unknown evidence kind")
        if row.get("basis") not in ("live", "historical", "none"):
            raise ValueError(f"{name}: unknown basis")
        evidence = row.get("evidence")
        if not isinstance(evidence, list) or not all(isinstance(s, str) and s.strip() for s in evidence):
            raise ValueError(f"{name}: invalid evidence list")
        if row["basis"] in ("historical", "live") and not evidence:
            raise ValueError(f"{name}: evidence locator required")
        if row["status"] in ("pass", "fail") and row["basis"] != "live":
            raise ValueError(f"{name}: pass/fail requires a check performed in this run")
    return report, hashlib.sha256(raw).hexdigest()


def disposition(old, new, same_suite):
    if old is None:
        return "added-capability"
    if new is None:
        return "missing-post-result"
    if not same_suite or any(old[key] != new[key] for key in ("procedure", "fixture", "kind")):
        return "review-comparability"
    before, after = old["status"], new["status"]
    if before == "pass":
        return {"pass": "preserved", "fail": "regression",
                "blocked": "preservation-unestablished", "untested": "preservation-unestablished"}[after]
    if before == "fail":
        return {"pass": "improvement-observed", "fail": "previous-failure-persists",
                "blocked": "unresolved", "untested": "unresolved"}[after]
    if after == "pass":
        return "newly-demonstrated"
    if after == "fail":
        return "newly-observed-failure"
    if before == after == "blocked":
        return "blocked-both-review-causes"
    if before == after == "untested":
        return "no-new-evidence"
    return "unresolved"


def compare(pre, post, pre_sha, post_sha):
    if (pre["phase"], post["phase"]) != ("pre", "post") or pre["run_id"] == post["run_id"]:
        raise ValueError("expected distinct pre and post runs, in order")
    same_suite = pre["suite_sha256"] == post["suite_sha256"]
    left = {r["id"]: r for r in pre["results"]}
    right = {r["id"]: r for r in post["results"]}
    rows = []
    for name in sorted(left.keys() | right.keys()):
        before, after = left.get(name), right.get(name)
        rows.append({"id": name, "pre": before, "post": after,
                     "finding": disposition(before, after, same_suite)})
    return {"schema": "wb.environment-comparison.v1",
            "pre_run": pre["run_id"], "pre_sha256": pre_sha,
            "post_run": post["run_id"], "post_sha256": post_sha,
            "same_suite": same_suite, "results": rows, "acceptance": "researcher-review-required"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("validate").add_argument("report", type=Path)
    comparison = subs.add_parser("compare")
    comparison.add_argument("pre", type=Path)
    comparison.add_argument("post", type=Path)
    comparison.add_argument("--pre-sha256", required=True, help="digest from the independent pre-migration checkpoint")
    args = parser.parse_args()
    if args.action == "validate":
        run, digest = read_report(args.report)
        result = {"run_id": run["run_id"], "phase": run["phase"],
                  "report_sha256": digest, "rows": len(run["results"])}
    else:
        pre, digest = read_report(args.pre)
        if digest != args.pre_sha256:
            raise ValueError("pre-migration report differs from the checkpoint digest")
        post, post_digest = read_report(args.post)
        result = compare(pre, post, digest, post_digest)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"qualification: {error}")
