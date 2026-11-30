#!/usr/bin/env python3
"""Validate and record local periodic audit stages inside an existing Case."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import PurePosixPath
import re
from secrets import token_hex
import stat
import subprocess
import sys
from unicodedata import normalize


SCHEMA = "wb.periodic-audit.case.v1"
STATE = "periodic-audit.json"
TEMP_PREFIX = ".periodic-audit-"
CASE_LOCK = "coordination.lock"
CASE_LOG = "coordination.json"
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE = os.O_NOFOLLOW | os.O_NONBLOCK
RECORD_LIMIT = 4 * 1024 * 1024
EVIDENCE_LIMIT = 16 * 1024 * 1024
STAGES = tuple(f"{phase}.{step}" for phase in ("II", "III", "IV", "V", "VI") for step in (1, 2, 3))
ROLES = {"monitor", "historian"}
LENSES = {"incremental", "reconciliation", "retrospective"}
BASIS = {"II.1": "planned", "II.2": "compared", "II.3": "investigated"}
RECONCILE = "Audit state may have changed; inspect snapshot before retrying"
COMMON = {"expected", "case_revision", "cycle"}
ADVANCE = {"stage", "layers", "inputs", "output", "acceptance", "negative", "roles", "lenses",
           "final_prompt", "performed"}
COMMAND_FIELDS = {
    "start": COMMON | {"task", "actor", "authority", "scope", "mode", "roles", "bootstrap"},
    "advance": COMMON | ADVANCE,
    "reconcile": COMMON | ADVANCE,
    "interrupt": COMMON | {"stage", "completed", "blockers", "role_context"},
    "replace-role": COMMON | {"stage", "role", "successor", "handoff"},
}


class AcceptanceUnknown(OSError):
    """A state replacement occurred and its final acknowledgment is uncertain."""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, keys, label):
    require(isinstance(value, dict) and value.keys() == keys, f"Unexpected or missing {label} fields")


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}", value),
            "Expected a bounded identifier")


def narrative(value):
    require(isinstance(value, str) and value.strip() and len(value) <= 4096 and "\x00" not in value,
            "Expected bounded nonblank evidence text")


def digest(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "Expected a SHA-256 digest")


def path(value, *, absolute=False):
    require(isinstance(value, str) and len(value) <= 1024 and "\\" not in value
            and all(ord(c) >= 32 and ord(c) != 127 for c in value), "Expected a bounded path")
    result = PurePosixPath(value)
    require(result.is_absolute() == absolute and result.root != "//" and result.as_posix() == value
            and result.name and ".." not in result.parts, "Expected a canonical POSIX path")
    return result


def path_key(pathname):
    return tuple(normalize("NFC", normalize("NFD", part).casefold()) for part in pathname.parts)


def under(candidate, base):
    return candidate[:len(base)] == base


def permitted(pathname, exclusions):
    key = path_key(pathname)
    require("external_references" not in key
            and not any(under(key, excluded) or under(excluded, key) for excluded in exclusions),
            "Excluded path")


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def strict_json(raw):
    def pairs(rows):
        value = dict(rows)
        require(len(value) == len(rows), "Duplicate JSON key")
        return value

    def reject(_):
        raise ValueError("Nonfinite JSON value")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=reject)


def bounded_read(stream, limit):
    raw = stream.read(limit + 1)
    require(len(raw) <= limit, "File exceeds the audit size limit")
    return raw


def regular_file(fd, device=None):
    info = os.fstat(fd)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected a regular single-link file")
    require(device is None or info.st_dev == device, "Path crosses the workspace filesystem")
    return info


@contextmanager
def directory(parts, *, base=None, device=None):
    fd = os.open("/", DIRECTORY) if base is None else os.dup(base)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            require(device is None or os.fstat(fd).st_dev == device, "Path crosses the workspace filesystem")
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_regular(name, parent_fd, *, device=None):
    fd = os.open(name, os.O_RDONLY | FILE, dir_fd=parent_fd)
    try:
        before = regular_file(fd, device)
        with os.fdopen(os.dup(fd), "rb") as stream:
            yield stream, before
    finally:
        os.close(fd)


def stable_bytes(stream, before, limit):
    require(before.st_size <= limit, "File exceeds the audit size limit")
    raw = bounded_read(stream, limit)
    after = os.fstat(stream.fileno())
    require((before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (len(raw), after.st_mtime_ns, after.st_ctime_ns), "File changed while it was checked")
    return raw


class Workspace:
    def __init__(self, fd, case, excludes):
        self.fd = fd
        self.device = os.fstat(fd).st_dev
        self.case = path_key(case)
        self.excludes = excludes

    def ref(self, value, *, admission=False):
        candidate = path(value)
        key = path_key(candidate)
        if admission:
            require("external_references" not in key and not any(under(key, denied) for denied in self.excludes),
                    "Excluded path")
        else:
            permitted(candidate, self.excludes)
        if under(key, self.case) and len(key) > len(self.case):
            name = key[len(self.case)]
            require(name not in {STATE, CASE_LOCK, CASE_LOG} and not name.startswith(TEMP_PREFIX),
                    "Case control records cannot serve as audit evidence")
        return candidate

    def pin(self, pin, roots=None):
        fields(pin, {"ref", "sha256"}, "pin")
        digest(pin["sha256"])
        candidate = self.ref(pin["ref"])
        require(roots is None or any(under(candidate.parts, root) for root in roots),
                "Evidence is outside the pinned scope")
        with directory(candidate.parts[:-1], base=self.fd, device=self.device) as parent:
            with open_regular(candidate.name, parent, device=self.device) as (stream, before):
                raw = stable_bytes(stream, before, EVIDENCE_LIMIT)
        require(raw, f"Empty evidence file: {candidate}")
        require(sha256(raw).hexdigest() == pin["sha256"], f"Evidence digest mismatch: {candidate}")
        return raw


def different(left, right):
    return left["sha256"] != right["sha256"] and path_key(path(left["ref"])) != path_key(path(right["ref"]))


def distinct(pins, message):
    require(all(different(pin, other) for index, pin in enumerate(pins) for other in pins[:index]), message)


class AuditEvidence:
    def __init__(self, workspace, scope, cycle, entry):
        self.workspace = workspace
        record = strict_json(workspace.pin(scope))
        fields(record, {"cycle", "entry", "read_roots"}, "scope")
        require((record["cycle"], record["entry"]) == (cycle, entry),
                "Case scope must authorize the exact named cycle and entry stage")
        roots = record["read_roots"]
        require(isinstance(roots, list) and 1 <= len(roots) <= 64, "Expected bounded admitted read roots")
        paths = [workspace.ref(root, admission=True) for root in roots]
        require(len({path_key(root) for root in paths}) == len(paths), "Duplicate admitted read root")
        self.roots = tuple(root.parts for root in paths)

    def pin(self, pin):
        return self.workspace.pin(pin, self.roots)

    def pins(self, pins, *, minimum=1):
        require(isinstance(pins, list) and minimum <= len(pins) <= 32, "Expected a bounded collection of pins")
        for pin in pins:
            self.pin(pin)
        distinct(pins, "Evidence collection contains the same path or bytes twice")
        return pins

    def layers(self, layers):
        fields(layers, {"generic", "local"}, "protocol layers")
        self.pin(layers["generic"])
        self.pin(layers["local"])
        distinct(list(layers.values()), "Generic and local layers require distinct evidence")

    def role(self, pin, cycle, stage, role):
        record = strict_json(self.pin(pin))
        fields(record, {"cycle", "stage", "role", "assignment", "observed", "evidence"}, "role evidence")
        require((record["cycle"], record["stage"], record["role"]) == (cycle, stage, role),
                "Role evidence must match its exact cycle, stage and role")
        assignment = record["assignment"]
        fields(assignment, {"profile", "instance", "caller", "runtime"}, "role assignment")
        identifier(assignment["profile"])
        identifier(assignment["caller"])
        narrative(assignment["runtime"])
        require(type(assignment["instance"]) is int and assignment["instance"] > 0,
                "Role evidence requires an allocated instance")
        narrative(record["observed"])
        evidence = self.pins(record["evidence"])
        require(all(different(pin, item) for item in evidence), "Role note cannot be its own evidence")
        return record

    def role_pair(self, pins, cycle, stage, assignments=None):
        fields(pins, ROLES, "role pair")
        records = {role: self.role(pins[role], cycle, stage, role) for role in sorted(ROLES)}
        distinct(list(pins.values()), "Monitor and Historian require distinct handbacks")
        monitor = records["monitor"]
        historian = records["historian"]
        for key in ("profile", "runtime"):
            require(monitor["assignment"][key] != historian["assignment"][key],
                    "Monitor and Historian require distinct profiles and runtime handles")
        for own, other in ((monitor, historian), (historian, monitor)):
            require(any(all(different(pin, counterpart) for counterpart in other["evidence"])
                        for pin in own["evidence"]), "Each role requires a distinct observed evidence artifact")
        if assignments is not None:
            require(all(records[role]["assignment"] == assignments[role]["assignment"] for role in ROLES),
                    "Stage evidence must use the current role assignments")
        return records

    def perspectives(self, lenses, stage, inputs):
        if stage not in BASIS:
            require(lenses is None, "Phase II perspectives belong to Phase II receipts")
            return
        fields(lenses, LENSES, "Phase II perspective")
        separate = []
        for name in sorted(LENSES):
            entry = lenses[name]
            fields(entry, {"basis", "coverage", "disposition", "evidence", "reuse"}, "perspective evidence")
            require(entry["basis"] == BASIS[stage], f"Wrong work basis for {stage} {name}")
            narrative(entry["coverage"])
            narrative(entry["disposition"])
            evidence = self.pins(entry["evidence"])
            reuse = entry["reuse"]
            if reuse is not None:
                fields(reuse, {"source", "original_coverage", "assumptions", "applicability", "verification"},
                       "perspective reuse")
                self.pin(reuse["source"])
                self.pin(reuse["verification"])
                for key in ("original_coverage", "assumptions", "applicability"):
                    narrative(reuse[key])
                require(different(reuse["source"], reuse["verification"]),
                        "Unchanged identity alone cannot verify reused coverage")
                require(any(different(reuse["source"], pin) for pin in evidence),
                        "A reused source alone cannot verify perspective work")
            excluded = inputs + ([reuse["source"]] if reuse is not None else [])
            separate.append((name, [pin for pin in evidence if all(different(pin, one) for one in excluded)]))
        for name, evidence in separate:
            others = [pin for owner, pins in separate if owner != name for pin in pins]
            require(any(all(different(pin, one) for one in others) for pin in evidence),
                    f"{stage} {name} requires its own evidence beyond source identity")

    def performed(self, pin, cycle, stage, excluded):
        record = strict_json(self.pin(pin))
        fields(record, {"cycle", "stage", "operation", "evidence"}, "performed work")
        require((record["cycle"], record["stage"]) == (cycle, stage),
                "Performed work must match its exact cycle and stage")
        narrative(record["operation"])
        evidence = self.pins(record["evidence"])
        require(any(all(different(item, one) for one in excluded + [pin]) for item in evidence),
                "Execution requires work evidence beyond its input and disposition records")


@contextmanager
def case_lock(fd, *, writing):
    try:
        lock = os.open(CASE_LOCK, os.O_RDONLY | FILE, dir_fd=fd)
    except FileNotFoundError:
        require(not writing, "An existing coordination lock and accepted Case task are required")
        yield
        return
    try:
        regular_file(lock, os.fstat(fd).st_dev)
        mode = fcntl.LOCK_EX if writing else fcntl.LOCK_SH
        try:
            fcntl.flock(lock, mode | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Case is busy; inspect snapshot before retrying") from error
        yield
    finally:
        os.close(lock)


def case_snapshot(workspace, case, helper, excludes, case_fd, expected_helper):
    try:
        info = os.stat(CASE_LOG, dir_fd=case_fd, follow_symlinks=False)
    except FileNotFoundError:
        info = None
    require(info is None or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= RECORD_LIMIT),
            "Case record is not a bounded regular single-link file")
    with directory(helper.parts[1:-1]) as helper_parent:
        with open_regular(helper.name, helper_parent) as (stream, before):
            helper_digest = sha256(stable_bytes(stream, before, RECORD_LIMIT)).hexdigest()
            require(expected_helper is None or helper_digest == expected_helper, "Case helper edition changed")
            stream.seek(0)
            fd = stream.fileno()
            # Execute the already opened, operator-selected trusted Case helper.
            args = [sys.executable, "-I", "-B", f"/dev/fd/{fd}", "--workspace", str(workspace), "--case", str(case)]
            for exclude in excludes:
                args.extend(("--exclude", exclude))
            result = subprocess.run(args + ["snapshot"], pass_fds=(fd,), capture_output=True, timeout=30, check=False)
            after = os.fstat(fd)
            require((before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                    == (after.st_size, after.st_mtime_ns, after.st_ctime_ns), "Case helper changed while in use")
    require(result.returncode == 0, "Selected Case helper refused the snapshot")
    require(len(result.stdout) <= RECORD_LIMIT, "Case snapshot exceeds the audit size limit")
    current = strict_json(result.stdout)
    require(isinstance(current, dict) and {"revision", "tasks", "events", "claims"} <= current.keys()
            and isinstance(current["tasks"], dict), "Unexpected Case snapshot")
    digest(current["revision"])
    return current, helper_digest


def case_binding(current, binding, *, active):
    task = current["tasks"].get(binding["task"])
    require(task is not None and "response" in task and task["response"]["decision"] == "accepted",
            "Audit requires an accepted Case task")
    offer = task["offer"]
    permission = task["response"]["permission"]
    require(offer["recipient"] == binding["actor"] and offer["scope_ref"] == binding["scope"]["ref"]
            and permission["authority_ref"] == binding["authority"]["ref"],
            "Audit scope, authority and actor must match the accepted Case task")
    if active:
        now = datetime.now(timezone.utc)
        valid_until = datetime.fromisoformat(permission["valid_until"].replace("Z", "+00:00"))
        checked = datetime.fromisoformat(permission["checked_at"].replace("Z", "+00:00"))
        require(task["state"] == "accepted" and checked <= now < valid_until,
                "Case task or its recorded permission is no longer current")


class Ledger:
    def __init__(self, workspace, case):
        self.workspace = workspace
        self.case = case
        self.state = {"status": "empty", "cycle": None, "next_stage": None, "receipts": [],
                      "interruption": None, "roles": {}, "prior_cycles": []}
        self.revision = sha256(b"[]").hexdigest()
        self.evidence = None
        self.stage_roles = {}

    def apply(self, command, request, *, active):
        require(command in COMMAND_FIELDS, "Unknown audit command")
        fields(request, COMMAND_FIELDS[command], command)
        digest(request["expected"])
        digest(request["case_revision"])
        identifier(request["cycle"])
        require(request["expected"] == self.revision, "Stale audit revision; inspect before retry")
        if active:
            require(request["case_revision"] == self.case["revision"], "Stale Case revision; inspect before retry")
        if command == "start":
            self.start(request, active=active)
        else:
            require(self.state["status"] in {"active", "interrupted"} and request["cycle"] == self.state["cycle"],
                    "Request must name the active authorized cycle")
            case_binding(self.case, self.state, active=active)
            if command == "reconcile":
                self.accept_stage(request, replace=True)
            else:
                require(request["stage"] == self.state["next_stage"], "Request does not match the current stage")
                if command == "advance":
                    self.accept_stage(request)
                elif command == "interrupt":
                    self.interrupt(request)
                else:
                    self.replace_role(request)
        # The hash chain binds each operation and its expected predecessor.
        self.revision = sha256(encoded({"command": command, "request": request})).hexdigest()

    def start(self, request, *, active):
        require(self.state["status"] in {"empty", "done"}, "An earlier cycle is unfinished")
        for key in ("task", "actor"):
            identifier(request[key])
        for key in ("authority", "scope"):
            fields(request[key], {"ref", "sha256"}, key)
        case_binding(self.case, request, active=active)
        prior = list(self.state["prior_cycles"])
        if self.state["status"] == "done":
            prior.append({key: self.state[key] for key in ("cycle", "task", "authority", "receipts")})
        require(len(prior) < 64, "Audit cycle history exceeds the supported Case bound")
        require(all(request["cycle"] != item["cycle"] and request["task"] != item["task"]
                    and different(request["authority"], item["authority"]) for item in prior),
                "A new cycle requires a new Case task and distinct current authority")
        mode = request["mode"]
        require(mode in {"establishment", "recurring"}, "Expected a supported cycle mode")
        entry = "VI.3" if mode == "establishment" else "II.1"
        self.workspace.pin(request["authority"])
        distinct([request["authority"], request["scope"]], "Authority and scope need distinct records")
        self.evidence = AuditEvidence(self.workspace, request["scope"], request["cycle"], entry)
        roles = self.evidence.role_pair(request["roles"], request["cycle"], "activation")
        bootstrap = request["bootstrap"]
        if mode == "establishment":
            require(not prior, "Only the first Case entry may establish the audit at VI.3")
            fields(bootstrap, {"final_prompt", "layers", "predecessor"}, "establishment predecessor")
            self.evidence.layers(bootstrap["layers"])
            for key in ("final_prompt", "predecessor"):
                self.evidence.pin(bootstrap[key])
            distinct([bootstrap["final_prompt"], bootstrap["predecessor"], *bootstrap["layers"].values()],
                     "First establishment requires separate prompt, layer and predecessor evidence")
        else:
            require(bootstrap is None, "Recurring cycles start at II.1 without an establishment predecessor")
        self.stage_roles = {}
        self.state = {
            "status": "active", "cycle": request["cycle"], "next_stage": entry,
            "mode": mode, "task": request["task"], "actor": request["actor"], "authority": request["authority"],
            "scope": request["scope"], "bootstrap": bootstrap, "receipts": [], "interruption": None,
            "roles": {role: {"assignment": role_record["assignment"], "activation": request["roles"][role]}
                      for role, role_record in roles.items()}, "prior_cycles": prior,
        }

    def accept_stage(self, request, *, replace=False):
        stage = request["stage"]
        cycle = self.state["cycle"]
        receipts = self.state["receipts"]
        evidence = self.evidence
        if replace:
            require(receipts and stage == receipts[-1]["stage"] and stage.endswith(".2")
                    and self.state["next_stage"] == stage[:stage.index(".")] + ".3",
                    "Reconciliation can be amended only for the immediate pending execution")
        previous = receipts[:-1] if replace else receipts
        evidence.layers(request["layers"])
        inputs = evidence.pins(request["inputs"])
        if previous:
            require(previous[-1]["output"] in inputs, "Stage inputs must include the verified predecessor output")
        elif self.state["bootstrap"]:
            require(self.state["bootstrap"]["predecessor"] in inputs,
                    "First establishment requires the verified predecessor input")
        for key in ("output", "acceptance"):
            evidence.pin(request[key])
        negative = evidence.pins(request["negative"])
        control = [request["output"], request["acceptance"], *negative]
        distinct(control, "Output, acceptance and adverse checks require distinct records")
        separate = inputs + list(request["layers"].values())
        require(all(different(item, prior) for item in control for prior in separate),
                "Acceptance and output require evidence beyond the stage inputs")
        for receipt in previous:
            require(all(different(request[key], receipt[other]) for key in ("output", "acceptance")
                        for other in ("output", "acceptance")), "Each stage requires its own output and acceptance")
        roles = evidence.role_pair(request["roles"], cycle, stage, self.state["roles"])
        for role, record in roles.items():
            observed = [pin for prior_stage in self.stage_roles.values() for pin in prior_stage[role]["evidence"]]
            counterpart = roles["historian" if role == "monitor" else "monitor"]["evidence"]
            require(any(all(different(pin, old) for old in observed + counterpart) for pin in record["evidence"]),
                    "Each role requires new stage-specific observation evidence")
        evidence.perspectives(request["lenses"], stage, separate)
        final = request["final_prompt"]
        performed = request["performed"]
        if stage.endswith(".1"):
            require(final is None, "Prompt generation saves a draft without an accepted final prompt")
        else:
            evidence.pin(final)
            distinct([final, *control], "Final prompt requires its own evidence identity")
        if stage.endswith(".2"):
            require(all(different(final, pin) for pin in separate), "Final prompt must be distinct from the draft and inputs")
            if replace:
                require(different(final, receipts[-1]["final_prompt"]), "Amended final prompt needs a new edition")
            if self.state["prior_cycles"]:
                prior = self.state["prior_cycles"][-1]["receipts"]
                prefix = stage.split(".")[0]
                for receipt in prior:
                    if receipt["stage"] == prefix + ".2":
                        require(receipt["final_prompt"] in inputs, "Reconciliation requires the prior comparable final prompt")
                    if receipt["stage"] == prefix + ".3":
                        require(receipt["output"] in inputs, "Reconciliation requires the prior comparable outcome")
        if stage.endswith(".3"):
            accepted = previous[-1] if previous else self.state["bootstrap"]
            require(final == accepted["final_prompt"], "Execution must use the exact reconciled final prompt")
            require(request["layers"] == accepted["layers"], "Execution requires the reconciled protocol editions")
            evidence.performed(performed, cycle, stage, separate + control + [final, *request["roles"].values()])
            distinct([performed, final, *control], "Performed work requires its own evidence identity")
        else:
            require(performed is None, "Performed work is recorded only for execution")
        self.stage_roles[stage] = roles
        if replace:
            receipts[-1] = request
            return
        receipts.append(request)
        position = STAGES.index(stage) + 1
        self.state["next_stage"] = STAGES[position] if position < len(STAGES) else None
        self.state["status"] = "active" if self.state["next_stage"] else "done"
        self.state["interruption"] = None

    def interrupt(self, request):
        self.evidence.pins(request["completed"], minimum=0)
        blockers = request["blockers"]
        require(isinstance(blockers, list) and 1 <= len(blockers) <= 32, "Expected unresolved blockers")
        for blocker in blockers:
            narrative(blocker)
        self.evidence.role_pair(request["role_context"], self.state["cycle"], request["stage"], self.state["roles"])
        self.state["status"] = "interrupted"
        self.state["interruption"] = request

    def replace_role(self, request):
        require(self.state["status"] == "interrupted", "Role replacement requires an interrupted checkpoint")
        role = request["role"]
        require(role in ROLES, "Expected Monitor or Historian role")
        succession = self.evidence.role(request["successor"], self.state["cycle"], "activation", role)
        current = self.state["roles"][role]["assignment"]
        successor = succession["assignment"]
        other = self.state["roles"]["historian" if role == "monitor" else "monitor"]["assignment"]
        require((successor["profile"], successor["caller"]) == (current["profile"], current["caller"])
                and successor["instance"] > current["instance"] and successor["runtime"] != other["runtime"],
                "Successor must preserve role Profile and caller with a new, distinct assignment")
        handoff = strict_json(self.evidence.pin(request["handoff"]))
        fields(handoff, {"cycle", "stage", "role", "previous", "successor", "checkpoint", "evidence"},
               "role handoff")
        require((handoff["cycle"], handoff["stage"], handoff["role"], handoff["previous"], handoff["successor"])
                == (self.state["cycle"], request["stage"], role, current, successor),
                "Handoff must bind the exact departing and receiving assignments at the current stage")
        require(handoff["checkpoint"] in self.state["interruption"]["completed"],
                "Handoff requires a verified interruption checkpoint")
        continuity = self.evidence.pins(handoff["evidence"])
        distinct([request["successor"], request["handoff"], handoff["checkpoint"], *continuity],
                 "Successor requires separate activation, checkpoint and handoff receipts")
        self.state["roles"][role] = {"assignment": successor, "activation": request["successor"],
                                      "handoff": request["handoff"]}


def read_events(fd, config):
    try:
        with open_regular(STATE, fd, device=os.fstat(fd).st_dev) as (stream, before):
            record = strict_json(stable_bytes(stream, before, RECORD_LIMIT))
    except FileNotFoundError:
        return None, []
    fields(record, {"schema", "config", "events"}, "audit record")
    stored = record["config"]
    fields(stored, config.keys() | {"case_helper_sha256"}, "Case binding")
    require(record["schema"] == SCHEMA and all(stored[key] == value for key, value in config.items())
            and isinstance(record["events"], list),
            "Audit record schema, Case route or exclusion set changed")
    digest(stored["case_helper_sha256"])
    return stored["case_helper_sha256"], record["events"]


def commit(fd, config, events):
    raw = encoded({"schema": SCHEMA, "config": config, "events": events})
    require(len(raw) <= RECORD_LIMIT, "The audit record exceeds the supported Case bound")
    temporary = TEMP_PREFIX + token_hex(16)
    writer = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | FILE, 0o600, dir_fd=fd)
    replaced = False
    try:
        with os.fdopen(writer, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, STATE, src_dir_fd=fd, dst_dir_fd=fd)
        replaced = True
        os.fsync(fd)
    except OSError as error:
        if replaced:
            raise AcceptanceUnknown(RECONCILE) from error
        os.unlink(temporary, dir_fd=fd)
        raise


def output(value):
    data = memoryview(encoded(value) + b"\n")
    while data:
        written = os.write(1, data)
        require(written > 0, "Could not write receipt")
        data = data[written:]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, help="Absolute workspace directory")
    parser.add_argument("--case", required=True, help="Existing private workspace-relative Case directory")
    parser.add_argument("--case-helper", required=True, help="Absolute path to the trusted Multiagent Case helper")
    parser.add_argument("--exclude", action="append", default=[], help="Excluded workspace-relative root")
    parser.add_argument("command", choices=("snapshot", *COMMAND_FIELDS))
    args = parser.parse_args(argv)
    committed = False
    try:
        workspace = path(args.workspace, absolute=True)
        case = path(args.case)
        helper = path(args.case_helper, absolute=True)
        exclusions = tuple(path_key(path(exclude)) for exclude in args.exclude)
        require(len(exclusions) <= 64 and len(exclusions) == len(set(exclusions)), "Invalid exclusion set")
        permitted(workspace, ())
        permitted(helper, tuple(path_key(workspace / path(exclude)) for exclude in args.exclude))
        permitted(case, exclusions)
        config = {"case": str(case), "excludes": sorted(args.exclude)}
        command = args.command
        write = command != "snapshot"
        request = strict_json(bounded_read(sys.stdin.buffer, RECORD_LIMIT)) if write else None
        with directory(workspace.parts[1:]) as workspace_fd:
            roots = Workspace(workspace_fd, case, exclusions)
            with directory(case.parts, base=workspace_fd, device=roots.device) as case_fd:
                with case_lock(case_fd, writing=write):
                    expected_helper, events = read_events(case_fd, config)
                    observed_case, helper_digest = case_snapshot(workspace, case, helper, config["excludes"],
                                                                 case_fd, expected_helper)
                    config["case_helper_sha256"] = helper_digest
                    ledger = Ledger(roots, observed_case)
                    for event in events:
                        fields(event, {"command", "request"}, "recorded event")
                        ledger.apply(event["command"], event["request"], active=False)
                    proposed = {"command": command, "request": request}
                    retry = bool(write and events and events[-1] == proposed)
                    if write and not retry:
                        ledger.apply(command, request, active=True)
                        commit(case_fd, config, events + [proposed])
                        committed = True
        output({**ledger.state, "revision": ledger.revision, "case_revision": observed_case["revision"],
                "case_helper_sha256": helper_digest, "idempotent": retry})
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.TimeoutExpired) as error:
        if committed or isinstance(error, AcceptanceUnknown):
            print(json.dumps({"status": "acceptance-unknown", "reason": RECONCILE}), file=sys.stderr)
            return 3
        print(json.dumps({"status": "refused", "reason": str(error)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
