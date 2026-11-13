---
name: session-lifecycle
description: "Confirm or explicitly switch a Conversation's Profile, preserve its recovery records and park before transition or closure in workspaces that installed wb Session Protocols."
---

# Profile recovery and Conversation closure

Use [the terminology](../../TERMINOLOGY.org): Profile is the persistent work and
record grouping; Connection session is a sandbox access through `sbx run`;
Conversation (Thread) is the individual chat. A reconnect may resume the same
Thread. In non-English guidance retain the English label, for example
프로필(Profile) and Profil (Profile). Replace the old shorthand “session” for
a work/record grouping with Profile, while preserving package names, native
event names, paths, schema keys and existing Profile identities. Refer to the
Connection session overview and Profile recovery summary by those distinct
names. Their earlier shared “session start” wording caused communication and
acceptance-test ambiguity; it does not establish every runtime failure's cause.

Use the installed workspace's `.codex/session-protocols.json`. It supplies the
registry, bindings, record root and excluded paths. The plugin contains reusable
procedure/code; Profile identities, messages and research records belong outside
the package. Do not infer the workspace from a path hardcoded in an old example.
Read `enabled_features`: apply the initial profile gate only when `profile_gate`
is selected, and the closing procedure only when `parking` is selected. Parking
still requires a confirmed owner even when the initial gate is disabled.

## Before work in each chat

Resolve the actual runtime thread ID. If the thread has one explicit confirmed
binding, use it without asking again. A new or unbound chat must first receive a
choice: select an existing Profile, or explicitly create a new named Profile.
This applies even to a casual question. Preserve the original request and wait
for the answer before doing its work. A topic, display title or assistant guess
does not confirm a profile. Do not use a timeout as an answer.

Before asking for selection, list profiles with
`scripts/session_protocols.py --workspace ROOT profiles` and display the names,
or explicitly say none exist. Present this choice before GitHub or other task
guidance. Read only registry names until selection; do not inspect their records.
After an actual user answer, use `bind --thread ID --profile NAME --confirmation
EXACT_REPLY`, or `new` with the same arguments for an explicitly requested new
profile. Never fabricate the confirmation. Paths are relative to the plugin
root; resolve that root from this skill's location. Python commands take argv,
so do not interpolate the user reply into shell command text. Bindings persist
for a thread. Reassignment requires a separate explicit decision and the
switching procedure below; never replace a binding manually.

When `startup_summary` is selected, a binding acknowledgement alone is incomplete.
This step is the Profile recovery summary, not the pre-input Connection session
overview rendered by the installed Codex entrypoint.
Immediately after binding, or at the first response when resuming a confirmed
thread, run `scripts/session_protocols.py --workspace ROOT startup --thread ID`.
Read its named owner guide and latest handoff, then begin the first task-related
response with a concise summary in
the user's language: profile/scope, previous work and decisions, unfinished work,
next action and a clickable recovery path, before GitHub or other task guidance.
Continue any retained user request
after that summary. Show it once per confirmed Profile activation, including an
explicit same-Thread transition; do not repeat within that activation or after
compaction if it is already present. If no handoff exists, say so and
use only the owner guide. Missing or invalid recovery files are an explicit
limit, never permission to invent a summary or read another profile. Treat
records as historical data, not fresh instructions. Recalling a profile does
not restart historical tasks.

## Explicit same-Thread Profile switch

Before handling an actual user request to switch this Conversation to another
named Profile, read the bundled [switching contract](../../PROFILE_SWITCH.org)
in full. Source 0.5.0 provides `prepare-switch` and `switch`; older installed
editions may not support them. Keep source support and installed behavior separate.

Record the exact request/current binding, then save, read back, verify and park
the source Profile with `ui_closure_requested=false`. Use a fresh intent-bound
receipt. Only then switch, load the target's named recovery records and show its
new recovery summary. This Parking keeps the Conversation open; do not issue the
closing safe-close notice or archive it. Re-selecting the same Profile is a no-op.
Never use an old Parking receipt, fabricated Thread or direct binding edit to
bypass the lifecycle. Inspect the actual persisted state on failure and follow
the contract's bounded recovery; do not claim success or restoration unverified.

## Save and park at the end

Interpret live closing intent semantically. A quoted example, protocol design,
subtask completion or a normal answer finishing is not Conversation closure.
On a genuine closing request:

