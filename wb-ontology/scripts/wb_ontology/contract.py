"""Version 1 of the inert, operational ontology contract."""
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import re

VERSION = "0.1.0"
TEMPLATE = "wb.ontology.template.v1"
RECORDS = "wb.ontology.records.v1"
EDITION = "wb.ontology.edition.v1"
LIMIT = 8 * 1024 * 1024
EFFECTS = {"require", "limit", "challenge", "context", "alternative", "advice"}
STATES = {"observed", "unavailable", "withdrawn", "unresolved"}
SOURCES = {
    "items": "id kind label scope owner source revision limit state",
    "links": "id scope subject predicate object witness owner source revision limit state objections",
    "uses": "question scope ref role effect advisory route reason restriction state status",
    "questions": "id scope text limit status evidence_complete available_routes objections inherited_objections",
    "impact": "id scope before after altered via advisory",
    "bridges": "origin target topic left right relation basis allowed limit availability",
    "history": "scope identity recorded effective state item meaning limit availability",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def decode(raw):
    check(len(raw) <= LIMIT, "input exceeds 8 MiB")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)
        encode(obj)
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid or excessively nested UTF-8 JSON") from exc
    return obj


def reject(_):
    raise ValueError("non-finite number")


def fields(obj, required, optional=""):
    must = set(required.split())
    check(isinstance(obj, dict) and must <= obj.keys() <= must | set(optional.split()),
          f"expected {required} (optional: {optional or 'none'})")
    return obj


def text(value):
    check(isinstance(value, str) and value.strip() and len(value) <= 4096 and value.isprintable(),
          "expected nonempty printable text up to 4096 characters")
    return value


def key(value):
    check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,159}", text(value)), "invalid key")
    return value


def number(value):
    check(type(value) is int and 0 <= value <= 2**53 - 1, "expected a nonnegative safe integer")
    return value


def items(value, maximum=20000, minimum=0):
    check(isinstance(value, list) and minimum <= len(value) <= maximum, "invalid list size")
    return value


def keys(value, maximum=256, minimum=0):
    names = [key(v) for v in items(value, maximum, minimum)]
    check(len(names) == len(set(names)), "duplicate entry")
    return names


def mapping(value, minimum=0):
    check(isinstance(value, dict) and minimum <= len(value) <= 512, "expected a bounded map")
    for name in value:
        key(name)
    return value


def ordered(deps):
    try:
        return list(TopologicalSorter(deps).static_order())
    except CycleError as exc:
        raise ValueError("cycle in strict order or evidence dependencies") from exc


def validate_template(t):
    fields(t, "schema id version domain title kinds predicates roles tables views", "minimum")
    check(t["schema"] == TEMPLATE and t["domain"] == "operational", "unsupported template or domain")
    key(t["id"])
    key(t["version"])
    text(t["title"])
    kinds = mapping(t["kinds"], 1)
    for description in kinds.values():
        text(description)
    for spec in mapping(t["predicates"]).values():
        fields(spec, "meaning pairs", "strict optional witness carry")
        text(spec["meaning"])
        seen = set()
        for pair in items(spec["pairs"], 512, 1):
            items(pair, 2, 2)
            check(all(key(k) in kinds for k in pair), "unknown endpoint kind")
            check(tuple(pair) not in seen, "duplicate endpoint pair")
            seen.add(tuple(pair))
        for flag in ("strict", "optional", "carry"):
            check(type(spec.get(flag, False)) is bool, "expected a predicate flag")
        check(spec.get("witness", "optional") in ("required", "optional", "forbidden"),
              "unknown witness policy")
        check(not spec.get("carry") or spec.get("witness") == "required",
              "passing on objections requires a witness")
    for effect in mapping(t["roles"]).values():
        check(key(effect) in EFFECTS, "unsupported effect")
    check(set(keys(t.get("minimum", []))) <= set(t["roles"]), "unknown minimum role")
    for table in mapping(t["tables"]).values():
        fields(table, "fields key", "bound")
        columns = mapping(table["fields"], 1)
        check(not {"availability", "count", "total"}.intersection(columns), "reserved field")
        for value in columns.values():
            check(value in ("text", "integer", "ref", "question") or
                  (isinstance(value, str) and value.startswith("kind:") and value[5:] in kinds),
                  "unknown column type")
        check(set(keys(table["key"], minimum=1)) <= columns.keys(), "unknown key column")
        if "bound" in table:
            check(columns.get(key(table["bound"])) == "question", "expected a question column")
    for view in mapping(t["views"], 1).values():
        fields(view, "title from", "columns where group total")
        text(view["title"])
        source = key(view["from"])
        if source in SOURCES:
            cols = set(SOURCES[source].split())
            numbers = {"effective", "recorded"} if source == "history" else set()
        else:
            check(source.startswith("table.") and source[6:] in t["tables"], "unknown row source")
            spec = t["tables"][source[6:]]["fields"]
            cols = set(spec) | {"availability"}
            numbers = {k for k, v in spec.items() if v == "integer"}
        for k, v in mapping(view.get("where", {})).items():
            check(k in cols, "unknown filter column")
            if source in SOURCES:
                check(k not in {"objections", "inherited_objections", "available_routes", "before",
                                "after", "via"} and (source, k) != ("impact", "advisory"),
                      "filter by a scalar column")
            if k in numbers:
                number(v)
            elif source in SOURCES and k in {"advisory", "altered", "evidence_complete"}:
                check(type(v) is bool, "expected a boolean filter")
            else:
                text(v)
        check(not ("columns" in view and "group" in view), "choose projection or grouping")
        for k in ("columns", "group"):
            if k in view:
                check(set(keys(view[k], minimum=1)) <= cols, "unknown projection column")
        if "total" in view:
            check("group" in view and key(view["total"]) in numbers, "sum needs a grouped integer")
    return t


def empty(t, project, audience):
    validate_template(t)
    return dict(schema=RECORDS, project=key(project), audience=text(audience),
                template=t["id"] + "@" + t["version"], scopes={}, items=[], links=[],
                questions=[], tables={name: [] for name in t["tables"]},
                aliases=[], bridges=[], history=[])
