#!/usr/bin/env python3
"""Bounded, read-only MPH metadata inventory and solver-neutral spec checks.

No model expressions are evaluated. ZIP members are never extracted to disk.
This is a format/consistency aid, not a COMSOL reader or a physics validator.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
import zipfile

MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_MEMBERS = 256
MAX_TEXT_BYTES = 8 * 1024 * 1024
TEXT_MEMBERS = ("fileversion", "modelinfo.xml", "usedlicenses.txt", "dmodel.xml")
STATES = {"confirmed", "derived", "inferred", "missing", "solver_specific", "implementation_choice"}


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# Inspect selected XML bytes as inert model metadata; the extraction does not start a solver.
def parse_xml(raw: bytes) -> ET.Element:
    # Refuse DTD/entity processing; no external resources or expanded entity data.
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("DTD/entity declarations are outside this metadata route")
    return ET.fromstring(raw)


# Inventory the selected model container and report what the inspected members can establish.
def inspect_mph(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("source must be a regular non-symlink file")
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("source exceeds the bounded 256 MiB route")
    result = {"schema": "wb.fem-metadata/v1", "source_name": path.name,
              "source_bytes": path.stat().st_size, "source_sha256": sha256(path),
              "route": "bounded ZIP inventory and selected XML; no expression evaluation",
              "limitations": ["not a supported COMSOL API/export", "no binary mesh/solution interpretation",
                              "XML feature selections do not establish physical boundary mapping",
                              "metadata does not prove publication identity or executable model state"]}
    if not zipfile.is_zipfile(path):
        result.update(format="opaque", disposition="request supported solver export")
        return result
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > MAX_MEMBERS:
            raise ValueError("too many ZIP members for bounded route")
        if len({i.filename for i in members}) != len(members):
            raise ValueError("duplicate ZIP member names")
        result["format"] = "zip"
        result["members"] = [{"name": i.filename, "bytes": i.file_size,
                              "compressed_bytes": i.compress_size} for i in members]
        roots = {}
        selected_bytes = 0
        for name in TEXT_MEMBERS:
            if name not in archive.namelist():
                continue
            info = archive.getinfo(name)
            if info.file_size > MAX_TEXT_BYTES or info.flag_bits & 1:
                raise ValueError("selected member exceeds text limit or is encrypted")
            selected_bytes += info.file_size
            if selected_bytes > 2 * MAX_TEXT_BYTES:
                raise ValueError("selected text total exceeds limit")
            with archive.open(name) as stream:
                raw = stream.read(MAX_TEXT_BYTES + 1)
            if len(raw) > MAX_TEXT_BYTES:
                raise ValueError("selected member exceeds actual read limit")
            result.setdefault("text_sha256", {})[name] = hashlib.sha256(raw).hexdigest()
            if name.endswith(".xml"):
                roots[name] = parse_xml(raw)
            else:
                result[name] = raw.decode("utf-8", errors="strict").strip()
        if "modelinfo.xml" in roots:
            root = roots["modelinfo.xml"]
            result["modelinfo"] = {k: root.get(k) for k in ("comsolVersion", "modelType", "isRunnable")}
            result["physics_labels"] = [e.get("physics") for e in root.findall("physicsInfo")]
        if "dmodel.xml" in roots:
            root = roots["dmodel.xml"]
            # Explicit allowlist avoids serial numbers, modelPath and personal history.
            result["base_system"] = root.findtext("baseSystem")
            result["parameters"] = [dict(e.attrib) for e in root.findall("./ModelParam/expressions")]
            result["physics"] = []
            for physics in root.findall(".//Physics"):
                item = {"identity": dict(physics.attrib), "properties": [], "features": []}
                for prop in physics.findall("./PhysicsPropList/PhysicsProp"):
                    item["properties"].append({"tag": prop.get("tag"),
                        "parameters": [dict(p.attrib) for p in prop.findall("param")]})
                for feature in physics.findall("./PhysicsFeatureList/PhysicsFeature"):
                    item["features"].append({"identity": dict(feature.attrib),
                        "flags": feature.findtext("entityFlags"),
                        "selection": [dict(e.attrib) for e in feature.findall("./selection/explicit")],
                        "parameters": [dict(p.attrib) for p in feature.findall("param")]})
                result["physics"].append(item)
            result["geometry"] = []
            for geom in root.findall(".//GeomSequence"):
                result["geometry"].append({"tag": geom.get("tag"),
                    "axisymmetric": geom.findtext("axisymmetric"), "unit": geom.findtext("lengthUnit"),
                    "dimension": geom.findtext("sdim"), "features": [{"identity": dict(f.attrib),
                    "flags": f.findtext("entityFlags"),
                    "properties": [dict(p.attrib) for p in f.findall("propertyValue") if p.get("name") in
                                   {"p:size", "p:lx", "p:ly", "p:pos", "p:x", "p:y"}]}
                    for f in geom.findall("./GeomFeatureList/GeomFeature")]})
            result["studies"] = [{"identity": dict(f.attrib),
                "properties": [dict(p.attrib) for p in f.findall("propertyValue") if p.get("name") in
                               {"p:activate", "p:tlist", "p:mesh", "p:nott"}]}
                for f in root.findall(".//StudyFeature")]
            result["functions"] = [{"identity": dict(f.attrib), "flags": f.findtext("entityFlags"),
                "properties": [dict(p.attrib) for p in f.findall("propertyValue") if p.get("name") in
                               {"p:funcname", "p:expr", "p:args"}]}
                for f in root.findall(".//FunctionFeature")]
            result["couplings"] = [{"identity": dict(c.attrib), "flags": c.findtext("entityFlags"),
                "parameters": [dict(p.attrib) for p in c.findall("param")]}
                for c in root.findall(".//MultiphysicsCoupling")]
            result["mesh_scaling"] = [{"identity": dict(m.attrib),
                "properties": [dict(p.attrib) for p in m.findall("propertyValue") if p.get("name") in
                               {"p:xscale", "p:yscale", "p:scale", "p:elemcount"}]}
                for m in root.findall(".//MeshFeature")]
    return result


# Check the extracted model specification and preserve the distinction between known fields and missing solver input.
def check_spec(spec: dict, require_executable: bool = False) -> list[str]:
    """Check declared consistency; never infer missing geometry or equations."""
    errors = []
    if spec.get("schema") != "wb.fem-model-spec/v1":
        errors.append("unsupported schema")
    for key in ("model_id", "scope", "sources", "facts", "required_for_execution", "comparison"):
        if key not in spec:
            errors.append("missing " + key)
    sources = spec.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(s, dict) for s in sources):
        return errors + ["sources must be objects in a list"]
    source_ids = [s.get("id") for s in sources]
    if any(not isinstance(s, str) or not s for s in source_ids) or len(set(source_ids)) != len(source_ids):
        errors.append("source IDs must be unique nonempty strings")
    for source in sources:
        if not source.get("citation") or not source.get("rights"):
            errors.append("source requires citation and rights: " + str(source.get("id")))
        digest = source.get("sha256", "")
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            errors.append("source requires lowercase SHA256: " + str(source.get("id")))
    facts = spec.get("facts", [])
    if not isinstance(facts, list) or not all(isinstance(f, dict) for f in facts):
        return errors + ["facts must be objects in a list"]
    fact_ids = [f.get("id") for f in facts]
    if any(not isinstance(f, str) or not f for f in fact_ids) or len(set(fact_ids)) != len(fact_ids):
        errors.append("fact IDs must be unique nonempty strings")
    for fact in facts:
        fid, state = fact.get("id"), fact.get("status")
        if state not in STATES:
            errors.append("invalid fact status: " + str(fid))
        if state in {"confirmed", "derived", "solver_specific"} and not fact.get("provenance"):
            errors.append("evidence required: " + str(fid))
        if state in {"derived", "inferred", "missing", "implementation_choice"} and not fact.get("reason"):
            errors.append("reason required: " + str(fid))
        if state == "missing" and "value" in fact:
            errors.append("missing fact cannot have a value: " + str(fid))
        for ref in fact.get("provenance", []):
            if ref.get("source") not in source_ids or not ref.get("locator"):
                errors.append("unknown source or absent locator: " + str(fid))
    required = spec.get("required_for_execution", [])
    if not isinstance(required, list) or not all(isinstance(x, str) for x in required):
        errors.append("required_for_execution must be a list of fact IDs")
        required = []
    mapping = {f.get("id"): f for f in facts}
    for fid in required:
        if fid not in mapping:
            errors.append("undefined required fact: " + str(fid))
        elif require_executable and mapping[fid].get("status") in {"missing", "inferred", "solver_specific"}:
            errors.append("execution blocked by unresolved required fact: " + str(fid))
    comparison = spec.get("comparison", {})
    if not isinstance(comparison, dict) or comparison.get("status") not in {"not_performed", "blocked", "performed"}:
        errors.append("comparison requires explicit status")
    elif comparison.get("status") == "performed" and not comparison.get("evidence"):
        errors.append("performed original comparison requires evidence")
    elif comparison.get("status") != "performed" and not comparison.get("reason"):
        errors.append("unperformed comparison requires reason")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    inspect = subs.add_parser("inspect", help="bounded metadata route, no model execution")
    inspect.add_argument("source", type=Path)
    inspect.add_argument("--output", type=Path, required=True, help="new file in isolated output directory")
    inspect.add_argument("--protected-root", type=Path,
                         help="read-only input tree containing source; default: source parent directory")
    check = subs.add_parser("check", help="validate explicit solver-neutral specification")
    check.add_argument("spec", type=Path)
    check.add_argument("--require-executable", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            source = args.source.resolve()
            protected = (args.protected_root or args.source.parent).resolve()
            if not protected.is_dir() or not source.is_relative_to(protected):
                raise ValueError("protected root must be an existing directory containing source")
            if args.output.resolve().is_relative_to(protected):
                raise ValueError("output must be outside the protected input root")
            result = inspect_mph(args.source)
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, indent=2)
                stream.write("\n")
            print(json.dumps({"output": str(args.output), "source_sha256": result["source_sha256"], "format": result["format"]}))
            return 0
        errors = check_spec(json.loads(args.spec.read_text(encoding="utf-8")), args.require_executable)
        print(json.dumps({"valid": not errors, "errors": errors, "claim": "declared consistency only"}, indent=2))
        return int(bool(errors))
    except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError, TypeError, KeyError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
