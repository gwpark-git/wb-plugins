#!/usr/bin/env python3
"""Check a declared local evidence map; do not execute tests or certify its claims."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

SCHEMA = "wb-test-protocols.evidence.v1"
KINDS = {"unit", "fixture", "native", "model", "user_report"}
STATUSES = {"PASS", "FAIL", "ERROR", "TIMEOUT", "INCOMPLETE", "NOT_RUN", "SKIP"}
UNATTEMPTED = {"NOT_RUN", "SKIP"}
MAX_JSON = 256 * 1024
MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
LIMITS = [
    "CONSISTENT means only that the declared evidence map is internally consistent and its selected local file hashes match.",
    "This checker does not execute tests, establish product correctness, decide release readiness or grant action authority.",
    "Run kinds, commands, environments, source editions, snapshot timing and oracle outcomes are reviewer attestations, not independently observed facts.",
    "A declared file map may omit relevant code; its completeness and the actual executed snapshot remain the reviewer's responsibility.",
    "A user_report supports only a user_report requirement; it is not an independently observed native or model check.",
]


class EvidenceError(ValueError):
    def __init__(self, code, message, location="manifest"):
        super().__init__(message)
        self.code, self.location = code, location


def problem(code, message, location):
    raise EvidenceError(code, message, location)


# Check allowed keys and bounded values before interpreting evidence identity or state.
def shape(value, required, optional=(), location="manifest"):
    if not isinstance(value, dict):
        problem("type", "Expected an object", location)
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        problem("fields", "Missing fields: %s; unsupported fields: %s" %
                (sorted(missing), sorted(extra)), location)
    return value


def text(value, location, maximum=4096):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        problem("type", "Expected a nonempty bounded string", location)
    return value


def array(value, location, nonempty=True):
    if not isinstance(value, list) or (nonempty and not value) or len(value) > 512:
        problem("type", "Expected a bounded list" + (" with at least one item" if nonempty else ""), location)
    return value


def identifier(value, location):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value):
        problem("id", "Expected a stable nonempty identifier", location)
    return value


def environment(value, location):
    if not isinstance(value, dict) or not value or len(value) > 32:
        problem("environment", "Environment must be a nonempty string map", location)
    for key, val in value.items():
        text(key, location, 64)
        text(val, location, 256)
    return value


# Keep each source locator relative to the selected root before opening evidence files.
def relative(value, location):
    text(value, location, 1024)
    if value.startswith("/") or "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        problem("path", "Only normalized relative POSIX paths are allowed", location)
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        problem("path", "Empty, dot and parent path components are forbidden", location)
    return value


class Files:
    """Read explicit regular files via directory fds; never follow a child symlink."""
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.exclusions, self.cache, self.total = [], {}, 0
        if self.root.is_symlink() or not self.root.is_dir():
            problem("root", "Root must be an existing nonsymlink directory", "root")
        if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
            problem("platform", "This helper requires POSIX directory-fd and no-follow file access", "root")

    def read(self, name, limit=MAX_FILE):
        name = relative(name, "path")
        if any(name == x or name.startswith(x + "/") for x in self.exclusions):
            problem("excluded", "Declared path is excluded: " + name, name)
        if name in self.cache:
            data = self.cache[name]
            if len(data) > limit:
                problem("size", "Declared file exceeds its size limit", name)
            return data
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fds = []
        try:
            fd = os.open(self.root, directory_flags)
            fds.append(fd)
            parts = name.split("/")
            for part in parts[:-1]:
                fd = os.open(part, directory_flags, dir_fd=fd)
                fds.append(fd)
            file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            fds.append(file_fd)
            metadata = os.fstat(file_fd)
            if not stat.S_ISREG(metadata.st_mode):
                problem("file", "Only regular files are allowed", name)
            if metadata.st_size > limit:
                problem("size", "Declared file exceeds its size limit", name)
            chunks, size = [], 0
            while size <= limit:
                block = os.read(file_fd, min(65536, limit + 1 - size))
                if not block:
                    break
                chunks.append(block)
                size += len(block)
            data = b"".join(chunks)
            if len(data) > limit or self.total + len(data) > MAX_TOTAL:
                problem("size", "Declared file or total read budget exceeded", name)
            self.cache[name] = data
            self.total += len(data)
            return data
        except OSError as exc:
            problem("file", "Cannot read declared regular nonsymlink file (%s)" % exc.__class__.__name__, name)
        finally:
            for fd in reversed(fds):
                os.close(fd)

    def artifact(self, value, location):
        shape(value, ("path", "sha256"), location=location)
        path = relative(value["path"], location)
        expected = value["sha256"]
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            problem("hash", "Expected a lowercase SHA-256 digest", location)
        if hashlib.sha256(self.read(path)).hexdigest() != expected:
            problem("hash", "Declared SHA-256 differs from selected file bytes", location)
        return path, expected


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            problem("duplicate_key", "Duplicate JSON object key", key)
        result[key] = value
    return result


# Build unique record indexes and validate status and cross-reference names from that declared set.
def indexed(value, label):
    result = {}
    for i, item in enumerate(array(value, label)):
        if not isinstance(item, dict):
            problem("type", "Expected record object", "%s[%d]" % (label, i))
        key = identifier(item.get("id"), label)
        if key in result:
            problem("duplicate_id", "Duplicate identifier: " + key, label)
        result[key] = item
    return result


def status(record, location):
    value = record.get("status")
    if not isinstance(value, str) or value not in STATUSES:
        problem("status", "Unknown or missing terminal status", location)
    return value


def ref(value, records, location):
    key = identifier(value, location)
    if key not in records:
        problem("reference", "Missing referenced record: " + key, location)
    return records[key]


# Compare both snapshots against the selected evidence sources without rerunning an experiment.
def snapshot(value, source, files, location):
    shape(value, ("before", "after"), location=location)
    for phase in ("before", "after"):
        observed, paths = {}, set()
        for item in array(value[phase], location + "." + phase):
            shape(item, ("source_path", "path", "sha256"), location=location)
            key = relative(item["source_path"], location)
            if key in observed:
                problem("snapshot", "Duplicate snapshot source mapping", location)
            path, digest = files.artifact({"path": item["path"], "sha256": item["sha256"]}, location)
            if path in paths:
                problem("snapshot", "Snapshot paths must map one-to-one to selected source paths", location)
            paths.add(path)
            observed[key] = digest
        if observed != source:
            problem("snapshot", "Executed snapshot file map differs from the selected source map", location + "." + phase)


# Check actual source, run, case and claim relationships against the selected manifest.
def validate(data, files, report, manifest_path):
    shape(data, ("schema", "sources", "runs", "cases", "claims"), ("exclusions",), "manifest")
    if data["schema"] != SCHEMA:
        problem("schema", "Unsupported evidence schema", "schema")
    files.exclusions = [relative(x, "exclusions") for x in array(data.get("exclusions", []), "exclusions", False)]
    if len(set(files.exclusions)) != len(files.exclusions):
        problem("duplicate_path", "Duplicate exclusion", "exclusions")
    if any(manifest_path == x or manifest_path.startswith(x + "/") for x in files.exclusions):
        problem("excluded_manifest", "Exclusions contradict the explicitly selected manifest input", manifest_path)
    sources, runs, cases, claims = (indexed(data[key], key) for key in ("sources", "runs", "cases", "claims"))
    report["declared_statuses"] = {key: [{"id": name, "status": record.get("status")} for name, record in rows.items()]
                                    for key, rows in (("runs", runs), ("cases", cases), ("claims", claims))}
    source_maps = {}
    for key, source in sources.items():
        shape(source, ("id", "edition", "files"), location="source:" + key)
        text(source["edition"], key, 256)
        entries = [files.artifact(item, "source:" + key) for item in array(source["files"], key)]
        if len(dict(entries)) != len(entries):
            problem("duplicate_path", "Duplicate source file path", key)
        source_maps[key] = dict(entries)
    for key, run in runs.items():
        shape(run, ("id", "kind", "source", "environment", "status"), ("argv", "log", "snapshot", "notes"), "run:" + key)
        ref(run["source"], sources, key)
        if not isinstance(run["kind"], str) or run["kind"] not in KINDS:
            problem("kind", "Unknown evidence kind", key)
        environment(run["environment"], key)
        state = status(run, key)
        if state in UNATTEMPTED and any(field in run for field in ("argv", "log", "snapshot")):
            problem("evidence", "NOT_RUN/SKIP cannot declare execution fields; retain the plan or reason in notes", key)
        if "notes" in run:
            text(run["notes"], key)
        if run["kind"] == "user_report" and ("argv" in run or "snapshot" in run):
            problem("kind", "A user_report cannot declare agent execution or an executed snapshot", key)
        attempted = state not in UNATTEMPTED
        if attempted and "log" not in run:
            problem("evidence", "An attempted/reported outcome requires a retained log artifact", key)
        if "log" in run:
            files.artifact(run["log"], key + ".log")
        if run["kind"] != "user_report" and attempted:
            if "argv" not in run or "snapshot" not in run:
                problem("evidence", "Execution requires argv and before/after snapshot evidence", key)
        if "argv" in run:
            for arg in array(run["argv"], key + ".argv"):
                text(arg, key + ".argv")
        if "snapshot" in run:
            snapshot(run["snapshot"], source_maps[run["source"]], files, key + ".snapshot")
    for key, case in cases.items():
        shape(case, ("id", "contract", "oracle", "failure_example", "status", "run_ids"), ("notes",), "case:" + key)
        for field in ("contract", "oracle", "failure_example"):
            text(case[field], key + "." + field)
        if "notes" in case:
            text(case["notes"], key + ".notes")
        state = status(case, key)
        ids = array(case["run_ids"], key + ".run_ids", state == "PASS")
        if len(ids) != len(set(identifier(item, key) for item in ids)):
            problem("duplicate_reference", "Duplicate run reference", key)
        linked = [ref(item, runs, key) for item in ids]
        if state == "PASS" and any(item["status"] != "PASS" for item in linked):
            problem("unsupported_pass", "PASS case references a non-PASS run", key)
    for key, claim in claims.items():
        shape(claim, ("id", "statement", "source", "edition", "environment", "status", "requirements"), ("notes",), "claim:" + key)
        text(claim["statement"], key)
        if "notes" in claim:
            text(claim["notes"], key + ".notes")
        source = ref(claim["source"], sources, key)
        if text(claim["edition"], key, 256) != source["edition"]:
            problem("edition", "Claim edition differs from its selected source edition", key)
        required_environment = environment(claim["environment"], key)
        state = status(claim, key)
        seen = set()
        for requirement in array(claim["requirements"], key + ".requirements"):
            shape(requirement, ("case", "kind"), location=key)
            case = ref(requirement["case"], cases, key)
            kind = requirement["kind"]
            if not isinstance(kind, str) or kind not in KINDS:
                problem("kind", "Unknown required evidence kind", key)
            pair = (requirement["case"], kind)
            if pair in seen:
                problem("duplicate_reference", "Duplicate case/kind requirement", key)
            seen.add(pair)
            support = [runs[item] for item in case["run_ids"] if runs[item]["status"] == "PASS"
                       and runs[item]["kind"] == kind and runs[item]["source"] == claim["source"]
                       and all(runs[item]["environment"].get(k) == v for k, v in required_environment.items())]
            if case["status"] != "PASS" or not support:
                gap = {"claim": key, "case": requirement["case"], "kind": kind,
                       "reason": "No PASS support with the required source, kind and environment"}
                report["gaps"].append(gap)
                if state == "PASS":
                    problem("unsupported_pass", "PASS claim lacks its required typed evidence", key)


# Compare owner-attested applicability only after validating the exact original evidence.
def compare_validity(files, prior_path, current_path, data, manifest_bytes):
    fields = ('manifest_sha256', 'claim', 'requirement', 'target', 'dependencies', 'config',
              'environment', 'oracle', 'level', 'verifier', 'audience', 'validity', 'closure_complete')
    records = []
    for path in (prior_path, current_path):
        record = json.loads(files.read(path, MAX_JSON).decode(), object_pairs_hook=reject_duplicate_keys)
        shape(record, fields, ("valid_until",), location="validity")
        records.append(record)
    prior, current = records
    reasons = []
    for key in fields:
        if prior[key] != current[key]:
            reasons.append("changed:" + key)
        if key == 'closure_complete':
            if prior[key] is not True or current[key] is not True:
                reasons.append("unknown-dependency-closure")
        elif key in ('dependencies','environment'):
            for r in records:
                if not isinstance(r[key], dict) or (key == 'environment' and not r[key]):
                    reasons.append("unknown:" + key)
                    break
                if any(not isinstance(v,str) or not v.strip() for v in r[key].values()):
                    reasons.append("unresolved:" + key)
                    break
        elif any(not isinstance(r[key],str) or not r[key].strip() for r in records):
            reasons.append("unknown:" + key)
    if prior.get('valid_until') != current.get('valid_until'):
        reasons.append("changed:valid_until")
    if 'valid_until' in prior:
        try:
            deadline = datetime.fromisoformat(prior['valid_until'])
            if deadline.tzinfo is None or deadline <= datetime.now(timezone.utc):
                reasons.append("expired-or-unzoned")
        except (ValueError,TypeError):
            reasons.append("unknown-expiration")
    if prior['manifest_sha256'] != hashlib.sha256(manifest_bytes).hexdigest():
        reasons.append("different-evidence-edition")
    claim = next((c for c in data['claims'] if c['id'] == prior['claim']), None)
    if claim is None or claim['status'] != 'PASS':
        reasons.append("no-supported-pass")
    elif claim['edition'] != prior['target'] or claim['environment'] != prior['environment']:
        reasons.append("claim-target-or-environment-mismatch")
    if prior['level'] not in ('source','installed','active','user-visible'):
        reasons.append("unknown-verification-level")
    return {"disposition":"rerun" if reasons else "reuse-candidate",
            "reasons":reasons, "claim":prior['claim'], "mode":"shadow"}


# Return the observed consistency, errors and missing evidence along with the scope limits.
def check(root, manifest, prior=None, current=None):
    report = {"consistency": "INCONSISTENT", "errors": [], "gaps": [], "declared_statuses": {}, "limits": LIMITS}
    files = None
    try:
        files = Files(root)
        raw = files.read(manifest, MAX_JSON)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_keys,
                          parse_constant=lambda value: problem("json", "Nonfinite JSON number", value))
        validate(data, files, report, relative(manifest, "manifest"))
        if prior is not None or current is not None:
            if prior is None or current is None:
                problem("validity", "Both prior and current validity records are required", "validity")
            report["validity"] = compare_validity(files, prior, current, data, raw)
        report["consistency"] = "CONSISTENT"
    except EvidenceError as exc:
        report["errors"].append({"code": exc.code, "location": exc.location, "message": str(exc)})
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        report["errors"].append({"code": "json", "location": "manifest", "message": exc.__class__.__name__})
    report["checked_artifacts"] = len(files.cache) if files else 0
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--prior-validity", help="Prior owner-attested validity record relative to root")
    parser.add_argument("--current-validity", help="Current owner-attested validity record relative to root")
    args = parser.parse_args(argv)
    report = check(args.root, args.manifest, args.prior_validity, args.current_validity)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["consistency"] == "CONSISTENT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
