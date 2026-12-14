"""Independent operational queries over validated, permitted rows."""
from collections import defaultdict, deque

from .contract import check, encode, fields, key, keys, number, text


class Reading:
    """One reproducible evaluation, possibly with an explicit hypothetical loss."""

    def __init__(self, model, without=()):
        self.model = model
        self.effects = model.template["roles"]
        self.without = lost = set(keys(list(without), 20000))
        check(lost <= model.entries.keys(), "unknown withdrawal")
        self.states, self.results, self.challenges = {}, {}, {}
        self.previous = {}
        distance = {}
        for name in model.order:
            row = model.entries[name]
            deps = model.deps[name]
            touched = [k for k in deps if k in distance]
            if name in lost:
                distance[name] = 0
                self.previous[name] = None
            elif touched:
                parent = min(touched, key=lambda p: (distance[p], p))
                self.previous[name] = parent
                distance[name] = distance[parent] + 1
            state = "withheld" if name in lost else row.get("state", "observed")
            issues = []
            if name in model.questions:
                result = self._assess(row)
                if state != "observed":
                    result.update(status="unresolved", available_routes=[], evidence_complete=False)
                elif not result["evidence_complete"]:
                    state = "incomplete"
                issues = sorted(set(result["objections"] + result["inherited_objections"]))
                self.results[name] = result
            else:
                if name in model.links:
                    if "missing_kind" in row and state == "observed":
                        state = "unresolved"
                    if model.template["predicates"][row["predicate"]].get("carry"):
                        issues = self.challenges[row["witness"]]
                if state == "observed" and any(self.states[p] != "observed" for p in deps):
                    state = "dependent gap"
            self.states[name] = state
            self.challenges[name] = issues

    def _assess(self, question):
        roles, groups = defaultdict(list), defaultdict(list)
        inherited, gaps = set(), []
        for u in question["uses"]:
            ref, effect = u["ref"], self.effects[u["role"]]
            roles[effect].append(ref)
            if effect == "alternative":
                groups[u["route"]].append(ref)
            if effect not in ("context", "advice"):
                inherited.update(self.challenges.get(ref, ()))
            if effect in ("limit", "challenge") and self.states.get(ref) != "observed":
                gaps.append(ref)

        def absent(refs):
            return [r for r in refs if self.states.get(r) != "observed"]

        missing = {route: absent(roles["require"] + group)
                   for route, group in sorted((groups or {"common": []}).items())}
        surviving = [route for route, unmet in missing.items() if not unmet]
        complete = bool(surviving) and not gaps
        challenges = roles["challenge"]
        advice = [k for k in roles["advice"] if k in self.without or
                  self.model.entries[k].get("state", "observed") != "observed"]
        status = "conflict" if challenges or inherited else "review" if complete else "unresolved"
        return dict(status=status, evidence_complete=complete, available_routes=surviving,
                    alternatives=missing, mandatory_gaps=gaps, objections=challenges,
                    inherited_objections=sorted(inherited), withdrawn_challenges=absent(challenges),
                    context_lost=absent(roles["context"]), lost_advice=advice)

    def path(self, ref):
        path = []
        while ref is not None and ref in self.previous:
            path.append(ref)
            ref = self.previous[ref]
        return path[::-1]

    def impact(self):
        check(self.without, "supply at least one withdrawal")
        baseline = Reading(self.model)
        changes = {}
        for name, row in self.model.questions.items():
            advice = [r for r in row["uses"] if self.effects[r["role"]] == "advice"
                      and r["ref"] in self.without]
            if name not in self.previous and not advice:
                continue
            before, after = baseline.results[name], self.results[name]
            via = []
            if name in self.without:
                via.append(dict(ref=name, path=[name], reason="question withheld"))
            for u in row["uses"]:
                if u["ref"] in self.previous and self.effects[u["role"]] != "advice":
                    via.append(dict(u, path=self.path(u["ref"]) + [name]))
            changes[name] = dict(id=name, scope=row["scope"], before=before, after=after,
                                 altered=before != after, via=via, advisory=advice)
        return dict(changes=changes, reached=sorted(self.previous),
                    unassessed=sorted(self.model.questions.keys() - changes.keys()))

    def describe(self, ref):
        check(key(ref) in self.model.entries, "unknown identity")
        row = self.model.entries[ref]
        result = dict(record=row, state=self.states[ref], objections=self.challenges[ref],
                      dependencies=self.model.deps[ref], path=self.path(ref))
        if ref in self.results:
            result["assessment"] = self.results[ref]
        return result

    def find(self, term, scope=None, within=None):
        """Show ambiguous matches with their original meanings. Never resolve by similarity."""
        check(scope is None or scope in self.model.scopes, "unknown scope")
        exact = text(term)
        term = exact.casefold()
        check(within is None or any(a["within"] == within for a in self.model.records["aliases"]),
              "unknown alias context")

        def visible(name):
            return scope is None or self.model.entries[name]["scope"] in ("project", scope)

        aliases = [a for a in self.model.records["aliases"]
                   if a["term"].casefold() == term and visible(a["ref"])
                   and (within is None or a["within"] == within)]
        names = {a["ref"] for a in aliases}
        for ref, row in self.model.entries.items():
            if within is None and visible(ref) and (ref == exact or
                    any(row.get(c, "").casefold() == term for c in ("label", "text"))):
                names.add(ref)
        return dict(matches=sorted(names), aliases=aliases, ambiguous=len(names) > 1,
                    states={k: self.states[k] for k in sorted(names)})

    def walk(self, start, depth=1, direction="out", predicate=None, limit=200):
        """A bounded map of recorded edges in their original direction."""
        check(key(start) in self.model.items and 1 <= number(depth) <= 16, "check start and depth")
        check(1 <= number(limit) <= 2000 and direction in ("out", "in", "both"), "check limit or direction")
        check(predicate is None or key(predicate) in self.model.template["predicates"], "unknown predicate")
        edges = defaultdict(list)
        for name, row in sorted(self.model.links.items()):
            if predicate and row["predicate"] != predicate:
                continue
            a, b = row["subject"], row["object"]
            if direction in ("out", "both"):
                edges[a].append((name, b))
            if direction in ("in", "both"):
                edges[b].append((name, a))
        queue, seen, found = deque([(start, 0)]), {start}, {}
        while queue:
            node, step = queue.popleft()
            if step >= depth:
                continue
            for name, dest in edges[node]:
                if name in found:
                    continue
                if len(found) == limit:
                    return dict(edges=list(found.values()), truncated=True)
                found[name] = self.describe(name)
                if self.states[name] == "observed" and dest not in seen:
                    seen.add(dest)
                    queue.append((dest, step + 1))
        return dict(edges=list(found.values()), truncated=False)

    def comparison(self, origin, target):
        check(origin != target and {origin, target} <= self.model.scopes, "invalid scope direction")
        return [r for r in self.bridge_rows() if r["origin"] == origin and r["target"] == target]

    def bridge_rows(self):
        for r in self.model.records["bridges"]:
            yield dict(r, availability=self.availability(r[c] for c in ("basis", "left", "right")))

    def availability(self, refs):
        return "observed" if all(self.states[r] == "observed" for r in refs) else "incomplete"

    def history(self, scope, known, effective):
        check(scope in self.model.scopes, "unknown scope")
        number(known)
        number(effective)
        latest = {}
        for row in self.model.records["history"]:
            if row["scope"] != scope or row["recorded"] > known or row["effective"] > effective:
                continue
            token = row["identity"]
            if token not in latest or row["recorded"] > latest[token]["recorded"]:
                latest[token] = dict(row, availability=self.states[row["item"]])
        rows = sorted(latest.values(), key=lambda r: (r["effective"], r["recorded"], r["identity"]))
        return dict(scope=scope, known=known, effective=effective,
                    visible=[r for r in rows if r["state"] == "available"],
                    withdrawn=[r for r in rows if r["state"] == "withdrawn"])

    def ask(self, query, budget=8192):
        """A temporary question may identify explicit unmet needs."""
        fields(query, "scope text limit uses", "needs")
        pending = set(keys(query.get("needs", [])))
        check(not pending.intersection(self.model.entries) and all(k.startswith("need:") for k in pending),
              "use distinct new need: keys")
        deps = self.model._uses(query, pending)
        check(pending <= set(deps), "unused need")
        return self._packet(query, self._assess(query), budget)

    def context(self, name, budget=8192):
        check(key(name) in self.results, "unknown question")
        return self._packet(self.model.questions[name], self.results[name], budget)

    def _packet(self, question, assessment, budget):
        check(number(budget) <= 1048576, "context budget exceeds 1 MiB")
        primary, optional = set(), set()

        def select(row, result):
            routes = result["available_routes"]
            for u in row["uses"]:
                effect = self.effects[u["role"]]
                secondary = effect in ("context", "advice") or (
                    effect == "alternative" and routes and u["route"] != routes[0])
                (optional if secondary else primary).add(u["ref"])
            primary.update(result["inherited_objections"])

        select(question, assessment)
        # Traverse in reverse topological order so nested challenges and all
        # mandatory premises are included without expanding a shared path twice.
        for ref in reversed(self.model.order):
            if ref in primary:
                if ref in self.model.questions:
                    select(self.model.questions[ref], self.results[ref])
                else:
                    primary.update(self.model.deps[ref])
        optional.difference_update(primary)

        def cite(ref):
            if ref not in self.model.entries:
                return dict(id=ref, state="unmet")
            item = self.model.entries[ref]
            citation = {k: item[k] for k in ("id", "scope", "label", "text", "owner", "revision",
                        "source", "locator", "limit", "subject", "predicate", "object") if k in item}
            citation["state"] = self.states[ref]
            if ref in self.results:
                citation.update(status=self.results[ref]["status"], uses=item["uses"])
            return citation

        packet = dict(project=self.model.records["project"], audience=self.model.records["audience"],
                      question=question, assessment=assessment, citations=[cite(k) for k in sorted(primary)])
        required = len(encode(packet))
        enough = required <= budget
        left = budget - required
        omitted = []
        for ref in sorted(optional):
            entry = cite(ref)
            size = len(encode(entry)) + int(bool(packet["citations"]))
            if size > left:
                omitted.append(ref)
            else:
                packet["citations"].append(entry)
                left -= size
        return dict(assessment=assessment, required_bytes=required, budget=budget, omitted=omitted,
                    preview=packet if enough else None, used_bytes=budget-left if enough else 0,
                    status=assessment["status"] if enough else "incomplete")

    def _rows(self, source):
        m = self.model
        if source == "items":
            for name, row in m.items.items():
                yield dict(row, state=self.states[name])
        elif source == "links":
            for name, row in m.links.items():
                yield dict(row, state=self.states[name], objections=self.challenges[name])
        elif source == "questions":
            for name, q in m.questions.items():
                yield dict(id=name, scope=q["scope"], text=q["text"], limit=q["limit"], **self.results[name])
        elif source == "uses":
            for name, q in m.questions.items():
                for u in q["uses"]:
                    yield dict(u, question=name, scope=q["scope"], effect=self.effects[u["role"]],
                               advisory=self.effects[u["role"]] == "advice",
                               state=self.states[u["ref"]], status=self.results[name]["status"])
        elif source == "impact":
            yield from self.impact()["changes"].values()
        elif source == "history":
            for r in m.records["history"]:
                yield dict(r, availability=self.states[r["item"]])
        elif source == "bridges":
            yield from self.bridge_rows()
        else:
            name = source[6:]
            refs = [c for c, t in m.template["tables"][name]["fields"].items() if t not in ("text", "integer")]
            for row in m.records["tables"][name]:
                yield dict(row, availability=self.availability(row[c] for c in refs))

    def matrix(self, name, focus=None):
        """View definitions select rows and shape. A filter cannot change a verdict."""
        check(key(name) in self.model.template["views"], "unknown view")
        view = self.model.template["views"][name]
        source = view["from"]
        check(focus is None or key(focus) in self.model.entries, "unknown focus")
        columns = {
            "items": ("id",), "links": ("id", "subject", "object", "witness"),
            "questions": ("id",), "uses": ("question", "ref"), "history": ("item",),
            "bridges": ("basis", "left", "right"), "impact": ("id",),
        }
        decision = {"questions": "id", "uses": "question", "impact": "id"}.get(source)
        if source.startswith("table."):
            spec = self.model.template["tables"][source[6:]]
            columns[source] = [c for c, t in spec["fields"].items() if t not in ("text", "integer")]
            decision = spec.get("bound")
        rows, groups, seen = [], {}, set()
        matched = 0
        for row in self._rows(source):
            if focus is not None and not any(row.get(c) == focus for c in columns[source]):
                continue
            if any(type(row.get(c)) != type(v) or row.get(c) != v for c, v in view.get("where", {}).items()):
                continue
            matched += 1
            if decision:
                seen.add(row[decision])
            if "group" in view:
                fields_ = {c: row.get(c) for c in view["group"]}
                target = groups.setdefault(encode(fields_), dict(fields_, count=0))
                target["count"] += 1
                if "total" in view:
                    target["total"] = number(target.get("total", 0) + row[view["total"]])
            else:
                rows.append({c: row.get(c) for c in view["columns"]} if "columns" in view else row)
        if "group" in view:
            rows = [groups[k] for k in sorted(groups)]
        response = dict(view=name, title=view["title"], matched=matched, rows=rows)
        if decision:
            response.update(unassessed=sorted(self.model.questions.keys() - seen),
                            assessments={k: self.results[k] for k in sorted(seen)})
        return response
