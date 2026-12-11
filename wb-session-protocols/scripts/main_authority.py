"""Profile-level Main designation and local handoff admission."""

import hashlib
import json
import os
from uuid import UUID


SLOTS = "ordinary_main_v1"
OPERATIONS = "ordinary_main_operations_v1"


def enabled(config):
    value = config.get("single_main", False)
    if type(value) is not bool:
        raise ValueError("Invalid single_main configuration")
    return value


def operation_id(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("An exact operation UUID is required")
    return value


def command_enrollment(api, root, config, profile):
    entry = config.get("command_affiliations", {}).get(profile)
    if entry is None:
        return None
    enrollment = json.loads(api.local(root, entry, config, exists=True).read_bytes())
    if (enrollment.get("schema") != "wb.command-affiliation-enrollment.v1"
            or enrollment.get("scope") != "workbench-commands" or enrollment.get("profile") != profile):
        raise ValueError("Invalid command Main enrollment")
    return enrollment


def slot(api, root, config, data, profile):
    """Read either the ordinary owner or the explicitly configured command owner."""
    row = data.get(SLOTS, {}).get(profile)
    command = command_enrollment(api, root, config, profile)
    if command is not None:
        if row is not None:
            raise ValueError("Competing ordinary and command Main registrations")
        row = dict(thread=command["main"], session=command["main"], activation=command.get("activation", 1),
                   binding_sha256=command["binding_sha256"], route="command")
    if row is None:
        return None
    if row.get("phase") == "VACANT":
        if type(row.get("activation")) is not int or row["activation"] < 1:
            raise ValueError("Invalid vacant Main activation")
        return None
    thread, activation = row["thread"], row["activation"]
    registered = api.profiles(root, config).get(profile, {})
    binding = data.get("bindings", {}).get(thread)
    if (not api.THREAD.fullmatch(thread) or row["session"] != thread
            or type(activation) is not int or activation < 1
            or not registered or registered.get("kind") or not binding
            or binding.get("profile") != profile or not binding.get("confirmation")
            or api.binding_digest(binding) != row["binding_sha256"]):
        raise ValueError("Main registration differs from the confirmed Profile binding")
    return row


def designation(api, binding, thread, activation):
    return {"role": "Main", "route": "ordinary", "thread": thread, "session": thread,
            "activation": activation, "binding_sha256": api.binding_digest(binding)}


def required(config, data, profile):
    legacy = config.get("single_main_legacy_profiles", [])
    if not isinstance(legacy, list) or not all(isinstance(item, str) for item in legacy):
        raise ValueError("Invalid single_main_legacy_profiles configuration")
    return ((enabled(config) and profile not in legacy) or profile in data.get(SLOTS, {})
            or profile in config.get("command_affiliations", {}))


def current(api, root, config, data, profile):
    row = slot(api, root, config, data, profile)
    if row is None and required(config, data, profile):
        raise ValueError("Main requires an explicit designation of a confirmed Thread")
    return row


def require_writer(api, root, config, profile, thread, data=None):
    if data is None:
        data = api.bindings(root, config)
    if api.profiles(root, config).get(profile, {}).get("kind"):
        return
    row = current(api, root, config, data, profile)
    if row is not None and row["thread"] != thread:
        raise ValueError("Thread lacks current Main authority. Reenter the Profile's designated Main.")


def target(row, profile, state="MAIN"):
    return {key: row[key] for key in ("thread", "session", "activation", "route")} | {
        "state": state, "profile": profile, "native_state": "UNKNOWN",
    }


def during_selection(api, root, config, data, profile, thread):
    row = slot(api, root, config, data, profile)
    if row:
        if row["thread"] != thread:
            return target(row, profile, "REUSE_MAIN")
        return None
    if required(config, data, profile) and any(
        item.get("profile") == profile and item.get("confirmation")
        for item in data.get("bindings", {}).values()
    ):
        raise ValueError("Existing bindings require an explicit Main designation before entry")
    return None


def register_selection(api, config, data, profile, thread, binding):
    if required(config, data, profile):
        rows = data.setdefault(SLOTS, {})
        previous = rows.get(profile, {})
        if previous and previous.get("phase") != "VACANT":
            raise ValueError("Main selection already exists")
        rows[profile] = designation(api, binding, thread, previous.get("activation", 0) + 1)


def release_selection(api, root, config, data, profile, thread):
    row = slot(api, root, config, data, profile)
    if row is None:
        return
    if row["thread"] != thread or row["route"] != "ordinary":
        raise ValueError("Switch requires current ordinary Main authority")
    data[SLOTS][profile] = {"phase": "VACANT", "activation": row["activation"]}


def designate(api, root, config, profile, thread, confirmation, operation, expected, receipt,
              admit_fresh=False):
    """Adopt legacy membership or explicitly replace an ordinary Main after Parking."""
    operation_id(operation)
    if not api.NAME.fullmatch(profile) or not api.THREAD.fullmatch(thread) or not confirmation.strip():
        raise ValueError("Explicit Profile and Main confirmation is required")
    if expected is not None and expected < 1:
        raise ValueError("Expected activation must be positive")
    with api.locked(root, config):
        api.require_legacy(root, config, profile, thread)
        data = api.bindings(root, config)
        operations = data.setdefault(OPERATIONS, {})
        identity = dict(profile=profile, thread=thread, confirmation=confirmation,
                        expected_activation=expected, receipt=receipt, admit_fresh=admit_fresh)
        if operation in operations:
            original = operations[operation]
            if original["identity"] != identity:
                raise ValueError("Main designation operation already has different data")
            return original["result"]
        entry = api.profiles(root, config).get(profile, {})
        if (not enabled(config) or not entry or entry.get("kind")
                or profile in config.get("command_affiliations", {})):
            raise ValueError("This Profile requires its own lifecycle operator for Main designation")
        binding = api.bound(root, config, thread)
        if binding and binding["profile"] != profile:
            raise ValueError("Designate an explicitly confirmed bound Thread")
        old = slot(api, root, config, data, profile)
        if any(intent.get("from_binding", {}).get("profile") == profile or intent.get("profile") == profile
               for intent in data.get("pending_profile_transitions", {}).values()):
            raise ValueError("Reconcile pending Profile transitions before Main designation")
        if old is not None:
            if old["activation"] != expected or not receipt or thread == old["thread"]:
                raise ValueError("Replacement requires the current activation, a different bound Thread and checked Parking")
            recovery = api.profile_recovery(root, config, profile)
            if recovery.get("receipt_path") != receipt or recovery.get("record_state") != "PARKED":
                raise ValueError("Replacement requires the current Main's latest verified Parking")
            parked = json.loads(api.local(root, receipt, config, exists=True).read_bytes())
            if (parked.get("thread_id") != old["thread"]
                    or parked.get("binding_sha256") != old["binding_sha256"]
                    or parked.get("main_activation") != old["activation"]
                    or parked.get("ui_closure", {}).get("requested") is not True):
                raise ValueError("Parking does not release the current Main activation")
        elif expected is not None or receipt is not None:
            raise ValueError("A first designation has no predecessor activation or receipt")
        if binding is None:
            if (not admit_fresh or old is None or thread in data.get("bindings", {})
                    or thread in api.runtime_sessions(data)
                    or os.environ.get("CODEX_THREAD_ID") != thread
                    or os.environ.get("CODEX_SESSION_ID") != thread
                    or api.transition_history(data, thread)):
                raise ValueError("Designate an existing binding or explicitly admit the current fresh native Thread")
            binding = {"profile": profile, "confirmation": confirmation, "confirmed_at_utc": api.now(),
                       "source": "explicit parked Main replacement", "activation_id": operation}
            data.setdefault("bindings", {})[thread] = binding
        elif admit_fresh:
            raise ValueError("The chosen Thread already has a confirmed binding")
        previous = data.get(SLOTS, {}).get(profile, {})
        row = designation(api, binding, thread, previous.get("activation", 0) + 1)
        result = target(row, profile)
        operations[operation] = {"identity": identity, "result": result}
        data.setdefault(SLOTS, {})[profile] = row
        api.write_json(api.local(root, config["bindings"], config), data)
        return result


def confirmed_caller(api, root, config, data, thread):
    binding = api.bound(root, config, thread)
    if not binding:
        raise ValueError("Handoff requires a confirmed caller Thread")
    name = binding["profile"]
    api.require_legacy(root, config, name, thread)
    row = current(api, root, config, data, name)
    if row is None or row["thread"] != thread:
        raise ValueError("Handoff requires the current Main of the caller's Profile")
    require_open(api, root, config, name, row)
    return name, row


def require_open(api, root, config, profile, row):
    if row["route"] == "command":
        enrollment = command_enrollment(api, root, config, profile)
        if (enrollment["main"] != row["thread"] or enrollment.get("activation", 1) != row["activation"]
                or api.command_main_status(root, config, profile, enrollment, True)["phase"] != "OPEN"):
            raise ValueError("Command Main is closed to new handoffs")


def handoff(api, root, config, action, thread, operation, profile=None, body_file=None):
    operation_id(operation)
    if (not thread or os.environ.get("CODEX_THREAD_ID") != thread
            or os.environ.get("CODEX_SESSION_ID") != thread):
        raise ValueError("Handoff requires the current local native Thread and Session")
    with api.locked(root, config):
        data = api.bindings(root, config)
        caller, source = confirmed_caller(api, root, config, data, thread)
        path = api.local(root, config["state_root"] + "/main-handoffs/" + operation + ".json", config)
        row = json.loads(path.read_bytes()) if path.exists() else None
        if action == "offer":
            api.require_legacy(root, config, profile=profile)
            if profile == caller:
                raise ValueError("Select a different receiving Profile")
            with api.local(root, body_file, config, exists=True).open("rb") as stream:
                raw = stream.read(32_769)
            if not raw.strip() or len(raw) > 32_768:
                raise ValueError("Expected bounded UTF-8 handoff text")
            body = raw.decode("utf-8")
            digest = hashlib.sha256(raw).hexdigest()
            if row:
                if (row["source"] != target(source, caller) or row["destination"]["profile"] != profile
                        or row["body_sha256"] != digest):
                    raise ValueError("Handoff operation already has different data")
            else:
                destination = current(api, root, config, data, profile)
                if destination is None:
                    raise ValueError("Receiving Profile has no qualified Main")
                require_open(api, root, config, profile, destination)
                row = {"source": target(source, caller), "destination": target(destination, profile),
                       "body_sha256": digest, "body": body, "state": "OFFERED"}
                api.write_json(path, row)
        elif row is None:
            raise ValueError("Unknown handoff operation")
        elif action == "redeem":
            if row["destination"] != target(source, caller):
                raise ValueError("Handoff destination activation changed")
            sender = row["source"]
            live = current(api, root, config, data, sender["profile"])
            if live is None or target(live, sender["profile"]) != sender:
                raise ValueError("Handoff sender activation changed")
            require_open(api, root, config, sender["profile"], live)
            if row["state"] != "OFFERED":
                raise ValueError("Handoff already admitted; inspect the original receipt")
            row["state"] = "ADMITTED"
            api.write_json(path, row)
            return {"operation": operation, **row}
        elif target(source, caller) not in (row["source"], row["destination"]):
            raise ValueError("Handoff receipt is outside the current Main scope")
        return {"operation": operation, **{key: value for key, value in row.items() if key != "body"}}
