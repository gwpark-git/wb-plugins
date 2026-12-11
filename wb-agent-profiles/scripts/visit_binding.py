"""Use an installed Session Protocols owner to authenticate a local research Thread.

Only a trusted endpoint may supply origin. The native CLI uses its own Thread
and Session environment, following the Session owner's same-user trust model.
This adapter neither selects a Profile nor grants Main writer authority.
"""
from contextlib import contextmanager
import hashlib
import json
import os


def _require(condition, message):
    if not condition:
        raise PermissionError(message)


def _identity(host, thread, session, activation, role, owner):
    value = dict(host=host, thread=thread, session=session, activation=activation, role=role)
    encoded = json.dumps([value, owner], sort_keys=True, separators=(",", ":")).encode()
    return dict(value, binding_sha256=hashlib.sha256(encoded).hexdigest())


@contextmanager
def binding(workspace, *, principal, session_owner, origin=None):
    """Hold the Session writer fence through a short visit effect."""
    api = session_owner
    root, cfg = api.configuration(workspace)
    if origin is None:
        thread = os.environ.get("CODEX_THREAD_ID", "")
        session = os.environ.get("CODEX_SESSION_ID", "")
    else:
        _require(isinstance(origin, dict) and set(origin) == {"profile", "thread", "session", "activation", "endpoint"},
                 "A verified broker origin is required")
        thread, session = origin["thread"], origin["session"]
        _require(type(origin["activation"]) is int and origin["activation"] > 0, "Invalid broker activation")
        _require(all(isinstance(origin[k], str) and origin[k].strip() for k in ("profile", "endpoint")),
                 "A named broker Profile and endpoint are required")
    _require(isinstance(thread, str) and api.THREAD.fullmatch(thread)
             and isinstance(session, str) and api.THREAD.fullmatch(session), "Native Thread identity required")
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        managed = api.component("managed_sessions")
        name = origin["profile"] if origin else None
        registered = api.bound(root, cfg, thread)
        if not name:
            name = (registered or {}).get("profile")
            if not name:
                names = [name for name, row in managed.table(data).items() if thread in row["threads"]]
                _require(len(names) == 1, "Thread has no confirmed Profile")
                name = names[0]
        _require(name in api.profiles(root, cfg), "Unknown Session Profile")
        p = managed.table(data).get(name)
        if p:
            b = p["threads"].get(thread, {})
            workspace_id, spec, grant = managed.policy(api, root, cfg, name, principal)
            _require(p["workspace_id"] == workspace_id and p["profile_id"] == spec["profile_id"],
                     "Managed Profile identity changed")
            managed.verify_open(api, root, cfg, data, name, p)
            req = origin or dict(thread=thread, session=session, endpoint=b.get("endpoint"), activation=p["activation"])
            b = managed.binding(p, principal, req)
            if origin is not None:
                _require(b["role"] == "Sub", "A Notebook caller requires its registered Sub")
            managed.eligible_history(grant, b)
            managed.allowed(grant, "submit", b["endpoint"])
            managed.qualification(api, root, cfg, spec, b["endpoint"])
            yield _identity(name, thread, session, p["activation"], b["role"],
                            [p["profile_id"], b["endpoint"], b["history_revision"], principal])
            return
        _require(not api.profiles(root, cfg)[name].get("kind"), "Derived Profile requires its qualified worker")
        authority = api.component("main_authority")
        row = authority.current(api, root, cfg, data, name)
        if origin is not None:
            _require(row is not None and row["route"] == "command" and origin["endpoint"] == "command-notebook",
                     "No registered Notebook origin for this endpoint")
            enrollment = authority.command_enrollment(api, root, cfg, name)
            _require(enrollment["principal"] == principal and origin["activation"] == row["activation"],
                     "Notebook principal or activation changed")
            authority.require_open(api, root, cfg, name, row)
            ledger = api.command_notebook_state(root, cfg, name, enrollment)
            b = ledger[1]["studies"].get(thread, {}) if ledger else {}
            _require(b.get("state") == "ACTIVE" and b.get("role") == "Sub" and b["session"] == session
                     and b["thread"] == thread and b["activation"] == row["activation"],
                     "Notebook Sub is stale or unregistered")
            yield _identity(name, thread, session, b["activation"], "Sub", [enrollment["profile_id"], b["start"], principal])
            return
        _require(thread == session and registered and registered.get("confirmation")
                 and registered["profile"] == name, "Unbound native Thread")
        _require(thread not in data.get("pending_profile_transitions", {}), "Profile transition in progress")
        if row:
            _require(row["thread"] == thread, "Former Main or unregistered Sub")
            if row["route"] == "command":
                enrollment = authority.command_enrollment(api, root, cfg, name)
                _require(enrollment["principal"] == principal, "Command principal changed")
            authority.require_open(api, root, cfg, name, row)
        else:
            _require(name in cfg.get("single_main_legacy_profiles", []) or not authority.enabled(cfg),
                     "A current Thread designation is required")
        if not row or row["route"] == "ordinary":
            recovery = api.profile_recovery(root, cfg, name)
            if recovery.get("record_state") == "PARKED":
                # A confirmed successor has a new activation and can read the prior Main's handoff.
                receipt = api.local(root, recovery["receipt_path"], cfg, exists=True)
                previous = json.loads(receipt.read_bytes())
                _require(row and type(previous.get("main_activation")) is int
                         and row["activation"] > previous["main_activation"],
                         "Recover this parked Profile before visiting")
        yield _identity(name, thread, session, row["activation"] if row else 1,
                        "Main" if row else "Thread", [api.binding_digest(registered), principal])
