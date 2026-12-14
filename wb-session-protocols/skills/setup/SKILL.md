---
name: session-protocols-setup
description: "Prepare, review and install the wb Session Protocols plugin with explicit user selection of its hooks and workspace scope."
---

# Install wb Session Protocols

Read the package's `INSTALLATION.org`, [startup guide](../../STARTUP_GUIDE.org)
and [terminology](../../TERMINOLOGY.org). Distinguish the pre-input overview at
Connection session startup from Profile selection/recovery inside a Conversation
(Thread). Use Profile for the work/record grouping, including 프로필(Profile) and
Profil (Profile); preserve stored names and compatibility identifiers.

Prepare the package and exact installer plan before asking for approval.
Before presenting that plan, compare its source/audit hashes and every named
Workspace file baseline with the current files, including AGENTS.md; also check
the planned native/entrypoint baselines. Re-plan changed state while preserving
later edits and existing authorization. Show the current plan path/digest. Explain
selected hook events/features, storage, native cache/configuration, the normal
Codex entrypoint, existing integration migration and rollback in one concrete
change list. In a collection installation, the selected declarative plugins and this
active setup can have separate plans. State which plan has no hooks and which
adds the listed hooks; do not describe the whole installation as hook-free.
Setup registers session_management as the default management Profile. If the
configured registry already contains that name, setup verifies and preserves
its owner. A reviewed upgrade can add the missing owner while keeping ordinary
Profiles, the older wb_plugins_management identity, bindings and saved history.
An unregistered directory or conflicting management owner requires reconciliation.
The new record starts unbound. The researcher selects a Profile before work.
Protected administration uses the deployment's authenticated operator entry.

Explain the first use in the user's language. Show what to expect on
connection and after selecting `session_management`. Confirm a visible
summary with the recovery link. If either is missing, follow the
[separate recovery checks](../../INSTALLATION.org#first-reply). Keep the
personal User Profile suggestion optional and preserve an existing choice.

Ask only for choices not already explicit in the user's request. The
default recommendation is `profile_gate,startup_summary,parking`: profile
selection before work, a Connection session overview and a Profile recovery
summary after confirmation/resume, and parking before closure. The native
end-event receipt is optional and does not save semantic records.

When authorization is still missing, offer one consolidated question after the
change list: approve all listed settings together? The default is **No — ask
individually**. An actual Yes authorizes only those exact plans/features. An
actual No proceeds to individual questions. If unanswered for 60 seconds,
switch to individual questions without treating the elapsed time as a reply or
permission. Keep all dependent changes pending until actual answers arrive;
do not submit an approval record based on a preselected option. Preserve earlier
explicit authorization and do not ask for the same permission again.

Retain actual decisions and their source in approval JSON tied to each final
plan digest and exact feature list. Apply the plan, run its emitted native
plugin commands and `next_entrypoint_commands`, and individually review/trust
selected hooks through the supported UI under the actual authorization. A
consolidated user approval permits the listed work; it does not turn the native
trust mechanism into trust-all or a bypass. Never fabricate trust hashes.

Check plugin discovery, enabled/trusted hooks, ordinary Codex startup,
fresh-Conversation Profile choice, post-selection recovery summary and selected
receipt/parking behavior separately. Missing selected events, untrusted handlers
or pending entrypoint activation mean incomplete setup. Report passed and
unperformed checks separately; do not claim everything is verified from package
discovery or trust labels.
Verify that the single managed Profile-entry block starts AGENTS.md and that
unrelated instructions survive installation/upgrade. Check actual profile names
before selection and the summary as the first task-related response after
confirmation; native Codex banners and model-visible hook context are separate.
Match each handler's native source to the planned delivery: project for the
default installer-managed adapter, plugin for verified bundled delivery.
For `startup_summary`, source 0.4.7 defaults to `--startup-integration auto`:
in the recognized Docker sandbox it plans registration through the ordinary
`codex` entrypoint. Finish the returned activation commands. The local
`startup_launcher.command` alone is not the usual startup-route integration.
`--startup-integration project` is an explicit manual-launch opt-out. In an
unknown environment, resolve the actual startup route and report incomplete
Connection session setup until its integration is performed.

The current environment is Codex CLI inside a Docker sandbox (Linux/POSIX).
Other environments may need different launch, terminal and reconnect handling.
Verify the normal `codex` command with a real PTY: zero user/model task prompts,
overview before the native header, ready input area and the complete guide
retained in screen/scrollback. A chat shell runner may have no terminal; allocate
a PTY yourself using the available tool or Python rather than asking the user
to repeat `python3 .codex/session-protocols/launch.py` in chat. A non-TTY error
does not complete this check. Actual host `sbx run` reconnect and sandbox
recreation remain separate checks; do not claim them from a local PTY test.
Preserve curated guide data; do not populate it by reading all profile records.
Check a fresh runtime's trust result as well as the UI label; the 0.167.x trial
showed these can disagree for bundled hooks. Do not claim activation from the
UI alone or hand-edit trust state to resolve a mismatch.

Installation applies to the configured Workspace and its registered startup
route. The reviewed sandbox entrypoint can be shared, while unregistered
Workspaces pass through to native Codex. Do not expand that scope, publish,
copy private Profiles into the plugin or submit an automatic model prompt/new
Conversation. Preserve confirmed Thread bindings and unknown/later-edited
launchers for explicit integration. Report the completed installation yourself;
do not transfer routine activation and terminal verification to the user.
