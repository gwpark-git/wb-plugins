#!/usr/bin/env python3
"""Inspect a selected ontology edition. Only init and revise create files."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import sys

# Support Python isolated mode without a package manager or a user site.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wb_ontology import (Model, Reading, VERSION, create, difference, empty, load,
                         open_edition, validate_template)
from wb_ontology.contract import check, digest


def parser():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--version", action="version", version=VERSION)
    commands = p.add_subparsers(dest="command", required=True)

    def command(name, purpose, read=True, loss=False):
        sub = commands.add_parser(name, help=purpose, description=purpose, allow_abbrev=False)
        if read:
            sub.add_argument("edition", help="Selected directory")
            sub.add_argument("--expect", help="Require a separately retained edition SHA-256")
        if loss:
            sub.add_argument("--without", action="append", default=[], metavar="KEY",
                             help="Simulate loss of a record. Repeat for joint loss.")
        return sub

    c = command("validate", "Check a template, optionally with records", False)
    c.add_argument("template")
    c.add_argument("--records")
    c = command("init", "Create a new project edition", False)
    c.add_argument("template")
    c.add_argument("destination")
    c.add_argument("--records")
    c.add_argument("--project")
    c.add_argument("--audience")
    c = command("revise", "Create a successor from complete proposed inputs")
    c.add_argument("destination")
    c.add_argument("--template")
    c.add_argument("--records", required=True)
    command("diff", "Compare an edition and its direct successor").add_argument("successor")
    command("check", "Recheck the edition and list views")
    command("show", "Inspect one record and its dependencies", loss=True).add_argument("id")
    c = command("find", "Find exact keys, labels and scoped aliases")
    c.add_argument("term")
    c.add_argument("--scope")
    c.add_argument("--within", help="Exact alias context")
    c = command("walk", "Navigate recorded statements without inferring new ones", loss=True)
    c.add_argument("id")
    c.add_argument("--depth", type=int, default=1)
    c.add_argument("--direction", choices=("in", "out", "both"), default="out")
    c.add_argument("--predicate")
    c.add_argument("--limit", type=int, default=200)
    c = command("compare", "Inspect the recorded direction between scopes", loss=True)
    c.add_argument("origin")
    c.add_argument("target")
    c = command("history", "Read a scope at two explicit cutoffs", loss=True)
    c.add_argument("scope")
    c.add_argument("--known", type=int, required=True)
    c.add_argument("--effective", type=int, required=True)
    c = command("matrix", "Render one view from this template", loss=True)
    c.add_argument("view")
    c.add_argument("--focus")
    c = command("impact", "Check the consequences of named losses", loss=True)
    c.add_argument("--source", action="append", default=[], help="Exact source label, never opened")
    for mode, purpose, which in (("ask", "Evaluate an unsaved question file", "query"),
                                 ("context", "Preview a saved question", "id")):
        c = command(mode, purpose, loss=True)
        c.add_argument(which)
        c.add_argument("--budget", type=int, default=8192, help="UTF-8 bytes for the compact preview")
    return p


def summary(model):
    reading = Reading(model)
    return dict(project=model.records["project"], audience=model.records["audience"],
                template=model.records["template"], entries=len(model.entries),
                views={name: v["title"] for name, v in model.template["views"].items()},
                states=Counter(reading.states.values()),
                outcomes=Counter(r["status"] for r in reading.results.values()))


def run(a):
    op = a.command
    if op in ("init", "validate"):
        t = validate_template(load(a.template))
        if op == "validate":
            if a.records is None:
                return dict(result=dict(template=t["id"], version=t["version"], digest=digest(t), views=t["views"]))
            return dict(result=summary(Model(t, load(a.records))))
        if a.records is not None:
            check(a.project is None and a.audience is None, "records already select project and audience")
            d = load(a.records)
        else:
            check(a.project is not None and a.audience is not None,
                  "supply --records or both --project and --audience")
            d = empty(t, a.project, a.audience)
        m = Model(t, d)
        return dict(receipt=create(a.destination, m), result=summary(m))
    m, meta = open_edition(a.edition)
    check(a.expect is None or a.expect == meta["edition"], "unexpected edition")
    if op in ("diff", "revise"):
        if op == "revise":
            t = load(a.template) if a.template is not None else m.template
            new = Model(t, load(a.records))
        else:
            new, child = open_edition(a.successor)
            check(child["parent"] == meta["edition"], "not the direct successor")
        changes = difference(m, new)
        loss = changes["removed"] + changes["changed"]
        if loss:
            changes["prior_loss_scenario"] = Reading(m, loss).impact()
        changes["prior"] = summary(m)
        changes["current"] = summary(new)
        if op == "revise":
            child = create(a.destination, new, (m, meta))
        return dict(receipt=child, result=changes)
    lost = getattr(a, "without", [])
    if op == "impact":
        check(len(set(a.source)) == len(a.source), "repeated source")
        for source in a.source:
            refs = [k for k, row in m.entries.items() if row["source"] == source]
            check(refs, "no record with that exact source")
            lost.extend(refs)
    reading = Reading(m, lost)
    result = {
        "check": lambda: summary(m),
        "show": lambda: reading.describe(a.id),
        "find": lambda: reading.find(a.term, a.scope, a.within),
        "walk": lambda: reading.walk(a.id, a.depth, a.direction, a.predicate, a.limit),
        "compare": lambda: reading.comparison(a.origin, a.target),
        "history": lambda: reading.history(a.scope, a.known, a.effective),
        "matrix": lambda: reading.matrix(a.view, a.focus),
        "impact": reading.impact,
        "context": lambda: reading.context(a.id, a.budget),
        "ask": lambda: reading.ask(load(a.query), a.budget),
    }[op]()
    return dict(receipt=meta, without=sorted(lost), result=result)


def main():
    args = parser().parse_args()
    try:
        answer = run(args)
        answer["license_summary"] = [
            {"material": "wb-ontology " + VERSION,
             "notice": "Gunwoo Park. Retain the MIT grant in LICENSE and the scope in NOTICE.md."},
            {"material": platform.python_implementation() + " " + platform.python_version(),
             "notice": "See the interpreter LICENSE and bundled notices. Project data retain their own terms."}]
        print(json.dumps(answer, ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, OSError, RecursionError) as exc:
        print("Refused:", str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
