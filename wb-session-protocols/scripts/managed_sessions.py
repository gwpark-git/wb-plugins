"""Opt-in Session Profile coordinator. Only a trusted local operator invokes these APIs.

The existing workspace flock orders every legacy and managed owner change. Pending
external effects are recorded before dispatch and never redispatched on uncertainty.
"""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

EDITION = "managed_sessions_v1"
ID = re.compile(r"[A-Za-z0-9._:/-]{1,160}")
DIGEST = re.compile(r"[0-9a-f]{64}")
TERMINAL = {"SETTLED", "REGISTERED", "CANCELLED", "RETIRED", "PARKED", "SAVED", "OPEN"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def token(value):
    require(isinstance(value, str) and ID.fullmatch(value), "Invalid managed identity")
    return value


def words(value):
    require(
        isinstance(value, str) and value.strip() and len(value) <= 8192, "Explicit operation details required"
    )
    return value


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode())


def location(api, root, cfg, value):
    path = api.local(root, value, cfg)
    require(
        path == root / value and str(path.relative_to(root)) == value, "A canonical managed path is required"
    )
    return path


def regular(path, limit=8 << 20):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
            "Invalid managed record file",
        )
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "Managed record exceeds size limit")
    return raw


def pinned(api, root, cfg, ref, *, under=None):
    require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "Supply a pinned evidence file")
    path = location(api, root, cfg, ref["path"])
    require(under is None or under in path.parents, "Evidence is outside its assigned owner")
    raw = regular(path)
    require(sha(raw) == ref["sha256"], "Evidence edition differs")
    return raw


def table(data):
    require(
        all(k == EDITION for k in data if k.startswith("managed_sessions")),
        "Unsupported managed lifecycle edition",
    )
    profiles = data.get(EDITION, {})
    require(isinstance(profiles, dict), "Invalid managed lifecycle owner")
    return profiles


def protected(data, profile=None, thread=None):
    rows = table(data)
    if profile is not None and profile in rows:
        return True
    if thread is not None:
        if data.get("bindings", {}).get(thread, {}).get("profile") in rows:
            return True
        if data.get("runtime_sessions", {}).get(thread, {}).get("profile") in rows:
            return True
        return any(thread in p["threads"] for p in rows.values())
    return False


def policy(api, root, cfg, name, principal):
    actual, current = api.configuration(root)
    require(
        actual == root and current == cfg,
        "Managed operator configuration changed; reload its current routing",
    )
    private = root.stat()
    require(
        private.st_uid == os.geteuid() and stat.S_IMODE(private.st_mode) & 0o077 == 0,
        "Managed records require a private operator workspace with confined worker identities",
    )
    data = json.loads(regular(location(api, root, cfg, cfg.get("managed_policy", ""))))
    require(
        data.get("schema") == "wb.managed-policy.v1" and data["workspace_root"] == str(root),
        "Managed workspace identity differs",
    )
    spec = data["profiles"].get(name, {})
    grant = spec.get("grants", {}).get(token(principal))
    require(isinstance(grant, dict), "Managed Profile access unavailable")
    return token(data["workspace_id"]), spec, grant


def qualification(api, root, cfg, spec, endpoint):
    q = json.loads(pinned(api, root, cfg, spec["qualification"]))
    require(
        q.get("schema") == "wb.managed-route-qualification.v1"
        and q.get("workspace_root") == str(root)
        and q.get("profile_id") == spec["profile_id"]
        and endpoint in q.get("endpoints", [])
        and q.get("mode") == "private-broker"
        and q.get("all_writers_accounted") is True
        and q.get("legacy_direct_writers") == []
        and q.get("unsettled_prior_work") == [],
        "Current managed writer/dispatch route is unqualified",
    )
    uids = q.get("worker_uids")
    require(
        isinstance(uids, list)
        and uids
        and all(type(uid) is int and uid > 0 and uid != os.geteuid() for uid in uids),
        "Worker credentials must be separate from the operator",
    )
    require(q.get("checks"), "Missing actual route qualification evidence")
    for ref in q["checks"]:
        pinned(api, root, cfg, ref)
    return q


def route_uid(api, root, cfg, name, principal, endpoint, uid):
    workspace, spec, grant = policy(api, root, cfg, name, principal)
    p = table(api.bindings(root, cfg)).get(name)
    require(
        p
        and p["workspace_id"] == workspace
        and p["profile_id"] == spec["profile_id"]
        and endpoint in grant.get("endpoints", []),
        "Unauthorized managed native endpoint",
    )
    q = qualification(api, root, cfg, spec, endpoint)
    require(
        type(uid) is int and uid in q["worker_uids"], "Native peer does not have a qualified worker identity"
    )
    return True


def stores(api, root, cfg):
    owner = location(api, root, cfg, cfg["bindings"])
    return (
        owner,
        owner.with_suffix(owner.suffix + ".managed-head"),
        owner.with_suffix(owner.suffix + ".managed-pending"),
    )


def verify_store(data, marker, pending):
    require(not pending.exists(), "Managed transaction interrupted; run managed-reconcile-store")
    rows = table(data)
    if rows or marker.exists():
        require(
            rows and marker.is_file() and regular(marker).decode() == digest(rows),
            "Managed high-water record differs; restore the latest checked edition",
        )


def recover_store(api, root, cfg):
    """Complete only the recorded owner transaction at its known predecessor or effect."""
    owner, marker, pending = stores(api, root, cfg)
    if not pending.exists():
        data = api.bindings(root, cfg)
        return {"state": "CURRENT", "managed_profiles": len(table(data))}
    plan = json.loads(regular(pending, 128 << 20))
    require(plan["schema"] == "wb.managed-commit.v1", "Unknown managed commit journal")
    raw = regular(owner, 128 << 20)
    after = json.dumps(plan["data"], ensure_ascii=False, indent=2) + "\n"
    require(
        sha(raw) in (plan["before"], sha(after.encode())), "Divergent bindings; preserve for reconciliation"
    )
    new = digest(table(plan["data"]))
    previous = regular(marker).decode() if marker.exists() else None
    require(previous in (plan["old_marker"], new), "Divergent managed high-water record")
    if previous != new:
        api.atomic(marker, new)
    if raw != after.encode():
        api.atomic(owner, after)
    require(
        regular(owner, 128 << 20) == after.encode() and regular(marker).decode() == new,
        "Managed commit readback failed",
    )
    pending.unlink()
    api.sync_directory(pending.parent)
    return {"state": "RECOVERED", "managed_profiles": len(table(plan["data"]))}


def persist(api, root, cfg, data):
    owner, marker, pending = stores(api, root, cfg)
    require(not pending.exists(), "Recover the prior managed commit first")
    api.write_json(
        pending,
        {
            "schema": "wb.managed-commit.v1",
            "before": sha(regular(owner, 128 << 20)),
            "old_marker": regular(marker).decode() if marker.exists() else None,
            "data": data,
        },
    )
    recover_store(api, root, cfg)


def main_binding(api, root, cfg, data, name, p):
    main = p["threads"][p["main"]]
    registered = api.profiles(root, cfg).get(name, {})
    try:
        workspace, spec, grant = policy(api, root, cfg, name, main["principal"])
        allowed(grant, "connect", main["endpoint"])
        eligible_history(grant, main)
        if (
            workspace != p["workspace_id"]
            or spec["profile_id"] != p["profile_id"]
            or main["principal"] not in spec["operators"]
        ):
            return False
    except (OSError, KeyError, TypeError, ValueError):
        return False
    binding = data["bindings"].get(main["thread"])
    return (
        registered.get("entry") == p["owner"]
        and main["role"] == "Main"
        and main["activation"] == p["activation"]
        and main["state"] == "ACTIVE"
        and binding
        and binding.get("profile") == name
        and binding.get("confirmation")
        and api.binding_digest(binding) == main["binding_sha256"]
    )


def verify_open(api, root, cfg, data, name, p):
    require(
        p["phase"] == "OPEN" and main_binding(api, root, cfg, data, name, p),
        "Managed Profile admission closed or Main binding invalid",
    )


def scope_revision(grant):
    return token(grant.get("history_revision", "initial"))


def eligible_history(grant, b):
    require(
        b["history_revision"] == scope_revision(grant),
        "Thread history belongs to an earlier disclosure scope",
    )


def allowed(grant, action, endpoint=None):
    require(
        action in grant.get("actions", []) and (endpoint is None or endpoint in grant.get("endpoints", [])),
        "Managed operation unavailable for this principal or destination",
    )


def source(p, request):
    require(
        type(request.get("activation")) is int and request["activation"] == p["activation"],
        "Stale Main activation",
    )


def binding(p, principal, req):
    source(p, req)
    b = p["threads"].get(req.get("thread"), {})
    require(
        b.get("state") == "ACTIVE"
        and b["activation"] == p["activation"]
        and b["principal"] == principal
        and b["endpoint"] == req.get("endpoint")
        and b["session"] == req.get("session"),
        "Managed Thread identity/scope unavailable",
    )
    return b


