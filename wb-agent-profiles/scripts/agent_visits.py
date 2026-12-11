"""Private owner API for a Profile hosting visits by Affiliated individuals.

The caller supplies current authenticated authority, independently of request data.
One store belongs to one workspace and affiliation catalogue. See references/visits.org.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import uuid


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _text(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Nonblank text required")
    return value


def _new_id():
    return str(uuid.uuid4())


def _private_directory(root):
    root = Path(os.path.abspath(root))
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("Use a private directory without symbolic links")
    package = Path(__file__).resolve().parents[1]
    if root == package or package in root.parents:
        raise ValueError("Visit records belong outside the package")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = root.stat()
    if metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) & 0o077:
        raise PermissionError("The visit store requires an owner-private directory")
    return root


_HOST = (
    """CREATE TABLE invitations (
        host TEXT NOT NULL, thread TEXT NOT NULL, operation TEXT NOT NULL, intent TEXT NOT NULL,
        group_id TEXT PRIMARY KEY, UNIQUE(host, thread, operation))""",
    """CREATE TABLE visits (
        visit TEXT PRIMARY KEY, group_id TEXT NOT NULL REFERENCES invitations(group_id),
        host TEXT NOT NULL, thread TEXT NOT NULL, source TEXT NOT NULL, individual TEXT NOT NULL,
        background TEXT NOT NULL, purpose TEXT NOT NULL, state TEXT NOT NULL, worker TEXT,
        UNIQUE(group_id, individual))""",
    """CREATE INDEX visits_origin ON visits(host, thread)""",
    """CREATE UNIQUE INDEX one_visit_per_worker ON visits(json_extract(worker,'$.thread'))
        WHERE worker IS NOT NULL""",
    """CREATE TABLE runs (
        visit TEXT NOT NULL REFERENCES visits(visit), operation TEXT NOT NULL, request TEXT NOT NULL,
        state TEXT NOT NULL, result TEXT, PRIMARY KEY(visit, operation))""",
    """CREATE UNIQUE INDEX one_unsettled_turn ON runs(visit)
        WHERE state IN ('prepared','dispatching')""",
    """CREATE TABLE returns (
        visit TEXT PRIMARY KEY REFERENCES visits(visit), operation TEXT NOT NULL, episode TEXT NOT NULL,
        account TEXT NOT NULL, episode_digest TEXT NOT NULL, account_digest TEXT NOT NULL)""",
)
_RECEIVER = (
    """CREATE TABLE entries (
        visit TEXT PRIMARY KEY, group_id TEXT NOT NULL, source TEXT NOT NULL, individual TEXT NOT NULL,
        host TEXT NOT NULL, thread TEXT NOT NULL, content TEXT NOT NULL, digest TEXT NOT NULL,
        received_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))""",
    """CREATE INDEX entries_source ON entries(source, individual, host)""",
)
_DATABASES = {"host": (0x57425648, _HOST), "episode": (0x57425645, _RECEIVER),
              "account": (0x57425641, _RECEIVER)}
_UPGRADE = {
    "host": (
        "CREATE TABLE IF NOT EXISTS worker_allocations (visit TEXT PRIMARY KEY, operation TEXT NOT NULL)",
        """CREATE TABLE changes (visit TEXT NOT NULL, generation INTEGER NOT NULL,
           operation TEXT NOT NULL, intent TEXT NOT NULL, before_row TEXT NOT NULL,
           PRIMARY KEY(visit,generation), UNIQUE(visit,operation))""",
        """CREATE TABLE past_runs (visit TEXT NOT NULL, operation TEXT NOT NULL,
           generation INTEGER NOT NULL, run TEXT NOT NULL, PRIMARY KEY(visit,operation))""",
        "CREATE TABLE return_terms (visit TEXT PRIMARY KEY, thread TEXT NOT NULL, hosts TEXT NOT NULL)",
        """INSERT INTO return_terms SELECT r.visit,v.thread,json_array(v.host)
           FROM returns r JOIN visits v ON v.visit=r.visit""",
    ),
    "episode": ("CREATE TABLE audience (visit TEXT PRIMARY KEY, hosts TEXT NOT NULL)",),
    "account": (),
}


@contextmanager
def _database(root, role, *, writable=False):
    app_id, schema = _DATABASES[role]
    filename = _private_directory(root) / ("visits-" + role + ".sqlite3")
    for suffix in ("", "-journal", "-wal", "-shm"):
        candidate = Path(str(filename) + suffix)
        if candidate.is_symlink() or (candidate.exists() and
                (not candidate.is_file() or candidate.stat().st_nlink != 1)):
            raise ValueError("Unsafe visit store file")
    fd = os.open(filename, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    db = sqlite3.connect(filename, isolation_level=None, timeout=15)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA application_id").fetchone()[0] == 0:
            with _transaction(db):
                if db.execute("PRAGMA application_id").fetchone()[0] == 0:
                    if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                        raise ValueError("Unrecognized database")
                    for statement in schema:
                        db.execute(statement)
                    db.execute(f"PRAGMA application_id={app_id}")
                    db.execute("PRAGMA user_version=1")
        if db.execute("PRAGMA application_id").fetchone()[0] != app_id:
            raise ValueError("Unsupported visit database")
        if db.execute("PRAGMA user_version").fetchone()[0] == 1:
            with _transaction(db):
                if db.execute("PRAGMA user_version").fetchone()[0] == 1:
                    for statement in _UPGRADE[role]:
                        db.execute(statement)
                    db.execute("PRAGMA user_version=2")
        if db.execute("PRAGMA user_version").fetchone()[0] != 2:
            raise ValueError("Unsupported visit database")
        if writable:
            with _transaction(db):
                yield db
        else:
            yield db
    finally:
        db.close()


@contextmanager
def _transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _keys(row):
    return {"host": row["host"], "thread": row["thread"], "source": row["source"],
            "individual": row["individual"], "visit": row["visit"], "group": row["group_id"]}


def _scope(row):
    return {**_keys(row), "background": json.loads(row["background"])}


def _view(row):
    return {**_scope(row), "state": row["state"], "purpose": row["purpose"],
            "worker": json.loads(row["worker"]) if row["worker"] else None}


def _row(db, host, thread, visit):
    row = db.execute("SELECT * FROM visits WHERE host=? AND thread=? AND visit=?",
                     (_text(host), _text(thread), _text(visit))).fetchone()
    if row is None:
        raise KeyError("Visit unavailable")
    return row


def _turn(db, row, operation):
    run = db.execute("SELECT * FROM runs WHERE visit=? AND operation=?",
                     (row["visit"], _text(operation))).fetchone()
    if run is None:
        raise KeyError("Operation unavailable")
    return {"visit": row["visit"], "operation": operation, "state": run["state"],
            "request": json.loads(run["request"]), "result": json.loads(run["result"]) if run["result"] else None,
            "worker": json.loads(row["worker"]) if row["worker"] else None}


class VisitStore:
    """Pass an operator-owned guard factory; hold the current authority through each effect."""

    def __init__(self, root, authorize, *, episode_root=None, account_root=None):
        if not callable(authorize):
            raise TypeError("An authorization guard is required")
        self.root = _private_directory(root)
        self.authorize = authorize
        self.receiver_roots = {"episode": episode_root or self.root, "account": account_root or self.root}

    def _receiver(self, role, source, *, writable=False):
        root = self.receiver_roots[role]
        return _database(root(source) if callable(root) else root, role, writable=writable)

    def invite(self, host, thread, source, operation, members, purpose):
        host, thread, source, operation, purpose = map(_text, (host, thread, source, operation, purpose))
        if not isinstance(members, list) or not members:
            raise ValueError("Select visiting individuals")
        checked = []
        for member in members:
            if not isinstance(member, dict) or set(member) != {"individual", "background"}:
                raise ValueError("Expected an individual and a pinned background")
            if not isinstance(member["background"], dict) or not member["background"]:
                raise ValueError("Expected an admitted background")
            checked.append((_text(member["individual"]), _json(member["background"])))
        if len(set(individual for individual, _ in checked)) != len(checked):
            raise ValueError("Duplicate individual in the invitation")
        intent = _digest([source, checked, purpose])
        with _database(self.root, "host", writable=True) as db, ExitStack() as guards:
            previous = db.execute("SELECT * FROM invitations WHERE host=? AND thread=? AND operation=?",
                                  (host, thread, operation)).fetchone()
            if previous:
                if previous["intent"] != intent:
                    raise ValueError("Invitation operation belongs to different content")
                return self._visible_group(db, previous["group_id"], thread)
            group = _new_id()
            db.execute("INSERT INTO invitations VALUES (?,?,?,?,?)", (host, thread, operation, intent, group))
            visits = []
            for individual, background in checked:
                visit = _new_id()
                db.execute("INSERT INTO visits VALUES (?,?,?,?,?,?,?,?,'open',NULL)",
                           (visit, group, host, thread, source, individual, background, purpose))
                row = _row(db, host, thread, visit)
                guards.enter_context(self.authorize("invite", _scope(row)))
                visits.append(_view(row))
            # The context stack exits before the outer context manager. Commit under the grants.
            db.commit()
            return {"group": group, "visits": visits}

    def lookup_group(self, host, thread, operation):
        with _database(self.root, "host") as db:
            group = db.execute("SELECT group_id FROM invitations WHERE host=? AND thread=? AND operation=?",
                               (_text(host), _text(thread), _text(operation))).fetchone()
            if group is None:
                raise KeyError("Invitation unavailable")
            return self._visible_group(db, group[0], thread)

    def _visible_group(self, db, group, thread):
        rows = db.execute("SELECT * FROM visits WHERE group_id=? AND thread=? ORDER BY rowid", (group, thread)).fetchall()
        visits = []
        with ExitStack() as guards:
            for row in rows:
                try:
                    guards.enter_context(self.authorize("read", _scope(row)))
                    visits.append(_view(row))
                except PermissionError:
                    continue
            return {"group": group, "visits": visits}

    def get(self, host, thread, visit):
        with _database(self.root, "host") as db:
            row = _row(db, host, thread, visit)
            with self.authorize("read", _scope(row)):
                return _view(row)

    def reassign(self, host, new_thread, visit, operation, *, expected_origin, new_origin, checkpoint,
                 expected_generation=1, notebook_scope=None):
        """A new authenticated Thread claims a settled visit under an explicit host-owner grant."""
        for value in (host, new_thread, visit, operation, checkpoint):
            _text(value)
        if (type(expected_generation) is not int or expected_generation < 1
                or not isinstance(expected_origin, dict) or not isinstance(new_origin, dict)
                or (new_origin == expected_origin) != (notebook_scope is not None) or new_origin.get("host") != host
                or new_origin.get("thread") != new_thread or expected_origin.get("host") != host):
            raise ValueError("A new confirmed origin and expected generation are required")
        intent = _digest([expected_origin, new_origin, checkpoint, expected_generation])
        if notebook_scope is not None:
            if (not isinstance(notebook_scope, dict) or set(notebook_scope) != {"notebook", "edition", "documents"}
                    or not all(isinstance(notebook_scope[k], str) and notebook_scope[k] for k in ("notebook", "edition"))
                    or not isinstance(notebook_scope["documents"], list)):
                raise ValueError("A notebook identity and edition are required")
            intent = _digest([intent, notebook_scope])
        with _database(self.root, "host", writable=True) as db:
            row = db.execute("SELECT * FROM visits WHERE host=? AND visit=?", (host, visit)).fetchone()
            if not row:
                raise KeyError("Visit unavailable")
            scope = {**_scope(row), "operation": operation, "expected_origin": expected_origin,
                     "new_origin": new_origin, "checkpoint": checkpoint, "expected_generation": expected_generation}
            if notebook_scope is not None:
                if scope["background"].get("notebook_scope", {}).get("notebook") != notebook_scope["notebook"]:
                    raise ValueError("Notebook histories cannot change owners")
                scope["notebook_scope"] = notebook_scope
            with self.authorize("refresh-notebook" if notebook_scope is not None else "reassign", scope):
                bg = scope["background"]
                generation = bg.get("generation", 1)
                previous = db.execute("SELECT intent FROM changes WHERE visit=? AND operation=?",
                                      (visit, operation)).fetchone()
                if previous:
                    if previous[0] != intent or bg.get("origin") != new_origin or generation != expected_generation + 1:
                        raise ValueError("Reassignment operation changed or superseded")
                    return _view(row)
                if (row["state"] not in ("open", "return_pending") or generation != expected_generation
                        or bg.get("origin") != expected_origin or row["thread"] != expected_origin.get("thread")):
                    raise ValueError("Reassignment origin or generation changed")
                runs = db.execute("SELECT operation,state FROM runs WHERE visit=?", (visit,)).fetchall()
                if any(run["state"] not in ("completed", "failed") for run in runs):
                    raise ValueError("Settle the outstanding worker before reassignment")
                if row["worker"] is None and db.execute("SELECT 1 FROM worker_allocations WHERE visit=?", (visit,)).fetchone():
                    raise ValueError("Reconcile original worker allocation before reassignment")
                db.execute("INSERT INTO changes VALUES (?,?,?,?,?)",
                           (visit, generation, operation, intent, _json(_view(row))))
                db.executemany("INSERT INTO past_runs VALUES (?,?,?,?)", [
                    (visit, r["operation"], generation, _json(_turn(db, row, r["operation"]))) for r in runs])
                db.execute("DELETE FROM runs WHERE visit=?", (visit,))
                db.execute("DELETE FROM worker_allocations WHERE visit=?", (visit,))
                bg = {**bg, "origin": new_origin, "generation": generation + 1, "checkpoint": checkpoint}
                if notebook_scope is not None:
                    bg["notebook_scope"] = notebook_scope
                db.execute("UPDATE visits SET thread=?,background=?,worker=NULL WHERE visit=?",
                           (new_thread, _json(bg), visit))
                result = _view(_row(db, host, new_thread, visit))
                db.commit()
                return result

    def list_visits(self, host, thread):
        with _database(self.root, "host") as db:
            result = []
            rows = db.execute("SELECT * FROM visits WHERE host=? AND thread=? ORDER BY rowid",
                              (_text(host), _text(thread))).fetchall()
            for row in rows:
                try:
                    with self.authorize("read", _scope(row)):
                        result.append(_view(row))
                except PermissionError:
                    continue
            return result

    @contextmanager
    def _effect(self, action, host, thread, visit, *, writable=True, **details):
        with _database(self.root, "host", writable=writable) as db:
            row = _row(db, host, thread, visit)
            with self.authorize(action, {**_scope(row), **details}):
                yield db, row
                if writable:
                    db.commit()

    def begin(self, host, thread, visit, operation, request):
        _text(operation)
        payload = _json(request)
        with self._effect("begin", host, thread, visit, operation=operation) as (db, row):
            previous = db.execute("SELECT request FROM runs WHERE visit=? AND operation=?", (visit, operation)).fetchone()
            if previous:
                if previous[0] != payload:
                    raise ValueError("Operation belongs to a different request")
                with self.authorize("lookup", {**_scope(row), "operation": operation}):
                    return {**_turn(db, row, operation), "claimed": False}
            if row["state"] != "open":
                raise ValueError("Visit is fenced for return")
            if db.execute("SELECT 1 FROM past_runs WHERE visit=? AND operation=?", (visit, operation)).fetchone():
                raise ValueError("Operation belongs to a prior generation")
            if db.execute("SELECT 1 FROM runs WHERE visit=? AND state IN ('prepared','dispatching')", (visit,)).fetchone():
                raise ValueError("Reconcile the outstanding turn")
            db.execute("INSERT INTO runs VALUES (?,?,?,'prepared',NULL)", (visit, operation, payload))
            return {**_turn(db, row, operation), "claimed": True}

    def has_operation(self, host, thread, visit, operation):
        with self._effect("read", host, thread, visit, writable=False) as (db, row):
            return bool(db.execute("""SELECT 1 FROM runs WHERE visit=? AND operation=?
                UNION ALL SELECT 1 FROM past_runs WHERE visit=? AND operation=? LIMIT 1""",
                (visit, operation, visit, operation)).fetchone())

    def bind_worker(self, host, thread, visit, operation, worker):
        with self._effect("bind-worker", host, thread, visit, operation=operation) as (db, row):
            return self._record_worker(db, row, operation, worker)

    def _record_worker(self, db, row, operation, worker):
        if not isinstance(worker, dict) or not isinstance(worker.get("thread"), str) or not worker["thread"].strip():
            raise ValueError("A verified worker Thread identity is required")
        if row["state"] != "open" or _turn(db, row, operation)["state"] != "prepared":
            raise ValueError("Cannot bind this worker")
        if row["worker"] is not None and row["worker"] != _json(worker):
            raise ValueError("A distinct worker already owns this history")
        if db.execute("SELECT 1 FROM changes WHERE json_extract(before_row,'$.worker.thread')=?", (worker["thread"],)).fetchone():
            raise ValueError("Worker history belongs to a retired generation")
        try:
            db.execute("UPDATE visits SET worker=? WHERE visit=?", (_json(worker), row["visit"]))
        except sqlite3.IntegrityError as exc:
            raise ValueError("Worker history already belongs to another visit") from exc
        return _view(_row(db, row["host"], row["thread"], row["visit"]))

    def bind_worker_factory(self, host, thread, visit, operation, create):
        """Claim a first allocation before its native effect. Never retry a lost allocation blindly."""
        key = (host, thread, visit)
        with self._effect("bind-worker", *key, operation=operation) as (db, row):
            if row["state"] != "open" or _turn(db, row, operation)["state"] != "prepared":
                raise ValueError("Cannot bind this worker")
            first = row["worker"] is None
            if first:
                if db.execute("SELECT 1 FROM worker_allocations WHERE visit=?", (visit,)).fetchone():
                    raise ValueError("Reconcile original worker allocation before retry")
                db.execute("INSERT INTO worker_allocations VALUES (?,?)", (visit, operation))
        with self._effect("bind-worker", *key, operation=operation) as (db, row):
            if row["state"] != "open" or _turn(db, row, operation)["state"] != "prepared":
                raise ValueError("Cannot bind this worker")
            previous = json.loads(row["worker"]) if row["worker"] else None
            return self._record_worker(db, row, operation, create(previous))

    @contextmanager
    def tool_effect(self, host, thread, visit, operation):
        """Fence a tool read or write against revocation, completion and explicit return."""
        with self._effect("tool", host, thread, visit, operation=operation) as (db, row):
            if row["state"] != "open" or _turn(db, row, operation)["state"] != "dispatching":
                raise ValueError("Tool action belongs to an inactive run")
            yield

    def dispatch(self, host, thread, visit, operation, callback):
        """Submit once under the guard. On an uncertain native effect retain its original ID."""
        with self._effect("dispatch", host, thread, visit, operation=operation) as (db, row):
            run = _turn(db, row, operation)
            if row["state"] != "open" or row["worker"] is None or run["state"] != "prepared":
                raise ValueError("Dispatch unavailable; reconcile original operation")
            db.execute("UPDATE runs SET state='dispatching' WHERE visit=? AND operation=?", (visit, operation))
        with self._effect("dispatch", host, thread, visit, operation=operation) as (db, row):
            if row["state"] != "open" or _turn(db, row, operation)["state"] != "dispatching":
                raise ValueError("Dispatch fenced; reconcile original operation")
            return callback()

    def finish(self, host, thread, visit, operation, result, *, failed=False):
        if not isinstance(result, dict):
            raise ValueError("A checked outcome object is required")
        payload = _json(result)
        terminal = "failed" if failed else "completed"
        with self._effect("finish", host, thread, visit, operation=operation) as (db, row):
            run = _turn(db, row, operation)
            if run["state"] in ("completed", "failed"):
                if run["state"] != terminal or _json(run["result"]) != payload:
                    raise ValueError("Conflicting settlement")
            elif run["state"] == "prepared" and not failed:
                raise ValueError("Require dispatch before scientific completion")
            else:
                db.execute("UPDATE runs SET state=?, result=? WHERE visit=? AND operation=?",
                           (terminal, payload, visit, operation))
            # A settlement-only caller may close a run after ordinary result access was withdrawn.
            db.commit()
            try:
                with self.authorize("lookup", {**_scope(row), "operation": operation}):
                    return _turn(db, row, operation)
            except PermissionError:
                return {"visit": visit, "operation": operation, "state": terminal}

    def lookup(self, host, thread, visit, operation, *, settlement=False):
        if settlement:
            with self._effect("finish", host, thread, visit, writable=False, operation=operation) as (db, row):
                run = _turn(db, row, operation)
                prompt = run["request"].get("input") if isinstance(run["request"], dict) else None
                return {"visit": visit, "operation": operation, "state": run["state"], "worker": run["worker"],
                        "input_sha256": hashlib.sha256(prompt.encode()).hexdigest() if isinstance(prompt, str) else None}
        with _database(self.root, "host") as db:
            archived = db.execute("""SELECT p.run,c.before_row FROM past_runs p JOIN changes c
                ON p.visit=c.visit AND p.generation=c.generation WHERE p.visit=? AND p.operation=?""",
                               (_text(visit), _text(operation))).fetchone()
            if archived:
                old = json.loads(archived["before_row"])
                if old["host"] != host or old["thread"] != thread:
                    raise KeyError("Operation unavailable")
                with self.authorize("lookup", {**old, "operation": operation}):
                    return json.loads(archived["run"])
            row = _row(db, host, thread, visit)
            with self.authorize("lookup", {**_scope(row), "operation": operation}):
                return _turn(db, row, operation)

    def return_status(self, host, thread, visit):
        with self._effect("return", host, thread, visit, writable=False) as (_, row):
            return {"visit": visit, "state": row["state"]}

    def latest_operation(self, host, thread, visit):
        with self._effect("lookup", host, thread, visit, writable=False) as (db, _):
            recent = db.execute("SELECT operation FROM runs WHERE visit=? ORDER BY rowid DESC LIMIT 1",
                                (visit,)).fetchone()
            return recent[0] if recent else None

    def _deposit(self, role, row, content, expected, keys, hosts):
        """Read a receipt without redisclosing an already accepted payload."""
        with self._receiver(role, row["source"], writable=True) as db:
            prior = db.execute("SELECT digest FROM entries WHERE visit=?", (row["visit"],)).fetchone()
            if prior:
                if prior[0] != expected:
                    raise ValueError("Receiving owner reports a conflicting receipt")
                return
            with self.authorize(role + "-write", {**_scope(row), "content": content, "experience_hosts": hosts}):
                db.execute("""INSERT INTO entries
                    (visit,group_id,source,individual,host,thread,content,digest) VALUES (?,?,?,?,?,?,?,?)""",
                           (keys["visit"], keys["group"], keys["source"], keys["individual"],
                            keys["host"], keys["thread"], content, expected))
                if role == "episode":
                    db.execute("INSERT INTO audience VALUES (?,?)", (keys["visit"], _json(hosts)))
                db.commit()

    def return_visit(self, host, thread, visit, operation, episode, account, *, experience_hosts=None):
        """Fence the host, verify settlement and write the two independently admitted receipts.

        episode and account are separate already-cleared narratives, not the host result.
        Repeat with identical content to reconcile a lost or partial receipt.
        """
        operation, episode, account = map(_text, (operation, episode, account))
        if experience_hosts is not None and not isinstance(experience_hosts, list):
            raise ValueError("An explicit list of permitted experience readers is required")
        hosts = sorted({_text(h) for h in experience_hosts}) if experience_hosts is not None else [host]
        with self._effect("return", host, thread, visit, operation=operation) as (db, row):
            terms = db.execute("SELECT thread,hosts FROM return_terms WHERE visit=?", (visit,)).fetchone()
            if terms and json.loads(terms["hosts"]) != hosts:
                raise ValueError("Return already pinned to different audiences")
            keys = {**_keys(row), "thread": terms["thread"] if terms else thread}
            expected = {role: _digest([role, keys, content] + ([hosts] if role=="episode" and hosts != [host] else []))
                        for role, content in (("episode", episode), ("account", account))}
            prior = db.execute("SELECT * FROM returns WHERE visit=?", (visit,)).fetchone()
            if prior is None:
                db.execute("INSERT INTO return_terms VALUES (?,?,?)", (visit, thread, _json(hosts)))
                db.execute("INSERT INTO returns VALUES (?,?,?,?,?,?)",
                           (visit, operation, episode, account, expected["episode"], expected["account"]))
                db.execute("UPDATE visits SET state='return_pending' WHERE visit=?", (visit,))
            elif prior["episode_digest"] != expected["episode"] or prior["account_digest"] != expected["account"]:
                raise ValueError("Return already pinned to different content")
            # A prepared turn has never been sent. A dispatching turn requires independently
            # observed native settlement; preserve the durable return intent until then.
            db.execute("UPDATE runs SET state='failed', result=? WHERE visit=? AND state='prepared'",
                       (_json({"reason": "returned_before_dispatch"}), visit))
            pending_turn = db.execute("SELECT operation FROM runs WHERE visit=? AND state='dispatching'", (visit,)).fetchone()
            if pending_turn:
                return {**_keys(row), "state": "return_pending", "pending": "turn", "operation": pending_turn[0]}
        for role, content in (("episode", episode), ("account", account)):
            try:
                with self._effect("return", host, thread, visit, operation=operation) as (_, current):
                    self._deposit(role, current, content, expected[role], keys, hosts)
            except (PermissionError, OSError, sqlite3.OperationalError):
                return {**_keys(row), "state": "return_pending", "pending": role}
        with self._effect("return", host, thread, visit, operation=operation) as (db, row):
            db.execute("UPDATE visits SET state='returned' WHERE visit=?", (visit,))
            return {**_keys(row), "state": "returned", "receipts": expected}

    def _entries(self, role, source, individual, host):
        sql = "SELECT * FROM entries WHERE source=?"
        params = [_text(source)]
        if individual is not None:
            sql += " AND individual=?"
            params.append(_text(individual))
        if host is not None and role != "episode":
            sql += " AND host=?"
            params.append(_text(host))
        rows = []
        action = "recall" if role == "episode" else "accounts"
        with self._receiver(role, source) as db:
            # Release the SQLite read cursor before consulting an external grant owner.
            # A concurrent receiver commit may hold that owner's guard.
            for row in db.execute(sql + " ORDER BY rowid", params).fetchall():
                scope = {**_keys(row), "reader_host": host}
                try:
                    with ExitStack() as guards:
                        if host is not None and role == "episode":
                            audience = db.execute("SELECT hosts FROM audience WHERE visit=?", (row["visit"],)).fetchone()
                            allowed = json.loads(audience[0]) if audience else [row["host"]]
                            if host not in allowed:
                                continue
                            if row["host"] != host:
                                guards.enter_context(self.authorize("cross-host-reuse", scope))
                        guards.enter_context(self.authorize(action, scope))
                        rows.append({**_keys(row), role: row["content"], "digest": row["digest"],
                                     "received_at": row["received_at"]})
                except PermissionError:
                    continue
        return rows

    def recall(self, source, individual, *, host=None):
        """Individually reauthorize each returned experience for its current reader."""
        return self._entries("episode", _text(source), _text(individual), host)

    def accounts(self, source):
        """Read a source-local investigation account with its returned participant entries."""
        groups = {}
        for record in self._entries("account", _text(source), None, None):
            group = groups.setdefault(record["group"], {
                "group": record["group"], "host": record["host"], "source": source, "participants": [],
            })
            group["participants"].append(record)
        return list(groups.values())
