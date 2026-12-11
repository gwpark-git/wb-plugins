# Workbench Plugins reader guide

[AI-generated text · provenance](DOCUMENTATION_PROVENANCE.json)

Workbench plugins give your agent repeatable ways to handle tasks you would otherwise explain from scratch. Use this guide when you want to resume a project, give a specialist a defined job, check a change, or prepare work for other readers. Each package below explains what you supply and what you should see in return.

[Collection README](README.md), [Reveal.js summary](SUMMARY.html), [PDF summary](SUMMARY.pdf), [Communication Agent](COMMUNICATION.org)

## Choose and check a procedure

Start with one task. If you are returning to work tomorrow, start with [Session Protocols](#wb-session-protocols). If you want a specialist to review part of that work, add [Agent Profiles](#wb-agent-profiles). If you are reviewing draft changes with the agent, use [User-in-Loop Review](#wb-user-in-loop-review).

**One project, two kinds of Profile.** Imagine a viscosity study named **Flow study**. Its Session Profile holds the current decision about the fitting method, what was checked, and what to do next. You can open a new conversation and choose that record group. Within that conversation, assign a **P-DataReview** Agent Profile to check the units on two supplied plots. That assignment has its own scope, snapshot and findings. You can keep working on the study while the specialist’s report remains attributable to that assignment.

The examples use fictional work and names. Actual options depend on the installed edition and your workspace configuration. The technical links at the end of each section explain setup and limits.

## Trace a research operation

A Session Profile owns saved work and its handoffs. A Thread is a particular conversation. A managed Main has an identity and activation selected by the Session owner. A Sub is an execution instance with a bounded task and its own lifecycle. A Branch can retain a separate line of work under its own binding. A Branch name alone creates no managed worker. A local handoff helps the next reader recover the work. On a managed route, the owner can additionally match a returned packet to the actual recipient.

```text
researcher chooses a Profile → Session owner admits a Main and a scoped Sub
  Sub completes work → writer released → frozen return awaits the Main
  Main receives matching input → Turn completes → owner recognizes retirement

source enrolls an individual → host receives an affiliation → host invites a visitor
  visitor answers its host → explicit return sends cleared experience to the source
```

A model can choose the next question, interpret a failure and draft a handoff. The deterministic owner checks the binding, original operation, grant and receipt before it records an effect. If a reply is lost, inspect the original operation. A new submission creates a different question about state. A withdrawn grant can prevent further reads even when an old receipt exists. Only the receiver can establish what arrived. [Managed Threads](wb-session-protocols/MANAGED_THREADS.org) · [Individual registration and affiliation](wb-agent-profiles/references/affiliations.org) · [Visiting and returning](wb-agent-profiles/references/visits.org)

### Read three selected passages

From the repository root, create a temporary synthetic Org file and an owner selection. This example needs Python 3 and write access to the temporary directory. It uses no Profile, provider or index.

```sh
study=$(mktemp -d)
python3 - "$study" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
content = b"* Method\nCount each preparation once.\n* Units\nLength in nm.\n* Limits\nTwo preparations.\n"
(root / "study.org").write_bytes(content)
source = {"id": "study", "owner": "example", "path": "study.org",
          "sha256": hashlib.sha256(content).hexdigest(), "related": []}
(root / "selection.json").write_text(json.dumps(
    {"schema": "wb.knowledge-selection.v1", "sources": [source]}))
PY
python3 wb-project-knowledge/scripts/resolve_knowledge.py \
  --root "$study" --selection "$study/selection.json" --batch <<'JSON'
[{"source":"study","mode":"section","query":"Method"},{"source":"study","mode":"section","query":"Units"},{"source":"study","mode":"section","query":"Limits"}]
JSON
```

The packet contains three ordered results with their source edition and line coordinates. Change the second query to an absent heading and the two other results remain available. A partial packet exits with status 3. Editing the file changes its digest. Review it before issuing a replacement selection. For a dependent question, read the first answer before submitting the next. [Resolver contract](wb-project-knowledge/references/local-files.org)

### Recover a grouped check

Suppose the assigned specialist knows two independent checks in advance, one for units and one for the count of independent preparations. In an authorized active step, the specialist records both items in one plan and uses the controller's `check-unit` command with the operation ID and plan file. A declared prerequisite allows a dependent item to run after an expected result. The receipt carries the step, plan digest, status of each item and first error. Use `unit-result` under the same step and operation after an interrupted response. Changed inputs require a new decision. An unexpected exit, a skipped dependent item and an interrupted item have different implications for the reviewer. Select a scientific follow-up only after interpreting the observations. The package reference supplies the full Python invocation and the plan schema. [Check Unit procedure](wb-active-development/references/logical-refactoring.org)

Fresh Session Protocols 0.12.1 workspaces designate one ordinary Main. If the legacy Active Development launcher attempts to bind its specialist as a second ordinary Thread, the owner returns `REUSE_MAIN` before task delivery. Preserve the existing Main. An upgraded receiver that retained the earlier ordinary binding policy can admit that legacy assignment. Protected Main/Sub execution uses its separately enrolled broker. [Main authority](wb-session-protocols/MAIN_AUTHORITY.org) · [Active Development](wb-active-development/README.org)

### Decide what a successful check establishes

A verifier comparing a regression run first names the claim, inputs, oracle, dependencies, environment and audience. With matched evidence the shadow comparator may return `reuse-candidate`. A changed dependency or expired validity can yield `rerun`. Run the applicable checks and obtain the receiving evidence required for the claim. Two observations of one operation can document different stages of the same effect. The optional local workflow reader keeps identities and missing information visible. It cannot infer a provider charge or scientific validity from an execution record. [Evidence contract](wb-test-protocols/references/evidence.org) · [Workflow monitoring](wb-session-protocols/accounting/WORKFLOW-MONITORING.org)

## wb-session-protocols

**Source 0.12.1, Resume a workstream with its saved decisions**

Use Session Protocols when a project lasts across more than one chat. A **Session Profile** is a named set of work records for one workstream. The agent can recover its saved decisions, completed checks and next steps from the latest verified handoff. This is the workbench Profile, distinct from a chat or a sandbox connection.

- **Session Profile** answers “Which workstream and records do I need?” Choose a registered Profile or explicitly ask to create one.
- **Conversation/Thread** is the individual chat. A confirmed binding associates it with the chosen Profile. A new chat can select the same Profile.
- **Recovery summary and handoff** tell you where work stopped. On an actual closing request, a configured agent saves and verifies the handoff before reporting the recovery path.

**When you return the next day.** Choose the fictional **Flow study** Profile in a new chat. Check that the recovery summary names the fitting method already chosen, the outstanding comparison and the saved handoff link. If there is no verified handoff, expect that gap to be stated.

**When you change tasks.** In the same chat, explicitly ask to switch from **Flow study** to **Teaching materials**. With switching configured, inspect the saved source checkpoint and the new Profile’s own recovery summary. The chat can continue after the switch.

**When you finish for today.** Ask to close the conversation. Check the saved handoff for the completed run, the unresolved unit check and where to resume. The completion notice confirms the record state. Actual chat closure depends on client support.

[Setup and package entry](wb-session-protocols/README.org), [Term definitions](wb-session-protocols/TERMINOLOGY.org)

**Initialize a workspace.** Use the [Session setup](wb-session-protocols/INSTALLATION.org) to establish the management Profile and the [User Profile procedure](wb-user-profile/INSTALLATION.org) to record the first human Admin. Before selecting protected administration or managed Threads, verify the Admin signing identity, operating-system-isolated writer and native endpoint on that receiver.

## wb-agent-profiles

**Source 0.7.1, Give a specialist a clear, resumable assignment**

Use an **Agent Profile** for a recurring specialty, such as checking model assumptions, reviewing documentation or assessing a test. A profile keeps the specialist’s method and limits. Each assignment takes a snapshot of that profile and has its own numbered record, so findings for different jobs remain attributable to the right work.

- **Profile and invocation.** The Profile defines the recurring role. An invocation records one assignment, its snapshot and its findings.
- **Scoped handoff.** Give the specialist the full allocated profile, the applicable rules, only the sources needed for the assignment, and a concrete acceptance check. Actual conversation inheritance depends on the runtime setting.
- **Continuation and learning.** The original caller can resume its invocation. Reviewed lessons can inform later assignments after all invocations are done. These lessons are advisory.

**Review two plots.** Assign **P-DataReview** to check the units and normalization against two selected synthetic plots. Ask for a list of discrepancies with figure locations and a conclusion you can verify. The result is an attributed specialist report with the assumptions and sources used.

**Follow up on a correction.** Ask the original caller to resume that invocation after one axis label changes. Check that the follow-up retains the original finding and records what changed. A new assignment on a separate figure receives its own record.

**Use two specialists on one project.** In **Flow study**, have one specialist check the units and another read the documentation for clarity, if the runtime and scope permit delegation. Read their results separately and reconcile discrepancies against the source before recording a project decision.

[Package entry](wb-agent-profiles/README.md), [Assignment and recovery procedure](wb-agent-profiles/references/protocol.org)

**Revise an established role.** When an audit adds an evidence requirement, record the previous edition and the reasons for the reviewed change. Verify that a fresh invocation uses the revised profile and an existing invocation keeps its snapshot. [Profile revision procedure](wb-agent-profiles/references/protocol.org#persona-revision)

## wb-multiagent-system

**Source 0.1.5, Hand off work through a shared Case**

An independent reviewer can accept a defined assignment, return an artifact and record evidence for the receiver. Give the reviewer a fixed document edition and the acceptance check. Use the receiving runtime to launch the assignment. In the Case, verify who accepted and returned it, which bytes they checked, and the receiver's final disposition. Periodic Audit uses this Case helper for snapshot and progression checks.

[Package entry](wb-multiagent-system/README.md), [Case procedure](wb-multiagent-system/references/protocol.org)

## wb-security-intake

**Source 0.2.2, Inspect a package before relying on it**

Use Security Intake when a plugin, prompt or integration is new to your project or changes what it can read or run. The result is a review of the selected source and its effects, with a disposition you can act on.

- **Inspect the entry point** and the files, commands or dependencies it can reach.
- **Trace data and effects** such as writes, hooks, network destinations and storage.
- **Recheck the selected change** after adapting it. Review findings preserve the scope of your decision.

**A colleague sends a plugin folder.** Ask which entry points, dependencies and hooks it declares. Expect a source-linked explanation of what could execute and what still needs inspection before you decide whether to use it.

**A previously reviewed prompt starts asking for an upload.** Compare the selected version with your baseline. Check which data and destination changed, then record the disposition for that change.

[Package entry](wb-security-intake/README.org), [Review procedure](wb-security-intake/references/protocol.org)

## wb-plugin-installer

**Source 0.2.3, Turn a reviewed source package into a working installation**

Use Plugin Installer when you want a named plugin edition enabled in a specific workspace. It connects the package review to a concrete installation plan and a check in the receiving runtime.

- **Exact edition and destination** identify the source and the workspace you intend to change.
- **Concrete plan** shows affected files, optional settings and expected effects.
- **Receiving check** identifies what the runtime discovers and what a representative use actually does.

**Try a text-only plugin in a test workspace.** Review the plan and authorize the selected installation. Check that the runtime lists the expected skill and that a small authorized task reaches the right procedure.

**Replace an earlier edition.** Inspect which managed files and settings the plan would change. Check that your existing records are retained and verify the installed identity before trusting the new guidance.

[Package entry](wb-plugin-installer/README.org), [Installation reference](wb-plugin-installer/references/installation.org)

## wb-protocol-to-plugin

**Source 0.2.2, Package a method you will reuse elsewhere**

Use Protocol to Plugin when a successful local practice is worth using across projects. It helps you isolate the reusable method and choose the right home for it, from an existing plugin section to an independent package.

- **Trigger and result** explain when the procedure applies and what it produces.
- **Source ownership** identifies the rules and evidence that shaped the method. Private records stay with their owner.
- **Distribution boundary** gives a portable package the resources and licenses it needs when copied independently.

**Reuse a review checklist.** Bring a selected checklist used across two projects. Compare an amendment to an existing review plugin with a separate package. Expect a reasoned decision and a clear owner for the maintained procedure.

**Package an approved lab handoff method.** Replace private paths and examples with settings and synthetic inputs. Copy the draft package to a clean location and confirm that its references resolve there.

[Package entry](wb-protocol-to-plugin/README.org), [Extraction procedure](wb-protocol-to-plugin/references/extraction.org)

## wb-periodic-audit

**Source 0.1.4, Recover useful knowledge and verify that a new receiver can use it**

**Start or resume an audit.** Use Phase I to establish the project scope, baseline and two maintained protocol layers. For a previously audited project, compare the current baseline with the last verified one and confirm the actual Monitor and Historian assignments. Each authorized cycle then proceeds through Phases II–VI in fifteen separate stages. Generate, reconcile and execute a prompt with verification in each phase.

**Audit a calibration workflow.** Investigate a changed output unit, a superseded quickstart and an unchanged note that points to a prior validation gap. Record each of the three perspectives in Phase II. Later, ask an independent receiver to discover and run the consolidated method. Check the resulting evidence and recheck any corrected deficiency.

**Check a detached copy.** The package tests exercise the stage guard with the wb Multiagent System 0.1.2 Case helper. Agent Profiles supports revising an existing Monitor or Historian while preserving its identity. The receiving runtime activates the roles, and their distinct stage evidence establishes actual participation.

[Package entry](wb-periodic-audit/README.md), [Phase I foundation](wb-periodic-audit/references/phase-i.org), [Worked calibration example](wb-periodic-audit/examples/three-perspectives.org)

## wb-publication-support

**Source 0.5.7, Give a reader a usable manual, summary or presentation**

Use Publication Support to explain a project to readers who did not help build it. Start with what they need to do and the source that supports it. Deliver the chosen formats with clear provenance and checks appropriate to each one.

- **Source-unit review** traces code, scripts, settings and data to local explanations and maintained technical references. Strict JSON and CSV use keyed field companions.
- **Full guide and summary** serve different reading needs. Use the summary to choose a path and open the guide for the practical steps.
- **Format-specific validation** records what was checked for each output. When several formats are required, use the same source edition and show incomplete delivery if a required output is missing or unvalidated.

**Document a lab plotting utility.** Trace a named style through the function that loads it and the preset fields that set its dashes and font. Read the schema or field companion for a CSV or strict JSON file. Run the first example when authorized and check its expected plot, units and output record.

**Deliver an editable teaching deck.** If you request Reveal.js and PowerPoint, check both outputs. If only the Reveal.js file validates, keep it with its status and record that the requested pair is incomplete.

[Package entry](wb-publication-support/README.org), [Source-unit documentation review](wb-publication-support/references/documentation-system.org#source-unit-documentation-review)

**Record the prepared edition.** For a Git-managed release, record the local source and public-candidate commits and verify the candidate tree against its manifest. [Git commit and candidate identity](wb-publication-support/references/protocol.org#git-commit-and-candidate-identity)

## wb-test-protocols

**Source 0.1.5, Design a check that can catch the wrong behavior**

Use Test Protocols when “the script ran” leaves your actual question unanswered. The package helps specify an observable result, explain what counts as evidence and retain exactly what was checked.

- **Acceptance check** gives a concrete expected behavior or independent reference.
- **Failure case** demonstrates whether the check detects a meaningful error.
- **Evidence scope** states which input, source edition and environment the result covers.

**Check a unit conversion.** Use three small input values with known expected outputs. Include a deliberately wrong conversion in an isolated test and confirm that the same check fails.

**Walk through a new feature.** Prepare a worksheet with the starting state, exact action, expected response and recovery. Record what you personally observed in the chosen environment.

[Package entry](wb-test-protocols/README.md), [Practical worksheet procedure](wb-test-protocols/references/practical-examples.org)

## wb-project-knowledge

**Source 0.1.2, Carry selected decisions to another workspace**

Use Project Knowledge when a team or project needs a reusable handoff or an update to previously received material. It identifies what is transferred, which decisions the destination owns, and what remains unresolved.

- **Migration** prepares a selected, inventoried handoff.
- **Cross-project update** compares a change with the confirmed receiving baseline.
- **Destination ownership** preserves local decisions and records conflicting interpretations.

**Prepare a handoff for a collaborator.** Select the methods, decisions and examples they are allowed to receive. Expect an inventory and enough context to identify the intended current baseline.

**Update one transferred convention.** Compare the new convention with the destination’s existing choice. Review the conflict and recorded explanation before reconciling it.

[Package entry](wb-project-knowledge/README.md), [Project knowledge procedure](wb-project-knowledge/references/protocol.org)

## wb-scientific-modernization

**Source 0.2.0, Update scientific software while checking the scientific behavior**

Use Scientific Modernization when an older calculation needs a new implementation or a more reusable setup. The procedure starts by writing down the scientific behavior you need to preserve, then selects checks appropriate to the change.

- **Level 1 Modernization** preserves a runnable baseline and maps interfaces and architecture.
- **Level 2 Modernization** preserves the numerical architecture and checks affected operations and their order against retained behavior.
- **Level 3 Modernization** aims for Scientific Composability for Multiscale Simulation. Run a small test in which independent packages exchange a defined scientific quantity.

Keep the modernization level, researcher-defined Verification Scope and actual evidence distinct. Carry applicable earlier requirements forward. Record Unit, Result and Physical Quantity checks with their references. A physical quantity can need both regression and independent physical validation.

Report retained capabilities, new scientific capabilities, coupled behavior and post-processing at their respective scopes. A port of one numerical routine supports a claim about that routine.

**Port a small legacy calculation.** Choose a known parameter set and compare the new values with the retained reference. Expect an explicit tolerance and a report of any mismatch.

**Wrap an existing solver for reuse.** Add only the interface that the specified workflow needs. Check units and one representative output before documenting which further scientific cases remain open.

**Connect a property table to a solver.** Use a real producer and consumer.
Check equivalent exchange, the downstream response to a controlled change
and a boundary such as out-of-domain input. Record physical validation
and interpolation limits alongside the interface result.

[Package entry](wb-scientific-modernization/README.md), [Level sequence](wb-scientific-modernization/references/code-modernization.org), [Verification Scope](wb-scientific-modernization/references/verification.org), [Evaluation worksheet](wb-scientific-modernization/assets/code-modernization-evaluation.org)

## wb-research-audit

**Source 0.1.3, Check both attribution and permission for a specific use**

Use Research Audit when you depend on a paper, dataset, library or figure and need to explain where it came from and what use the evidence supports.

- **Citation audit** checks attribution and source identity.
- **License audit** checks the intended operation, such as use, modification or redistribution.
- **Edition-specific evidence** makes it possible to reassess conclusions when the input or intended use changes.

**Prepare figures for a report.** Identify the dataset edition and cite the actual source. If you intend to include the underlying dataset, review the redistribution terms separately.

**Update a library before sharing an example.** Check its selected version and notices. Expect a record that lists which prior findings carry forward and which need a fresh check.

[Package entry](wb-research-audit/README.md), [Audit procedures](wb-research-audit/references/protocol.org)

## wb-fem-model-extraction

**Source 0.1.0, Recover a reusable description of a finite element model**

Use FEM Model Extraction when a legacy model is spread across input files, exports and notes. It helps you reconstruct the scientific specification in terms that can be checked before choosing a solver or migration path.

- **Supported sources** establish what you can read from the original model and its exports.
- **Model specification** records geometry, materials, loads, boundary conditions and relevant numerical settings when evidence exists.
- **Evidence labels** distinguish observed values, inferences and unavailable information.

**Assess an older beam model.** Supply an authorized input file and one mesh export. Verify that the resulting specification attributes the boundary conditions and marks an unavailable property explicitly.

**Compare two solver setups.** Start from the same documented assumptions and identify what must be reproduced in the new solver. Numerical equivalence needs its own selected comparison.

[Package entry](wb-fem-model-extraction/README.md), [Extraction procedure](wb-fem-model-extraction/references/protocol.org)

## wb-user-in-loop-review

**Source 0.2.3, See how your requests and annotations were handled**

Use User-in-Loop Review when one task produces several comments, corrections or decisions. It preserves what you actually said and gives each request a visible status, result and evidence.

- **Exact original** keeps your wording linked to its source and order.
- **Treatment and response** explain what changed, what remains and how it was checked.
- **Adoption and previews** distinguish a proposal, an accepted edit and a decision about a requirement. Compare matching fields from identified editions.

**Review five draft comments.** Ask for a disposition for each comment. Check that two comments about the same issue retain separate originals and both point to the shared correction.

**Revisit a changed rule.** Open a comparison of the previous and current wording of the same adopted clause. If the source changed and its comparison is stale, expect a clear status and a separately labelled current excerpt where available.

[Package entry](wb-user-in-loop-review/README.org), [Exact request records](wb-user-in-loop-review/references/request-records.org)

## wb-scientific-plotting

**Source 0.2.0, Request inspectable plotting code in a chosen style**

Use Scientific Plotting when you can describe the data, axes and intended appearance but want a repeatable plotting script. The package turns the description into readable Matplotlib source that you can inspect before executing.

- **Selected data and units** define the series, axis labels and comparison.
- **Explicit style** specifies the palette, line forms or monochrome choice.
- **Generated source** can be reviewed independently of any execution or output.

**Show sine and cosine together.** Ask for a synthetic Matplotlib plot with two labeled curves and the exact colors shown below. In the returned source, check the assignments, axis labels and legend before running it.

~~~example
Create Matplotlib code for sin(x) and cos(x) on 0 <= x <= 2*pi.
Use #185562 for sin(x) and #e19752 for cos(x). Label x in radians,
include a legend, and return the Python source for review.
~~~

**Prepare a monochrome figure.** Give the selected columns and units and ask for line styles that remain distinguishable when printed. Check the legend and styles separately from the values.

[Package entry](wb-scientific-plotting/README.md), [Plotting procedure](wb-scientific-plotting/references/protocol.org)

## wb-active-development

**Source 0.2.10, Follow a bounded development task from change to verification**

Use Active Development to coordinate a software task with a named Manager and separately attributable developer and QA work. You can see what was proposed, what changed, what was checked and what still needs a decision.

- **Run scope and baseline** establish the selected source, allowed work and acceptance result.
- **Role-specific evidence** keeps implementation, review, CI and researcher acceptance distinguishable.
- **Checkpoint and freshness** preserve the next safe action and identify documentation affected by a source change.

**Fix a reproducible import error.** Give the Manager the failing command, the permitted code area and the expected result. Check that the proposed change and the independent test refer to the same source edition.

**Pause before a larger change.** Review the current work and checkpoint. On resumption, compare the saved baseline and open checks with the current source before continuing.

[Package entry](wb-active-development/README.org), [Development procedure](wb-active-development/references/protocol.org)

## wb-user-profile

**Source 0.1.0, Record the first human administrator**

Choose a single consumer-owned record for the initial human Admin. The human confirms the stable User ID and assignments. Supply the decision and its digest to the bootstrap helper, then read the record back. On an existing workspace, the helper accepts an identical repeat and refuses a conflicting assignment. A protected deployment needs its own authenticated administrator and isolated writer.

**Start a lab workspace.** Copy the inert example outside the package and fill in the lab director’s confirmed identity and decision. The helper creates the first Admin record. **Retry after an interruption.** Submit the same evidence and inspect the existing record before recording completion.

[Initial Admin setup](wb-user-profile/INSTALLATION.org), [Identity and governance](wb-user-profile/references/protocol.org)

## wb-docker-migration

**Source 0.1.2, Compare two environments before accepting a migration**

Select a fixed catalog of checks and retain the digest of the first report. Run those checks again on the proposed replacement. The comparison helper shows each result and flags changed procedures, missing evidence and regressions.

**Replace a computation Sandbox.** Run the same synthetic calculation on each system. Inspect a numerical failure alongside the former pass. **Check a missing UI service.** Record the blocked probe in the new report so that the comparison leaves preservation unresolved until the operator can repeat it.

[Package entry](wb-docker-migration/README.md), [Migration and comparison procedure](wb-docker-migration/references/protocol.org)

## Documentation provenance

**Project Director:** Gunwoo Park

Reader edition 6, 2026-12-03. The integrating agent held the Communication Agent role. Publication Support reviewed the selected source packages, reader routes and detached test results. The examples describe use on a configured receiver.
See [collection provenance](DOCUMENTATION_PROVENANCE.json).

The browser manual is rendered from this Markdown source. The Reveal.js and PDF overviews use the same [summary source](SUMMARY.qmd). Package versions in the guide describe the packaged source.