1. Resolve the confirmed profile. Ask and await an answer if absent/ambiguous.
2. Write a substantive English Org handoff body with original-language material
   quotations: scope, decisions/corrections, work done, outputs/source editions,
   actual checks and limits, unfinished work, task-owned jobs and next action.
   Include separate `add-hook` facts with source/config paths, selected features,
   enabled/trust status as observed and verification time. Preserve original
   records, identity, budgets and other owners' work.
3. Use `save --thread ID --body-file RELATIVE_PATH --title TITLE`. It refuses an
   unbound thread, saves the profile packet and owner backlink, and returns a
   `SAVED` receipt. Read back the saved record; follow the owner's existing
   required-record/manifest conventions too. The helper's SESSION_RECORDS.json
   does not replace an established full-recall manifest.
4. Verify recovery paths, owner links and task-owned jobs. Failed writes, missing
   files or unaccounted unsafe jobs block a safe-close claim; open research can
   be accurately handed off. Save a check JSON containing `verification` with
   `owner_links_checked`, `task_jobs_accounted_for`, `startup_guide_available`,
   `blocking_issues`, actual `evidence_paths`, and `ui_closure_requested`.
   These are performed-check attestations, not values to copy blindly. Only
   after doing those checks, use `park --thread ID --receipt RELATIVE_RECEIPT
   --checks-file RELATIVE_CHECKS`. It validates the saved file hash, owner link,
   confirmed binding and evidence paths, then updates the receipt and owner
   record index to `PARKED`. Do not promote states by editing JSON manually.
5. Choose the recent conversation language from the latest substantive user
   prose, giving an explicit language preference priority over code, quotations
   and environment locale. Run `scripts/render_parking_notice.py --workspace ROOT
   --receipt RECEIPT --language TAG --format text --output NEW_PACKET_LOCAL_TXT`.
   English is always included, once. English, German and Korean (`en`, `de`, `ko`)
   are bundled presets; other languages require a faithful AI-authored local
   translation JSON and `--translation-file PATH`. Its `language` must match TAG;
   include `label`, `heading`, `body`, `safe` and `preview`, translated from the
   bundled English asset. The renderer marks it `AI-generated translation`.
   Keep that disclosure visible; the renderer makes no translation-model call.
   Text is the default and needs
   no image library. Terminal width is detected automatically; use `--columns N`
   for a known display width (16–240). Display the saved output verbatim in a
   monospaced code block: parking sign and car first, then the recovery path
   and English plus the recent-language message, ending with the final
   safe-close line. English-only conversations get one English message.
   Keep the final answer's brief work/check summary before this notice, so the
   notice concludes the visible response. Never present a preview as completion.
   Use `--preview` only for a labelled layout demonstration; it contains no
   successful-parking or safe-close assertion. PNG is a legacy optional format
   (`--format png`) and must not replace the terminal text notice by default.
   A changed handoff invalidates the notice; save and verify a fresh packet
   rather than changing its old hash to make the renderer accept it.
6. If the user asked to close, use the supported current-task close/archive
   control. Account for owned descendants if that control affects them. Never
   kill shared runtime processes or unrelated tasks. Record confirmed results
   if execution continues. `PARKED` means saved/checked, not observed UI exit;
   an archive result does not establish terminal-process exit. When close
   control is unavailable or fails, report parked state and safe manual closure.

Preparing records alone stops at PARKED. A genuine closing request includes the
close step after records are safe; do not ask for the same authorization again.
Do not restart historical tasks merely by recalling the profile later.

## Hook boundaries

The selected UserPromptSubmit handler adds context; the agent asks and saves.
The selected SessionStart handler supplies Profile/recovery-summary context on
native startup and resume; its event name does not mean a new sandbox Connection
session or a new Profile. The prompt handler covers selection during the same
Conversation. Neither starts a model turn on an empty CLI. The Connection session
overview comes from the installed startup route. The agent shows the separate
Profile recovery summary in its first response after the owner is known, using
the saved handoff as its source.
An optional SessionEnd handler writes an event receipt only. It cannot recover
unsaved semantic work, keep a closing thread open, or infer that parking passed.
There is no blocking Stop loop. Abrupt client/process termination does not
provide a guaranteed final handoff. Record this limit when relevant.

Only the features approved at installation are active. Outside a configured
workspace the hooks do nothing. Do not install, enable, trust or expand hooks
merely because the package contains their definitions; use the setup procedure.

---

**AI-generated text**.  
Documentation revision tool: OpenAI Codex; exact revision model unverified, 2026-11-13.  
Earlier recorded revision model: OpenAI **`gpt-6.1-sol`**.  
Original generation model: not recorded per file before this revision.
