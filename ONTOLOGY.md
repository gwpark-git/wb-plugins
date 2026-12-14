# What changes when a source goes missing?

**A first exercise with wb-ontology** · Gunwoo Park, Agentic Workbench
· [Documentation provenance](DOCUMENTATION_PROVENANCE.json)

You have a picture of a route and its caption. The caption refers to a key
that explains the labels. If that key disappears, can someone still open
the picture? Can a second editor check the citation? Those questions ask
for different evidence. The [example](wb-ontology/examples/records.json)
records only the second one.

## Begin with a sentence

**The map cites the key.** Read it left to right. The map is a figure,
the key is a record and *cites* has a direction. The editor labels that
statement `caption` and says where to find its source. A second editor
also needs the note restricting how the material may be used.

- An **ontology** defines what you can name and what each connection
  means. This [small definition](wb-ontology/examples/template.json)
  allows a figure to cite a record.
- A **relationship map** follows the statements an owner entered.
  Here the only arrow goes from the map to the key.
- **Relevance** depends on the question. The use restriction has no arrow
  on this map. The question nevertheless requires it.
- A **matrix** lays out selected records for comparison. The `citations`
  view shows the arrow. The `readiness` view shows whether a person
  has enough material to inspect the citation.

## Run one check locally

Use a trusted copy of wb-plugins on POSIX with Python 3.11 or later.
Start at the collection root and run these commands in one shell.
They create one example in a fresh temporary directory.

```sh
work=$(mktemp -d)
tool="$PWD/wb-ontology/scripts/ontology.py"
example="$PWD/wb-ontology/examples"
python3 -IB "$tool" init "$example/template.json" "$work/study" --records "$example/records.json"
python3 -IB "$tool" walk "$work/study" map
python3 -IB "$tool" matrix "$work/study" citations
python3 -IB "$tool" impact "$work/study" --without index
python3 -IB "$tool" impact "$work/study" --without terms
python3 -IB "$tool" matrix "$work/study" readiness
```

Read `result.changes.inspect` for each trial. The paths in `via`
explain the effect. Compare the `before` and `after` sections.

| What you try | Follow the dependency | What changes |
|---|---|---|
| Remove the label key in the trial | `index → caption → inspect` | The citation lacks an endpoint. Its review route disappears. |
| Remove the restriction instead | `terms → inspect` | The citation still has both endpoints. A required condition is absent. |
| Read again without a loss | The saved edition is intact | `review` means an editor can start inspecting the citation. |

The arrow in the map states who cites what. The first dependency path
starts at the missing key and follows the effect back to the question.
Reversing the original citation would give the wrong meaning.

A discovered path is a reason to look. A decision can keep its status
when an alternative survives. A missing path might reveal an omission in
the records. Check the underlying sources before taking action.

## Why keep this information as work grows?

An editor can remember one caption. Across several figures, editions
and teams, a single note may limit many uses. Meanwhile a file cited
by many figures may have a checked replacement. A count of links cannot
tell the editor which loss blocks work.

For one possible type of directed connection between distinct items,
ten items allow up to 90 pairs and a hundred allow up to 9,900. The
questions, sources and allowed types narrow what is worth checking.
Track direct links, questions reached and decisions changed separately.
Keep an explicit list of questions you have yet to assess.

| A practical question | What to use | Where judgment enters |
|---|---|---|
| What does this name refer to? | `find`, `show` and `walk` trace labels, entries and explicit statements. | Choose between competing meanings with the source owner. |
| Can another team use this result? | `compare` and `history` reveal a recorded direction and what was known at a cutoff. | Confirm purpose, scope and permission with the receiver. |
| What if a record or procedure changes? | `impact` tries a withdrawal. `diff` compares successive saved editions. | Verify that a real change behaves like the trial. |
| Which evidence should a new question carry? | `ask` checks a draft. `context` previews required records within a byte budget. | Supply the assumptions, review gaps and decide what may be shared. |
| Is the proposed simplification safe? | Compare the affected questions and surviving alternatives under each proposal. | Specify the objective, checks to preserve, costs and acceptable failures. |

The program reads only the supplied operational records. It cannot
establish that a source is true, authorize reuse or add a scientific
connection for a researcher. A procedure, a notation and a scientific
interpretation may each need a separate question.

## From impact to optimization

Suppose an editor can check a conversion using a hand count or a parser
log. Keeping one minimizes the number retained for routine review. If
review must survive losing either record, both are necessary. If both
depend on one missing rule, neither helps. The count alone tells us
nothing about actual time saved.

Try the independent **wb-templates** example under
`methods/ontology-decisions/README.md`. Its offline worksheet compares
four choices under three goals. The example supplies the choices and
counts records. The Plugin evaluates the declared evidence. Projects
can supply their own questions, rules and views.

Next, [save a correction without losing the earlier edition](wb-ontology/README.md)
or read the [commands and recovery steps](wb-ontology/references/operations.org).
Org files open as plain text. For a first project, start with one decision
someone will revisit and one counterexample that could change it.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| wb-ontology and the caption exercise | Gunwoo Park, version 0.1.0. Keep the [MIT license](wb-ontology/LICENSE) and [scope notice](wb-ontology/NOTICE.md). Record the full edition digest returned by `init` to identify the inputs. |
| Interpreter and optional examples | Record the actual Python version. CPython uses the PSF license with bundled notices. The optional ontology 1.0.0 collection in wb-templates has its own MIT grant. Project records retain their owner's terms. |
