# wb Multiagent System

[AI-generated text](#ai-assistance)

Coordinate authorized work across independent agents, runtimes and people
using one agreed handoff and the existing Workbench authorities. A Manager
can prepare a task for an independently operated environment even when it
cannot invoke that environment.

For a completed calibration review, inspect the Case task acceptance, the reviewer’s actual result and the source owner’s integration separately. A managed Sub return also needs its receiving Main’s acknowledgement. The [receiving procedure](references/protocol.org) describes the original-operation readback.

Start with the [coordination protocol](references/protocol.org) and the
[handoff worksheet](assets/handoff.org). For example, ask an independent
reviewer to check a bounded document against an explicit acceptance test.
Pin the document edition, give the receiver only the approved context, and
have the recipient record acceptance, a question or a refusal. Keep the
acceptance separate from actual execution and return the review with evidence.

Use the receiving workspace's Session Protocols and Agent Profiles when
those records are involved. The receiving environment's existing
authorization, User-in-Loop Review, source owners, verification and
provider policies continue to govern. The optional [case CLI](scripts/coordinate.py)
requires Python 3.11+ on POSIX with a local filesystem supporting
advisory locks and atomic replacement. The human document workflow
requires no code or GUI.

## Installation

Use the reviewed local plugin-installation procedure for the receiving
runtime. The Codex selector after native registration is
`wb-multiagent-system:multiagent-system`. The package carries no hooks,
runtime adapter, model, credential requirement or service. Install only the
package; select a single private case directory when applying the optional
CLI. Disable or uninstall the skill through the relevant runtime controls.
The consumer retains all cases, Profile records and prior evidence.

See the [protocol](references/protocol.org) for the case CLI and
[verification boundaries](references/verification.org) for conformance. Use the
[shared Workspace runtime guidance](references/runtime-boundaries.org) to record
and verify separate native and API clients on a common project mount. Use
[environment governance](references/environment-governance.org) for the
Primary Environment, subordinate development and integration responsibility.
For diagnosed runtime limitations, use the
[existing-case improvement procedure](references/improvement.org) for
two-way evidence, integration and receiving verification.

Source 0.1.2 adds the [specialized API task handoff contract](references/protocol.org#specialized-api-handoff)
and aligns the Case reference with the current full-history storage helper.
Use an existing offer to deliver an authorized specialized task and verify the
returned artifact digest, provenance and acceptance evidence at the receiver.
The Case helper records decisions and effects. Launch follows the receiving
runtime's admitted route.

## Was the task completed?

A local visit lets an individual work in the host Thread. Use an operational handoff instead when the other environment must exercise its own authority. Agree on the permitted input and the evidence to return before dispatch. If the sender loses the reply, recover the original Case and inspect the recipient's disposition. An offer, acceptance, produced artifact and verified result are separate observations. Keep the case open when the requested evidence is missing.

See [runtime boundaries](references/runtime-boundaries.org) and the [current source manifest](plugin.json).

## Author and project information

Gunwoo Park is the author and Project Director of Agentic Workbench (wb)
and defined the cross-runtime collaboration requirements. The package is
provided under the [MIT license](LICENSE).

### AI assistance

OpenAI Codex assisted with the protocol, implementation, verification and
shared Workspace runtime guidance.
Operational evidence and the researcher's authority remain with the consumer.
