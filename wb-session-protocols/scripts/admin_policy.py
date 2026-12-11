"""Apply one human-signed policy change on an independently protected local operator.

No listener, elevated launcher or trust bootstrap is installed by this module.
Use the operating system's OpenSSH verifier. Distribution consumers own their
identity, signers, route qualification, worker isolation and recovery access.
"""

import argparse
from contextlib import contextmanager, nullcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

import session_protocols as session
from managed_main_entry import checked_registration, protected_parents
from managed_sessions import DIGEST, location, regular, require, table, token

REGISTRATION = Path("/etc/wb/session-admin/registration.json")
NAMESPACE = "wb-session-management"
MAX_BYTES = 1 << 20


def parse(raw):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON field")
        return result

    value = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(value, dict), "Expected an object")
    return value


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_registration():
    # The privileged operator installs these files outside every study workspace.
    protected_parents(REGISTRATION, {0})
    metadata = REGISTRATION.lstat()
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 0
            and not metadata.st_mode & 0o022, "Invalid system operator registration")
    registration = parse(regular(REGISTRATION, MAX_BYTES))
    require(registration["schema"] == "wb.session-admin-registration.v1", "Unknown operator registration")
    checked_registration(REGISTRATION, Path(registration["workspace_root"]))
    return registration


def verify_human(registration, root, raw, signature):
    signer = Path(registration["allowed_signers"])
    checked_registration(signer, root)
    # Provision this pin after wb-user-profile inspect --confirmation-source.
    # Check its continued identity and authority for every operation, including retries.
    identity = Path(registration["user_profile"])
    checked_registration(identity, root)
    profile_bytes = regular(identity, 65536)
    require(sha(profile_bytes) == registration["user_profile_sha256"], "User Profile revision changed")
    user = parse(profile_bytes)
    admin = registration["admin"]
    require(isinstance(admin, str) and re.fullmatch(r"user-[A-Za-z0-9_-]+", admin)
            and user["schema"] == "wb.user-profile.v1"
            and user["account"] == {"user_id": admin, "participant_type": "human",
                                    "status": "enabled", "administrative_authority": "highest"}
            and user["bootstrap"].get("confirmed") is True
            and user["bootstrap"].get("confirmed_by") == admin
            and user["bootstrap"].get("actor_type") == "human", "Enabled human Admin required")
    # Pass a private snapshot to ssh-keygen so the verified bytes cannot change.
    with tempfile.TemporaryDirectory() as tmp:
        sig = Path(tmp) / "decision.sig"
        sig.write_bytes(signature)
        check = subprocess.run(
            ["/usr/bin/ssh-keygen", "-Y", "verify", "-f", str(signer),
             "-I", admin, "-n", NAMESPACE, "-s", str(sig)],
            input=raw, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
        )
    require(check.returncode == 0, "Human Admin signature unavailable or invalid")
    return admin


@contextmanager
def affiliation_fence(path):
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        mode = os.fstat(fd)
        require(stat.S_ISREG(mode.st_mode) and mode.st_nlink == 1 and not mode.st_mode & 0o077
                and mode.st_uid in (0, os.geteuid()), "Invalid affiliation policy lock")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def session_change(doc, profile, replacement, enrolled):
    required = {"profile_id", "operators", "grants", "qualification"}
    require(isinstance(replacement, dict) and required <= replacement.keys() <= required | {"project_roots"},
            "Invalid Session policy fields")
    profile_id = token(replacement["profile_id"])
    for name, row in enrolled.items():
        require((name == profile) == (row["profile_id"] == profile_id),
                "Conflicting enrolled Profile identity")
        require(row["workspace_id"] == doc["workspace_id"], "Wrong enrolled workspace")
    old = doc["profiles"].get(profile)
    require(old is None or old["profile_id"] == profile_id, "Cannot change the stable Profile identity")
    require(all(name == profile or spec["profile_id"] != profile_id for name, spec in doc["profiles"].items()),
            "Profile identity already assigned")
    require(isinstance(replacement["operators"], list) and isinstance(replacement["grants"], dict),
            "Expected operators and scoped grants")
    for actor in replacement["operators"]:
        token(actor)
    for actor, grant in replacement["grants"].items():
        token(actor)
        require(isinstance(grant, dict) and isinstance(grant.get("actions"), list)
                and isinstance(grant.get("endpoints"), list)
                and set(grant["actions"]) <= {"status","connect","submit","write","retire","lookup"},
                "Invalid research grant")
        for endpoint in grant["endpoints"]:
            token(endpoint)
    ref = replacement["qualification"]
    require(isinstance(ref, dict) and set(ref) == {"path", "sha256"} and isinstance(ref["path"], str)
            and DIGEST.fullmatch(ref["sha256"]), "Expected a pinned route qualification")
    doc["profiles"][profile] = replacement


