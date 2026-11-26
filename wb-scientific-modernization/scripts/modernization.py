#!/usr/bin/env python3
"""Prepare a selective plan or compare declared evidence identities; never run models."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

CATEGORIES = {"documentation", "structural", "io", "numerical", "scientific-model"}


def digest(path):
    """Return a SHA-256 hex fingerprint for one already selected file."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def output_path(name, base, request):
    """Reject excluded names before probes; never follow output aliases."""
    output = Path(os.path.abspath(name))
    excluded = [Path(os.path.abspath(base / value))
                for value in request.get("excluded_roots", [])]
    if any(output == root or output.is_relative_to(root) for root in excluded):
        raise ValueError("Excluded output")
    # lstat each permitted prefix in order. Stop at a symlink before any
    # subsequent prefix can follow it into a tree the consumer excluded.
    for prefix in (*reversed(output.parents), output):
        if prefix.is_symlink():
            raise ValueError("Output symlink aliases are not supported; choose a direct path")
    return output


def plan(request, base):
    """Hash an explicit file list, without traversing scientific directories."""
    required = ("objective", "source_root", "source_files", "behavior_to_preserve",
                "template", "change_categories", "environment", "validation")
    if any(not request.get(key) for key in required):
        raise ValueError("Missing required objective, source, behavior, destination or verification field")
    # Lexical exclusions precede filesystem probes, including resolve/readlink.
    excluded = [Path(os.path.abspath(base / path)) for path in request.get("excluded_roots", [])]
    def denied(path):
        """Identify the named excluded roots before reading a candidate path."""
        return any(path == root or path.is_relative_to(root) for root in excluded)
    source_name = Path(os.path.abspath(base / request["source_root"]))
    if denied(source_name):
        raise ValueError("Excluded source")
    source = source_name.resolve(strict=True)
    if denied(source):
        raise ValueError("Excluded source")
    categories = set(request["change_categories"])
    if not categories <= CATEGORIES:
        raise ValueError("Unknown change category")
    identities = {}
    for name in request["source_files"]:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Source file must be relative to source_root")
        candidate = source / relative
        if denied(candidate):
            raise ValueError("Excluded source")
        path = candidate.resolve(strict=True)
        if not path.is_relative_to(source) or candidate.is_symlink():
            raise ValueError("Source alias leaves declared ownership")
        if denied(path):
            raise ValueError("Excluded source")
        if not path.is_file():
            raise ValueError("Expected a named source file")
        identities[name] = digest(path)
    checks = request["validation"]
    if not isinstance(checks, list) or any(not isinstance(c, dict) or not c.get("id")
                                            or not c.get("verifies") or not c.get("does_not_verify")
                                            for c in checks):
        raise ValueError("Each selected check needs id, verifies and does_not_verify")
    if len({c["id"] for c in checks}) != len(checks):
        raise ValueError("Duplicate check identity")
    # This flag records a necessary decision, not permission inferred from a file.
    model_decision_needed = "scientific-model" in categories and not request.get("scientific_decision")
    return {"schema": "wb.modernization.plan.v1", "objective": request["objective"],
            "source_root": str(source), "dependencies": identities,
            "environment": request["environment"], "change_categories": sorted(categories),
            "behavior_to_preserve": request["behavior_to_preserve"], "template": request["template"],
            "selected_validation": checks, "prior_evidence": request.get("prior_evidence", []),
            "scientific_decision": request.get("scientific_decision"),
            "state": "SCIENTIFIC_DECISION_REQUIRED" if model_decision_needed else "PLANNED",
            "executed": False, "publication_approved": False}


def reuse(receipt, current):
    """PASS is reusable only for the same named dependencies, environment and oracle."""
    reasons = []
    for key in ("dependencies", "environment", "oracle"):
        if not receipt.get(key) or receipt.get(key) != current.get(key):
            reasons.append(key + " missing or changed")
    if receipt.get("outcome") != "PASS":
        reasons.append("prior outcome is not PASS")
    return {"state": "REUSABLE" if not reasons else "INVALIDATED", "reasons": reasons,
            "limit": "Identity comparison only; no test execution or physical/legal certification"}


def main():
    """Read caller-selected records, write only a fresh plan, and report format errors on stderr."""
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    part = actions.add_parser("plan")
    part.add_argument("--request", type=Path, required=True)
    part.add_argument("--output", type=Path, required=True)
    part = actions.add_parser("check-reuse")
    part.add_argument("--receipt", type=Path, required=True)
    part.add_argument("--current", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan":
            request_path = args.request.resolve(strict=True)
            request = json.loads(request_path.read_text())
            output = output_path(args.output, request_path.parent, request)
            # Intake applies exclusions before probing source paths. The output
            # has already passed its lexical exclusion and alias checks.
            result = plan(request, request_path.parent)
            source = Path(result["source_root"])
            protected = [source] + [(request_path.parent / value).resolve()
                                    for value in request.get("protected_roots", [])]
            if any(output == path or output.is_relative_to(path) for path in protected):
                raise ValueError("Output must stay outside every protected source root")
            if output.exists():
                raise ValueError("Preserve existing evidence; choose a new output path")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x") as handle:
                json.dump(result, handle, indent=2)
                handle.write("\n")
        else:
            result = reuse(json.loads(args.receipt.read_text()), json.loads(args.current.read_text()))
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