def visible(op):
    return {
        k: v
        for k, v in op.items()
        if k
        in (
            "operation",
            "kind",
            "state",
            "result",
            "work_dir",
            "thread",
            "session",
            "activation",
            "endpoint",
            "evidence",
            "task",
            "shutdown",
            "receipt",
            "handoff_path",
            "outstanding_operations",
            "requested_partner",
            "settings_sha256",
            "origin",
            "main_context",
        )
    }


def destination(main):
    return {k: main[k] for k in ("activation", "thread", "session", "endpoint", "principal", "history_revision")}


def return_authority(p, child, spec):
    main = p["threads"][p["main"]]
    require(child["parent"] == destination(main), "Return belongs to a different Main activation")
    require(spec.get("parent_intake") == "managed-main-v1", "Restore the qualified Main intake route")
    receiver = spec["grants"][main["principal"]]
    require(main["principal"] in spec["operators"], "The receiving Main operator changed")
    allowed(receiver, "submit", main["endpoint"])
    eligible_history(receiver, main)
    grant = spec["grants"][child["principal"]]
    allowed(grant, "lookup", child["endpoint"])
    allowed(grant, "submit", child["endpoint"])
    eligible_history(grant, child)
    check_main_dialogue(p, child, spec, grant)
    require(child["principal"] == main["principal"] or grant.get("return_to_main") == main["principal"],
            "No current return grant to this Main")
    return main


def parking_intake(api, root, cfg, data, name, p, spec, principal, req):
    require(p["phase"] == "DRAINING" and p["shutdown"] == req["parking_intake"]
            and main_binding(api, root, cfg, data, name, p) and principal in spec["operators"]
            and req["thread"] == p["main"], "No authorized Main Parking intake")
    retirement = p["operations"].get(req.get("parking_retirement"), {})
    require(retirement.get("state") == "AWAITING_PARENT" and retirement["activation"] == p["activation"],
            "No such frozen Sub return for this Parking")
    return_authority(p, p["threads"][retirement["thread"]], spec)
    binding(p, principal, req)


def check_main_dialogue(p, child, spec, grant):
    if not child.get("main_context"):
        return
    main = p["threads"][child["main_context"]["parent"]]
    require(child["parent"] == destination(main) and child["principal"] == main["principal"]
            and child["endpoint"] == main["endpoint"] and main["principal"] in spec["operators"]
            and (child.get("requested_partner") or "ordinary") in grant.get("main_dialogue_recipients", []),
            "The original Main dialogue release is unavailable")
    eligible_history(grant, main)