def affiliation_change(doc, profile_id, replacement):
    # Each row belongs to one stable Profile. Worker operations still consult
    # OperatorAccess's current subject, required pins and operation-specific grants.
    require(isinstance(replacement, list), "Expected scoped subject rows")
    selectors = []
    for row in replacement:
        require(isinstance(row, dict) and isinstance(row.get("subject"), dict)
                and row["subject"].get("profile") == profile_id
                and {"principal", "profile", "destination"} <= row["subject"].keys()
                and isinstance(row.get("grants"), list) and isinstance(row.get("required"), list)
                and type(row.get("byte_limit")) is int and row["byte_limit"] > 0,
                "Invalid affiliation subject or different receiving Profile")
        subject = row["subject"]
        require(set(subject) <= {"principal", "profile", "destination", "activation", "sub", "caller"},
                "Unknown affiliation subject field")
        for key, value in subject.items():
            if key == "activation":
                require(type(value) is int and value > 0, "Invalid activation")
            else:
                token(value)
        for previous in selectors:
            require(any(subject[k] != previous[k] for k in subject.keys() & previous.keys()),
                    "Overlapping affiliation subjects")
        selectors.append(subject)
        for grant in row["grants"]:
            require(isinstance(grant, dict) and set(grant) == {"action", "match"}
                    and isinstance(grant["match"], dict), "Invalid affiliation grant")
            token(grant["action"])
    doc["subjects"] = [s for s in doc["subjects"] if s["subject"]["profile"] != profile_id] + replacement


