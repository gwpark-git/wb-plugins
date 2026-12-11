#!/usr/bin/env python3
"""Local persona/instance records. SQLite owns state; JSON files are readable projections.

No model, network, process control, installation or approval inference is performed.
The caller string records provenance; it is not authentication against a filesystem owner.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile


SCHEMA = "wb.agent-profiles.v1"
STATES = {"ACTIVE", "IDLE", "DONE", "PARKED"}
MAX_INPUT = 262144
PACKAGE = Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


# Check bounded field text, Profile names and positive integer identifiers before using them in the record store.
def text_field(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_INPUT:
        raise ValueError(f"{label} must be nonblank bounded text")
    return value


def name_field(value):
    if not isinstance(value, str) or not re.fullmatch(r"P-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?", value):
        raise ValueError("Profile name must be shallow, e.g. P-FEM or P-FEM-mesh")
    return value


def integer(value, label):
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def validate_persona(persona):
    if not isinstance(persona, dict) or not persona:
        raise ValueError("Persona must be a nonempty JSON object")
    text_field(persona.get("purpose"), "Persona purpose")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


class Store:
    """A local record store with short atomic state changes and no long-lived lock.

    SQLite commits authoritative snapshots and memory together. Visible JSON files
    may lag after a process crash; materialize reconstructs them from committed data.
    Immutable snapshot divergence is reported rather than overwritten.
    """

    def __init__(self, root, *, create=False, excluded=()):
        self.excluded = [Path(os.path.abspath(p)) for p in excluded]
        self.root = self.safe(root)
        if self.root == PACKAGE or PACKAGE in self.root.parents:
            raise ValueError("Consumer store must be outside the distributable package")
        self.db_path = self.safe(self.root / "index.sqlite3")
        existed = self.db_path.exists()
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        elif not self.db_path.is_file():
            raise ValueError("Store not initialized")
        self.db = sqlite3.connect(str(self.db_path), timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=10000")
        if existed and self.db.execute("PRAGMA user_version").fetchone()[0] != 1:
            self.db.close()
            raise ValueError("Unsupported existing store schema; no automatic migration")
        if create:
            with self.transaction():
                self.db.execute("CREATE TABLE IF NOT EXISTS masters (name TEXT PRIMARY KEY, version INTEGER NOT NULL, next_id INTEGER NOT NULL, document TEXT NOT NULL)")
                self.db.execute("CREATE TABLE IF NOT EXISTS editions (name TEXT NOT NULL REFERENCES masters(name), version INTEGER NOT NULL, document TEXT NOT NULL, PRIMARY KEY(name,version))")
                self.db.execute("CREATE TABLE IF NOT EXISTS instances (name TEXT NOT NULL REFERENCES masters(name), id INTEGER NOT NULL, caller TEXT NOT NULL, runtime_agent TEXT, task TEXT NOT NULL, state TEXT NOT NULL, generation INTEGER NOT NULL, merged_generation INTEGER NOT NULL, archived INTEGER NOT NULL, snapshot TEXT NOT NULL, memory TEXT NOT NULL, created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL, PRIMARY KEY(name,id))")
                self.db.execute("PRAGMA user_version=1")
        if self.db.execute("PRAGMA user_version").fetchone()[0] != 1:
            self.db.close()
            raise ValueError("Unsupported store schema")

    def close(self):
        self.db.close()

    def safe(self, path):
        """Refuse declared excluded paths before probing, and refuse symlink routes."""
        path = Path(os.path.abspath(path))
        for excluded in self.excluded:
            if path == excluded or excluded in path.parents:
                raise ValueError("Excluded path")
        for part in [*reversed(path.parents), path]:
            if part.is_symlink():
                raise ValueError("Symlink route is not supported")
        return path

    def read_input(self, path, *, as_json=True, unique_keys=False):
        path = self.safe(path)
        if path.stat().st_size > MAX_INPUT:
            raise ValueError("Input exceeds 256 KiB")
        raw = path.read_text(encoding="utf-8")
        if not as_json:
            return raw
        return json.loads(raw, object_pairs_hook=unique_object if unique_keys else None,
                          parse_constant=lambda v: (_ for _ in ()).throw(ValueError(f"Nonfinite JSON: {v}")))

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def master(self, name):
        name_field(name)
        row = self.db.execute("SELECT * FROM masters WHERE name=?", (name,)).fetchone()
        if row is None:
            raise ValueError("Unknown Agent Profile")
        return row

    def instance(self, name, ident, caller=None):
        name_field(name)
        integer(ident, "Instance ID")
        row = self.db.execute("SELECT * FROM instances WHERE name=? AND id=?", (name, ident)).fetchone()
        if row is None:
            raise ValueError("Unknown invocation instance")
        if caller is not None and row["caller"] != caller:
            raise ValueError("Caller does not own this instance; invoke a new instance")
        return row

    def write_projection(self, path, value, *, immutable=False):
        path = self.safe(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
        if immutable and path.exists():
            if path.read_bytes() != data:
                raise ValueError(f"Immutable projection differs: {path}; preserve it and reconcile manually")
            return
        fd, temporary = tempfile.mkstemp(prefix=".projection-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def project_master(self, name):
        """Publish a consistent master view, serialized with other source writers."""
        with self.transaction():
            row = self.master(name)
            base = self.root / name / "master"
            for edition in self.db.execute("SELECT * FROM editions WHERE name=? ORDER BY version", (name,)):
                self.write_projection(base / f"v{edition['version']:06d}.json",
                                      json.loads(edition["document"]), immutable=True)
            self.write_projection(base / "CURRENT.json", {"version": row["version"],
                                                          "document_sha256": digest(json.loads(row["document"]))})
        return row["version"]

    def materialize(self, name):
        """Rebuild managed views only; preserve instance work files and old editions."""
        self.project_master(name)
        for instance in self.db.execute("SELECT * FROM instances WHERE name=? ORDER BY id", (name,)):
            self.project_instance(instance)
        return self.status(name)

    def project_instance(self, instance):
        directory = self.root / instance["name"] / "instances" / f"{instance['id']:06d}"
        self.write_projection(directory / "snapshot.json", json.loads(instance["snapshot"]), immutable=True)
        self.write_projection(directory / "memory.json", json.loads(instance["memory"]))
        self.write_projection(directory / "STATE.json", self.public_instance(instance))

    @staticmethod
    def public_instance(row):
        return {k: row[k] for k in ("id", "caller", "runtime_agent", "task", "state", "generation", "merged_generation", "archived", "created_utc", "updated_utc")} | {"memory_sha256": digest(json.loads(row["memory"]))}

    def status(self, name=None):
        if name is None:
            return {"schema": SCHEMA, "profiles": [self.status(row[0]) for row in self.db.execute("SELECT name FROM masters ORDER BY name")]}
        row = self.master(name)
        instances = [self.public_instance(i) for i in self.db.execute("SELECT * FROM instances WHERE name=? ORDER BY id", (name,))]
        active = [i["id"] for i in instances if i["state"] != "DONE"]
        return {"schema": SCHEMA, "name": name, "master_version": row["version"], "next_instance_id": row["next_id"], "master_status": "LOCKED" if active else "READY", "blocking_instances": active, "instances": instances, "master_path": str(self.root / name / "master" / f"v{row['version']:06d}.json"), "native_liveness": "NOT_OBSERVED"}

    def create(self, name, persona):
        name_field(name)
        validate_persona(persona)
        document = {"schema": SCHEMA, "name": name, "version": 1, "persona": persona, "lessons": [], "created_utc": now(), "authority": "Memory is advisory evidence; it grants no permissions or researcher approval."}
        with self.transaction():
            if self.db.execute("SELECT 1 FROM masters WHERE name=?", (name,)).fetchone():
                raise ValueError("Agent Profile already exists")
            self.db.execute("INSERT INTO masters VALUES(?,?,?,?)", (name, 1, 1, encoded(document)))
            self.db.execute("INSERT INTO editions VALUES(?,?,?)", (name, 1, encoded(document)))
        return self.materialize(name)

    def revise(self, name, proposal):
        name_field(name)
        fields = {"name", "expected_version", "persona", "revised_by", "revision_basis", "evidence"}
        if not isinstance(proposal, dict) or set(proposal) != fields:
            raise ValueError("Revision proposal schema has missing or unexpected fields")
        if proposal["name"] != name:
            raise ValueError("Revision proposal names a different Agent Profile")
        expected = integer(proposal["expected_version"], "Expected master version")
        persona = proposal["persona"]
        validate_persona(persona)
        text_field(proposal["revised_by"], "Reviser identity")
        text_field(proposal["revision_basis"], "Revision basis")
        evidence = proposal["evidence"]
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("Revision requires evidence locators")
        for locator in evidence:
            text_field(locator, "Evidence locator")
        proposal_sha256 = digest(proposal)

        revision_version = expected + 1
        with self.transaction():
            master = self.master(name)
            current = master["version"]
            replayed = expected < current
            if replayed:
                edition = self.db.execute("SELECT document FROM editions WHERE name=? AND version=?",
                                          (name, revision_version)).fetchone()
                receipt = json.loads(edition["document"]).get("last_revision", {}) if edition else {}
                if receipt.get("from_version") != expected or receipt.get("proposal_sha256") != proposal_sha256:
                    raise ValueError("Stale master version for revision")
            else:
                if expected != current:
                    raise ValueError("Expected master version does not match the current edition")
                document = json.loads(master["document"])
                if digest(document["persona"]) == digest(persona):
                    raise ValueError("Revision must change the persona")
                receipt = {"from_version": expected, "previous_document_sha256": digest(document),
                           "proposal_sha256": proposal_sha256, "revised_by": proposal["revised_by"],
                           "revision_basis": proposal["revision_basis"], "evidence": evidence, "utc": now()}
                document.update(version=revision_version, persona=persona, last_revision=receipt)
                updated = encoded(document)
                self.db.execute("INSERT INTO editions VALUES(?,?,?)", (name, revision_version, updated))
                self.db.execute("UPDATE masters SET version=?,document=? WHERE name=?",
                                (revision_version, updated, name))
        master_version = self.project_master(name)
        return {"schema": SCHEMA, "name": name, "revision_version": revision_version,
                "master_version": master_version, "replayed": replayed, "revision": receipt,
                "edition_path": str(self.root / name / "master" / f"v{revision_version:06d}.json")}

    def observe_assignment(self, name, ident):
        """Persist the effective owner revision in the same transaction as the transition."""
        try:
            policy = self.safe(self.root / "workflow-observation.json")
            if not policy.is_file() or self.read_input(policy) != {"schema": "wb.assignment-observation.v1", "enabled": True}:
                return
        except (OSError, ValueError):
            print("Workflow observation policy unavailable; assignment processing continues.", file=sys.stderr)
            return
        self.db.execute("CREATE TABLE IF NOT EXISTS assignment_observations_v1 ("
                        "name TEXT, instance INTEGER, revision INTEGER, metadata TEXT NOT NULL, "
                        "PRIMARY KEY(name,instance,revision), FOREIGN KEY(name,instance) REFERENCES instances(name,id))")
        row = self.instance(name, ident)
        last = self.db.execute("SELECT revision,metadata FROM assignment_observations_v1 "
                               "WHERE name=? AND instance=? ORDER BY revision DESC LIMIT 1", (name, ident)).fetchone()
        seq = last["revision"] + 1 if last else 1
        assignment = f"{name}.{ident}"
        info = {"owner": "agent-profiles", "kind": "assignment", "id": f"{assignment}.{seq}",
                "assignment_id": assignment, "at": row["updated_utc"], "status": row["state"],
                "source_edition": digest(json.loads(row["snapshot"])), "clock": "owner_transition_utc",
                "source_revision": str(row["generation"]),
                "scope_id": digest(row["caller"])}
        handle = row["runtime_agent"]
        if handle and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,160}", handle):
            info["recipient"] = handle
            if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", handle):
                info["thread"] = handle
        if last:
            old = json.loads(last["metadata"])
            if (old["status"], old.get("recipient"), old["source_revision"]) == (info["status"], info.get("recipient"), info["source_revision"]):
                return
            info["relations"] = [{"type": "supersedes", "owner": "agent-profiles", "id": old["id"]}]
        self.db.execute("INSERT INTO assignment_observations_v1 VALUES (?,?,?,?)", (name, ident, seq, encoded(info)))

    def observations(self, name, ident, caller):
        self.instance(name, ident, caller)
        present = self.db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='assignment_observations_v1'").fetchone()
        events = []
        if present:
            events = [json.loads(row[0]) for row in self.db.execute("SELECT metadata FROM assignment_observations_v1 "
                      "WHERE name=? AND instance=? ORDER BY revision", (name, ident))]
        return {"schema": "wb.monitor-evidence.v1", "events": events}

    def _allocate(self, name, master, caller, task, runtime_agent):
        ident = master["next_id"]
        stamp = now()
        self.db.execute("UPDATE masters SET next_id=next_id+1 WHERE name=?", (name,))
        self.db.execute("INSERT INTO instances VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (name, ident, caller, runtime_agent, task, "ACTIVE", 1, 0, 0,
                         master["document"], "[]", stamp, stamp))
        self.observe_assignment(name, ident)
        return ident

    def _project_allocated(self, name, ident):
        with self.transaction():
            row = self.instance(name, ident)
            self.project_instance(row)
        return self.public_instance(row) | {"instance_path": str(self.root / name / "instances" / f"{ident:06d}")}

    def invoke(self, name, caller, task, runtime_agent=None):
        text_field(caller, "Caller")
        text_field(task, "Task")
        if runtime_agent is not None:
            text_field(runtime_agent, "Runtime agent")
        with self.transaction():
            ident = self._allocate(name, self.master(name), caller, task, runtime_agent)
        return self._project_allocated(name, ident)

    def invoke_bound(self, name, caller, task, runtime_agent, *, operation, subject_sha256, snapshot_sha256):
        """Allocate one Global instance for a trusted caller's exact managed reservation."""
        for value in (caller, task, runtime_agent, operation):
            text_field(value, "Bound invocation input")
        for value in (subject_sha256, snapshot_sha256):
            if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
                raise ValueError("Expected a pinned binding and foundation")
        request = digest([name, caller, task, runtime_agent, operation, subject_sha256, snapshot_sha256])
        with self.transaction():
            master = self.master(name)
            if digest(json.loads(master["document"])) != snapshot_sha256:
                raise ValueError("Current Global foundation differs from the authorized edition")
            # Existing v1 masters, editions and instances retain their format.
            self.db.execute("CREATE TABLE IF NOT EXISTS managed_global_receipts_v1 ("
                            "caller TEXT PRIMARY KEY, operation TEXT NOT NULL, request TEXT NOT NULL, "
                            "name TEXT NOT NULL, id INTEGER NOT NULL, subject TEXT NOT NULL, settlement TEXT, "
                            "UNIQUE(name,id), FOREIGN KEY(name,id) REFERENCES instances(name,id))")
            known = self.db.execute("SELECT id, request FROM managed_global_receipts_v1 WHERE caller=?",
                                    (caller,)).fetchone()
            if known:
                if known["request"] != request:
                    raise ValueError("Global caller already belongs to another managed reservation")
                ident = known["id"]
            else:
                ident = self._allocate(name, master, caller, task, runtime_agent)
                self.db.execute("INSERT INTO managed_global_receipts_v1 VALUES (?,?,?,?,?,?,NULL)",
                                (caller, operation, request, name, ident, subject_sha256))
        return self._project_allocated(name, ident)

    def _bound_receipt(self, name, ident, caller, subject_sha256):
        exists = self.db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='managed_global_receipts_v1'").fetchone()
        if not exists:
            raise ValueError("No managed Global assignment")
        receipt = self.db.execute("SELECT settlement FROM managed_global_receipts_v1 "
                                  "WHERE caller=? AND subject=? AND name=? AND id=?",
                                  (caller, subject_sha256, name, ident)).fetchone()
        if receipt is None:
            raise ValueError("Different Global assignment")
        return receipt

    def instance_bound(self, name, ident, caller, *, subject_sha256):
        """Read the actual caller-owned instance under its original managed binding."""
        self._bound_receipt(name, ident, caller, subject_sha256)
        return self.instance(name, ident, caller)

    def settle_bound(self, name, ident, caller, *, subject_sha256, generation, operation, body, evidence):
        """Commit the exact original checked outcome, one memory entry and DONE together."""
        for value in (operation, body):
            text_field(value, "Bound settlement input")
        if not isinstance(evidence, list) or not 1 <= len(evidence) <= 8:
            raise ValueError("Expected bounded terminal evidence")
        for value in evidence:
            text_field(value, "Bound settlement evidence")
        integer(generation, "Generation")
        receipt = digest([subject_sha256, generation, operation, body, evidence])
        with self.transaction():
            row = self.instance(name, ident, caller)
            gate = self._bound_receipt(name, ident, caller, subject_sha256)
            if row["generation"] != generation:
                raise ValueError("Different Global assignment or generation")
            if gate["settlement"] is not None:
                if gate["settlement"] != receipt or row["state"] != "DONE":
                    raise ValueError("Different Global settlement or later lifecycle")
            else:
                if row["state"] != "ACTIVE":
                    raise ValueError("Settle the exact active Global assignment")
                memory = json.loads(row["memory"])
                if len(memory) >= 256:
                    raise ValueError("Instance memory limit reached")
                stamp = now()
                memory.append(dict(sequence=len(memory)+1, generation=generation, body=body,
                                   evidence=evidence, saved_utc=stamp))
                self.db.execute("UPDATE instances SET state='DONE',memory=?,updated_utc=? WHERE name=? AND id=?",
                                (encoded(memory), stamp, name, ident))
                self.observe_assignment(name, ident)
                self.db.execute("UPDATE managed_global_receipts_v1 SET settlement=? WHERE caller=?", (receipt, caller))
        return self._project_allocated(name, ident)

    def note(self, name, ident, caller, body, evidence):
        text_field(body, "Memory body")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("Memory requires evidence locators")
        for item in evidence:
            text_field(item, "Evidence locator")
        with self.transaction():
            row = self.instance(name, ident, caller)
            if row["state"] != "ACTIVE":
                raise ValueError("Resume instance to ACTIVE before adding memory")
            memory = json.loads(row["memory"])
            if len(memory) >= 256:
                raise ValueError("Instance memory limit reached; consolidate focused evidence")
            memory.append({"sequence": len(memory) + 1, "generation": row["generation"], "body": body, "evidence": evidence, "saved_utc": now()})
            self.db.execute("UPDATE instances SET memory=?,updated_utc=? WHERE name=? AND id=?", (encoded(memory), now(), name, ident))
        self.project_instance(self.instance(name, ident))
        return self.public_instance(self.instance(name, ident))

    def set_state(self, name, ident, caller, state, runtime_agent=None):
        if state not in STATES:
            raise ValueError("Unknown lifecycle state")
        with self.transaction():
            row = self.instance(name, ident, caller)
            if row["state"] == "DONE" and state != "ACTIVE":
                if state == "DONE":
                    return self.public_instance(row)
                raise ValueError("Resume DONE instance before changing its state")
            if state == "DONE" and not json.loads(row["memory"]):
                raise ValueError("Save completion memory before DONE")
            generation = row["generation"] + (row["state"] == "DONE" and state == "ACTIVE")
            self.db.execute("UPDATE instances SET state=?,generation=?,archived=?,runtime_agent=?,updated_utc=? WHERE name=? AND id=?", (state, generation, 0 if state == "ACTIVE" else row["archived"], runtime_agent if runtime_agent is not None else row["runtime_agent"], now(), name, ident))
            self.observe_assignment(name, ident)
        self.project_instance(self.instance(name, ident))
        return self.public_instance(self.instance(name, ident))

    def learning_input(self, name):
        master = self.master(name)
        rows = list(self.db.execute("SELECT * FROM instances WHERE name=? ORDER BY id", (name,)))
        if any(row["state"] != "DONE" for row in rows):
            raise ValueError("All invocation instances must be DONE before profiling")
        pending = [row for row in rows if row["generation"] > row["merged_generation"]]
        if not pending:
            raise ValueError("No new completed memory to consolidate")
        return {"name": name, "expected_version": master["version"], "instance_receipts": [{"id": row["id"], "generation": row["generation"], "memory_sha256": digest(json.loads(row["memory"]))} for row in pending], "memories": [{"id": row["id"], "generation": row["generation"], "memory": json.loads(row["memory"])} for row in pending]}

    def consolidate(self, name, proposal):
        if not isinstance(proposal, dict):
            raise ValueError("Proposal must be an object")
        if set(proposal) != {"name", "expected_version", "instance_receipts", "reviewed_by", "review_basis", "lessons"}:
            raise ValueError("Proposal schema has missing or unexpected fields")
        integer(proposal.get("expected_version"), "Expected master version")
        text_field(proposal.get("reviewed_by"), "Profiler identity")
        text_field(proposal.get("review_basis"), "Review basis")
        lessons = proposal.get("lessons")
        if not isinstance(lessons, list):
            raise ValueError("Lessons must be a list; empty is valid when nothing generalizes")
        with self.transaction():
            current = self.learning_input(name)
            if proposal.get("name") != name or proposal.get("expected_version") != current["expected_version"]:
                raise ValueError("Stale or wrong-master proposal")
            if proposal.get("instance_receipts") != current["instance_receipts"]:
                raise ValueError("Completed-memory receipts changed or omitted")
            valid_sources = {(i["id"], i["generation"]) for i in current["instance_receipts"]}
            checked = []
            for lesson in lessons:
                if not isinstance(lesson, dict) or set(lesson) != {"summary", "action", "scope", "evidence", "source_instances"}:
                    raise ValueError("Lesson schema: summary, action, scope, evidence, source_instances only")
                for field in ("summary", "action", "scope"):
                    text_field(lesson.get(field), field)
                if not isinstance(lesson["evidence"], list) or not lesson["evidence"]:
                    raise ValueError("Lesson needs evidence")
                for locator in lesson["evidence"]:
                    text_field(locator, "Evidence locator")
                sources = lesson["source_instances"]
                if not isinstance(sources, list) or not sources:
                    raise ValueError("Lesson needs contributing instances")
                for source in sources:
                    if not isinstance(source, dict) or set(source) != {"id", "generation"}:
                        raise ValueError("Lesson source requires instance id and generation")
                    integer(source["id"], "Source instance ID")
                    integer(source["generation"], "Source completion generation")
                    if (source["id"], source["generation"]) not in valid_sources:
                        raise ValueError("Lesson source is not a current completed instance")
                checked.append(lesson | {"lesson_sha256": digest(lesson), "reviewed_by": proposal["reviewed_by"], "review_basis": proposal["review_basis"], "accepted_utc": now(), "status": "ADVISORY_REVIEWED_MEMORY"})
            master = self.master(name)
            document = json.loads(master["document"])
            seen = {lesson["lesson_sha256"] for lesson in document["lessons"]}
            document["lessons"].extend(lesson for lesson in checked if lesson["lesson_sha256"] not in seen)
            document["version"] += 1
            document["last_consolidation"] = {"instance_receipts": current["instance_receipts"], "reviewed_by": proposal["reviewed_by"], "review_basis": proposal["review_basis"], "utc": now()}
            self.db.execute("INSERT INTO editions VALUES(?,?,?)", (name, document["version"], encoded(document)))
            self.db.execute("UPDATE masters SET version=?,document=? WHERE name=?", (document["version"], encoded(document), name))
            for receipt in current["instance_receipts"]:
                self.db.execute("UPDATE instances SET merged_generation=?,archived=1 WHERE name=? AND id=?", (receipt["generation"], name, receipt["id"]))
        return self.materialize(name)


