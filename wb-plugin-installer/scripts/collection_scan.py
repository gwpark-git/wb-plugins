"""Read local collection declarations and compare them with selected files.

Use only inert data. Values in a catalog cannot choose a module to run.
"""
import os
from pathlib import Path
import re
import tomllib

from plugin_installer import (NAME, VERSION, fingerprint,
                              read_json, regular, require)

SCOPES = ("wb-plugins", "wb-templates", "wb-applications")
SESSION = "wb-session-protocols"
ESSENTIAL = (SESSION, "wb-security-intake", "wb-plugin-installer", "wb-user-profile")
CATALOG = ".agents/plugins/marketplace.json"
SKILL = re.compile(r"^name:[ \t]*[\"']?([a-z0-9][a-z0-9-]{0,80})[\"']?[ \t]*$", re.M)
LIMIT = 16 * 1024 * 1024


def checked(path, exclusions=()):
    """Reject lexical exclusions before touching any filesystem entry."""
    path = Path(path).absolute()
    require(".." not in path.parts and not any(
        part.casefold() in {"external_references", ".git", "quarantine", "test-evidence-quarantine"} for part in path.parts),
        "Choose a local path outside excluded material.")
    require(not any(path.is_relative_to(x) for x in exclusions), "Excluded input.")
    for part in [*reversed(path.parents), path]:
        require(not part.is_symlink(), "Use a real directory or file, without links.")
    return path


def child(root, value, exclusions=()):
    """Treat catalog references as paths below their owner."""
    require(isinstance(value, str) and value.isprintable() and "\\" not in value and
            Path(value).parts and not Path(value).is_absolute(), "Use a relative component path.")
    return checked(root / value, exclusions)


def text(path):
    """Read bounded plain text from a checked, single-link file."""
    require(regular(path).st_size <= LIMIT, "Expected bounded metadata.")
    return path.read_text(encoding="utf-8")


def code(value):
    """Allow only portable selectors in reports and graph keys."""
    require(isinstance(value, str) and NAME.fullmatch(value) and len(value) < 80, "Invalid catalog name.")
    return value


def issue(report, name, finding, action, severity="problem", *, entry_scope=None):
    """Pair a discrepancy or missing observation with an operator action."""
    row = dict(component=name, finding=finding, action=action, severity=severity)
    if entry_scope:
        row["entry_scope"] = entry_scope
    report["findings"].append(row)


def read_roots(args):
    """Choose one edition per required scope, from the lowest to the selected level."""
    omit = [Path(os.path.abspath(p)) for p in args.exclude]
    top = checked(args.root, omit)
    require(top.is_dir(), "Supply the local folder for the selected scope.")
    roots = {args.scope: top}
    for scope, explicit in zip(SCOPES[:2], [args.plugins, args.templates]):
        if explicit:
            require(SCOPES.index(scope) < SCOPES.index(args.scope), "Use --root for the selected scope.")
            roots[scope] = checked(explicit, omit)
            require(roots[scope].is_dir(), f"Missing {scope} source.")
        elif SCOPES.index(scope) < SCOPES.index(args.scope):
            # Never guess between the private and public sibling editions.
            options = [checked(top.parent / name, omit) for name in (scope, scope + "-public")]
            found = [p for p in options if p.is_dir()]
            require(len(found) == 1, f"Supply one local {scope} via --{scope[3:]}. No unique sibling found.")
            roots[scope] = found[0]
    require(len(set(roots.values())) == len(roots), "Use distinct collection roots.")
    return {k: roots[k] for k in SCOPES if k in roots}, omit


def skill_id(path):
    """Recognize the single plain Skill name used by this collection."""
    head = text(path).splitlines()
    require(head and head[0] == "---" and "---" in head[1:160], "Missing skill front matter.")
    names = SKILL.findall("\n".join(head[1:head.index("---", 1)]))
    require(len(names) == 1, "Invalid Skill selector.")
    return names[0]