def administer(registration, raw, signature):
    request = parse(raw)
    require(set(request) == {"schema","admin","workspace","workspace_root","profile","owner",
                             "operation","expected_sha256","replacement"}
            and request["schema"] == "wb.admin-policy-change.v1", "Invalid Admin operation")
    root = Path(registration["workspace_root"])
    require(root.is_absolute() and root.resolve() == root and request["workspace_root"] == str(root)
            and request["workspace"] == registration["workspace_id"], "Wrong receiving workspace")
    token(registration["workspace_id"])
    info = root.stat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            "Requires an independently protected operator workspace")
    protected_parents(root / ".operator", {0, os.geteuid()})
    actor = verify_human(registration, root, raw, signature)
    require(request["admin"] == actor, "Wrong Admin subject")
    op = token(request["operation"])
    profile = request["profile"]
    require(isinstance(profile, str) and session.NAME.fullmatch(profile), "Invalid Profile selector")
    owner = request["owner"]
    require(owner in ("session","affiliation"), "Unknown policy owner")
    real_root, cfg = session.configuration(root)
    require(real_root == root, "Select the exact configured workspace")
    with session.locked(root, cfg):
        require(cfg == session.configuration(root)[1], "Configuration changed during Admin operation")
        profiles = session.profiles(root, cfg)
        require("session_management" in profiles and profile in profiles, "Unknown management or target Profile")
        require(isinstance(cfg.get("managed_policy"), str),
                "Provision the protected Session managed_policy route before applying a decision")
        session_path = location(session, root, cfg, cfg["managed_policy"])
        # Admin policies live in explicitly designated operator-only locations.
        # Never create a policy or receipt at a caller-supplied output path.
        require(session_path == Path(registration["session_policy"]), "Unexpected Session policy owner")
        if not session_path.exists():
            require(session_path == root / ".codex" / "session-admin" / "policy.json",
                    "Bootstrap a new policy in the dedicated operator directory")
        affiliation_path = Path(registration["affiliation_policy"])
        require(affiliation_path.is_absolute() and not affiliation_path.is_relative_to(root)
                and affiliation_path.resolve() == affiliation_path, "Invalid separate Affiliation policy path")
        reserved = {session_path, affiliation_path, affiliation_path.with_name(affiliation_path.name + ".lock"),
                    REGISTRATION, Path(registration["allowed_signers"]), Path(registration["user_profile"])}
        require(len(reserved) == 6, "Overlapping administrative owner paths")
        path = session_path if owner == "session" else affiliation_path
        protected_parents(path, {0, os.geteuid()})
        with affiliation_fence(path) if owner == "affiliation" else nullcontext():
            existing = None
            if path.exists():
                mode = path.stat()
                require(mode.st_uid in (os.geteuid(),0) and not mode.st_mode & 0o077, "Unsafe owner policy")
                existing = regular(path, MAX_BYTES)
                doc = parse(existing)
            else:
                require(owner == "session", "Initialize the Affiliation owner before applying grants")
                doc = {"schema":"wb.managed-policy.v1","workspace_root":str(root),
                       "workspace_id":request["workspace"],"profiles":{}}
            if owner == "session":
                require(doc["schema"] == "wb.managed-policy.v1" and doc["workspace_root"] == str(root)
                        and doc["workspace_id"] == request["workspace"], "Different Session owner")
            else:
                require(doc["schema"] == "wb.affiliation-policy.v1" and
                        doc["workspace"] == request["workspace"], "Different Affiliation owner")
            receipts = doc.setdefault("admin_operations_v1", {})
            request_digest = sha(raw)
            prior = receipts.get(op)
            if owner == "affiliation":
                session_doc = parse(regular(session_path, MAX_BYTES))
                require(session_doc["schema"] == "wb.managed-policy.v1"
                        and session_doc["workspace_root"] == str(root)
                        and session_doc["workspace_id"] == request["workspace"], "Different Session identity")
                spec = session_doc["profiles"].get(profile)
                require(isinstance(spec, dict), "Apply the receiving Session policy first")
                profile_id = spec["profile_id"]
                effective = [r for r in doc["subjects"] if r["subject"]["profile"] == profile_id]
            else:
                effective = doc["profiles"].get(profile)
            if prior is not None:
                require(prior["request_sha256"] == request_digest, "Operation ID has a different decision")
                return dict(receipt=prior, replay=True, current_sha256=sha(existing),
                            currently_effective=(effective == request["replacement"]))
            before = sha(existing) if existing is not None else None
            require(before == request["expected_sha256"], "Stale owner policy; inspect current revision")
            if owner == "session":
                session_change(doc, profile, request["replacement"], table(session.bindings(root, cfg)))
                ref = request["replacement"]["qualification"]
                if request["replacement"]["grants"]:
                    require(sha(regular(location(session, root, cfg, ref["path"]))) == ref["sha256"],
                            "Operator qualification revision changed")
            else:
                affiliation_change(doc, profile_id, request["replacement"])
            receipt = {"operation":op,"admin":actor,"profile":profile,"owner":owner,
                       "request_sha256":request_digest,"previous_sha256":before,"applied_utc":session.now()}
            receipts[op] = receipt
            updated = (json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
            require(len(updated) <= MAX_BYTES, "Owner policy exceeds reader capacity")
            session.atomic(path, updated.decode())
            require(regular(path, MAX_BYTES) == updated, "Reconcile the original operation at its owner")
            return dict(receipt=receipt, replay=False, currently_effective=True, current_sha256=sha(updated))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decision", type=Path, required=True)
    parser.add_argument("--signature", type=Path, required=True)
    args = parser.parse_args()
    try:
        registration = read_registration()
        result = administer(registration, regular(args.decision, MAX_BYTES), regular(args.signature, 32768))
        print(json.dumps(result))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Administrative change unavailable: {error}\n")


if __name__ == "__main__":
    main()
