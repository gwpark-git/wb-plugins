#!/usr/bin/env python3
"""Write a no-hook plugin from an explicitly authored spec; never install it."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


REQUIRED = {
    "name", "version", "description", "skill_body", "protocol_body",
    "source_summary", "license_status",
}
OPTIONAL = {"dependencies"}
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
VERSION = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
                     r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?\Z")


# Accept the bounded, explicitly selected scaffold description as data.
def read_spec(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        raise ValueError("spec must be a JSON object")
    if set(spec) - REQUIRED - OPTIONAL or REQUIRED - set(spec):
        raise ValueError("spec fields must be exactly required fields plus dependencies")
    for key in REQUIRED:
        if not isinstance(spec[key], str) or not spec[key].strip():
            raise ValueError(f"{key} must be a non-empty authored string")
    if len(spec["name"]) >= 64 or not NAME.fullmatch(spec["name"]):
        raise ValueError("name must be lowercase hyphenated, under 64 characters")
    if not VERSION.fullmatch(spec["version"]):
        raise ValueError("version must be a semantic version")
    if any(char in spec["description"] for char in "\r\n\0"):
        raise ValueError("description must be one line without NUL")
    dependencies = spec.get("dependencies", [])
    if not isinstance(dependencies, list) or any(
        not isinstance(item, str) or not item.strip() or "\n" in item or "\r" in item
        for item in dependencies
    ):
        raise ValueError("dependencies must be a list of non-empty single-line strings")
    spec["dependencies"] = dependencies
    return spec


# Build the expected portable package payload from the selected specification.
def package_files(spec: dict) -> dict[str, str]:
    name, version, description = (spec[key] for key in ("name", "version", "description"))
    portable = {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": name, "version": version, "description": description,
    }
    compat = {"name": name, "version": version, "description": description,
              "skills": "./skills/"}
    dependencies = "\n".join(f"- {item}" for item in spec["dependencies"])
    dependencies = dependencies or "No additional package-specific dependencies declared by the author."
    skill = (f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n"
             f"# {name}\n\n{spec['skill_body'].strip()}\n\n"
             "Read the [protocol](../../references/protocol.org) for the authored procedure.\n")
    return {
        "plugin.json": json.dumps(portable, ensure_ascii=False, indent=2) + "\n",
        ".codex-plugin/plugin.json": json.dumps(compat, ensure_ascii=False, indent=2) + "\n",
        f"skills/{name}/SKILL.md": skill,
        "references/protocol.org": spec["protocol_body"].strip() + "\n",
        "README.org": (
            f"#+title: {name}\n#+language: en\n\n{description}\n\n"
            f"[[file:skills/{name}/SKILL.md][Skill]] and [[file:references/protocol.org][protocol]] define the capability.\n"
            "[[file:INSTALLATION.org][Installation]] and [[file:PROVENANCE.org][source/license status]] remain part of the package contract.\n\n"
            "* Installation tooling\n"
            "The audited installation/application procedure requires Security Intake\n"
            "and Plugin Installer. These are workflow dependencies, not automatic\n"
            "runtime imports. Missing tools pause dependent installation, not source\n"
            "authoring; inspect/bootstrap them only within actual authorized scope.\n\n"
            f"* Additional author-declared dependencies\n{dependencies}\n\n"
            "This source scaffold has no hooks, executable setup, network service or\n"
            "automatic dependency installation. Referenced instructions may request\n"
            "actions; review the complete authored content before adoption/execution.\n"
            "Native support and semantic behavior require target-consumer verification.\n"
        ),
        "PROVENANCE.org": (
            "#+title: Source ownership and license status\n#+language: en\n\n"
            f"* Author-supplied source summary\n{spec['source_summary'].strip()}\n\n"
            f"* Author-supplied license status\n{spec['license_status'].strip()}\n\n"
            "This summary is not an audit or license grant. Keep private source\n"
            "history, user authorization and review receipts in the consumer.\n"
        ),
        "INSTALLATION.org": (
            f"#+title: {name} — installation and application\n#+language: en\n\n"
            "Review the complete authored package through Security Intake before\n"
            "adoption. Use the Plugin Installer workflow for concrete target scope,\n"
            "source identity, plan, actual authorization, staged/native installation\n"
            "and installed-edition application checks. Missing dependencies do not\n"
            "authorize silent bootstrap or grant installation approval.\n\n"
            "This scaffold does not register a marketplace. Add this package to an\n"
            "explicitly selected local catalog, using a package-relative local source\n"
            "path, and register/install through the target runtime's supported native\n"
            "controls. Confirm actual version, skill discovery, effective enablement\n"
            "scope and a representative authorized use. Report untested behavior.\n\n"
            "For updates review the changed edition/effects and preserve owner records.\n"
            "Removal uses supported native controls and preserves source, authored\n"
            "outputs, reviews and consumer handoffs. No hook trust action is required\n"
            "by this source layout. Public release needs explicit scope and licensing.\n"
        ),
    }


# Write a fresh scaffold directory; installation and use remain separate operations.
def create(spec: dict, destination: Path) -> dict:
    if ".." in destination.parts:
        raise ValueError("destination must not contain parent traversal")
    destination = destination.absolute()
    if destination.name != spec["name"]:
        raise ValueError("destination basename must equal the package name")
    for parent in (destination, *destination.parents):
        if parent.is_symlink():
            raise ValueError("destination must not pass through a symlink")
    if not destination.parent.is_dir():
        raise ValueError("destination parent must already be a directory")
    files = package_files(spec)
    # Exclusive mkdir refuses an existing destination, including a race with a
    # second writer. Cleanup covers ordinary failures, not abrupt process death.
    destination.mkdir()
    try:
        for relative, content in files.items():
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8") as handle:
                handle.write(content)
    except BaseException:
        shutil.rmtree(destination)
        raise
    return {"state": "SOURCE_AUTHORED", "name": spec["name"],
            "version": spec["version"], "destination": str(destination),
            "files": sorted(files), "reviewed": False, "installed": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = create(read_spec(args.spec), args.destination)
    except (ValueError, OSError, json.JSONDecodeError) as error:
        parser.exit(2, f"scaffold: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
