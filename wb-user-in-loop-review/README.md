# wb User-in-Loop Review

[English](README.md), [German](README.de.md), [Korean](README.ko.md)

Part of Workbench (`wb`), a project by Gunwoo Park. Package ID:
`wb-user-in-loop-review`; source version **0.2.5**. The review method covers both
annotations and live user requests across the selected projects. It preserves the actual original and records receipt, processing
order/dependencies, status, treatment, outcome, evidence, incomplete reasons and
a separate response in the original language.

If a reader says “please correct the axis label”, preserve that request even if a later message changes the unit. Link the revision to its source, inspect the corrected figure and reply in the reader’s language. While a separate owner still has to supply the revised figure, report the dependency and keep the request open.

The handling agent reconstructs the intended task from its context and tells you what will be done while proceeding. Start your request with `(request bypass)` to skip drafting. Put `[urgent]` first to skip optional tool exploration and improvement work. The agent announces each exception. [Working prompt and examples](references/request-records.org#working-prompt) explain the independent controls and the read-only `brief` command.

## Use and source ownership

Invoke `$wb-user-in-loop-review:user-in-loop-review` with the live request or
annotated artifact, authorized paths/exclusions, source order and consumer record
location. Read the [review procedure (English Org)](references/protocol.org) in
full; for request capture/status, also read the complete
[request-records procedure (English Org)](references/request-records.org).
The [skill](skills/user-in-loop-review/SKILL.md) is the agent discovery entry.
The Org procedures own detailed method; this English README owns public entry
content. The German and Korean editions cover the same workflow. Linked technical procedures remain
English; following a link is not evidence that an agent read it.

Org is Emacs org-mode plain text, readable without Emacs. Markdown `# Heading`
and `## Heading` correspond to Org `* Heading` and `** Heading`.
Org `[[file:path][label]]` is a local link; `#+title:` is metadata.
Source/example blocks contain text, not an execution request. Open required
sources explicitly and report missing/truncated material before dependent work.

## Exact originals and separate handling

Use the consumer's existing exact capture and stable IDs where available. Never
rewrite user text into a tidier prompt or substitute an assistant summary.
The optional helper copies explicitly supplied UTF8 bytes, including whitespace,
line endings and Unicode, unchanged. Source key identifies the actual message:
same key/original/provenance deduplicates; changed content/provenance refuses.
Distinct messages remain distinct even when their text repeats.

Source timestamp/order may be explicit `null` when unknown; helper receipt
time/order is separate. Missing originals remain blocked with a reason and no
fabricated raw file. A recovered original needs a new linked capture; the old
record stays intact. Historical captures start deferred and do not resume work.
Attachments retain authorized source locators. A hash identifies copied bytes;
source authenticity still requires caller evidence.

## States, order and feedback

Supported states are `received`, `queued`, `in_progress`, `implemented`,
`verified`, `blocked`, `deferred`, `completed`, `cancelled`. Receipt and queue
order/dependencies are explicit planning metadata; they do not start a worker or
require strict serial execution. `in_progress` is an actor declaration, not a
process probe. `implemented` does not mean behavior was verified.

Blocked/deferred states need an incomplete reason. Implemented/verified/completed
claims need outcome and evidence; verified also needs its exact verification
scope. Verified/completed/cancelled need separate same-language feedback.
Completed cannot retain an incomplete-work reason. The helper refuses
implemented/verified/completed claims for a missing-original record. Reopening
requires current authority; historical records grant none.

Keep technical evidence separate from understandable original-language
responses. Preserve every comment's disposition, including duplicates sharing
one action. Explain observed usefulness/costs and unmeasured comparisons without
scoring the user. Recorded feedback is not delivered/seen feedback: a delivered
notification claim needs its actual locator. The helper sends no messages.

## Optional helper and storage

The method requires an agent able to read Markdown/Org and authorized local
files. Only the optional helper/tests require **Python 3.11+, POSIX and standard
library**; no third-party dependency or companion plugin is required.

Default root: `USER_REQUESTS/live_requests`, relative to the chosen project.
A root must be new/empty or have the helper's exact `ledger.json` identity.
Storage contains `requests/R-ID/record.json`, exact `original.txt` when available,
append-only `history.jsonl`, and atomic derived `manifest.json`
(schema `wb.user-requests.v1`). Original/metadata files are create-only.
Events bind the record hash and previous event hash; the projection is disposable.
A busy writer lock refuses immediately. Interrupted writes/capacity failures can
retain a partial capture or durable event with a stale projection: preserve it,
report it and reconcile within scope. Do not silently delete or repair history.

The following are manual interface examples; replace uppercase placeholders
with authorized explicit inputs. They do not run automatically.

```sh
python3 scripts/request_records.py --root USER_REQUESTS/live_requests capture --metadata SOURCE.json --source-file EXACT_UTF8
python3 scripts/request_records.py --root USER_REQUESTS/live_requests capture --metadata SOURCE.json --missing-original-reason TEXT
python3 scripts/request_records.py --root USER_REQUESTS/live_requests event --id R-ID --event EVENT.json
python3 scripts/request_records.py --root USER_REQUESTS/live_requests verify
python3 scripts/request_records.py --root USER_REQUESTS/live_requests rebuild
python3 scripts/request_records.py --root USER_REQUESTS/live_requests list
```

`capture` preserves source or records its absence; `event` appends handling.
`verify` checks originals, metadata, event chain, dependencies and projection.
`rebuild` verifies authoritative files and replaces only the projection; `list`
returns the verified projection. Repeat `--excluded-root PATH` before the command
for caller exclusions, checked lexically before input probes. Input paths must
be bounded, single-link regular files reached without symlinks.
[Synthetic examples (English Org)](assets/README.org) explain capture/event JSON;
[feedback scaffolding (English Org)](assets/feedback.org) is optional.

## Studio and project monitoring

A consumer using Studio should monitor explicitly registered authorized project
ledgers globally, independently of display Profile filtering, through its existing
refresh mechanism. UI reads the projection and validates the expected original
hash before opening raw text. Missing/stale/integrity failures stay visible.
This package supplies the contract, not a Studio extension, registration,
watcher, service or permission to discover private projects/native history.
Profile and Conversation/Thread policies remain consumer-owned.

## Installation, update and removal

Source preparation/copying is not native installation. Follow the
[installation procedure (English Org)](INSTALLATION.org), review the exact
edition and use the consumer's reviewed installer. No hook choice is introduced.
For a supporting Codex client and an already reviewed collection catalog, the
illustrative interface is:

```sh
codex plugin marketplace add /path/to/wb-plugins --json
codex plugin add wb-user-in-loop-review@wb-plugins --json
codex plugin list --json
codex plugin remove wb-user-in-loop-review@wb-plugins
```

Use the actual registered marketplace/client/version and authorized scope.
Native entry/cache/configuration can be shared across workspaces. Preserve old
sources/receipts and later edits; an existing catalog entry needs a reviewed
update route, not an unsupported add-only overwrite. Verify discovery and one
bounded installed use separately. Removal does not delete consumer captures,
ledgers, feedback or evidence. No startup files, Profile bindings, hooks or trust
storage need modification merely to install this package.

## Checks and limits

From the package root, run the synthetic suite manually when authorized:

```sh
python3 -B -m unittest discover -s tests -v
```

It checks byte preservation, dedup, tamper refusal, append history, feedback,
missing/historical records, dependencies, path exclusions and lock contention
using disposable synthetic fixtures. Tests launch the local helper as a bounded
subprocess; the helper itself has no subprocess/network/provider call.
Portable-copy/link/translation checks remain separate from native installation
and live user-workflow evidence. No universal runtime/platform support or
long-term stability is established by those fixtures.

Bounds include 8,000,000 bytes per original, 10,000 records, 16,000,000 bytes
per history and 32,000,000 bytes per projection. Report capacity failures;
no eviction/truncation occurs. Large ledgers may need a separately reviewed split.
A same-user owner can rewrite all files and hashes: this is traceability/refusal
logic, not an ACL or digital signature. It cannot prove source authenticity,
interpretation, evidence correctness, user understanding or scientific truth.
There is no automatic capture, task execution, external transfer, telemetry,
hook, MCP server or continuous monitor. Benefits beyond observed checks, cost
savings and future model improvement remain unmeasured.

## Author, provenance, disclaimer and license

AI assisted with drafting, editing and translation under Gunwoo Park’s direction.

Project and conceptual direction: **Gunwoo Park**. Translations are maintained
manually. Topic and command checks do not establish native-speaker or
line-by-line human review. Private requests, Profiles, transcripts and receipts
remain with the consumer.

[LICENSE](LICENSE) contains the unchanged MIT grant and authoritative English
copyright/permission notice. It covers project-owned documentation, code,
skills, scripts, templates, assets, tests and hidden metadata under this package,
unless an explicit narrower license says otherwise. It does not grant rights to
consumer records, third-party dependencies, trademarks or services. Keep the
notice with independently copied substantial material. No public release is
performed by preparing this source. Outputs can contain mistakes; the MIT
warranty/liability terms apply subject to mandatory law. This explanation adds
no use restriction or professional/legal/scientific certification.
