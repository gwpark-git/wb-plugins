#!/usr/bin/env python3
"""Local citation/rights evidence consistency and report helper; no legal oracle.

"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

OPERATIONS = ("internal_execution", "internal_modification", "public_redistribution", "service_deployment")
CITATION_STATES = {"author_cited", "independently_verified", "ai_candidate", "unverified", "original_or_missing"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


# Compare declared evidence with named assets and report gaps without substituting a citation for a license finding.
def evaluate(inventory, base, previous=None):
    """Check declared evidence only. Attestations are not authenticated facts."""
    if inventory.get("schema") != "wb-research-audit/1":
        raise ValueError("unsupported inventory schema")
    evidence = {}
    for item in inventory.get("evidence", []):
        key = item["id"]
        if key in evidence:
            raise ValueError("duplicate evidence id: " + key)
        path = Path(item["path"])
        path = path if path.is_absolute() else Path(base) / path
        try:
            actual = file_digest(path)
            valid = actual == item.get("sha256")
            issue = "" if valid else "evidence bytes changed or expected digest absent"
        except (OSError, ValueError) as exc:
            actual, valid, issue = None, False, type(exc).__name__
        evidence[key] = {**item, "valid": valid, "actual_sha256": actual, "issue": issue}

    old = {a["id"]: a for a in (previous or {}).get("assets", [])}
    results, seen = [], set()
    for asset in inventory.get("assets", []):
        key = asset["id"]
        if key in seen:
            raise ValueError("duplicate asset id: " + key)
        seen.add(key)
        identity = asset.get("identity", {})
        if not isinstance(identity, dict) or any(
                not isinstance(identity.get(field), str) or not identity[field].strip()
                for field in ("source", "version", "method")):
            raise ValueError("identity requires nonblank strings for source, version and method: " + key)
        identity_hash = digest(identity)
        citation = asset.get("citation", {})
        state = citation.get("status", "unverified")
        if state not in CITATION_STATES:
            raise ValueError("unknown citation status: " + state)

        def valid_refs(refs):
            return bool(refs) and all(evidence.get(ref, {}).get("valid", False) for ref in refs)

        citation_refs = citation.get("evidence", [])
        checked_identity = citation.get("verified_identity") == identity
        if state in ("author_cited", "independently_verified") and not (valid_refs(citation_refs) and checked_identity):
            effective = "unverified"
        else:
            effective = state
        # Include the evidence bytes and all declared assessments. Unrelated assets
        # do not invalidate this asset; changed rights are always recomputed below.
        refs = set(citation_refs)
        for claim in asset.get("rights", {}).get("operations", {}).values():
            refs.update(claim.get("evidence", []))
        stamp = digest({"asset": asset, "evidence": {ref: evidence.get(ref) for ref in sorted(refs)}})
        prior = old.get(key)
        cache_state = "unchanged_reused" if prior and prior.get("assessment_fingerprint") == stamp else "checked"
        if prior and prior.get("identity_fingerprint") != identity_hash:
            cache_state = "identity_changed_invalidated"
        elif prior and cache_state != "unchanged_reused":
            cache_state = "assessment_or_evidence_changed"
        decisions = {}
        rights = asset.get("rights", {})
        rights_current = rights.get("verified_identity") == identity
        for operation in OPERATIONS:
            claim = rights.get("operations", {}).get(operation, {})
            requested = claim.get("decision", "BLOCK")
            basis = claim.get("basis", "")
            refs_for_op = claim.get("evidence", [])
            if requested not in ("AUTO", "REVIEW", "BLOCK"):
                raise ValueError("unknown operation decision: " + requested)
            if not rights_current or not valid_refs(refs_for_op) or not basis.strip():
                decision, reason = "BLOCK", "missing, stale or changed operation-specific rights evidence"
            elif operation in ("public_redistribution", "service_deployment") and requested == "AUTO":
                decision, reason = "REVIEW", "checker cannot grant release/deployment authorization"
            else:
                decision, reason = requested, basis
            decisions[operation] = {"decision": decision, "reason": reason, "evidence": refs_for_op}
        results.append({"id": key, "name": asset.get("name", key), "kind": asset.get("kind", "unknown"),
                        "identity": identity, "identity_fingerprint": identity_hash,
                        "assessment_fingerprint": stamp, "cache_state": cache_state,
                        "citation": {**citation, "effective_status": effective},
                        "use": asset.get("use", {}), "rights": {**rights, "operations": decisions}})
    coverage = {state: sum(a["citation"]["effective_status"] == state for a in results) for state in sorted(CITATION_STATES)}
    return {"schema": "wb-research-audit-result/1", "generated_utc": datetime.now(timezone.utc).isoformat(),
            "scope": inventory.get("scope", "unspecified"), "assets": results,
            "citation_coverage": coverage,
            "evidence": list(evidence.values()), "pending_decisions": inventory.get("pending_decisions", []),
            "publication_status": "NOT_APPROVED_BY_CHECKER",
            "limits": "Evidence hashes and auditor attestations only; no semantic, legal or user-identity authentication."}


def org(value):
    return str(value).replace("|", "\\vert{}").replace("\n", " ").replace("\r", " ")


# Render the reviewed scope and evidence decisions as a local record.
def render(result):
    lines = ["#+title: Citation and License User Review", "#+language: en", "",
             "* Scope and status", str(result["scope"]), "",
             "This report supports the declared operations. AUTO permits only the named internal operation on the recorded evidence. REVIEW withholds automatic action pending the named review. BLOCK stops only the affected operation.",
             "Publication status: NOT APPROVED BY CHECKER. This tool cannot authenticate source claims, legal conclusions or human consent.",
             "Citation coverage (declared status, not a completeness guarantee): " + org(result.get("citation_coverage", {})),
             "", "* Software, code and data inventory", "| Asset | Edition / method | Actual use | License / rights evidence |", "|-------+------------------+------------+---------------------------|"]
    for a in result["assets"]:
        edition = "; ".join(str(a["identity"].get(k, "")) for k in ("source", "version", "method"))
        lines.append("| " + " | ".join(org(v) for v in [a["name"], edition, a["use"].get("role", ""), a["rights"].get("license", "not established")]) + " |")
    lines += ["", "* Scientific reference inventory and provenance", "| Asset | Attribution status | Reference / relation / evidence | Cache |", "|-------+--------------------+---------------------------------+-------|"]
    for a in result["assets"]:
        c = a["citation"]
        metadata = "; ".join(str(k) + ": " + str(v) for k, v in c.get("metadata", {}).items() if v is not None)
        lines.append("| " + " | ".join(org(v) for v in [a["name"], c["effective_status"], metadata + "; evidence: " + ", ".join(c.get("evidence", [])), a["cache_state"]]) + " |")
    lines += ["", "* Operation-specific rights findings", "| Asset | Operation | Decision | Basis / next requirement |", "|-------+-----------+----------+--------------------------|"]
    for a in result["assets"]:
        for op, claim in a["rights"]["operations"].items():
            lines.append("| " + " | ".join(org(v) for v in [a["name"], op, claim["decision"], claim["reason"]]) + " |")
    lines += ["", "* Evidence and obligations"]
    for e in result["evidence"]:
        lines.append(f"- {org(e['id'])}: {org(e['path'])}; SHA256 {e.get('sha256', 'missing')}; bytes valid: {e['valid']}; {org(e.get('locator', ''))}; {org(e.get('note', ''))}")
    for a in result["assets"]:
        for obligation in a["rights"].get("obligations", []):
            lines.append(f"- {org(a['name'])}: {org(obligation)}")
    lines += ["", "* Pending researcher decisions"]
    lines += ["- " + org(x) for x in result["pending_decisions"]] or ["- No decision recorded."]
    lines += ["", "* Publication readiness", "- Continued internal testing: only operations individually marked AUTO.",
              "- Additional scientific review: required for the recorded model/validation gaps.",
              "- License/citation review: see REVIEW/BLOCK and obligations above.",
              "- Approved for public redistribution: NO; no approval is inferred from this report.",
              "", "* Explicit researcher decision (complete outside the checker)",
              "Decision: NOT RECORDED", "Scope / artifact edition: NOT RECORDED", "Date: NOT RECORDED", "Comments / actual user-message evidence: NOT RECORDED", "",
              "* Report provenance and limits", "Generated by wb-research-audit 0.1.3 from the explicit inventory; generated UTC: " + result["generated_utc"],
              result["limits"], ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--review", type=Path, help="create the single integrated user review; refuses overwrite")
    args = parser.parse_args(argv)
    outputs = [args.result] + ([args.review] if args.review else [])
    inputs = [args.inventory] + ([args.previous] if args.previous else [])
    if any(p.resolve() == q.resolve() for p in outputs for q in inputs) or len({p.resolve() for p in outputs}) != len(outputs):
        parser.error("input and output paths must be distinct")
    if any(p.exists() for p in outputs):
        parser.error("output already exists; choose a new evidence edition")
    try:
        inventory = json.loads(args.inventory.read_text())
        base = args.inventory.resolve().parent
        evidence_paths = [Path(item["path"]) for item in inventory.get("evidence", [])]
        evidence_paths = [(p if p.is_absolute() else base / p).resolve() for p in evidence_paths]
        if any(p.resolve() == evidence for p in outputs for evidence in evidence_paths):
            parser.error("output must not alias a declared evidence path, including missing evidence")
        for p in outputs:
            if not p.parent.is_dir():
                parser.error("output parent does not exist: " + str(p.parent))
        previous = json.loads(args.previous.read_text()) if args.previous else None
        result = evaluate(inventory, base, previous)
        # Exclusive creation also protects a file appearing after preflight.
        # The two report files are not a crash-atomic publication transaction.
        with args.result.open("x") as handle:
            handle.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        if args.review:
            with args.review.open("x") as handle:
                handle.write(render(result))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({"assets": len(result["assets"]), "invalid_evidence": sum(not e["valid"] for e in result["evidence"]), "publication_status": result["publication_status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
