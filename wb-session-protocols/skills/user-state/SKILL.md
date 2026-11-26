---
name: user-state
description: Assess input recency for a confirmed Profile and select bounded internal-test notification or approval requirements using an explicit scoped policy.
---

# Profile user-state and test discretion

Read [the user-state contract](../../USER_STATE.org) before using the helper. Supply actual timestamp metadata for the confirmed Profile and the existing scoped authorization; do not scan unrelated conversations or infer attention from a label.

Use `scripts/user_state.py --metadata PATH --policy PATH --expected-seconds N --role P-FEM` from this package. The helper reports a suggested action without running tests, sleeping, saving state, polling, or installing hooks. Re-evaluate when user input, scope or the estimate changes. Role policy can narrow the global budget and cannot approve a release or missing scientific choice. `ASK` remains pending when an actual answer is required; elapsed time is never consent.

On real Parking, account for task-owned Agent Profile and profiling jobs before the installed Session lifecycle's checked save/park. A source capability is not an installed update.