# Dispatch explicit Profile and invocation actions, preserving the caller and invocation identities across local operations.
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Consumer-owned store, outside this package")
    parser.add_argument("--excluded-root", action="append", default=[], help="Never probe/read/write this path")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    create = sub.add_parser("create")
    create.add_argument("--name", required=True)
    create.add_argument("--persona-file", required=True)
    revise = sub.add_parser("revise")
    revise.add_argument("--name", required=True)
    revise.add_argument("--proposal-file", required=True)
    for command in ("status", "materialize", "learning-input"):
        p = sub.add_parser(command)
        p.add_argument("--name", required=command != "status")
    invoke = sub.add_parser("invoke")
    invoke.add_argument("--name", required=True)
    invoke.add_argument("--caller", required=True)
    invoke.add_argument("--task", required=True)
    invoke.add_argument("--runtime-agent")
    for command in ("observations", "instance-status", "note", "state", "resume"):
        p = sub.add_parser(command)
        p.add_argument("--name", required=True)
        p.add_argument("--id", required=True, type=int)
        p.add_argument("--caller", required=True)
        if command == "note":
            p.add_argument("--body-file", required=True)
            p.add_argument("--evidence", action="append", required=True)
        if command == "state":
            p.add_argument("--state", choices=sorted(STATES - {"ACTIVE"}), required=True)
        if command == "resume":
            p.add_argument("--runtime-agent")
    consolidate = sub.add_parser("consolidate")
    consolidate.add_argument("--name", required=True)
    consolidate.add_argument("--proposal-file", required=True)
    args = parser.parse_args(argv)
    store = None
    try:
        store = Store(args.root, create=args.command == "init", excluded=args.excluded_root)
        if args.command == "init":
            result = store.status()
        elif args.command == "create":
            result = store.create(args.name, store.read_input(args.persona_file))
        elif args.command == "revise":
            result = store.revise(args.name, store.read_input(args.proposal_file, unique_keys=True))
        elif args.command == "invoke":
            result = store.invoke(args.name, args.caller, args.task, args.runtime_agent)
        elif args.command == "observations":
            result = store.observations(args.name, args.id, args.caller)
        elif args.command == "instance-status":
            result = store.public_instance(store.instance(args.name, args.id, args.caller))
        elif args.command == "note":
            result = store.note(args.name, args.id, args.caller, store.read_input(args.body_file, as_json=False), args.evidence)
        elif args.command == "state":
            result = store.set_state(args.name, args.id, args.caller, args.state)
        elif args.command == "resume":
            result = store.set_state(args.name, args.id, args.caller, "ACTIVE", args.runtime_agent)
        elif args.command == "consolidate":
            result = store.consolidate(args.name, store.read_input(args.proposal_file))
        elif args.command == "learning-input":
            result = store.learning_input(args.name)
        else:
            result = getattr(store, args.command)(args.name)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, RecursionError, sqlite3.Error) as error:
        print(json.dumps({"state": "REFUSED_OR_INCOMPLETE", "error": str(error), "recovery": "Inspect authoritative index; committed IDs are never reused. Run materialize after resolving a projection failure."}), file=sys.stderr)
        return 2
    finally:
        if store is not None:
            store.close()


if __name__ == "__main__":
    raise SystemExit(main())
