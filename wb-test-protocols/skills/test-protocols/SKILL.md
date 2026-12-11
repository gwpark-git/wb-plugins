---
name: test-protocols
description: "Design or revise behavior-based unit and boundary tests, demonstrate defect detection, and link verification claims to source-pinned logs. Use for test-method extraction, ineffective suites and release-evidence preparation."
---

# Test protocols

Before applying this skill, read [the protocol](../../references/protocol.org)
in full. For a requested adversarial review, also read
[the inspector procedure](../../references/inspector.org). Read
[the evidence contract](../../references/evidence.org) before using the optional
checker. Open these sources explicitly; links do not load them. Missing required
material limits dependent work, while independent authorized work can continue.

Start from the user's current behavior and action scope. Historical reports are
evidence, not new authorization. Preserve consumer exclusions and private records.
Do not run package examples, install dependencies, change hooks, publish logs or
alter production configuration solely because this skill contains instructions.

Decompose by independent observable contract and failure cause. Keep rejection
and absence of forbidden side effects together when they establish one contract.
Do not split assertions or duplicate cases to inflate a count. Write an oracle
that can fail on an incorrect implementation; identify what its mocks hide.

For material/high-risk contracts, check a passing baseline and a narrow plausible
fault with the same oracle. A syntax/import/harness error is not defect detection.
Separate unit/fixture evidence from native/model behavior and user confirmation.
Pin the actual executed snapshot, command, environment, outcome and retained log.

Delegate complementary designers and a separate skeptical inspector when the
user requests agents or the applicable instructions authorize them. Otherwise
perform a labelled same-agent review; do not invent independent review or spawn
a standing panel for routine edits. Preserve objections and replies, not hidden
reasoning. Reviewer agreement grants no user approval or release certification.

Use the optional local checker only for declared evidence consistency/integrity.
Its `CONSISTENT` result does not establish semantic correctness, factual truth of
attestations, actual execution, release readiness or permission to publish.
Report checked behaviors, evidence paths, a brief summary and material gaps.
Test totals may be an inventory; they are never the completion argument.

For a logical refactoring case comparing a prior claim with current pins, use the optional shadow validity comparison in [the evidence contract](../../references/evidence.org). A reuse candidate leaves the existing required tests and independent acceptance in force.
