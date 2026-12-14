"""Emit an inert, disposable projection for the existing wb Ontology consumer."""
from plugin_installer import require, text_json

BOUND = "Local selection and discovery only. No permission, trust, execution or release claim."


def project(report):
    """Retain scope dependencies and distinguish missing evidence from differences."""
    template = {
        "schema": "wb.ontology.template.v1", "id": "setup", "version": "1", "domain": "operational",
        "title": "Which selected capabilities need attention?",
        "kinds": {"collection": "A selected distribution", "plugin": "An expected plugin edition",
                  "skill": "A named workspace Skill", "entry": "A selected reading or package entry"},
        "predicates": {
            "includes": {"meaning": "Selected in this installation mode.",
                         "pairs": [["collection", "plugin"], ["collection", "entry"]]},
            "requires": {"meaning": "First use also includes this collection.",
                         "pairs": [["collection", "collection"]]},
            "offers": {"meaning": "The package declares this Skill for discovery.", "pairs": [["plugin", "skill"]]}},
        "roles": {"basis": "require"}, "minimum": ["basis"], "tables": {},
        "views": {
            "selection": {"title": "Selection, dependencies and Skills", "from": "links",
                          "columns": ["subject", "predicate", "object", "state", "limit"]},
            "readiness": {"title": "Evidence available for review", "from": "questions",
                          "columns": ["id", "text", "status", "evidence_complete"]}}}
    records = {
        "schema": "wb.ontology.records.v1", "project": "workbench", "audience": "local operator",
        "template": "setup@1", "scopes": {}, "items": [], "links": [], "questions": [],
        "tables": {}, "aliases": [], "bridges": [], "history": []}

    def add(group, key, state="observed", revision=None, **data):
        records[group].append(dict(id=key, state=state, owner="wb-plugin-installer", scope="project",
                                   source="doctor " + report["scope"], revision=revision or report["mode"],
                                   limit=BOUND, **data))
        return key

    def state_of(name, entry_scope=None):
        findings = [f for f in report["findings"]
                    if f["component"] == name and f.get("entry_scope") == entry_scope]
        return ("unavailable" if any(f["severity"] == "problem" for f in findings)
                else "unresolved" if findings else "observed")

    previous, dependencies = None, []
    for scope in report["collections"]:
        group = scope[3:]
        source = add("items", "collection." + scope, state_of(scope), kind="collection", label=scope)
        if previous:
            dependencies.append(add("links", "requires." + group, state_of(previous.removeprefix("collection.")),
                                    subject=source, predicate="requires", object=previous))
        previous = source
        for name, row in report[group].items():
            kind = "plugin" if group == "plugins" else "entry"
            # Template and Application catalogs can share a local identifier.
            key = "plugin." + name if kind == "plugin" else "entry." + group + "." + name
            state = row.get("state") or state_of(name, scope if kind == "entry" else None)
            target = add("items", key, state, row.get("version"), kind=kind, label=name)
            dependencies.append(add("links", "include." + group + "." + name, state, subject=source,
                                    predicate="includes", object=target))
            for skill in row.get("skills", []):
                seen = row.get("native", {}).get("visible_skills")
                evidence = "unresolved" if seen is None else "observed" if skill in seen else "unavailable"
                leaf = add("items", "skill." + skill, evidence, kind="skill", label=skill)
                dependencies.append(add("links", "offer." + skill, evidence, subject=target,
                                        predicate="offers", object=leaf))
        add("questions", "check." + group, text="Can the selected " + scope + " evidence be reviewed?",
            uses=[{"ref": ref, "role": "basis", "reason": "Required for this selection."} for ref in dependencies])
    return template, records


def export(report, directory, protected):
    """Write one new local evidence pair outside the selected package directories."""
    require(not any(directory.is_relative_to(root) for root in protected),
            "Use a fresh private graph directory outside sources and Codex home.")
    pair = project(report)
    directory.mkdir(mode=0o700, exist_ok=False)
    for name, data in zip(("template.json", "records.json"), pair):
        with (directory / name).open("x", encoding="utf-8") as stream:
            stream.write(text_json(data))
