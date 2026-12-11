"""Reviewed contributions from a visit to a source-owned research-method record."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import stat


def _wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@contextmanager
def _store(directory, write=False):
    root = Path(directory)
    if not root.is_absolute() or any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("Select an absolute private source directory")
    info = root.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise PermissionError("Use source-owner storage")
    path = root / "visit-methods.sqlite3"
    for suffix in ("", "-journal", "-wal", "-shm"):
        file = Path(str(path) + suffix)
        if file.is_symlink() or (file.exists() and (not file.is_file() or file.stat().st_nlink != 1)):
            raise ValueError("Unsafe source journal path")
    if not write and not path.exists():
        yield None
        return
    if write:
        os.close(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600))
    db = sqlite3.connect(path.as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True, isolation_level=None,timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        identity = db.execute("PRAGMA application_id").fetchone()[0]
        if identity == 0 and write and not db.execute("SELECT name FROM sqlite_master").fetchall():
            db.execute("PRAGMA application_id=1463962955")
            db.execute("CREATE TABLE proposals(id TEXT PRIMARY KEY, source TEXT, target TEXT, individual TEXT, host TEXT, intent TEXT, state TEXT)")
            db.execute("CREATE TABLE decisions(op TEXT PRIMARY KEY, proposal TEXT, intent TEXT, receipt TEXT)")
            db.execute("CREATE TABLE methods(source TEXT, target TEXT, individual TEXT, revision INTEGER, proposal TEXT UNIQUE, content TEXT, PRIMARY KEY(source,target,individual,revision))")
        elif identity != 1463962955:
            raise ValueError("Unsupported source journal")
        yield db
        db.execute("COMMIT")
    finally:
        db.close()


def propose(directory, proposal, request):
    intent = _wire(request)
    with _store(directory, True) as db:
        row = db.execute("SELECT intent,state FROM proposals WHERE id=?", (proposal,)).fetchone()
        if row:
            if row["intent"] != intent:
                raise ValueError("Proposal ID has different content")
            return dict(proposal=proposal,state=row["state"])
        db.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?,'proposed')",
                   (proposal,request["source"],request["target"],request["individual"],request["host"],intent))
        return dict(proposal=proposal,state="proposed")


def proposals(directory, source, target, individual):
    with _store(directory) as db:
        if db is None:
            return []
        rows = db.execute("SELECT id,state,intent FROM proposals WHERE source=? AND target=? AND individual=? ORDER BY rowid",
                          (source,target,individual))
        return [dict(proposal=r["id"],state=r["state"],submission=json.loads(r["intent"])) for r in rows]


def methods(directory, source, target, individual):
    with _store(directory) as db:
        if db is None:
            return []
        row = db.execute("SELECT target,revision,content,proposal FROM methods WHERE source=? AND target=? AND individual=? ORDER BY revision DESC LIMIT 1",
                         (source,target,individual)).fetchone()
        return [dict(row)] if row else []


def review(directory, operation, proposal, source, target, individual, reviewer, decision, base):
    if decision not in ("accept","decline","defer") or type(base) is not int or base < 0:
        raise ValueError("Invalid source decision or revision")
    intent = _wire([proposal,source,target,individual,reviewer,decision,base])
    with _store(directory, True) as db:
        previous = db.execute("SELECT intent,receipt FROM decisions WHERE op=?",(operation,)).fetchone()
        if previous:
            if previous["intent"] != intent:
                raise ValueError("Review operation has different content")
            return json.loads(previous["receipt"])
        row = db.execute("SELECT state,intent FROM proposals WHERE id=? AND source=? AND target=? AND individual=?",
                         (proposal,source,target,individual)).fetchone()
        if row is None:
            raise KeyError("Unknown source proposal")
        if row["state"] not in ("proposed","deferred"):
            raise ValueError("The source already decided this proposal")
        current = db.execute("SELECT COALESCE(max(revision),0) FROM methods WHERE source=? AND target=? AND individual=?",
                             (source,target,individual)).fetchone()[0]
        if base != current:
            raise ValueError("Source base changed; compare and review again")
        state = {"accept":"accepted","decline":"declined","defer":"deferred"}[decision]
        if decision=="accept":
            current += 1
            db.execute("INSERT INTO methods VALUES (?,?,?,?,?,?)",
                       (source,target,individual,current,proposal,json.loads(row["intent"])["content"]))
        db.execute("UPDATE proposals SET state=? WHERE id=?",(state,proposal))
        receipt = dict(proposal=proposal,target=target,revision=current,state=state)
        db.execute("INSERT INTO decisions VALUES (?,?,?,?)",(operation,proposal,intent,_wire(receipt)))
        return receipt
