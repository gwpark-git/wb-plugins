---
name: agent-profiles
description: Reuse Agent Profile definitions across runtimes, inspect caller-owned instances, isolate invocation memory and consolidate completed evidence into reviewed advisory lessons.
---

# Agent Profiles

[AI-generated text](../../README.md#ai-assistance)

Use a short understandable persona name such as `P-FEM`, `P-Physics` or `P-Prompt`. Read [the lifecycle protocol](../../references/protocol.org) before creating or managing an Agent Profile. A persona is a reusable working perspective, not a credential, native agent handle or authority to change the researcher's science.

Keep each consumer's master personas, invocation instances and evidence outside this package. Use the [local helper](../../scripts/agent_profiles.py) only within the actual authorized record root, passing that consumer's excluded roots. It provides local state and memory; it does not invoke agents, observe their liveness, authenticate callers, install hooks or grant approval.

On invocation, allocate a fresh numbered instance from the current master and associate the returned ID with the caller and actual runtime agent. Load its snapshot and only relevant reference routes. Keep the same instance IDLE for useful followups; the original caller resumes that instance. New callers receive new IDs. Save bounded outcome/evidence memory before DONE. Never label a running or unaccounted job DONE.

For a consumer-authorized persona change, follow the [owner-reviewed revision procedure](../../references/protocol.org#persona-revision). Submit the expected current master version and evidence. Keep existing assignments on their snapshots and use a fresh invocation for a handoff to the revised persona.

For an independently bound Session, use its exact Session UUID as `--caller`
and the actual runtime handle as `--runtime-agent`. Use `instance-status`
with that caller, Agent Profile name and instance ID when inspecting one
invocation. Its ACTIVE, IDLE, PARKED or DONE value is the assignment lifecycle.
For an execution observation, use the selected runtime's existing observer
and match the exact caller and runtime handle. Report unknown execution
when that evidence is absent.

After all instances of a master are DONE, a finite `P-Profiler` may read `learning-input`, reconcile conflicts and submit version-pinned, evidence-linked advisory lessons. The helper rechecks state and receipts atomically. Instance archives retain their context and IDs. Learned memory never upgrades consent, source ownership, scientific verification or execution permissions. Global user-state discretion and narrower role limits are inherited from the consumer; no advisory lesson can enlarge either.

For researcher annotations followed by a request to continue, read [feedback to execution](../../references/feedback-to-execution.org). It routes to the optional `wb-user-in-loop-review` capability, preserves exact human sources, requires separate replies in the comment language and ties execution to selective verification. P-Prompt synthesis is conditional on consequential ambiguity; ordinary replies do not create extra agents. P-Communication explains readiness, use, demonstrated benefit and limits before a user-requested approval. A consumer P-Monitor may perform finite event-triggered workflow review without a watcher or new authority.

For Session Profile Parking, stop or checkpoint task-owned profiling/helper work, save instance memory and mark affected instances PARKED. Verify actual job disposition and retain the instance/runtime association in the handoff, then use the consumer's installed Session Profile save/verify/park procedure. This helper neither kills jobs nor closes Conversations; PARKED is a resumable record state and blocks master learning. Do not add hooks or a permanent profiler service merely by applying this skill.

When the researcher selects a persistent Affiliated Agent, use the [individual owner interface](../../references/affiliations.org). Recover the stable Session identity, consult the scoped roster and allocate a caller-bound assignment inside the owner fence. Verify the complete required context at the receiving worker before reporting a specialist turn. Freeze the local outcome and submit only a named, cleared, completed contribution for an individual edition. Keep ordinary Global guests on the existing lifecycle. A live source or destination withdrawal applies on the next effect.

When the user asks to bring an affiliated individual into the current Profile, use the commissioned [visiting-agent route](../../references/visits.org). Use the current Thread to discover, invite and continue the selected individuals. Return them explicitly when requested. Read the resulting individual episodes and source Profile account under their admitted audiences. A task addressed to another Profile for execution still uses the Main handoff.

For a commissioned Notebook investigation, use the notebook-aware managed or visiting route. Apply its current standing instructions within the execution Profile's authority. Consult admitted knowledge references by their supplied resource IDs and cite the edition or passage used. Preserve individual results and follow the [Notebook worker history procedure](../../references/visits.org) on a changed rule or document release.
