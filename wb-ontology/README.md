# wb Ontology

[AI-generated text](#documentation-provenance)

**Gunwoo Park · Agentic Workbench**
Version 0.1.0 · Python 3.11 or later on POSIX · Standard library only

Which decisions need another look when an input changes? Record the direction
of a relationship, name the job each source does in a question and try removing
one source. The result shows the affected questions, missing evidence and any
surviving alternatives. An objection stays visible even if its source disappears.

You can also use this Plugin with no questions at all. For example, an archive
can count holdings by location using its own vocabulary and table definitions.

## Try a figure handoff

The invented [caption example](examples/records.json) asks whether another
editor can check a figure. Its **Template** defines two kinds of records and
the meaning of a citation. A **project edition** pairs one definition with
the records selected for one audience. A **view** selects and displays
part of that edition. Here the two views are `citations` and `readiness`.

From the package root, choose an unused directory in private local storage.
These commands use a new temporary directory and require no agent session.

```sh
work=$(mktemp -d)
tool="$PWD/scripts/ontology.py"
python3 -IB "$tool" validate examples/template.json --records examples/records.json
python3 -IB "$tool" init examples/template.json "$work/first" --records examples/records.json
python3 -IB "$tool" matrix "$work/first" citations
python3 -IB "$tool" impact "$work/first" --without index
python3 -IB "$tool" context "$work/first" inspect
```

The citation points from `map` to `index`. Removing the key to the labels
affects the caption and then the question. Look in
`result.changes.inspect.via` for `index → caption → inspect`. The answer
moves from `review` to `unresolved`. The last command sees the intact
edition again. A complete reading permits inspection. The editor decides
whether to proceed.

## Correct a record and keep the original

Suppose the editor actually withdraws the key. First prepare the proposed
records separately. Continue in the same shell.

```sh
python3 -IB - "$work" <<'PY'
from pathlib import Path
import json
import sys
dest = Path(sys.argv[1])
data = json.loads((dest / "first/records.json").read_text())
entry, = [r for r in data["items"] if r["id"] == "index"]
entry.update(state="withdrawn", revision="2")
(dest / "proposal.json").write_text(json.dumps(data, indent=2))
PY
python3 -IB "$tool" revise "$work/first" "$work/second" --records "$work/proposal.json"
python3 -IB "$tool" diff "$work/first" "$work/second"
python3 -IB "$tool" matrix "$work/second" readiness
python3 -IB "$tool" check "$work/first"
```

The second edition reports one changed entry and an unresolved question.
The first still reports one review. Keep its receipt separately for a later
`check --expect`. Reusing a destination is refused. Choose another unused
name to retry. For a real project confirm the source change with its owner.

## Bring your own method

- **Start empty.** Run `python3 -IB "$tool" init examples/template.json "$work/blank" --project study --audience "study team"`. Format a working copy with `python3 -m json.tool "$work/blank/records.json" "$work/draft.json"`. Add entries and use `revise`. Work outside the edition directories.
- **Use a worked method.** The optional **ontology** child of **wb-templates** supplies a review method with seven views and an independent archive example. Supply either definition to the same command. Its records and method can be copied into a new edition without keeping the original checkout.
- **Define a new method.** Read the [data contract](references/contract.org) for directed types, ordered evidence, history, scope comparisons and grouped tables. Follow the [operating guide](references/operations.org) for fresh questions, recovery, limits and the local Python interface.
- **Install the skill.** See [installation and verification](INSTALLATION.org). The [skill](skills/ontology/SKILL.md) helps an agent select the same commands. Running the local examples does not require installation.

Use only operational records already cleared for everyone reading the edition.
The program never opens a locator, scans a project or registers a Session
Profile. Keep source access, authentication, scientific knowledge links and
decisions with their original owners. Read the
[practice sheet](examples/practice.md) to record a local trial.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| wb-ontology | Gunwoo Park, Agentic Workbench, version 0.1.0. Keep [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md). Record the actual software revision and the full edition digest returned by the command. |
| Python | Record the interpreter version returned in the output and retain the applicable interpreter license and bundled notices when distributing it. |

## Reading the guides

Open an Org file as plain text in any editor. A line beginning with
`#+title:` is metadata. One or two leading stars mark a heading or
subheading. A link such as `[[file:README.md][Introduction]]` names a
file and a label. A source block shows an example and does not execute
when read as text.

## Author and project information

Gunwoo Park directs the project and its research workflow. The package
provides local operational analysis. A project owner decides what evidence
belongs in a reading and what can be shared.

## Documentation provenance

OpenAI Codex assisted with implementation, examples, tests and English
documentation under Gunwoo Park's direction. The caption and its records
are invented for instruction. No example represents a research finding.
