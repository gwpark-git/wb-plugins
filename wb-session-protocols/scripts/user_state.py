"""Classify explicit Profile input metadata and bound internal-test discretion.

Pure local decision support: no transcript discovery, timers, processes or writes.
An authorization record is an operator attestation, not authenticated consent.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path


def instant(value):
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO string")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timestamps need an explicit timezone")
    return result.astimezone(timezone.utc)


# Use observed input recency and declared missing states to derive a bounded recency classification.
def classify(metadata, now):
    if not isinstance(metadata, dict):
        raise ValueError("input metadata must be an object")
    if not isinstance(metadata.get("profile"), str) or not metadata["profile"].strip():
        raise ValueError("one confirmed Profile is required")
    last_input = instant(metadata["last_input_utc"])
    last_task = instant(metadata["last_task_utc"]) if metadata.get("last_task_utc") else None
    if last_input > now or (last_task and (last_task > now or last_task > last_input)):
        raise ValueError("future or inconsistent input metadata")
    age = (now - last_input).total_seconds()
    if metadata.get("explicit_break") is True:
        state, wt, basis = "user-inactive", 3600, "explicit_break"
    elif last_task and (now - last_task).total_seconds() <= 300:
        state, wt, basis = "user-ready", 300, "task_input_within_5min"
    elif age <= 1200:
        state, wt, basis = "user-responsive", 1200, "input_within_20min"
    elif age >= 3600:
        state, wt, basis = "user-inactive", 3600, "no_input_for_1h"
    else:
        state, wt, basis = "UNKNOWN", 1200, "20_to_60min_gap_conservative_responsive_budget"
    return {"profile": metadata["profile"], "state": state, "waiting_seconds": wt,
            "basis": basis, "last_input_utc": last_input.isoformat(), "as_of_utc": now.isoformat(),
            "input_age_seconds": age, "attention_observed": False}


# Apply the explicit role policy and expected duration to determine whether a test has a notification or approval requirement.
def decide(metadata, policy, expected_seconds, role, now):
    if not isinstance(policy, dict):
        raise ValueError("policy must be an object")
    if isinstance(expected_seconds, bool) or not math.isfinite(expected_seconds) or expected_seconds <= 0:
        raise ValueError("expected duration must be positive and finite")
    result = classify(metadata, now)
    if policy.get("profile") != result["profile"]:
        raise ValueError("policy belongs to a different Profile")
    cap = policy.get("max_test_seconds")
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not math.isfinite(cap) or cap <= 0:
        raise ValueError("a positive finite test cap is required")
    roles = policy.get("roles", {})
    if not isinstance(roles, dict):
        raise ValueError("roles must be an object")
    role_policy = roles.get(role, {})
    if not isinstance(role_policy, dict):
        raise ValueError("role policy must be an object")
    helpers = role_policy.get("max_helpers", 1)
    if type(helpers) is not int or helpers not in (0, 1):
        raise ValueError("temporary helper limit must be zero or one")
    role_cap = role_policy.get("max_seconds", cap)
    if isinstance(role_cap, bool) or not isinstance(role_cap, (int, float)) or not math.isfinite(role_cap) or role_cap <= 0:
        raise ValueError("role duration cap must be positive and finite")
    cap = min(cap, role_cap)
    # A role can narrow the global budget; it cannot manufacture new rights.
    wt = result["waiting_seconds"]
    auth = policy.get("authorization", {})
    if not isinstance(auth, dict):
        raise ValueError("authorization must be an object")
    attested = auth.get("internal_tests") is True and isinstance(auth.get("evidence"), str) and bool(auth["evidence"].strip())
    if not attested:
        action, reason = "ASK", "missing_internal_operation_authorization"
    elif policy.get("unresolved_required_approval") is True:
        action, reason = "ASK", "required_approval_remains_pending_regardless_of_elapsed_time"
    elif expected_seconds > cap:
        action, reason = "ASK", "exceeds_effective_duration_cap"
    elif expected_seconds < wt:
        action, reason = "RUN", "routine_authorized_internal_test"
    elif expected_seconds < 2 * wt:
        action, reason = "NOTIFY_AND_RUN", "authorized_test_between_wt_and_2wt"
    elif (auth.get("bounded_long_test_preapproval") is True and expected_seconds < 4 * wt):
        action, reason = "NOTIFY_AND_RUN_PREAUTHORIZED", "existing_bounded_preapproval_not_timeout_consent"
    else:
        action, reason = "ASK", "at_or_above_2wt_without_specific_bounded_preapproval"
    result.update(action=action, reason=reason, expected_seconds=expected_seconds,
                  role=role, effective_cap_seconds=cap, authorization_evidence=auth.get("evidence"),
                  helper_limit=helpers if role == "P-Profiler" else None,
                  approval_inferred_from_silence=False, enforcement="decision_support_only")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--expected-seconds", required=True, type=float)
    parser.add_argument("--role", default="P-Science")
    parser.add_argument("--now", help="Explicit aware timestamp for deterministic checks")
    args = parser.parse_args(argv)
    try:
        now = instant(args.now) if args.now else datetime.now(timezone.utc)
        result = decide(json.loads(args.metadata.read_text()), json.loads(args.policy.read_text()),
                        args.expected_seconds, args.role, now)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(2, f"user-state: {error}\n")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
