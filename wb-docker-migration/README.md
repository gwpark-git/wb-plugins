# wb Docker Migration

[AI-generated text](#provenance)

Use this protocol to determine whether a research environment still supports the same work after its Docker Sandbox is replaced. It also supports comparable qualification before and after an installation or runtime change. Gunwoo Park directs the Workbench project.

Start with the [phase protocol](references/protocol.org). The protocol is English Org plain text. Inventory and test the source, checkpoint the writers and shared workspace, perform the approved Host cutover, then rerun the same checks and review differences. Use the consumer's verification suites for the scientific, operational, security and interface checks. Keep the evidence, Host commands and approval records in that workspace.

**A numerical check passes but the reader cannot open the result.** Keep both observations. Match the comparison to the retained input and procedure, then inspect the post-migration viewer check. If the viewer needs an unavailable service, record the check as blocked. A passing solver check leaves usability on the replacement system unresolved.

## Checking reports

From the package directory, use Python 3.9 or later and explicit input paths. The digest for comparison comes from the independently retained old checkpoint.

```sh
python3 scripts/qualification.py validate old-run.json
python3 scripts/qualification.py validate new-run.json
python3 scripts/qualification.py compare old-run.json new-run.json --pre-sha256 "$retained_pre_sha256"
```

A report uses schema `wb.environment-qualification.v1`, a unique `run_id`, `phase` (`pre` or `post`), `suite_sha256` for the frozen test catalog and a nonempty `results` array. Each unique `id` has `procedure`, `fixture`, `kind` (deterministic, component, integration, provider or operator), `status` (pass, fail, blocked or untested), `basis` (live, historical or none), `evidence` (a list of locator strings) and a written `detail`. A live pass or fail needs evidence. Keep version/configuration observations in the run or companion inventory. The comparison retains both result objects for review.

The helper validates fields, checks the pre-report digest and prints differences. It executes no test commands and never opens evidence locators. The caller verifies referenced evidence, catalog coverage, target and Host configuration, and records the researcher's decision. Diagnostics exit nonzero for invalid input. A successful comparison can report regressions.

## Setup and removal

Install this declarative skill through an authorized local marketplace, or read the protocol and invoke the script directly. The package uses the Python standard library. There are no hooks, network connections, services, credential collectors or automatic migration actions. Removing the skill through the native plugin manager leaves consumer records with their owner. Docker Sandbox commands depend on the Host product release and belong in the dated consumer operator guide.

## Provenance

Gunwoo Park provided project direction and the migration and qualification requirements. OpenAI Codex prepared this protocol, documentation and helper under that direction. Internal receipts and qualification results belong to the consumer. This package follows the collection's [MIT license](LICENSE).
