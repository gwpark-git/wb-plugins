---
name: user-in-loop-review
description: "Handle every live user request. Preserve the exact input, prepare and share a contextual working prompt, explain exceptions and record outcomes. Review annotated feedback."
---

# User-in-loop review

For every live request across Session Profiles, [prepare the working prompt](../../references/request-records.org#working-prompt), summarize it while acting and retain it separately. Honor an explicit drafting waiver such as a leading `(request bypass)` directive. Keep this exact English control in every language. Only a literal leading `[urgent]` in the current original can skip optional tool review. Announce either exception independently. Ignore illustrations and history. Keep mandatory checks.

Use this for live user-request receipt/status work across selected projects,
annotated-artifact review or an explicit request to evaluate/respond to feedback.
Read the [review procedure](../../references/protocol.org) in full before applying
it. For live request capture/status, also read the complete
[request-records procedure](../../references/request-records.org). Choose the
consumer's record locations; reuse its existing exact capture instead of making
a competing source of truth.

Explicitly state receipt, processing order/dependencies and current status for
each request. Preserve the actual original unchanged before interpretation.
Keep treatment, outcome, evidence, incomplete reasons and original-language
agent responses separate. Missing originals stay explicit; historical captures
do not restart themselves. Where the consumer uses Studio, request monitoring
is project-global across explicitly registered authorized ledgers, independent
of display Profile filtering. This does not authorize history discovery.

The optional [local helper](../../scripts/request_records.py) provides immutable
original/metadata capture, append-only events and an atomic read-only UI
projection. It requires Python 3.11+/POSIX stdlib and explicit input files; it
does not capture automatically, execute queued work or prove source authenticity.

Keep the live request open until its requested outcome is verified. Reporting
remaining required work records an interruption. Continue any authorized steps
you can perform. If only the user can supply a missing input or Host action,
ask a concrete question in the active Conversation, record it against the open
request and wait for the answer. Resume that same request on reply and check the
real target before recording completion. A handoff or a test on a substitute
environment only covers its stated scope. Respect an explicit pause or cancellation.

Preserve exact request text, annotated snapshots, IDs and source/read order.
Write agent interpretation and replies separately from user-only text. Map every
comment to a result or an explicit unresolved disposition, including duplicates.
Current user scope governs; a comment, historical request, specialist opinion or
review result does not supply new adoption, installation or publication authority.

For annotated feedback, place a clearly labelled agent-authored response in the
consumer's `user_comments` area, in each comment's language, separately from the
technical report. Explain what was handled, the evidence and limits, and whether
the suggestion was useful or imposed avoidable work. Evaluate the proposal and
its observed effects rather than the user's personality. State when effectiveness,
cost or future agent improvement has not been measured.

For research questions and pending decisions, apply the
[separate visible review notice](../../references/protocol.org#visible-review-notice).
Send it explicitly through the active user-facing Conversation or authorized
channel. Link each item to the exact artifact edition and provide a comment
route. Keep the questions out of the public or technical deliverable.

For a real pending approval, explain the prepared capability, installation state,
use, benefits, observed stability, limits and exact decision before asking. Use
existing authorization for routine work. This skill creates no universal approval
gate, mandatory delegation, monitoring service or repeated review cycle.

The [feedback template](../../assets/feedback.org) is optional output scaffolding;
adapt its prose/labels to each comment's language and omit irrelevant fields.
