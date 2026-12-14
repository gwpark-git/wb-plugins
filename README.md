# Workbench Plugins

[AI-generated text · provenance](DOCUMENTATION_PROVENANCE.json)

**Project author and workflow direction: Gunwoo Park**

[English](README.md), [German](README.de.md), [Korean](README.ko.md)

[Current plugin guide](USAGE_GUIDE.md) · [browser guide](USAGE_GUIDE.html), [slides](SUMMARY.html), [PDF](SUMMARY.pdf)

**First installation?** Choose `wb-plugins` for Plugins, `wb-templates` to include Templates or `wb-applications` for the full Workbench. Each includes the preceding layers. Try `minimum` for one small task or `normal` for the regular collection. [See the choices](USAGE_GUIDE.md#first-installation) and [check the installation](wb-plugin-installer/references/first-use.org#doctor).

**Can the next reader use the same rule?** A change of reader can change what a plugin may do even when the file is identical. [Try the local comparison](wb-security-intake/references/protocol.org#compare), [trace a missing check](wb-periodic-audit/README.md#which-check-do-i-need) or read the [changes since the last publication](CHANGES-2026-12-14.md).

**Which records matter?** [Try a missing map key](ONTOLOGY.md) and see why a restriction with no arrow can still block a check. [Ontology guide](USAGE_GUIDE.md#wb-ontology)

**Follow a request.** The agent keeps your exact words, explains the intended check and starts with available tools. Start your request with `(request bypass)` to skip drafting. Only an opening `[urgent]` skips optional tool review. The agent announces each exception. [Try both helpers offline](REQUEST_WORKFLOW.md) · [12 December notes](CHANGES-2026-12-12.md)

Follow the [Periodic Audit walkthrough](USAGE_GUIDE.md#wb-periodic-audit) to establish a foundation or resume an authorized audit.

A **Session Profile** is where the workstream’s saved decisions, checks and next steps live. Say “Resume Flow study” in a new conversation, choose that Profile, and use the verified handoff to find the remaining comparison. An **Agent Profile** is a reusable specialist role. Ask the plotting reviewer to check units on two selected figures and expect a separate report for that assignment. You can use both within the same conversation.

Resume work with Session Protocols, assign a recurring specialist with Agent Profiles, or find a package by the outcome you need. The current reader guide gives practical examples for each package.

This is the English source README. The German and Korean pages are complete
translated editions, maintained alongside this source. Technical names and
executable identifiers retain their English forms. Linked protocol, evidence
and legal documents marked as English are separately maintained sources.

The public checks describe the catalog, documentation and verification scope. [Public-copy checks (English)](PUBLIC_CHECKS.org)

> [!NOTE]
> **Testing stage**
>
> An earlier recorded testing setup used **GPT-6.1 Sol with Extra High (`xhigh`) reasoning effort**. Profile recovery and saving before a conversation closes can involve lengthy reasoning and consume substantial time and usage allowance. The local connection guide starts no model turn. See the evidence for the selected current runtime. Optimization is planned after the package has stabilized, with preservation and reliable recovery of Profile information taking priority. See the [optimization plan (English)](wb-session-protocols/OPTIMIZATION.org).

## Since the November edition

| If you need to… | Start here |
| --- | --- |
| Understand who owns a delegated result | Follow the Main/Sub return and the host/source visit in the [reader guide](USAGE_GUIDE.md#trace-a-research-operation). |
| Read several known sections or recover a group of checks | Try the [three-passage example](USAGE_GUIDE.md#read-three-selected-passages) and [original-operation recovery](USAGE_GUIDE.md#recover-a-grouped-check). |
| Decide whether earlier software evidence still applies | Examine the inputs, oracle and acceptance owner in [evidence review](USAGE_GUIDE.md#decide-what-a-successful-check-establishes). |

The [November-to-December change summary](CHANGES-2026-12.md) explains the changes to specialist affiliation, context delivery, execution, evidence and local administration.

## English

Documentation roles: this README.md is the maintained public introduction;
README.org is a navigation entry. Internal protocols prefer Org. Markdown agent
entries explicitly require the relevant Org sources to be opened; links alone
are not loaded automatically. See [document ownership](PACKAGING.org#documentation-owners-and-formats).

The integrator handles day-to-day communication by default. Workbench routes
documentation through the assigned Communication Agent and a separate
Publication Support Agent for review. The Project Director can expressly
exclude either role.
Read the [Communication Agent protocol](COMMUNICATION.org) before applying it
and adopt the relevant instructions in your project.

Org files use the plain-text markup of **Emacs org-mode**. Like Markdown,
`.org` files can be read directly in a text editor or by an AI reading file text;
Emacs is optional for reading. The main notation changes are:

| Meaning | Markdown | Org |
| --- | --- | --- |
| Level 1 heading | `# Heading` | `* Heading` |
| Level 2 heading | `## Heading` | `** Heading` |
| Local file link | `[label](path)` | `[[file:path][label]]` |
| Document title metadata | A heading is commonly used | `#+title: Title` |

Org source/example blocks are document content; reading them does not request execution.

This collection is part of **Workbench (`wb`)**, the project author's independent
project. Its plugin package IDs use the **`wb-`** prefix to identify their origin.

For the research motivation and how wb-plugins, wb-templates and wb-applications
fit together, see the author's [informal letter about Workbench (English)](https://github.com/gwpark-git/agentic-workbench#readme).

Reusable protocols packaged as independently installable agent plugins. The
workflow connects source review, explicit installation, actual use and corrective
verification. The author's requirements shape explicit Profile selection, checked
Profile handoff, reviewed installation and reusable protocol packaging. Native
installation has been checked with Codex on Linux/POSIX. Private workbench records and Profiles stay with the
consumer. This directory can become a standalone repository; these files alone
do not establish that a GitHub repository or release has been published.

### Shared terminology

Use **Profile** for a named group of records such as `management`; it persists
across connections and conversations. **Project** is the work, **Workspace** its
folder, and **Docker sandbox** the isolated environment running it. The current
workflow uses a sandbox per project, but a folder and a sandbox are different
objects. **Connection session** means entering through `sbx run` in this workflow;
**Conversation/Thread** means an individual Codex chat, which can resume after
reconnecting. The [terminology guide](wb-session-protocols/TERMINOLOGY.org) owns
these definitions and their English/German/Korean labels.

Earlier debugging used “session start” for both a connection opening and Profile
selection/recovery. That ambiguity contributed to communication and acceptance
criteria mismatches; it does not establish every technical failure's cause.
The pre-input connection guide and the latest-record summary after confirmed
Profile selection are separate checks. The technical hook event `SessionStart`
keeps its exact name and does not itself prove pre-input display.

### Packages

| Plugin | Source version | Purpose |
| --- | --- | --- |
| [wb Session Protocols](wb-session-protocols/README.org) | 0.12.3 | Initialize the management Session Profile, resume saved work and manage protected Main and Sub Threads. |
| [wb Security Intake](wb-security-intake/README.org) | 0.3.0 | Review new packages, skills, prompts and instructions before adoption; recheck integration. |
| [wb Plugin Installer](wb-plugin-installer/README.org) | 0.4.0 | Plan and stage authorized installations, then verify native installation and installed use. |
| [wb Protocol to Plugin](wb-protocol-to-plugin/README.org) | 0.2.2 | Extract a reusable contextual protocol into an independent package. |
| [wb Periodic Audit](wb-periodic-audit/README.md) | 0.2.0 | Check effects of a change against independent observations. Run the 15 comprehensive stages with Monitor and Historian under current authority. |
| [wb Publication Support](wb-publication-support/README.org) | 0.5.9 | Prepare reader documentation and verify local source and publication-candidate commits. |
| [wb Test Protocols](wb-test-protocols/README.md) | 0.1.5 | Design behavior-based tests, challenge weak oracles and link scoped verification claims to reproducible logs. |
| [wb Docker Migration](wb-docker-migration/README.md) | 0.1.2 | Qualify a replacement Sandbox with a frozen capability baseline and a reviewed comparison. |
| [wb Project Knowledge](wb-project-knowledge/README.md) | 0.1.3 | Check selected links and local editions, then prepare or reconcile a knowledge handoff. |
| [wb Ontology](wb-ontology/README.md) | 0.1.0 | Define terms, trace recorded relationships and see which questions depend on a changed source. |
| [wb Scientific Modernization](wb-scientific-modernization/README.md) | 0.2.0 | Preserve scientific contracts; select change-specific validation and hand off independent templates. |
| [wb Research Audit](wb-research-audit/README.md) | 0.1.3 | Separate citation provenance from operation-specific rights; invalidate changed evidence and prepare one integrated review. |
| [wb FEM Model Extraction](wb-fem-model-extraction/README.md) | 0.1.0 | Extract accessible model facts into a solver-independent specification, keeping inferred/missing information explicit. |
| [wb Agent Profiles](wb-agent-profiles/README.md) | 0.7.1 | Record specialist assignments and snapshots, including optional Affiliated Agent membership in a protected deployment. |
| [wb Multiagent System](wb-multiagent-system/README.md) | 0.1.5 | Cross-runtime handoffs, receiving decisions, independent evidence and cooperative case-level write claims. |
| [wb User Profile](wb-user-profile/README.md) | 0.1.1 | Stable human User ID, explicit initial Admin, annotation provenance and project governance. |
| [wb User-in-Loop Review](wb-user-in-loop-review/README.org) | 0.2.5 | Record every live request with its exact original, order/status/evidence and same-language response; preserve annotated review and explain readiness before a pending approval. |
| [wb Scientific Plotting](wb-scientific-plotting/README.md) | 0.2.0 | Interpret natural-language plot requests, validate an internal contract and generate readable Matplotlib code using template styles. |
| [wb Active Development](wb-active-development/README.org) | 0.2.12 | Assess changes, compare scripted work against controls and coordinate authorized development. |

For a new workspace, follow the [Session setup](wb-session-protocols/INSTALLATION.org) and [initial human Admin procedure](wb-user-profile/INSTALLATION.org). The User Profile records an explicitly confirmed human assignment. Protected management also requires a signed decision from that Admin and an operating-system-protected writer. Existing workspaces keep their registered Profiles and bindings.

Manager documentation maintenance follows the existing [Active Development
contract](wb-active-development/references/protocol.org#documentation-freshness):
inspect a finite current catalog at relevant changes/completion, update the
authoritative owner and affected entry/catalog/translation views, and retain
source pins, actual coverage and remaining gaps in existing task records. Static
documentation checks do not run products, upgrade installations or add a service.

These are source versions. An existing installation can retain an earlier edition
until a reviewed update. The requested name `publication_support` is registered
as `wb-publication-support`, following the collection's identifier convention.

Session Protocols supports an explicitly requested Profile switch within the same
Conversation/Thread: save, check and park the current Profile before changing the
binding and recovering the selected Profile. The Conversation stays open. Read
the [switching contract](wb-session-protocols/PROFILE_SWITCH.org); existing
installations require a separate reviewed update to gain this capability.

### Installation

Choose a plugin, then ask your agent: “Review the local candidate at ./candidate and its installer before execution;
prepare an installation plan for this project, showing storage, settings and any
optional hooks.” Review that concrete plan, install within the agreed scope and
try the installed procedure. An independently copied child needs a destination
catalog entry and its declared companion dependencies. Ordinary documentation
work can use the procedure directly when native installation is outside scope.

Before presenting a prepared plan, verify its source hashes and current Workspace,
native and entrypoint baselines, including `AGENTS.md`. Re-plan changed state
while preserving later edits and earlier authorization.

At first setup, after showing the concrete combined list of settings, hooks and
startup-entrypoint changes, the agent asks whether to approve all listed changes
together. The default is **No — ask individually**. After 60 seconds without an
answer, it switches to individual questions; that timeout grants no consent and
starts no installation. An actual Yes covers only the displayed plan. Existing
authorization remains valid, and native hook trust still uses supported
individual review controls without a trust-all bypass.

1. Prepare a reviewed distribution copy preserving required hidden `.agents/`
   and package `.codex-plugin/` metadata, LICENSE and resources. Omit `.git`,
   `__pycache__`, `*.pyc`, `*.pyo` and private consumer records; inspect the actual
   tree before sharing. `.gitignore` does not filter ordinary file copies.
   See [copy boundaries](PACKAGING.org#copy-and-verify). A single child travels with its
   included `LICENSE`, resources and declared dependencies.
2. Before running candidate code, read the [wb Security Intake procedure](wb-security-intake/references/protocol.org)
   and review the candidate and installer. First use can bootstrap from reviewed
   inert source; the installer does not have to be installed already.
3. Follow the [installation guide](wb-plugin-installer/INSTALLATION.org) and
   [exact command/attestation reference](wb-plugin-installer/references/installation.org).
   Prepare an edition-bound audit and concrete plan, retain actual authorization,
   stage, run the emitted native commands, then inspect a fresh runtime and use
   the installed entrypoint. Templates are not approval or completed audits.
4. wb Session Protocols has [its own setup](wb-session-protocols/INSTALLATION.org): select
   Profile/startup-summary/parking features and any hooks explicitly. The generic declarative
   staging helper declines active hook/MCP packages. Review and verify each
   selected hook through supported controls. Package discovery alone does not
   complete setup: verify selected features, trusted events, the normal startup
   entrypoint and the visible summary after Profile selection or recovery.

The project's current environment is **Codex CLI inside a Docker sandbox
(Linux/POSIX)**. For selected `startup_summary`, the setup helper defaults to reviewed
normal-`codex` entrypoint registration in a recognized sandbox. The installation
agent must run the emitted activation commands and verify the normal `codex`
route with a PTY: guide before input, ready composer and retained scrollback.
It must not finish by handing the user a separate `launch.py` command. A chat's
plain shell runner may lack a terminal; the agent supplies the PTY for this check.
See [startup integration](wb-session-protocols/STARTUP_GUIDE.org).

Project-only manual launch is an explicit opt-out. Unknown environments remain
incomplete until their actual entrypoint is adapted and checked. Other environments
can need different binary paths, terminal handling or reconnect integration.
A local normal-`codex` check does not establish a host `sbx run` reconnect;
verify that actual reopening route separately when required.

Example inventory from a reviewed local source copy:

```sh
cd /path/to/wb-plugins
python3 wb-plugin-installer/scripts/plugin_installer.py inventory \
  --source ./wb-publication-support
```

This command only inventories source. It does not install or trust it. Native
registration/enablement uses the selected `CODEX_HOME` and can affect availability
across workspaces. A local collection is not a guarantee of zero client networking.

### Usage examples

After installation, ask the agent using the relevant skill:

```text
$wb-security-intake:security-intake Review ./candidate before adopting its instructions.
$wb-plugin-installer:plugin-installer Install the reviewed ./candidate in this consumer; plan exact effects and add no optional hooks.
$wb-protocol-to-plugin:protocol-to-plugin Extract the reusable review method from the permitted context; keep private records outside the package.
$wb-publication-support:publication-support Prepare English, German and Korean docs for ./my-package with project-author credit, the central provenance link, the chosen license and examples.
$wb-session-protocols:session-lifecycle Save this conversation to its confirmed Profile and close the conversation after the checks pass.
```

The final line is an example of a live closing request, not a request to close
the conversation in which this README is being reviewed.

### Requirements and limits

Native install/discovery was checked on Linux/POSIX with Codex 0.167.2; other
clients/platforms need verification. Helpers use Python 3.10+ or 3.11+ as documented.
Profile record locking requires POSIX. Conversation closure uses terminal text: a parking sign and car,
then the recovery path and English plus the recent conversation language. English,
German and Korean are presets; other languages are marked as AI-generated translations.
English appears once. Text needs no image library.
Its optional legacy PNG renderer additionally needs Pillow and
fonts and has Linux font defaults. wb Publication Support provides editorial guidance. wb Security Intake adds
an optional scope comparison to its review procedure. Runtime permissions
stay with the receiving system. Abrupt termination
does not guarantee a final Profile handoff. See [packaging conventions](PACKAGING.org).

### Attribution, disclaimer and license

Text, translations and examples may contain errors or omissions. Verify them
against the actual package and environment. See the [full disclaimer](DISCLAIMER.md).

**MIT applies to this collection root and all descendants**, regardless of its
directory name, including project-owned code,
documentation, skills, scripts, templates, assets, tests and hidden metadata,
unless an explicit narrower license states otherwise. A child `LICENSE` copying
the same MIT grant preserves it for standalone transport. Third-party material
and dependencies retain their own terms. See [LICENSE](LICENSE) and
[scope and exceptions](LICENSE_SCOPE.md). The software is provided **AS IS**.

The Communication procedure now includes separate feedback in each comment’s language and an understandable capability explanation before a requested approval. User-in-Loop Review owns the reusable cycle; Agent Profiles owns persona state and finite Communication/Monitoring responsibilities. Source readiness does not imply native installation.

A detached source archive records the source prepared for review. Destination installation and public-release approval have their own records.