def package(path, name, omit=(), *, receiver=False):
    """Compare native and portable selectors and every declared local Skill."""
    manifest = {}
    files = {}
    for key in ("plugin.json", ".codex-plugin/plugin.json"):
        f = child(path, key, omit)
        if receiver and name == SESSION and key == "plugin.json" and not f.exists():
            continue  # codex-compat install.py projection omits the portable manifest
        value = read_json(f)
        require(value["name"] == name and VERSION.fullmatch(value["version"]), "Invalid plugin identity.")
        if key == ".codex-plugin/plugin.json":
            require(value.get("skills", "./skills/") == "./skills/", "Unexpected Skill path.")
        manifest[key] = value["version"]
        files[key] = fingerprint(f)
    require(len(set(manifest.values())) == 1, "Portable and native versions disagree.")
    folder = child(path, "skills", omit)
    skills = []
    for entry in sorted(folder.iterdir()):
        d = checked(entry, omit)
        if d.name == ".DS_Store" and d.is_file():
            continue
        require(d.is_dir(), "Unexpected Skill entry.")
        f = child(d, "SKILL.md", omit)
        skills.append(name + ":" + skill_id(f))
        files[f.relative_to(path).as_posix()] = fingerprint(f)
    require(skills and len(skills) == len(set(skills)), "Missing or duplicate Skill.")
    return {"version": manifest[".codex-plugin/plugin.json"], "skills": skills, "entrypoints": files}


def plugin_sources(root, mode, report, omit):
    """Read selected identities, entrypoints and any published member pins."""
    catalog = read_json(child(root, CATALOG, omit))
    require(catalog["name"] == "wb-plugins", "Use the wb-plugins collection marketplace.")
    entries = {}
    for row in catalog["plugins"]:
        key = code(row["name"])
        require(key.startswith("wb-") and key not in entries and row["source"] ==
                {"source": "local", "path": "./" + key}, "Duplicate or nonlocal plugin source.")
        entries[key] = row
    selected = list(ESSENTIAL) if mode == "minimum" else sorted(set(entries) | set(ESSENTIAL))
    report["optional"]["wb-plugins"] = sorted(set(entries) - set(selected))
    report["plugins"] = plugins = {}
    for key in selected:
        row = plugins[key] = {"route": "session-setup" if key == SESSION else "installer-review"}
        if key not in entries:
            issue(report, key, "missing marketplace entry", "Restore the catalog from the selected edition.")
            continue
        try:
            path = child(root, key, omit)
            row.update(package(path, key, omit))
            if entries[key].get("version", row["version"]) != row["version"]:
                issue(report, key, "catalog version differs", "Align the declared plugin and its manifests.")
            if key == SESSION:
                hooks = child(path, "hooks/hooks.json", omit)
                row["hooks"] = fingerprint(hooks)
                for leaf in ("install.py", "session_protocols.py"):
                    row["entrypoints"]["scripts/" + leaf] = fingerprint(child(path, "scripts/" + leaf, omit))
        except (ValueError, KeyError, TypeError, OSError):
            issue(report, key, "invalid source, manifest or Skill", "Inspect both manifests, Skill entries and reviewed files.")
    if mode == "normal":
        for path in root.iterdir():
            if path.name.startswith("wb-") and path.name not in entries and path not in omit:
                f = child(root, path.name + "/plugin.json", omit)
                if f.is_file():
                    issue(report, code(path.name), "unlisted source", "Review the package separately before listing it.")
    public = child(root, "PUBLIC_MANIFEST.json", omit)
    if not public.exists():
        report["public_inventory"] = "not supplied"
        return
    m = read_json(public)
    require(m["schema"] == "wb.plugins.public-source.v1", "Unexpected public inventory.")
    if set(m["packages"]) != set(entries):
        issue(report, "wb-plugins", "marketplace and public inventory disagree", "Use one intact edition.")
    for key, row in plugins.items():
        if m["packages"].get(key) != row.get("version"):
            issue(report, key, "public version differs", "Reconcile the source and its public inventory.")
    verify_rows(root, m["files"], report, "wb-plugins", omit, set(selected) if mode == "minimum" else None)
    pins = report["published_files"] = {name: {} for name in selected}
    for item in m["files"]:
        prefix, sep, leaf = item["path"].partition("/")
        if prefix in pins and sep:
            pins[prefix][leaf] = item["sha256"]
    report["public_inventory"] = "selected and checked"


