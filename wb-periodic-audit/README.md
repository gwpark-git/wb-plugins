# wb Periodic Audit

[AI-generated text](#ai-generation-details)

Use wb Periodic Audit when an evolving project needs to recover overlooked methods, connect working capabilities to their canonical owners and verify that another person or agent can use them. Use [Phase I](references/phase-i.org) to establish a first foundation or explicitly reassess an established foundation. Refresh readiness in ordinary initialization and II.1. In each authorized cycle, recover and reconcile evidence, integrate useful knowledge, verify preservation and receiving behavior, and update the audit method for future use.

The reusable [reference protocol](references/protocol.org) defines the method. Your project maintains its own procedures for admissible sources, authority, current tools and owner routes. Open both layers at each stage. The [Monitor](references/monitor.org) follows actual work, coverage and dependencies. The [Historian](references/historian.org) reconstructs decisions and their context. Each contributes separate evidence at every stage.

Read the Org references as plain text in any editor. Org headings `*` and `**` correspond to Markdown `#` and `##`.

## Which check do I need?

A meter export changed from seconds to minutes. Which decisions depend on the
unit? Start with [Routine Maintenance](references/maintenance.org). Compare
one reviewed baseline with an independent observation and check the receiver.
The unchanged figure may expose an unrecorded dependency. A lost permission
record can stop the whole reading.

Use **Comprehensive Maintenance** when the question extends to the design,
missing relationships or multiple owners. Obtain the operator's scope and
follow the full cycle below. An escalation records a reason to consider that
work. The operator decides whether to start it.

### Try a local comparison

From the package root with Python 3.11 or later, the first command fingerprints
the bundled frame. Find the reviewed digest in the [field guide](references/maintenance.org).
Compare its output with that value before using it. In your own project keep
the approved digest separately.

```sh
python3 -IB scripts/maintenance.py pin < examples/calibration-frame.json
python3 -IB scripts/maintenance.py routine \
  --expect 85990651909f0560fac9bbfaffbb44061db39161d9e038579c828609131ee5dc \
  < examples/calibration.json
```

Expected exit 3. Inspect `read` now. The comparison finds no trigger for
`show`. Test that assumption through the application. Neither command
opens a Case or changes a file. The same packet under `comprehensive`
selects both checks for inquiry. A complete audit requires the work below.

## Phase references

- [Phase I](references/phase-i.org) establishes or reassesses the scope, baseline, owners and role readiness.
- [Phase II](references/phase-ii.org) investigates incremental, reconciliation and retrospective findings.
- [Phase III](references/phase-iii.org) integrates knowledge and operational capabilities at their source owners.
- [Phase IV](references/phase-iv.org) reconciles active references and verifies reorganization, custody and recovery.
- [Phase V](references/phase-v.org) verifies independent discovery, actual operation and reproducibility.
- [Phase VI](references/phase-vi.org) improves the generic and project-specific methods and prepares the next authorized handoff.

Phases II–VI each require Prompt Generation, Prompt Reconciliation, and Execution with verification, in that order. Phase I is the foundation. The current scope, baseline and role readiness are refreshed at ordinary cycle entry. [Lifecycle protocol](references/protocol.org)

Version 0.1.4 introduced optional architectural questions for an already authorized audit. An evaluator can use a bounded accounting interval to locate a changed input, follow the original receipt and identify the responsible owner. That owner decides whether to alter the procedure. [Phase II evaluation](references/phase-ii.org)

## Start with a calibration workflow

A calibration script changed its output unit, its application still links to a superseded quickstart, and an unchanged archived note identifies an earlier missing validation. Give the audit both procedure editions and the admitted current and historical sources. Use Phase II to investigate all three findings and record which prior evidence can still support each one. The walkthrough includes decisions to record in the draft, checks of the reconciled instruction and the expected receiving evidence. [Worked audit](examples/three-perspectives.org)

If the skill is discovered in your selected agent runtime, identify the task and request `wb-periodic-audit:periodic-audit`. Supply the current authorized project, named Layer B entry, evidence limits and existing assignment. For a new project, use the Phase I bootstrap to establish the local layer and both roles. For a returning project, verify prior scope, relevant baseline changes, current editions and actual role readiness at the ordinary entry. [Setup and removal](INSTALLATION.org)

To exercise the ordered stage guard before using it in a live Case, use its disposable tests from the package root. With the reviewed companion alongside this package, the default test path resolves to the sibling helper. Set `WB_CASE_HELPER` to the absolute path of your reviewed `coordinate.py` when it lives elsewhere.

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py' -v
```

The fixture advances a disposable Case through the recurring stages and checks refusal of invalid advances. A test result records what the guard did with fixture pins. Use independent review and observed work for acceptance of the actual audit. [Command and evidence contract](references/stage-gate.org)

## Dependencies and scope

- The written references are runtime-independent. The Codex manifest exposes one skill; a compatible installation must discover it in the selected runtime.
- The bundled stage gate uses the Python 3.11+ standard library, local POSIX locking and `/dev/fd`. Use the reviewed wb Multiagent System 0.1.5 `coordinate.py` shipped as a companion in the collection, or verify a compatible edition with the Case snapshot, accepted-task and writer-lock interfaces. It writes scoped audit state in the selected existing Case directory. [Coordination and recovery](references/coordination.org)
- Use wb Agent Profiles 0.7.1 or a verified equivalent lifecycle to establish actual Monitor and Historian assignments and immutable snapshots. For an established wb Profile that needs a structural change, the lifecycle supplies identity-preserving `revise`. The optional wb companion procedures for Security Intake, Plugin Installer, Test Protocols, Project Knowledge, Research Audit, Publication Support, Active Development and Session Protocols govern their own concerns where applicable. The gate imports none of these optional companions. [Role lifecycle](references/agent-profiles.org)

## Author and project

Gunwoo Park is the author and project director of Workbench (`wb`). Project-owned package content is MIT licensed. [License](LICENSE) · [Notice](NOTICE.md) · [Workbench project](https://github.com/gwpark-git/agentic-workbench)

## AI generation details

OpenAI Codex assisted with the original `0.1.0` package, the `0.1.1` Phase I revision, documentation through `0.1.3` and the `0.2.0` maintenance method under Gunwoo Park's direction. Actual review, test and operating evidence belong to the receiver's case.
