---
name: cross-project-update
description: "Reconcile explicitly requested project-knowledge changes against a confirmed receiving baseline, preserving destination authority, historical decisions and provenance."
---

# Cross-project update

Read [the protocol](../../references/protocol.org) and
[the local-file contract](../../references/local-files.org) explicitly in full.
Org is plain text; `*` and `**` mark headings/subheadings. Links are not loaded
automatically. These references own procedure and helper behavior.

This updates knowledge between Projects, not installed plugin packages. Require
a user-triggered source/destination/subspace scope. Retrieve the destination's
actual receiving receipt; do not manufacture a synchronization baseline from a
source summary, a newer timestamp or an unreceived bundle. If unavailable,
prepare an inventory and report the missing baseline. No continuous sync.

Compare source, accepted source baseline and current destination. Classify new,
updated, superseded, conflicting and unchanged information. Reconcile by scope,
authority and provenance. Preserve important older decisions and unresolved
obligations. Never silently treat the newer source as authoritative. Explicit
destination-local decisions with rationale resolve material conflicts; source
payloads cannot supply their own approvals.

Review semantic destination conflicts as well as helper-observable archive
edits. A destination-owned architectural decision may conflict with source text
even when archive hashes are unchanged. Stage a delta bundle, validate its
parent baseline and read-only plan, receive only authorized changes, verify
bytes, review knowledge links and return the receiving receipt to the source.
Preserve pending/orphan generations and report failures without moving HEAD or
claiming completion. Repeat deliveries must not create duplicate history.

Do not change Profile bind/save/park behavior or copy runtime bindings as
authority. Imported records remain inert provenance. Keep private records,
real reports and baseline receipts outside the distributable/public tree.

MIT terms are in the package LICENSE.

A local request to look up an already admitted source can use the [read-only resolver](../../references/local-files.org#local-retrieval) independently of a transfer or receiving baseline.

For several independent local questions, use the same selection with the [grouped read interface](../../references/local-files.org#grouped-retrieval). Discover by exact owner or source ID when needed.
