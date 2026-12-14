"""Validate and index one owner-selected edition. Never open a record locator."""
from collections import defaultdict
from copy import deepcopy

from .contract import (LIMIT, RECORDS, STATES, check, encode, fields, items, key, keys,
                       mapping, number, ordered, text, validate_template)


class Model:
    def __init__(self, template, records):
        template, records = deepcopy(template), deepcopy(records)
        self.template = t = validate_template(template)
        self.records = d = fields(records, "schema project audience template scopes items links questions "
                                          "tables aliases bridges history")
        check(len(encode(t)) <= LIMIT and len(encode(d)) <= LIMIT, "oversize edition")
        check(d["schema"] == RECORDS and d["template"] == t["id"] + "@" + t["version"],
              "records do not select this template version")
        key(d["project"])
        text(d["audience"])
        check("project" not in mapping(d["scopes"]), "project is the shared scope")
        for spec in d["scopes"].values():
            fields(spec, "purpose limit")
            text(spec["purpose"])
            text(spec["limit"])
        self.scopes = {"project", *d["scopes"]}
        self.entries = {}
        self.deps = {}
        self.items = self._index("items", "kind label", "depends")
        self.links = self._index("links", "subject predicate object", "witness missing_kind")
        self.questions = self._index("questions", "text uses", "reading method")
        check(len(self.entries) <= 20000, "too many entries")
        for name, row in self.items.items():
            text(row["label"])
            check(key(row["kind"]) in t["kinds"], "unknown item kind")
            self.deps[name] = keys(row.get("depends", []))
            for ref in self.deps[name]:
                self._ref(ref, row["scope"])
        self._links()
        for name, row in self.questions.items():
            self.deps[name] = self._uses(row)
        self.order = ordered(self.deps)
        self._tables()
        self._scopes()

    def _index(self, group, extra, optional):
        index = {}
        for row in items(self.records[group]):
            fields(row, "id scope owner source revision limit " + extra, "state locator " + optional)
            name = key(row["id"])
            check(name not in self.entries, "ambiguous entry identity")
            check(key(row["scope"]) in self.scopes, "unknown scope")
            check(key(row.get("state", "observed")) in STATES, "unknown availability")
            for col in ("owner", "source", "revision", "limit", "locator", "reading", "method"):
                if col in row:
                    text(row[col])
            index[name] = self.entries[name] = row
        return index

    def _ref(self, ref, scope):
        check(key(ref) in self.entries, "unknown reference " + ref)
        check(self.entries[ref]["scope"] in ("project", scope),
              "cross-scope dependency, use a separate directed comparison")
        return ref

    def _links(self):
        graphs = defaultdict(lambda: defaultdict(list))
        for name, row in self.links.items():
            scope = row["scope"]
            rule = self.template["predicates"].get(key(row["predicate"]))
            check(rule is not None, "unknown predicate")
            subject, target = self._ref(row["subject"], scope), key(row["object"])
            check(subject in self.items and subject != target, "expected distinct item endpoints")
            dependencies = [subject]
            if target in self.entries:
                self._ref(target, scope)
                check(target in self.items and "missing_kind" not in row, "invalid target")
                kind = self.items[target]["kind"]
                dependencies.append(target)
            else:
                check(rule.get("optional") and "missing_kind" in row, "missing required target")
                kind = key(row["missing_kind"])
            check([self.items[subject]["kind"], kind] in rule["pairs"], "invalid direction or kinds")
            policy = rule.get("witness", "optional")
            if "witness" in row:
                check(policy != "forbidden", "unexpected witness")
                dependencies.append(self._ref(row["witness"], scope))
            else:
                check(policy != "required", "missing witness")
            self.deps[name] = list(dict.fromkeys(dependencies))
            if rule.get("strict"):
                graphs[row["predicate"]][target].append(subject)
        for group in graphs.values():
            ordered(group)

    def _uses(self, row, pending=()):
        text(row["text"])
        text(row["limit"])
        check(key(row["scope"]) in self.scopes, "unknown scope")
        roles, seen, deps = set(), set(), []
        for u in items(row["uses"], 512, 1):
            fields(u, "ref role reason", "route restriction")
            ref = key(u["ref"])
            if ref not in pending:
                self._ref(ref, row["scope"])
            role = key(u["role"])
            effect = self.template["roles"].get(role)
            check(effect is not None, "unknown role")
            roles.add(role)
            check((effect == "alternative") == ("route" in u), "alternative needs a route")
            route = key(u["route"]) if "route" in u else None
            check(route != "common", "common is reserved for shared requirements")
            text(u["reason"])
            check(("restriction" in u) == (effect == "advice"), "advice needs a restriction")
            if "restriction" in u:
                text(u["restriction"])
            token = (ref, role, route)
            check(token not in seen, "duplicate use")
            seen.add(token)
            if effect != "advice":
                deps.append(ref)
            else:
                check(ref in self.items and not self.items[ref].get("depends"), "use a primary advisory item")
        check(set(self.template.get("minimum", [])) <= roles, "missing mandatory role")
        check(any(self.template["roles"][r] in ("require", "alternative") for r in roles),
              "a question needs a premise or an alternative")
        return list(dict.fromkeys(deps))

    def _tables(self):
        defs = self.template["tables"]
        check(mapping(self.records["tables"]).keys() == defs.keys(), "missing or unknown table")
        for name, table in defs.items():
            spec, identities = table["fields"], set()
            for row in items(self.records["tables"][name]):
                check(isinstance(row, dict) and row.keys() == spec.keys(), "wrong observation fields")
                refs, scopes = set(), set()
                for col, sort in spec.items():
                    value = row[col]
                    if sort == "integer":
                        number(value)
                    elif sort == "text":
                        text(value)
                    else:
                        check(key(value) in self.entries, "unknown observation endpoint")
                        if sort == "question":
                            check(value in self.questions, "expected question")
                        elif sort.startswith("kind:"):
                            check(value in self.items and self.items[value]["kind"] == sort[5:],
                                  "wrong observation kind")
                        refs.add(value)
                        scopes.add(self.entries[value]["scope"])
                check(len(scopes - {"project"}) <= 1, "observation crosses scopes")
                if "bound" in table:
                    question = row[table["bound"]]
                    check(refs - {question} <= set(self.deps[question]), "unbound observation")
                identity = tuple(row[c] for c in table["key"])
                check(identity not in identities, "duplicate observation key")
                identities.add(identity)

    def _scopes(self):
        aliases, pairs, history = set(), set(), set()
        for row in items(self.records["aliases"]):
            fields(row, "term within ref use limit")
            text(row["use"])
            text(row["limit"])
            check(key(row["ref"]) in self.entries, "unknown alias target")
            token = (text(row["term"]).casefold(), text(row["within"]), row["ref"])
            check(token not in aliases, "duplicate alias")
            aliases.add(token)
        for row in items(self.records["bridges"]):
            fields(row, "origin target topic left right relation basis allowed limit")
            a, b = key(row["origin"]), key(row["target"])
            check(a != b and {a, b} <= self.scopes, "invalid scope direction")
            for c in ("relation", "allowed", "limit"):
                text(row[c])
            self._ref(row["left"], a)
            self._ref(row["right"], b)
            self._ref(row["basis"], a)
            token = (a, b, text(row["topic"]), row["left"], row["right"])
            check(token not in pairs, "ambiguous directed comparison")
            pairs.add(token)
        for row in items(self.records["history"]):
            fields(row, "identity scope recorded effective state item meaning limit")
            check(key(row["scope"]) in self.scopes, "unknown history scope")
            self._ref(row["item"], row["scope"])
            text(row["meaning"])
            text(row["limit"])
            number(row["effective"])
            check(row["state"] in ("available", "withdrawn"), "invalid history state")
            token = (row["scope"], key(row["identity"]), number(row["recorded"]))
            check(token not in history, "ambiguous event order")
            history.add(token)