def members(directory, omit, *, repository=False):
    """Bounded package listing, without interpreting a candidate's own ignores."""
    pending = [directory]
    count = 0
    while pending:
        for path in pending.pop().iterdir():
            if repository and path == directory / ".git":
                continue
            count += 1
            require(count <= 50000, "Package listing exceeds the diagnostic bound.")
            checked(path, omit)
            if path.is_dir():
                pending.append(path)
            else:
                regular(path)
                yield path.relative_to(directory).as_posix()


def verify_rows(root, rows, report, owner, omit, only=None, *, inventory=None, entry_scope=None):
    """Check selected published bytes. An inventory does not authenticate itself."""
    require(isinstance(rows, list) and 0 < len(rows) <= 50000, "Invalid file inventory.")
    seen = set()
    changed = []
    for row in rows:
        key = row["path"]
        require(isinstance(key, str) and Path(key).as_posix() == key and
                not Path(key).is_absolute() and ".." not in Path(key).parts and key not in seen,
                "Invalid or duplicate inventory member.")
        if only is not None and key != CATALOG and key not in only and key.split("/", 1)[0] not in only:
            continue
        seen.add(key)
        try:
            f = child(root, key, omit)
            st = regular(f)
            if (st.st_size != row["bytes"] or fingerprint(f) != row["sha256"] or
                    ("mode" in row and row["mode"] != ("100755" if st.st_mode & 0o111 else "100644"))):
                changed.append(key)
        except (OSError, ValueError):
            changed.append(key)
    if inventory and only is None:
        actual = set(members(root, omit, repository=True))
        changed.extend(sorted(actual - {inventory} - seen))
        require(inventory not in seen, "Unexpected self-reference in inventory.")
    if owner == "wb-plugins":
        needed = {CATALOG} | {k + "/" + s for k, r in report["plugins"].items() for s in r.get("entrypoints", {})}
        changed.extend(sorted(needed - seen))
        for name in report["plugins"]:
            folder = child(root, name, omit)
            if folder.is_dir():
                changed.extend(sorted(name + "/" + key for key in members(folder, omit)
                                      if name + "/" + key not in seen))
    elif only is not None:
        changed.extend(sorted(only - seen))
    if changed:
        issue(report, owner, "manifest bytes or members differ", "Recover the named members or review a new inventory.",
              entry_scope=entry_scope)
    report.setdefault("inventories", {})[owner] = {"checked": len(seen), "different": changed}