def freeze_return(api, root, cfg, p, child, op, spec):
    """The closing actor releases the summary. Only ordinary same-scope results can add text."""
    main = return_authority(p, child, spec)
    results = [r for r in p["operations"].values()
               if r["kind"] == "submit" and r.get("thread") == child["thread"]]
    sequence = p.get("return_sequence", 0) + 1
    ordinary = (child["principal"] == main["principal"] and child["endpoint"] == main["endpoint"]
                and not child["requested_partner"] and child["origin"] == "operator")
    last_outcome = []
    excerpts = []
    budget = 8192
    for result in reversed(results):
        row = {k: result[k] for k in ("operation", "state")}
        if result.get("result"):
            row["turn"] = result["result"]["turn"]
        if result["state"] == "SETTLED" and (ordinary or not last_outcome):
            report = json.loads(pinned(api, root, cfg, result["evidence"]))
            payload = json.loads(pinned(api, root, cfg, report["readbacks"][0]))
            require(payload["operation"] == result["operation"] and payload["turn"] == row["turn"],
                    "Source result does not match the settled operation")
            evidence = payload.get("input_evidence", {})
            kinds = [s["kind"] for s in evidence.get("sources", [])]
            row["outcome"] = payload["state"]
            ordinary = (ordinary and evidence.get("state") == "native_input_verified" and
                        kinds in (["instruction"], ["instruction", "main_dialogue"]))
            if ordinary:
                for message in reversed(payload["messages"]):
                    if not budget:
                        break
                    content = message["text"]
                    excerpts.append({"operation": row["operation"], "turn": row["turn"],
                                     "outcome": row["outcome"], "text": content[:budget],
                                     "complete": len(content) <= budget})
                    budget -= min(budget, max(1, len(content)))
        if not last_outcome:
            last_outcome.append(row)
        if not ordinary:
            excerpts.clear()
            break
    packet = dict(schema="wb.sub-return.v1", profile=p["profile_id"], parent=child["parent"],
                  child={k: child[k] for k in ("activation", "thread", "session", "endpoint", "operation")},
                  retirement=op["operation"], sequence=sequence, summary=op["confirmation"],
                  accepted_operations=len(results), cutoff=results[-1]["operation"] if results else None,
                  outcomes=last_outcome, excerpts=list(reversed(excerpts)),
                  source_access="Use original scoped records and result operations for full history.",
                  interpretation="Attributed Sub report; verify claims before adopting changes.")
    raw = json.dumps(packet, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    stamp = sha(raw)
    path = location(api, root, cfg, cfg["state_root"] + "/managed-returns/" + stamp + ".json")
    if not path.exists():
        write_raw(api, path, raw)
    require(regular(path) == raw, "Frozen return packet differs")
    p["return_sequence"] = sequence
    op["packet"] = {"path": str(path.relative_to(root)), "sha256": stamp}
    op["sequence"] = sequence


def confirm_observation(api, root, cfg, p, spec, retirement):
    child = p["threads"][retirement["thread"]]
    try:
        return_authority(p, child, spec)
    except (ValueError, KeyError):
        return  # Keep the original observed Turn until its receiving scope is available again.
    settled_artifact(api, root, cfg, p, child, retirement, retirement["evidence"])
    retirement["recognition"] = retirement.pop("observation")
    retirement["state"] = child["state"] = "RETIRED"


def return_batch(api, root, cfg, p, spec, carrier):
    batch = []
    for op in sorted((r for r in p["operations"].values() if r["state"] == "AWAITING_PARENT"),
                     key=lambda r: r["sequence"]):
        if op.get("observation"):
            confirm_observation(api, root, cfg, p, spec, op)
            continue
        if op.get("carrier") or carrier.get("parking_retirement", op["operation"]) != op["operation"]:
            continue
        child = p["threads"][op["thread"]]
        try:
            return_authority(p, child, spec)
        except (ValueError, KeyError):
            continue  # Preserve the obligation without disclosing a withdrawn source.
        packet = pinned(api, root, cfg, op["packet"]).decode()
        batch.append(packet)
        op["carrier"] = carrier["operation"]
        carrier.setdefault("sub_returns", []).append(op["operation"])
        # Keep each native exchange inside the transport limit; later entries retain their sequence.
        if sum(len(item.encode()) for item in batch) >= 65536:
            break
    return batch


def acknowledge_returns(api, root, cfg, p, spec, carrier, report):
    entries = carrier.get("sub_returns", [])
    if not entries:
        return
    matched = False
    if report["disposition"] == "completed":
        observed = json.loads(pinned(api, root, cfg, report["readbacks"][0]))
        if observed["state"] == "completed":
            proof = observed["input_evidence"]
            require(observed["operation"] == carrier["operation"] and observed["turn"] == report["result"]["turn"]
                    and proof["state"] == "native_input_verified"
                    and proof["returns"] == [p["operations"][key]["packet"]["sha256"] for key in entries],
                    "Missing matched Main Turn input for the selected return batch")
            matched = True
    for key in entries:
        retirement = p["operations"][key]
        child = p["threads"][retirement["thread"]]
        require(retirement.get("carrier") == carrier["operation"] and child["state"] == "AWAITING_PARENT",
                "Parent return claim changed")
        if matched:
            retirement["observation"] = dict(operation=carrier["operation"], turn=observed["turn"],
                                             packet=retirement["packet"]["sha256"],
                                             input_sha256=proof["native_input_sha256"])
            confirm_observation(api, root, cfg, p, spec, retirement)
        else:
            del retirement["carrier"]


def operation(p, principal, key):
    op = p["operations"].get(token(key))
    require(op and op["principal"] == principal, "Operation unavailable")
    return op


def selected_records(profile, principal, grant, request):
    """Project receipt references in reverse admission order, within the selected Sub."""
    scope = {"activation", "thread", "session", "endpoint"}
    require(scope <= request.keys() <= scope | {"limit"}, "Select one exact Sub destination")
    limit = request.get("limit", 20)
    require(type(limit) is int and 1 <= limit <= 32, "Select a record limit from 1 to 32")
    require(type(request["activation"]) is int and request["activation"] > 0, "Invalid Sub activation")
    for field in ("thread", "session", "endpoint"):
        token(request[field])
    allowed(grant, "lookup", request["endpoint"])
    child = profile["threads"].get(request["thread"], {})
    require(
        child.get("role") == "Sub"
        and child.get("principal") == principal
        and all(child.get(field) == request[field] for field in scope)
        and (
            child["state"] == "RETIRED"
            or child["state"] in ("ACTIVE", "RETIRING", "AWAITING_PARENT")
            and child["activation"] == profile["activation"]
        ),
        "Selected Sub records unavailable",
    )
    eligible_history(grant, child)
    records = []
    for op in reversed(profile["operations"].values()):
        if op["principal"] != principal or any(op.get(field) != request[field] for field in scope):
            continue
        if op["kind"] == "submit":
            if op.get("history_revision") != child["history_revision"]:
                continue
        elif (
            op["kind"] != "retire-begin"
            or op["state"] not in ("AWAITING_PARENT", "RETIRED")
            or child.get("retirement") != op["operation"]
        ):
            continue
        row = {field: op[field] for field in ("operation", "kind", "state")}
        if op["kind"] == "submit" and op.get("result", {}).get("turn"):
            row["turn"] = op["result"]["turn"]
        records.append(row)
        if len(records) == limit:
            break
    return {"records": records}


def fresh(data, p, principal, action, req, state):
    key = token(req.get("operation"))
    for other in table(data).values():
        existing = other["operations"].get(key)
        if existing:
            require(
                other is p
                and existing["principal"] == principal
                and existing["kind"] == action
                and existing["digest"] == digest(req),
                "Managed operation identity already used",
            )
            return existing, False
    op = {
        "operation": key,
        "kind": action,
        "principal": principal,
        "digest": digest(req),
        "state": state,
        "activation": p["activation"],
    }
    p["operations"][key] = op
    return op, True


def outstanding(p):
    return [
        op
        for op in p["operations"].values()
        if op["activation"] == p["activation"]
        and op["kind"] in ("reserve", "submit", "checkpoint", "write")
        and op["state"] not in (TERMINAL | {"PARKING_CONTROL"})
    ]


def inventory(p):
    children = {
        b["operation"]: {
            k: b[k]
            for k in (
                "operation",
                "thread",
                "session",
                "endpoint",
                "origin",
                "task",
                "principal",
                "work_dir",
                "state",
            )
        }
        for b in p["threads"].values()
        if b["role"] == "Sub" and b["activation"] == p["activation"] and b["state"] != "RETIRED"
    }
    pending = outstanding(p)
    for op in pending:
        if op["kind"] == "reserve":
            children[op["operation"]] = visible(op) | {"principal": op["principal"]}
    return {"children": children, "outstanding": [visible(op) for op in pending]}


def status(api, root, cfg, name, principal):
    data = api.bindings(root, cfg)
    p = table(data).get(name)
    if p is None:
        return {"managed": False, "profile": name}
    workspace, spec, grant = policy(api, root, cfg, name, principal)
    allowed(grant, "status")
    require(
        workspace == p["workspace_id"] and spec["profile_id"] == p["profile_id"], "Managed identity differs"
    )
    operator = principal in spec["operators"]
    rows = [
        dict(b, native_state="UNKNOWN")
        for b in p["threads"].values()
        if operator
        or b["principal"] == principal
        and b["endpoint"] in grant["endpoints"]
        and b["history_revision"] == scope_revision(grant)
    ]
    for op in outstanding(p):
        if op["kind"] == "reserve" and (
            operator
            or op["principal"] == principal
            and op["endpoint"] in grant["endpoints"]
            and op["history_revision"] == scope_revision(grant)
        ):
            rows.append(
                dict(
                    role="Sub",
                    thread=None,
                    session=None,
                    native_state="UNKNOWN",
                    principal=op["principal"],
                    **visible(op),
                )
            )
    for b in rows:
        b.pop("binding_sha256", None)
        b["observation_source"] = "Session binding owner; native execution unobserved"
    valid = bool(main_binding(api, root, cfg, data, name, p))
    allowed_actions = ["status"]
    if "lookup" in grant["actions"]:
        allowed_actions.append("lookup")
    if p["phase"] == "OPEN" and valid:
        allowed_actions.extend(a for a in ("connect", "submit", "write", "retire", "manage-affiliations")
                               if a in grant["actions"])
        if operator:
            allowed_actions.append("park-begin")
    elif operator and p["phase"] == "PARKED":
        allowed_actions.extend(["recover-main", "rollback-cut"])
    elif operator and p["phase"] in ("QUIESCING", "DRAINING", "FINALIZING"):
        allowed_actions.append("inventory")
        if p["phase"] in ("QUIESCING", "DRAINING"):
            allowed_actions.extend(["consent", "cancel"])
        if not inventory(p)["children"] and not outstanding(p):
            allowed_actions.append("finalize")
    progress = None
    if operator and p["shutdown"]:
        op = p["operations"][p["shutdown"]]
        progress = {
            "operation": op["operation"],
            "last_durable_step": op["state"],
            "unsettled_children": len(inventory(p)["children"]),
            "outstanding_operations": len(outstanding(p)),
        }

    return {
        "managed": True,
        "workspace_id": workspace,
        "profile_id": p["profile_id"],
        "profile": name,
        "phase": p["phase"],
        "activation": p["activation"],
        "valid_main": valid,
        "study_setting_receipts": True,
        "parent_intake_available": spec.get("parent_intake") == "managed-main-v1",
        "main_dialogue_available": bool(spec.get("parent_intake") == "managed-main-v1"
                                       and "ordinary" in grant.get("main_dialogue_recipients", [])
                                       and main_binding(api, root, cfg, data, name, p)
                                       and p["threads"][p["main"]]["principal"] == principal),
        "allowed_actions": allowed_actions,
        "shutdown_progress": progress,
        "observed_at_utc": api.now(),
        "activities": rows,
        "shutdown": p["shutdown"] if operator else None,
    }


def bind_main(api, root, cfg, data, name, p, principal, req, spec, grant, *, successor):
    endpoint = token(req["endpoint"])
    allowed(grant, "connect", endpoint)
    qualification(api, root, cfg, spec, endpoint)
    require(principal in spec["operators"], "Main designation requires the Profile operator")
    thread, session = req["thread"], token(req["session"])
    require(
        api.THREAD.fullmatch(thread) and thread not in api.runtime_sessions(data), "Invalid native Thread"
    )
    require(
        not any(thread in entry["threads"] for entry in table(data).values()), "Native Thread already used"
    )
    require(
        not any(
            b.get("profile") == name or b.get("from_binding", {}).get("profile") == name
            for b in data.get("pending_profile_transitions", {}).values()
        ),
        "Resolve the existing Profile transition first",
    )
    confirmation = words(req["confirmation"])
    known = api.profiles(root, cfg)[name]
    require(
        not known.get("kind") and known["entry"] == p["owner"], "Eligible ordinary Profile owner required"
    )
    recovery = api.profile_recovery(root, cfg, name)
    require(
        recovery.get("handoff_sha256") and recovery["handoff_sha256"] == req["expected_handoff_sha256"],
        "Checked starting handoff differs",
    )
    if successor:
        source(p, req)
        require(
            p["phase"] == "PARKED"
            and thread not in data["bindings"]
            and recovery["record_state"] == "PARKED"
            and recovery["receipt_path"] == p["head"]["receipt"],
            "Successor requires a fresh native Thread and current parked head",
        )
        data["bindings"][thread] = {
            "profile": name,
            "confirmation": confirmation,
            "confirmed_at_utc": api.now(),
            "source": "explicit managed Main recovery",
            "activation_id": req["operation"],
        }
    else:
        existing = api.bound(root, cfg, thread)
        require(
            existing
            and existing["profile"] == name
            and api.binding_digest(existing) == req.get("expected_binding_sha256"),
            "Explicit Main binding differs",
        )
    p["activation"] += 1
    p.update(main=thread, phase="OPEN", shutdown=None)
    p["threads"][thread] = {
        "role": "Main",
        "thread": thread,
        "session": session,
        "endpoint": endpoint,
        "work_dir": None,
        "origin": token(req.get("origin", "operator")),
        "history_revision": scope_revision(grant),
        "task": "Profile continuity",
        "principal": principal,
        "activation": p["activation"],
        "state": "ACTIVE",
        "operation": req["operation"],
        "binding_sha256": api.binding_digest(data["bindings"][thread]),
    }
    return recovery


def work_directory(api, root, cfg, data, p, principal, req):
    area = api.runtime_work_area(root, cfg)
    rel = str(area / ("managed-" + digest([p["profile_id"], principal, req["operation"]])))
    require(req.get("work_dir", rel) == rel, "Managed work directory differs from this reservation")
    path = location(api, root, cfg, rel)
    require(not path.exists(), "Managed work directory already has an owner")
    for row in api.runtime_sessions(data).values():
        other = Path(row["work_dir"])
        require(
            not Path(rel).is_relative_to(other) and not other.is_relative_to(Path(rel)),
            "Independent runtime work area overlaps",
        )
    return rel


def checks(api, root, cfg, ref, schema, expected):
    obj = json.loads(pinned(api, root, cfg, ref))
    require(
        obj.get("schema") == schema and all(obj.get(k) == v for k, v in expected.items()),
        "Settlement evidence identity differs",
    )
    return obj


def settled_artifact(api, root, cfg, p, b, op, ref):
    doc = checks(
        api,
        root,
        cfg,
        ref,
        "wb.managed-retirement.v1",
        {
            "profile_id": p["profile_id"],
            "activation": p["activation"],
            "operation": op["operation"],
            "thread": b["thread"],
            "session": b["session"],
            "endpoint": b["endpoint"],
        },
    )
    require(
        doc.get("outstanding_jobs") == []
        and doc.get("outstanding_assignments") == []
        and doc.get("dirty_documents") == []
        and doc.get("worker_disposition") in ("stopped", "never-started", "independently-transferred")
        and doc.get("writers_revoked") is True,
        "Sub work or writer disposition unresolved",
    )
    area = location(api, root, cfg, b["work_dir"])
    require(pinned(api, root, cfg, doc["completion"], under=area).strip(), "Empty Sub completion")
    require(doc.get("readbacks"), "Settlement requires worker and writer readback evidence")
    for item in doc["readbacks"]:
        pinned(api, root, cfg, item)
    return doc


def current_head(api, root, cfg, name):
    info = api.profile_recovery(root, cfg, name)
    owner = location(api, root, cfg, info["owner_path"])
    index = api.owner_record_index(root, cfg, owner, exists=True)
    receipt = location(api, root, cfg, info["receipt_path"])
    return {
        "receipt": info["receipt_path"],
        "handoff_path": info["handoff_path"],
        "handoff_sha256": info["handoff_sha256"],
        "owner_sha256": sha(regular(owner)),
        "index_sha256": sha(regular(index)),
        "receipt_sha256": sha(regular(receipt)),
    }


def archive(api, root, cfg, name, principal, req, head, extra=()):
    owner = location(api, root, cfg, api.profiles(root, cfg)[name]["entry"])
    index = api.owner_record_index(root, cfg, owner)
    paths = {
        str(owner.relative_to(root)),
        str(index.relative_to(root)),
        api.CONFIG,
        cfg["registry"],
        cfg["bindings"],
        cfg["managed_policy"],
    }
    paths.update(extra)
    for row in json.loads(regular(index))["records"]:
        handoff = location(api, root, cfg, row["handoff_path"])
        receipt = handoff.with_name("PARKING.json")
        packet = json.loads(regular(receipt))
        api.checked_record(root, cfg, packet)
        require(
            packet["state"] == row["state"]
            and packet["thread_id"] == row["thread_id"]
            and packet["handoff_path"] == row["handoff_path"],
            "Legacy index/packet mismatch at enrollment",
        )
        paths.update([str(receipt.relative_to(root)), row["handoff_path"], *packet["verified_paths"]])
    base = location(
        api, root, cfg, cfg["state_root"] + "/managed-baselines/" + digest([name, principal, req])
    )
    manifest = {}
    for rel in sorted(paths):
        raw = regular(location(api, root, cfg, rel))
        key = sha(raw)
        destination = base / key
        if not destination.exists():
            write_raw(api, destination, raw)
        require(sha(regular(destination)) == key, "Baseline archive readback differs")
        manifest[rel] = key
    ref = base / "manifest.json"
    expected = {"files": manifest, "head": head}
    if ref.exists():
        require(json.loads(regular(ref)) == expected, "Existing baseline differs")
    else:
        api.write_json(ref, expected)
    return {"path": str(ref.relative_to(root)), "sha256": sha(regular(ref))}


def write_raw(api, path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Publish a complete content-addressed member even if collection is interrupted.
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".capture-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
        api.sync_directory(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def snapshot(api, root, cfg, name, p, principal, req, spec):
    require(
        p["phase"] == "PARKED" and p["head"] == current_head(api, root, cfg, name),
        "Take the retained rollback cut at a checked Parking",
    )
    _, marker, _ = stores(api, root, cfg)
    paths = {str(marker.relative_to(root)), p["baseline"]["path"], spec["qualification"]["path"]}
    for op in p["operations"].values():
        for field in ("evidence", "journal"):
            if op.get(field):
                paths.add(op[field]["path"])
        if op["kind"] == "write" and op["state"] == "SETTLED":
            paths.add(op["result"]["path"])
        if op.get("evidence"):
            doc = json.loads(pinned(api, root, cfg, op["evidence"]))
            paths.update(item["path"] for item in doc.get("readbacks", []))
            if doc.get("completion"):
                paths.add(doc["completion"]["path"])
    for item in req.get("retained_files", []):
        pinned(api, root, cfg, item)
        paths.add(item["path"])
    for item in json.loads(pinned(api, root, cfg, spec["qualification"]))["checks"]:
        paths.add(item["path"])
    baseline = location(api, root, cfg, p["baseline"]["path"])
    for key in json.loads(pinned(api, root, cfg, p["baseline"]))["files"].values():
        paths.add(str((baseline.parent / key).relative_to(root)))
    return archive(api, root, cfg, name, principal, req, p["head"], paths)


def verify_backup(api, root, cfg, ref):
    manifest = json.loads(pinned(api, root, cfg, ref))
    directory = location(api, root, cfg, ref["path"]).parent
    for rel, key in manifest["files"].items():
        location(api, root, cfg, rel)
        require(
            DIGEST.fullmatch(key) and sha(regular(directory / key)) == key, "Backup member readback differs"
        )
    return {"state": "VERIFIED", "files": len(manifest["files"]), "head": manifest["head"], "manifest": ref}


def packet_plan(api, root, cfg, data, name, p, req, op, parking):
    require(
        main_binding(api, root, cfg, data, name, p) and current_head(api, root, cfg, name) == p["head"],
        "Canonical head or writer changed; reconcile first",
    )
    body = pinned(api, root, cfg, req["body"]).decode("utf-8")
    title = words(req["title"])
    require(
        body.strip() and "\n" not in title and "]" not in title and "[" not in title,
        "Invalid handoff body/title",
    )
    now = api.now()
    stamp = digest([p["workspace_id"], p["profile_id"], p["activation"], op["operation"]])
    owner = location(api, root, cfg, p["owner"])
    path = api.owned_path(root, cfg, owner, "parking/managed-" + stamp + "/HANDOFF.org")
    receipt = path.with_name("PARKING.json")
    index = api.owner_record_index(root, cfg, owner)
    require(not path.parent.exists(), "Managed packet path already exists")
    handoff = str(path.relative_to(root))
    text = f"#+title: {title}\n#+date: {now[:10]}\n#+language: en\n\nProfile: ={name}=\nThread: ={p['main']}=\n\n{body.rstrip()}\n"
    state = "PARKED" if parking else "SAVED"
    link = str(path.relative_to(owner.parent))
    owner_text = regular(owner).decode() + f"\n* Session record — {now}\n[[file:{link}][{title}]]\n"
    indexed = json.loads(regular(index))
    indexed["records"].append({"thread_id": p["main"], "state": state, "handoff_path": handoff})
    verification = {"profile_confirmed": True, "records_read_back": True}
    verified = [p["owner"], handoff]
    if parking:
        report = checks(
            api,
            root,
            cfg,
            req["checks"],
            "wb.managed-parking-checks.v1",
            {
                "profile_id": p["profile_id"],
                "activation": p["activation"],
                "shutdown": p["shutdown"],
                "blocking_issues": [],
            },
        )
        for k in ("owner_links_checked", "task_jobs_accounted_for", "startup_guide_available"):
            require(report.get("verification", {}).get(k) is True, "Main Parking checks incomplete")
            verification[k] = True
        require(report.get("readbacks"), "Main Parking requires performed check evidence")
        for ref in report["readbacks"]:
            pinned(api, root, cfg, ref)
            verified.append(ref["path"])
        verified.append(req["checks"]["path"])
    record = {
        "schema": "agent-plugins.session-parking.v1" if parking else "agent-plugins.session-record.v1",
        "state": state,
        "profile": name,
        "thread_id": p["main"],
        "saved_at_utc": now,
        "handoff_path": handoff,
        "binding_sha256": p["threads"][p["main"]]["binding_sha256"],
        "verified_paths": verified,
        "handoff_sha256": sha(text.encode()),
        "verification": verification,
        "ui_closure": {
            "requested": parking and p["operations"][p["shutdown"]]["ui_closure_requested"],
            "observed": False,
        },
        "blocking_issues": [],
        "managed_activation": p["activation"],
        "managed_operation": op["operation"],
    }
    if parking:
        record.update(
            parked_at_utc=now,
            checks_file=req["checks"]["path"],
            managed_children_sha256=digest(
                [
                    b
                    for b in p["threads"].values()
                    if b["role"] == "Sub" and b["activation"] == p["activation"]
                ]
            ),
        )
    # The private journal freezes exact projected bytes. A retry applies only a
    # missing effect whose current predecessor still equals the recorded edition.
    journal = location(api, root, cfg, cfg["state_root"] + "/managed-packets/" + stamp + ".json")
    contents = [
        (path, None, text),
        (receipt, None, json.dumps(record, ensure_ascii=False, indent=2) + "\n"),
        (owner, p["head"]["owner_sha256"], owner_text),
        (index, p["head"]["index_sha256"], json.dumps(indexed, ensure_ascii=False, indent=2) + "\n"),
    ]
    api.write_json(
        journal,
        [{"path": str(file.relative_to(root)), "before": before, "text": s} for file, before, s in contents],
    )
    op.update(
        journal={"path": str(journal.relative_to(root)), "sha256": sha(regular(journal))},
        state="FINALIZING",
        receipt=str(receipt.relative_to(root)),
        handoff_path=handoff,
    )
    if parking:
        p["phase"] = "FINALIZING"
    persist(api, root, cfg, data)


def finish_packet(api, root, cfg, data, name, p, op, parking):
    require(main_binding(api, root, cfg, data, name, p), "Main binding changed during packet recovery")
    rows = json.loads(pinned(api, root, cfg, op["journal"]))
    for row in rows:
        path = location(api, root, cfg, row["path"])
        current = sha(regular(path)) if path.exists() else None
        require(
            current in (row["before"], sha(row["text"].encode())),
            "Divergent canonical projection; retain and reconcile",
        )
    for row in rows:
        path = location(api, root, cfg, row["path"])
        raw = row["text"].encode()
        if not path.exists() or regular(path) != raw:
            api.atomic(path, row["text"])
        require(regular(path) == raw, "Managed projection readback failed")
    head = current_head(api, root, cfg, name)
    require(head["receipt"] == op["receipt"], "Canonical head was superseded")
    op["state"] = "PARKED" if parking else "SAVED"
    p["head"] = head
    if parking:
        p["phase"] = "PARKED"
        p["threads"][p["main"]]["state"] = "PARKED"


def action(api, root, cfg, name, principal, kind, req):
    require(isinstance(req, dict) and api.NAME.fullmatch(name), "Invalid managed request")
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        rows = table(data)
        p = rows.get(name)
        if kind in ("enroll", "recover-main"):
            require(principal in spec["operators"], "Profile operator required")
            if p is None:
                require(kind == "enroll", "Profile is unenrolled")
                authority = api.component("main_authority")
                require(
                    name not in cfg.get("command_affiliations", {}),
                    "Retire the separate command enrollment before protected enrollment",
                )
                previous = authority.slot(api, root, cfg, data, name)
                require(previous is None or previous["thread"] == req["thread"],
                        "Promote only the designated ordinary Main")
                data.get(authority.SLOTS, {}).pop(name, None)
                p = {
                    "workspace_id": workspace,
                    "profile_id": token(spec["profile_id"]),
                    "owner": api.profiles(root, cfg)[name]["entry"],
                    "activation": 0,
                    "threads": {},
                    "operations": {},
                    "phase": "PARKED",
                    "main": None,
                    "shutdown": None,
                }
                require(
                    not any(r["profile_id"] == p["profile_id"] for r in rows.values()),
                    "Managed identity already assigned",
                )
                data.setdefault(EDITION, {})[name] = p
            require(
                workspace == p["workspace_id"] and spec["profile_id"] == p["profile_id"],
                "Managed identity differs",
            )
            op, new = fresh(data, p, principal, kind, req, "PREPARED")
            if new:
                require(kind != "enroll" or not p["activation"], "Main has already been designated")
                recovery = bind_main(
                    api,
                    root,
                    cfg,
                    data,
                    name,
                    p,
                    principal,
                    req,
                    spec,
                    grant,
                    successor=kind == "recover-main",
                )
                p["head"] = current_head(api, root, cfg, name)
                if kind == "enroll":
                    p["baseline"] = archive(api, root, cfg, name, principal, req, p["head"])
                op.update(
                    activation=p["activation"],
                    state="OPEN",
                    result={"recovery": recovery, "baseline": p["baseline"]},
                )
                persist(api, root, cfg, data)
            return visible(op)
        require(
            p and p["workspace_id"] == workspace and p["profile_id"] == spec["profile_id"],
            "Managed Profile identity unavailable",
        )
        operator = principal in spec["operators"]
        if kind == "records":
            return selected_records(p, principal, grant, req)
        if kind in ("rollback-cut", "verify-backup"):
            require(operator, "Profile operator required for recovery archives")
            if kind == "verify-backup":
                ref = req["manifest"]
                permitted = [p["baseline"]] + [
                    v["result"]["manifest"]
                    for v in p["operations"].values()
                    if v["kind"] == "rollback-cut" and v["state"] == "SETTLED"
                ]
                require(ref in permitted, "Recovery archive belongs to another operation")
                return verify_backup(api, root, cfg, ref)
            op, new = fresh(data, p, principal, kind, req, "PREPARED")
            if new:
                ref = snapshot(api, root, cfg, name, p, principal, req, spec)
                op.update(state="SETTLED", result=verify_backup(api, root, cfg, ref))
                persist(api, root, cfg, data)
            return visible(op)
        if kind == "lookup":
            allowed(grant, "lookup")
            op = operation(p, principal, req["operation"])
            retained = p["threads"].get(op.get("thread"))
            if op["kind"] in ("enroll", "recover-main", "park-begin", "checkpoint", "rollback-cut"):
                require(operator, "Operator receipt unavailable")
            if op.get("endpoint"):
                allowed(grant, "lookup", op["endpoint"])
            if retained and retained["role"] == "Sub" and retained["principal"] != principal:
                # The coordinator may recover its own shutdown receipt. Access
                # to the child's completion content belongs to its researcher.
                require(operator and op["kind"] == "retire-begin", "Operation unavailable")
                return {field: op[field] for field in ("operation", "kind", "state", "activation")}
            if retained and (retained["role"] == "Sub" or not operator):
                eligible_history(grant, retained)
            if "history_revision" in op and (op["kind"] in ("reserve", "submit") or not operator):
                eligible_history(grant, op)
            return visible(op)
        if kind in ("inspect-return", "return-carriers"):
            verify_open(api, root, cfg, data, name, p)
            main = binding(p, principal, req)
            allowed(grant, "lookup", main["endpoint"])
            eligible_history(grant, main)
            require(operator and main["role"] == "Main", "Use the designated Main")
            if kind == "return-carriers":
                return list(dict.fromkeys(r["carrier"] for r in p["operations"].values()
                                          if r["state"] == "AWAITING_PARENT" and r.get("carrier") and not r.get("observation")
                                          and r["activation"] == main["activation"]))
            op = p["operations"].get(token(req["retirement"]), {})
            require("packet" in op, "No scoped Sub return")
            child = p["threads"][op["thread"]]
            return_authority(p, child, spec)
            return {"packet": json.loads(pinned(api, root, cfg, op["packet"])),
                    "sha256": op["packet"]["sha256"], "state": op["state"],
                    "recognition": op.get("recognition")}
        if kind == "attach":
            verify_open(api, root, cfg, data, name, p)
            allowed(grant, "connect", req["endpoint"])
            b = binding(p, principal, req)
            eligible_history(grant, b)
            qualification(api, root, cfg, spec, b["endpoint"])
            result = dict(b, workspace_id=workspace, profile_id=p["profile_id"], profile=name)
            if b["role"] == "Main":
                result["recovery"] = api.profile_recovery(root, cfg, name)
            return result
        if kind == "register-manual":
            allowed(grant, "connect", req["endpoint"])
            require(operator, "Manual history and route qualification require the authenticated operator")
            op, new = fresh(data, p, principal, kind, req, "REGISTERED")
            if new:
                verify_open(api, root, cfg, data, name, p)
                source(p, req)
                qualification(api, root, cfg, spec, req["endpoint"])
                thread = req["thread"]
                session = token(req["session"])
                require(
                    api.THREAD.fullmatch(thread)
                    and thread not in api.runtime_sessions(data)
                    and not any(thread in r["threads"] for r in rows.values()),
                    "Manual Thread already has another role",
                )
                old = data.get("bindings", {}).get(thread)
                require(
                    not old or old.get("profile") == name and old.get("confirmation"),
                    "Prior Thread binding differs",
                )
                work_dir = work_directory(api, root, cfg, data, p, principal, req)
                proof = checks(
                    api,
                    root,
                    cfg,
                    req["native_evidence"],
                    "wb.managed-manual-native.v1",
                    {
                        "workspace_id": workspace,
                        "profile_id": p["profile_id"],
                        "activation": p["activation"],
                        "operation": req["operation"],
                        "principal": principal,
                        "endpoint": req["endpoint"],
                        "thread": thread,
                        "session": session,
                        "work_dir": work_dir,
                        "task": req["task"],
                        "history_eligible": True,
                        "dispatch_confined": True,
                        "writer_confined": True,
                        "unsettled_native_operations": [],
                    },
                )
                require(
                    proof.get("readbacks"),
                    "Current native identity, history and confinement readbacks required",
                )
                for ref in proof["readbacks"]:
                    pinned(api, root, cfg, ref)
                words(req["confirmation"])
                op.update(
                    thread=thread,
                    session=session,
                    endpoint=req["endpoint"],
                    origin=token(req.get("origin", "cli")),
                    task=words(req["task"]),
                    work_dir=work_dir,
                    evidence=req["native_evidence"],
                    result={"thread": thread, "session": session},
                )
                p["threads"][thread] = dict(
                    role="Sub",
                    state="ACTIVE",
                    principal=principal,
                    activation=p["activation"],
                    requested_partner=None,
                    history_revision=scope_revision(grant),
                    **{
                        k: op[k]
                        for k in ("thread", "session", "endpoint", "origin", "operation", "task", "work_dir")
                    },
                )
                persist(api, root, cfg, data)
            if op["activation"] == p["activation"] and p["threads"][op["thread"]]["state"] == "ACTIVE":
                directory = location(api, root, cfg, op["work_dir"])
                directory.mkdir(mode=0o700, exist_ok=True)
                api.sync_directory(directory.parent)
            return visible(op)
        if kind in ("reserve", "submit"):
            allowed(grant, "connect" if kind == "reserve" else "submit", req["endpoint"])
            token(req["endpoint"])
            op, new = fresh(data, p, principal, kind, req, "RESERVED" if kind == "reserve" else "PREPARED")
            if new:
                if "parking_intake" in req:
                    require(kind == "submit", "Parking intake is a Main receipt operation")
                    parking_intake(api, root, cfg, data, name, p, spec, principal, req)
                    message = "Receive the finalized Sub reports for this coordinated Parking."
                    require(req["payload_sha256"] == digest({"schema": "wb.python.v1", "message": message,
                                                              "context": []}), "Unexpected Parking intake input")
                    op.update(parking_intake=p["shutdown"], parking_retirement=req["parking_retirement"])
                else:
                    verify_open(api, root, cfg, data, name, p)
                source(p, req)
                qualification(api, root, cfg, spec, req["endpoint"])
                op["endpoint"] = req["endpoint"]
                op["history_revision"] = scope_revision(grant)
                if kind == "reserve":
                    op.update(
                        origin=token(req.get("origin", "operator")),
                        task=words(req["task"]),
                        work_dir=work_directory(api, root, cfg, data, p, principal, req),
                        requested_partner=(
                            token(req["requested_partner"])
                            if req.get("requested_partner") is not None
                            else None
                        ),
                    )
                    if spec.get("parent_intake") is not None:
                        op["parent"] = destination(p["threads"][p["main"]])
                        main = return_authority(p, op, spec)
                        if (op["requested_partner"] or "ordinary") in grant.get("main_dialogue_recipients", []):
                            op["main_context"] = {"parent": main["thread"], "method": "completed-dialogue"}
                            check_main_dialogue(p, op, spec, grant)
                    if "settings_sha256" in req:
                        require(isinstance(req["settings_sha256"], str)
                                and DIGEST.fullmatch(req["settings_sha256"]),
                                "Exact study settings digest required")
                        op["settings_sha256"] = req["settings_sha256"]
                else:
                    b = binding(p, principal, req)
                    eligible_history(grant, b)
                    require(DIGEST.fullmatch(req["payload_sha256"]), "Exact native payload digest required")
                    op.update(thread=b["thread"], session=b["session"], payload_sha256=req["payload_sha256"])
                persist(api, root, cfg, data)
            if kind == "reserve" and op["state"] == "RESERVED" and p["phase"] == "OPEN":
                folder = location(api, root, cfg, op["work_dir"])
                folder.mkdir(mode=0o700, exist_ok=True)
                api.sync_directory(folder.parent)
            return visible(op)
        if kind == "register":
            op = operation(p, principal, req["operation"])
            allowed(grant, "connect", op["endpoint"])
            require(
                op["kind"] == "reserve"
                and op["activation"] == p["activation"]
                and op["state"] in ("ACCEPTED", "REGISTERED"),
                "Native allocation requires reconciliation",
            )
            eligible_history(grant, op)
            native = op["result"]
            require(
                native == {"thread": req["thread"], "session": req["session"]},
                "Native identity differs from allocation readback",
            )
            if op["state"] == "REGISTERED":
                return visible(op)
            require(
                main_binding(api, root, cfg, data, name, p)
                and p["phase"] in ("OPEN", "QUIESCING", "DRAINING"),
                "Invalid Main binding",
            )
            qualification(api, root, cfg, spec, op["endpoint"])
            thread = native["thread"]
            require(
                not protected(data, thread=thread)
                and thread not in data["bindings"]
                and thread not in api.runtime_sessions(data),
                "Native Thread already used",
            )
            p["threads"][thread] = {
                "role": "Sub",
                "history_revision": op["history_revision"],
                "state": "ACTIVE",
                "principal": principal,
                "activation": p["activation"],
                **{
                    k: op[k]
                    for k in ("endpoint", "origin", "operation", "task", "work_dir", "requested_partner")
                },
                **({"settings_sha256": op["settings_sha256"]} if "settings_sha256" in op else {}),
                **({"main_context": op["main_context"]} if "main_context" in op else {}),
                **({"parent": op["parent"]} if "parent" in op else {}),
                **native,
            }
            op.update(state="REGISTERED", **native)
        elif kind == "settle":
            op = operation(p, principal, req["operation"])
            allowed(grant, "lookup", op.get("endpoint"))
            if op["state"] in ("SETTLED", "CANCELLED"):
                require(req["evidence"] == op["evidence"], "Different settlement replay")
                return visible(op)
            require(
                op["kind"] in ("submit", "reserve")
                and op["state"] in ("RESERVED", "PREPARED", "EXECUTING", "ACCEPTED", "PARKING_CONTROL"),
                "Invalid operation stage for settlement",
            )
            report = checks(
                api,
                root,
                cfg,
                req["evidence"],
                "wb.managed-effect-settlement.v1",
                {
                    "profile_id": p["profile_id"],
                    "activation": op["activation"],
                    "operation": op["operation"],
                    "endpoint": op["endpoint"],
                },
            )
            disposition = report.get("disposition")
            require(
                report.get("readbacks") and disposition in ("completed", "not-accepted", "cancelled"),
                "Missing native settlement readback",
            )
            for item in report["readbacks"]:
                pinned(api, root, cfg, item)
            if op["state"] == "EXECUTING" and disposition == "completed":
                native_result(api, op, report.get("result"))
                op["result"] = report["result"]
            if op["state"] in ("ACCEPTED", "PARKING_CONTROL"):
                require(
                    disposition != "not-accepted" and report.get("result") == op["result"],
                    "Native receipt changed",
                )
            if op["kind"] == "reserve" and disposition == "completed":
                result = report.get("result")
                native_result(api, op, result)
                op.update(state="ACCEPTED", result=result)
            else:
                require(
                    disposition != "completed" or op["state"] in ("EXECUTING", "ACCEPTED", "PARKING_CONTROL"),
                    "Unsent operation has no completed effect",
                )
                op["state"] = "SETTLED" if disposition == "completed" else "CANCELLED"
            acknowledge_returns(api, root, cfg, p, spec, op, report)
            op["evidence"] = req["evidence"]
        elif kind == "park-begin":
            require(operator, "A Main Parking request requires the authorized operator")
            source(p, req)
            op, new = fresh(data, p, principal, kind, req, "QUIESCING")
            if new:
                verify_open(api, root, cfg, data, name, p)
                require(not any("parent" in child and child["state"] in ("RETIRING", "AWAITING_PARENT")
                                for child in p["threads"].values()),
                        "Complete the existing Sub return in the OPEN Main before starting coordinated Parking")
                require(
                    req["thread"] == p["main"] and type(req.get("ui_closure_requested")) is bool,
                    "Explicit Main closing intent required",
                )
                op.update(
                    confirmation=words(req["confirmation"]),
                    ui_closure_requested=req["ui_closure_requested"],
                    approved={},
                    decisions={},
                )
                if req.get("control_operation") is not None:
                    control = operation(p, principal, req["control_operation"])
                    require(
                        control["kind"] == "submit"
                        and control["state"] == "ACCEPTED"
                        and control["thread"] == p["main"]
                        and control["activation"] == p["activation"],
                        "Main control must be its exact accepted native operation",
                    )
                    evidence = checks(
                        api,
                        root,
                        cfg,
                        req["control_evidence"],
                        "wb.managed-parking-control.v1",
                        {
                            "profile_id": p["profile_id"],
                            "activation": p["activation"],
                            "shutdown": op["operation"],
                            "operation": control["operation"],
                            "thread": p["main"],
                            "turn": control["result"]["turn"],
                            "ordinary_writes_fenced": True,
                        },
                    )
                    require(evidence.get("readbacks"), "Control-turn correlation evidence required")
                    for ref in evidence["readbacks"]:
                        pinned(api, root, cfg, ref)
                    control["state"] = "PARKING_CONTROL"
                    op["control_operation"] = control["operation"]
                p.update(phase="QUIESCING", shutdown=op["operation"])
        elif kind in ("inventory", "consent", "cancel", "finalize"):
            require(operator, "Shutdown operator required")
            op = operation(p, principal, req["operation"])
            if op["kind"] == "park-begin" and op["state"] == "CANCELLED":
                if kind == "cancel" and op.get("cancel_digest") == digest(req):
                    return visible(op)
                if kind == "consent" and op["decisions"].get(req.get("revision")) == {
                    "answer": req.get("confirmation"),
                    "children": req.get("children"),
                    "approved": req.get("approved"),
                }:
                    return visible(op)
            require(
                op["kind"] == "park-begin"
                and op["activation"] == p["activation"]
                and p["shutdown"] == op["operation"],
                "Shutdown identity differs",
            )
            if kind == "inventory":
                inv = inventory(p)
                revision = digest([op["operation"], p["activation"], inv])
                op["displayed"] = {"revision": revision, "inventory": inv}
                persist(api, root, cfg, data)
                return {
                    **op["displayed"],
                    "phase": p["phase"],
                    "operation": op["operation"],
                    "native_state": "UNKNOWN",
                }
            if kind == "consent":
                shown = op.get("displayed", {})
                revision = req["revision"]
                reply = {
                    "answer": words(req["confirmation"]),
                    "children": req["children"],
                    "approved": req["approved"],
                }
                previous = op["decisions"].get(revision)
                if previous is not None:
                    require(previous == reply, "Decision already recorded for this inventory")
                    return visible(op)
                require(
                    p["phase"] in ("QUIESCING", "DRAINING")
                    and revision == shown.get("revision")
                    and shown["inventory"] == inventory(p),
                    "Display the current inventory before consent",
                )
                targets = reply["children"]
                require(
                    type(reply["approved"]) is bool
                    and isinstance(targets, list)
                    and len(targets) == len(set(targets))
                    and targets
                    and set(targets) <= shown["inventory"]["children"].keys(),
                    "Consent must identify displayed targets",
                )
                op["decisions"][revision] = reply
                if reply["approved"]:
                    for target in targets:
                        op["approved"][target] = digest(shown["inventory"]["children"][target])
                    p["phase"] = op["state"] = "DRAINING"
                else:
                    require(
                        not op.get("approved"),
                        "After partial consent use explicit cancel and reconcile prior effects",
                    )
                    if (
                        op.get("control_operation")
                        and p["operations"][op["control_operation"]]["state"] == "PARKING_CONTROL"
                    ):
                        p["operations"][op["control_operation"]]["state"] = "ACCEPTED"
                    p.update(phase="OPEN", shutdown=None)
                    op["state"] = "CANCELLED"
            elif kind == "cancel":
                if p["phase"] == "PARKED":
                    return visible(op)
                words(req["confirmation"])
                require(
                    p["phase"] in ("QUIESCING", "DRAINING"),
                    "Final packet already in progress; recover that operation",
                )
                require(
                    not any(b["state"] == "RETIRING" for b in p["threads"].values())
                    and not any(o["state"] == "EXECUTING" for o in outstanding(p)),
                    "Resolve uncertain effects before reopening",
                )
                op["state"] = "CANCELLED"
                op["cancel_digest"] = digest(req)
                if (
                    op.get("control_operation")
                    and p["operations"][op["control_operation"]]["state"] == "PARKING_CONTROL"
                ):
                    p["operations"][op["control_operation"]]["state"] = "ACCEPTED"
                p.update(phase="OPEN", shutdown=None)
            elif kind == "finalize":
                if p["phase"] == "PARKED":
                    require(
                        op["final_digest"] == digest(req) and p["head"] == current_head(api, root, cfg, name),
                        "Parked head or request changed",
                    )
                    return visible(op)
                require(
                    not inventory(p)["children"] and not outstanding(p),
                    "Outstanding Sub, reservation, or Main work blocks Parking",
                )
                for child in p["threads"].values():
                    if child["role"] == "Sub" and child["activation"] == p["activation"]:
                        retirement = p["operations"][child["retirement"]]
                        settled_artifact(api, root, cfg, p, child, retirement, retirement["evidence"])
                if "journal" not in op:
                    op["final_digest"] = digest(req)
                    packet_plan(api, root, cfg, data, name, p, req, op, True)
                require(op["final_digest"] == digest(req), "Finalization inputs changed")
                finish_packet(api, root, cfg, data, name, p, op, True)
        elif kind in ("retire-begin", "retire-finish"):
            if kind == "retire-begin":
                allowed(grant, "retire", req["endpoint"])
                op, new = fresh(data, p, principal, kind, req, "RETIRING")
                if new:
                    source(p, req)
                    b = p["threads"].get(req["thread"], {})
                    require(
                        b.get("role") == "Sub"
                        and b["activation"] == p["activation"]
                        and b["state"] == "ACTIVE"
                        and b["session"] == req["session"]
                        and b["endpoint"] == req["endpoint"],
                        "Sub retirement identity differs",
                    )
                    if p["phase"] == "OPEN":
                        require(b["principal"] == principal or operator, "Sub retirement unavailable")
                    else:
                        shutdown = p["operations"][p["shutdown"]]
                        row = inventory(p)["children"][b["operation"]]
                        require(
                            operator
                            and p["phase"] == "DRAINING"
                            and req.get("shutdown") == p["shutdown"]
                            and shutdown["approved"].get(b["operation"]) == digest(row),
                            "Identified Sub Parking requires current consent",
                        )
                    op.update(
                        confirmation=words(req["confirmation"]),
                        thread=b["thread"],
                        session=b["session"],
                        endpoint=b["endpoint"],
                        work_dir=b["work_dir"],
                        outstanding_operations=[
                            visible(o) for o in outstanding(p) if o.get("thread") == b["thread"]
                        ],
                    )
                    if p["phase"] == "DRAINING":
                        op["shutdown"] = p["shutdown"]
                    b["state"] = "RETIRING"
                if op.get("observation"):
                    confirm_observation(api, root, cfg, p, spec, op)
                op["outstanding_operations"] = [
                    visible(o) for o in outstanding(p) if o.get("thread") == op["thread"]
                ]
            else:
                op = operation(p, principal, req["operation"])
                allowed(grant, "retire", op["endpoint"])
                require(op["kind"] == "retire-begin", "Retirement operation required")
                if op["state"] in ("RETIRED", "AWAITING_PARENT"):
                    require(req["evidence"] == op["evidence"], "Retirement evidence changed")
                    return visible(op)
                b = p["threads"][op["thread"]]
                require(
                    b["state"] == "RETIRING"
                    and not any(o.get("thread") == b["thread"] for o in outstanding(p)),
                    "Sub work outstanding",
                )
                retirement_scope(p, b, op)
                settled_artifact(api, root, cfg, p, b, op, req["evidence"])
                if "parent" in b:
                    freeze_return(api, root, cfg, p, b, op, spec)
                    b["state"] = op["state"] = "AWAITING_PARENT"
                else:
                    b["state"] = op["state"] = "RETIRED"
                b["retirement"] = op["operation"]
                op["evidence"] = req["evidence"]
        elif kind == "write":
            allowed(grant, "write", req["endpoint"])
            verify_open(api, root, cfg, data, name, p)
            b = binding(p, principal, req)
            eligible_history(grant, b)
            require(b["role"] == "Sub", "Scoped write requires an active Sub")
            qualification(api, root, cfg, spec, b["endpoint"])
            op, new = fresh(data, p, principal, kind, req, "PREPARED")
            target = location(api, root, cfg, req["path"])
            area = location(api, root, cfg, b["work_dir"])
            require(".broker" not in target.relative_to(root).parts, "Broker evidence has a separate writer")
            if area not in target.parents:
                require(
                    req["path"] in grant.get("project_files", {}).get(b["thread"], []),
                    "No project file assignment",
                )
                require(
                    any(
                        location(api, root, cfg, directory) in target.parents
                        for directory in spec.get("project_roots", [])
                    ),
                    "Outside configured project document roots",
                )
                private = [
                    root / v
                    for v in (
                        ".codex",
                        cfg["profiles_root"],
                        cfg["registry"],
                        cfg["bindings"],
                        cfg["state_root"],
                        cfg["managed_policy"],
                        cfg["runtime_work_root"],
                        p["owner"],
                    )
                ]
                require(
                    not any(
                        target == path or path in target.parents or target in path.parents for path in private
                    ),
                    "Project assignment overlaps a protected owner",
                )
                require(
                    not any(
                        location(api, root, cfg, row["entry"]).parent in target.parents
                        for row in api.profiles(root, cfg).values()
                    ),
                    "Project assignment overlaps a registered owner",
                )
            content = req["text"]
            require(
                isinstance(content, str) and len(content.encode()) <= 1 << 20 and "expected_sha256" in req,
                "Bounded text and prior edition required",
            )
            old = sha(regular(target)) if target.exists() else None
            expected = req["expected_sha256"]
            wanted = sha(content.encode())
            if op["state"] == "SETTLED":
                return visible(op)
            if new:
                require(expected == old, "Document edition changed")
                op.update(
                    thread=b["thread"],
                    session=b["session"],
                    endpoint=b["endpoint"],
                    target=req["path"],
                    before=expected,
                    after=wanted,
                )
                persist(api, root, cfg, data)
            require(old in (expected, wanted), "Divergent partial write; retain and reconcile")
            if old != wanted:
                api.atomic(target, content)
            require(sha(regular(target)) == wanted, "Document write readback differs")
            op.update(state="SETTLED", result={"path": req["path"], "sha256": wanted})
        elif kind == "reconcile-write":
            op = operation(p, principal, req["operation"])
            allowed(grant, "lookup", op.get("endpoint"))
            require(op["kind"] == "write", "Scoped document-write operation required")
            if op["state"] != "PREPARED":
                return visible(op)
            file = location(api, root, cfg, op["target"])
            observed = sha(regular(file)) if file.exists() else None
            if observed == op["after"]:
                op.update(state="SETTLED", result={"path": op["target"], "sha256": observed})
            else:
                require(observed == op["before"], "Divergent document edition; preserve and reconcile")
                op.update(state="CANCELLED")
        elif kind == "checkpoint":
            allowed(grant, "write", req["endpoint"])
            op, new = fresh(data, p, principal, kind, req, "PREPARED")
            if op["state"] == "SAVED":
                return visible(op)
            if new:
                verify_open(api, root, cfg, data, name, p)
                b = binding(p, principal, req)
                require(
                    b["role"] == "Main"
                    and not any(o["kind"] == "checkpoint" and o is not op for o in outstanding(p)),
                    "Canonical checkpoint requires the Main writer",
                )
                packet_plan(api, root, cfg, data, name, p, req, op, False)
            finish_packet(api, root, cfg, data, name, p, op, False)
        else:
            raise ValueError("Unsupported managed lifecycle operation")
        persist(api, root, cfg, data)
        return visible(op)


def native_result(api, op, result):
    require(isinstance(result, dict), "Missing attributable native effect readback")
    if op["kind"] == "reserve":
        require(
            set(result) == {"thread", "session"}
            and api.THREAD.fullmatch(result["thread"])
            and token(result["session"]),
            "Invalid native allocation readback",
        )
    else:
        require(
            "turn" in result
            and set(result) <= {"turn", "thread", "session"}
            and token(result["turn"])
            and result.get("thread", op["thread"]) == op["thread"]
            and result.get("session", op["session"]) == op["session"],
            "Invalid native submission readback",
        )


def effect(api, root, cfg, name, principal, key, callback, *, requesting_scope=None, parent_input=False):
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        p = table(data).get(name)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        require(
            p and workspace == p["workspace_id"] and spec["profile_id"] == p["profile_id"],
            "Managed Profile identity differs",
        )
        op = operation(p, principal, key)
        require(op["kind"] in ("reserve", "submit"), "Operation has no external dispatch")
        allowed(grant, "connect" if op["kind"] == "reserve" else "submit", op["endpoint"])
        if op["state"] not in ("RESERVED", "PREPARED"):
            return visible(op)
        if op.get("parking_intake"):
            require(parent_input, "Use the qualified Parking intake carrier")
            parking_intake(api, root, cfg, data, name, p, spec, principal, op)
        else:
            verify_open(api, root, cfg, data, name, p)
        source(p, op)
        eligible_history(grant, op)
        qualification(api, root, cfg, spec, op["endpoint"])
        if requesting_scope is not None:
            parent = binding(p, principal, requesting_scope)
            require(parent["role"] == "Sub" and parent["endpoint"] == op["endpoint"]
                    and parent["activation"] == op["activation"], "Different requesting notebook scope")
            eligible_history(grant, parent)
            allowed(grant, "submit", parent["endpoint"])
        if op["kind"] == "submit":
            check_main_dialogue(p, binding(p, principal, op), spec, grant)
        else:
            check_main_dialogue(p, op, spec, grant)
            require(location(api, root, cfg, op["work_dir"]).is_dir(), "Reserved work directory unavailable")
        batch = []
        if parent_input:
            require(op["kind"] == "submit" and op["thread"] == p["main"] and principal in spec["operators"],
                    "Return delivery requires the designated Main")
            batch = return_batch(api, root, cfg, p, spec, op)
            require(not op.get("parking_intake") or batch, "No released return for this Parking intake")
        op["state"] = "EXECUTING"
        persist(api, root, cfg, data)
        result = callback(batch) if parent_input else callback()
        native_result(api, op, result)
        op.update(state="ACCEPTED", result=result)
        persist(api, root, cfg, data)
        return visible(op)


@contextmanager
def bound_guard(api, root, cfg, name, principal, req, right):
    require(right in ("connect", "submit", "write", "status"), "Unknown managed binding right")
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        p = table(data).get(name)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        require(
            p and p["workspace_id"] == workspace and p["profile_id"] == spec["profile_id"],
            "Managed Profile identity differs",
        )
        verify_open(api, root, cfg, data, name, p)
        b = binding(p, principal, req)
        eligible_history(grant, b)
        check_main_dialogue(p, b, spec, grant)
        allowed(grant, right, b["endpoint"])
        qualification(api, root, cfg, spec, b["endpoint"])
        yield dict(b, workspace_id=workspace, profile_id=p["profile_id"])


@contextmanager
def result_guard(api, root, cfg, name, principal, req, key):
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        p = table(data).get(name)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        require(p and p["workspace_id"] == workspace and p["profile_id"] == spec["profile_id"],
                "Managed Profile identity differs")
        op = operation(p, principal, key)
        b = p["threads"].get(req.get("thread"))
        keys = ("activation", "thread", "session", "endpoint")
        require(op["kind"] == "submit" and op["state"] == "SETTLED" and b and b["role"] == "Sub"
                and b["principal"] == principal and all(req.get(k) == op.get(k) == b.get(k) for k in keys),
                "Completed result belongs to a different study or operation")
        allowed(grant, "lookup", b["endpoint"])
        allowed(grant, "submit", b["endpoint"])
        eligible_history(grant, b)
        check_main_dialogue(p, b, spec, grant)
        yield dict(b, profile=name, workspace_id=workspace, profile_id=p["profile_id"])


@contextmanager
def affiliation_guard(api, root, cfg, name, principal, activation, endpoint):
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        p = table(data).get(name)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        require(p and p["workspace_id"] == workspace and p["profile_id"] == spec["profile_id"],
                "Managed Profile identity differs")
        require(type(activation) is int and activation == p["activation"], "Profile activation changed")
        verify_open(api, root, cfg, data, name, p)
        allowed(grant, "manage-affiliations", endpoint)
        qualification(api, root, cfg, spec, endpoint)
        yield dict(workspace_id=workspace, profile_id=p["profile_id"], activation=activation, thread=p["main"])


@contextmanager
def settlement_guard(api, root, cfg, name, principal, key):
    with api.locked(root, cfg):
        data = api.bindings(root, cfg)
        p = table(data).get(name)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        require(
            p and p["workspace_id"] == workspace and p["profile_id"] == spec["profile_id"],
            "Managed Profile identity differs",
        )
        op = operation(p, principal, key)
        allowed(grant, "lookup", op.get("endpoint"))
        require(
            op["kind"] in ("reserve", "submit")
            and op["state"] in ("EXECUTING", "ACCEPTED", "REGISTERED", "SETTLED", "CANCELLED"),
            "No dispatched operation to reconcile",
        )
        yield dict(
            visible(op),
            workspace_id=workspace,
            profile_id=p["profile_id"],
            payload_sha256=op.get("payload_sha256"),
        )


def retirement_scope(p, b, op):
    if p["phase"] == "OPEN":
        return
    require(p["phase"] == "DRAINING" and p["shutdown"], "Shutdown consent pending")
    if op.get("shutdown") != p["shutdown"]:
        shut = p["operations"][p["shutdown"]]
        row = inventory(p)["children"][b["operation"]]
        require(
            shut["approved"].get(b["operation"]) == digest(row),
            "Current identified-child consent required for retirement",
        )


@contextmanager
def retirement_guard(api, root, cfg, name, principal, key):
    with api.locked(root, cfg):
        p = table(api.bindings(root, cfg)).get(name)
        workspace, spec, grant = policy(api, root, cfg, name, principal)
        require(
            p and workspace == p["workspace_id"] and spec["profile_id"] == p["profile_id"],
            "Managed Profile identity differs",
        )
        op = operation(p, principal, key)
        allowed(grant, "retire", op.get("endpoint"))
        require(
            op["kind"] == "retire-begin"
            and op["state"] == "RETIRING"
            and op["activation"] == p["activation"],
            "No eligible retiring Sub",
        )
        b = p["threads"][op["thread"]]
        require(
            b["state"] == "RETIRING" and not any(o.get("thread") == b["thread"] for o in outstanding(p)),
            "Work remains to settle before the native retirement",
        )
        require(
            b["principal"] == principal or principal in spec["operators"],
            "Current retirement authority unavailable",
        )
        retirement_scope(p, b, op)
        qualification(api, root, cfg, spec, b["endpoint"])
        yield dict(b, workspace_id=workspace, profile_id=p["profile_id"])