def artifacts(root, scope, mode, report, omit):
    """Check selected Template and Application inputs without starting them."""
    templates = scope == "wb-templates"
    key = scope[3:]
    catalog = read_json(child(root, key + ".json", omit))
    schemas = ("wb.templates.catalog.v1",) if templates else ("wb.public-applications.catalog.v1", "wb.applications.catalog.v1")
    require(catalog["schema"] in schemas, f"Unknown {key} catalog.")
    data = {}
    for item in catalog[key] + ([] if templates else catalog.get("local_candidates", [])):
        name = code(item["id"])
        require(name not in data, f"Duplicate {key} entry.")
        data[name] = item
    must = "ontology" if templates else "wb-notebook"
    selected = [must] if mode == "minimum" else sorted(set(data) | {must})
    report["optional"][scope] = sorted(set(data) - set(selected))
    report[key] = {}
    for name in selected:
        meta = data.get(name, {})
        row = report[key][name] = {"entry_checked": False}
        try:
            part = meta["path"]
            if (isinstance(part, str) and "/" not in part and NAME.fullmatch(part)
                    and part not in {"quarantine", "test-evidence-quarantine"} and root/part not in omit
                    and (root / part).is_symlink()):
                issue(report, name, "separately managed link", "Check the target with its owner.", "unverified",
                      entry_scope=scope)
                continue
            package_dir = child(root, part, omit)
            entry = meta.get("entry", "README.md")
            if name == "wb-notebook" and mode == "minimum":
                # A reader needs the saved example, not the Host Client.
                if child(package_dir, "interface-guide", omit).is_dir():
                    entry = "interface-guide/examples/reading.html"
                elif child(root, "wb-notebook/interface-guide", omit).is_dir():
                    package_dir = child(root, "wb-notebook", omit)
                    entry = "interface-guide/examples/reading.html"
                else:
                    raise ValueError("Missing standalone reading.")
            elif name == "ontology" and mode == "minimum":
                entry = "practice.md"
            checked_entry = child(package_dir, entry, omit)
            row["entry"] = checked_entry.relative_to(root).as_posix()
            row["sha256"] = fingerprint(checked_entry)
            row["entry_checked"] = True
            row["version"] = meta.get("version") or meta.get("working_version") or meta.get("documented_version")
            if row["version"]:
                require(isinstance(row["version"], str) and row["version"].isprintable()
                        and len(row["version"]) < 128, "Unexpected edition.")
            package_root = package_dir
            if name == "wb-notebook" and meta.get("distribution_manifest"):
                manifest = read_json(child(package_dir, meta["distribution_manifest"], omit))
                require(manifest["schema"] == "wb.notebook.handover.v1", "Unexpected application inventory.")
                verify_rows(package_dir, manifest["entries"], report, name, omit,
                            {entry} if mode == "minimum" else None, inventory=meta["distribution_manifest"],
                            entry_scope=scope)
                package_root = child(package_dir, "notebook", omit)
            if mode == "normal":
                pyproject = child(package_root, "pyproject.toml", omit)
                node = child(package_root, "package.json", omit)
                actual = None
                if pyproject.exists():
                    actual = tomllib.loads(text(pyproject)).get("project", {}).get("version")
                elif node.exists():
                    actual = read_json(node).get("version")
                row["source_version"] = actual
                if actual and row["version"] and actual != row["version"]:
                    issue(report, name, "catalog and source versions differ", "Confirm which edition this application or template expects.",
                          entry_scope=scope)
        except (ValueError, OSError, TypeError, KeyError):
            issue(report, name, "missing or invalid catalog payload", "Obtain the selected package from its owner. Keep its existing approval boundary.",
                  entry_scope=scope)
    if scope == "wb-applications" and mode == "normal":
        candidate = data.get("wb-notebook", {})
        need = candidate.get("required_client")
        if need and report[key].get("wb-client", {}).get("source_version") != need:
            issue(report, "wb-client", "required Client " + str(need) + " not verified", "Use the compatible Client from its separate maintainer.",
                  entry_scope=scope)
        version = candidate.get("templates_collection")
        if version and version != report["templates_version"]:
            issue(report, scope, "Templates edition differs", "Match the Templates catalog expected by the application.")
    if templates:
        report["templates_version"] = catalog.get("version")
        metadata = "provenance/DISTRIBUTION_MANIFEST.json"
        path = child(root, metadata, omit)
        if path.exists():
            m = read_json(path)
            require(m["schema"] in {"wb.templates.public-distribution.v1", "wb.templates.public-distribution.v2"}
                    and m["file_count"] == len(m["entries"]) and
                    m["payload_bytes"] == sum(x["bytes"] for x in m["entries"]), "Invalid Template manifest.")
            verify_rows(root, m["entries"], report, scope, omit,
                        {"templates.json", "ontology/practice.md"} if mode == "minimum" else None,
                        inventory=metadata)


def selection(args):
    """Build the common input to start, diagnosis, review and planning."""
    roots, omit = read_roots(args)
    r = dict(schema="wb.collection.diagnosis.v1", scope=args.scope, mode=args.mode,
             collections=list(roots), findings=[], optional={})
    plugin_sources(roots[SCOPES[0]], args.mode, r, omit)
    for scope, root in list(roots.items())[1:]:
        artifacts(root, scope, args.mode, r, omit)
    return r, roots, omit
