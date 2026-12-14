"""First-use choices and readback. This module never installs or repairs packages."""
from pathlib import Path
import json
import tomllib

from plugin_installer import (NAME, VERSION, fingerprint, read_json, require, sha, text_json)
from collection_scan import (CATALOG, SCOPES, SESSION, checked, child, code, issue, members,
                             package, selection, text)

ERRORS = (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError, RecursionError)
FEATURES = ["profile_gate", "startup_summary", "parking"]
BUDGET = {
    "minimum": "Choose a lower-cost available model and modest reasoning for routine work. Check usage limits. "
               "Add a capability such as scientific plotting when needed.",
    "normal": "Check model availability and usage limits. Use your usual model for routine work and reserve "
              "higher effort for difficult reviews. Skip optional services until needed."
}
RECOVER = {
    "summary": "After Profile selection, run the installed session_protocols.py startup --thread ID. "
               "Give the scope, prior decisions, open work, next action and recovery path. "
               "If unbound, offer Profiles first. Report missing records without inventing history.",
    "connection": "Check startup_summary, the configured guide and the reviewed terminal entrypoint. "
                  "Try the ordinary launch in a terminal. Check supported handler trust separately."
}
FIRST = ("Offer session_management for a new workspace. After selection show the initial Session Profile "
         "summary. Suggest user-JD with personal identifier JD for # JD: comments if still undecided. "
         "A personal tag assigns no rights. Confirm the initial human Admin separately before reporting readiness.")


def owner_checks(report):
    """Describe the right next check. Never execute an inspected package."""
    checks = [
        {"owner": "wb-plugin-installer", "step": "Check the staging receipt before native installation. Check the installed copy afterward.",
         "entry": "scripts/plugin_installer.py check"},
        {"owner": SESSION, "step": "Review the setup plan and selected events. Verify the normal entry and the first Profile reply.",
         "entry": "scripts/install.py plan"},
        {"owner": "wb-user-profile", "step": "If a confirmed record exists, use its owner to check the tag and confirmation.",
         "entry": "scripts/user_profile.py inspect"}
    ]
    if "wb-ontology" in report["plugins"]:
        checks.append({"owner": "wb-ontology", "entry": "scripts/ontology.py validate",
                       "step": "Validate the optional graph, then inspect selection, readiness and missing dependencies."})
    if "templates" in report:
        minimum = report["mode"] == "minimum"
        checks.append({"owner": SCOPES[1], "step": "Make a reviewed working copy in a fresh directory. Keep notices.",
                       "entry": "tools/export_template.py" + (" --template ontology" if minimum else "") + " --destination NEW"})
    if "applications" in report:
        if report["mode"] == "minimum":
            checks.append({"owner": "wb-notebook", "step": "Read the saved example offline. No Client or kernel is needed.",
                           "entry": "interface-guide/examples/reading.html"})
        else:
            checks.append({"owner": "wb-client", "step": "Obtain the compatible Client separately and verify it with its maintainer.",
                           "entry": "wb-client/README.md"})
            checks.append({"owner": "wb-notebook", "step": "Verify the portable copy. Follow examples/README.md for the selected services.",
                           "entry": "verify.py"})
    return checks


def guidance(report):
    """Separate the selected review batch from the remaining owners and their checks."""
    report["owner_checks"] = owner_checks(report)
    report["model_guidance"] = BUDGET[report["mode"]]
    report["first_use"] = FIRST
    report["recovery"] = RECOVER
    report["handoff"] = {
        "declarative": [k for k in report["plugins"] if k != SESSION],
        "active": {"package": SESSION, "procedure": "INSTALLATION.org", "suggested_features": FEATURES},
        "other_owners": [k for k in report["collections"] if k != SCOPES[0]],
        "finish": "Run doctor with the same scope, mode and sources in the receiving workspace."
    }


def batch(args):
    """Expand only declarative packages. The existing plan binds actual paths and bytes."""
    args.root = args.collection
    require(args.mode and args.scope, "Choose --scope and --mode for a collection.")
    report, roots, omit = selection(args)
    require(not any(x["severity"] == "problem" for x in report["findings"]),
            "Recheck the selected sources with start. Resolve source findings before planning.")
    if hasattr(args, "control"):
        for key, names in zip(SCOPES, [(CATALOG, "PUBLIC_MANIFEST.json"),
                                       ("templates.json", "provenance/DISTRIBUTION_MANIFEST.json"),
                                       ("applications.json",)]):
            if key in roots:
                for name in names:
                    path = child(roots[key], name, omit)
                    if path.exists() and path not in args.control:
                        args.control.append(path)
    group = []
    for key in report["plugins"]:
        if key != SESSION:
            directory = child(roots[SCOPES[0]], key, omit)
            # Refuse excluded trees and unknown special files before the legacy hasher runs.
            for _ in members(directory, omit):
                pass
            group.append(directory)
    return group


def config(path):
    """Use only the requested local configuration and tolerate a new workspace."""
    if not path.exists():
        return {}
    return tomllib.loads(text(path))


def workspace_summary(report, workspace, args, omit):
    """A configured guide and two observed displays are three different facts."""
    observed = report["startup"] = {"summary": args.summary, "connection": args.connection,
                                    "trust": "not tested", "guide": "unknown", "features": []}
    for key in ("summary", "connection"):
        if observed[key] == "missing":
            issue(report, SESSION, "missing " + key, RECOVER[key])
    try:
        path = child(workspace, ".codex/session-protocols.json", omit)
        if not path.exists():
            issue(report, SESSION, "no workspace setup", "Review Session Protocols setup for this workspace.")
            return
        cfg = read_json(path)
        require(cfg["schema"] == "agent-plugins.session-protocols.config.v1", "Unexpected setup.")
        features = cfg["enabled_features"]
        require(isinstance(features, list), "Invalid features.")
        observed["features"] = [f for f in FEATURES if f in features]
        if "startup_summary" not in features:
            issue(report, SESSION, "startup_summary not selected", "Confirm the intended feature choice before changing it.", "unverified")
            return
        guide = child(workspace, cfg["startup_guide"], omit)
        data = read_json(guide)
        require(data["schema"] == "agent-plugins.startup-guide.v1" and isinstance(data["profiles"], dict),
                "Unexpected guide.")
        observed["guide"] = "present"
    except ERRORS:
        issue(report, SESSION, "invalid setup or missing guide", RECOVER["connection"])


def registry(report, home, workspace, roots, omit):
    """Consider only registered local marketplaces under a supplied root."""
    markets, flags = {}, {}
    for folder in (home, child(workspace, ".codex", omit)):
        cfg = config(child(folder, "config.toml", omit))
        for key, row in cfg.get("plugins", {}).items():
            if key.startswith("wb-") and key.count("@") == 1:
                name, market = key.split("@")
                flags[code(name), code(market)] = row.get("enabled")
        for key, row in cfg.get("marketplaces", {}).items():
            if row.get("source_type") == "local" and NAME.fullmatch(key):
                markets[code(key)] = row.get("source")
    report["other_enabled"] = sorted(n + "@" + m for (n, m), v in flags.items()
                                      if v is True and n not in report["plugins"])
    candidates = {}
    permitted = {workspace, roots[SCOPES[0]]}
    for key, raw in markets.items():
        relevant = any(n in report["plugins"] and m == key for n, m in flags)
        try:
            require(isinstance(raw, str) and Path(raw).is_absolute() and
                    any(Path(raw).is_relative_to(parent) for parent in permitted), "Out of scope.")
            root = checked(raw, omit)
            catalog = read_json(child(root, CATALOG, omit))
            require(catalog["name"] == key, "Registry name mismatch.")
            seen = set()
            for item in catalog["plugins"]:
                name = item["name"]
                if name not in report["plugins"]:
                    continue
                require(name not in seen and item["source"]["source"] == "local", "Invalid registry.")
                seen.add(name)
                path = child(root, item["source"]["path"], omit)
                candidates[name, key] = (root, path)
        except ERRORS:
            for pair in list(candidates):
                if pair[1] == key:
                    del candidates[pair]
            if relevant:
                issue(report, key, "unverified local marketplace", "Check the registered catalog and supply the matching workspace and source.")
    return flags, candidates


def session_projection(args, workspace, target, report, omit):
    """Check only the supplied plan. Its fingerprint is not evidence of approval."""
    data = read_json(checked(args.session_plan, omit))
    digest = data.pop("plan_sha256")
    require(data["schema"] == "agent-plugins.session-protocols.install-plan.v1" and
            digest == sha(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()) and
            data["workspace"] == str(workspace) and data["plugin_selector"] == report["plugins"][SESSION]["selector"] and
            child(workspace, data["package_destination"], omit) == target, "Different Session plan.")
    require(data["package_omitted_paths"] in ([], ["plugin.json"]), "Unsupported Session projection.")
    cfg = read_json(child(workspace, ".codex/session-protocols.json", omit))
    require(sorted(data["features"]) == sorted(cfg["enabled_features"]), "Changed features.")
    published = report.get("published_files", {}).get(SESSION)
    pins = data["package_source_hashes"].copy()
    if published is not None:
        require(pins == {k: v for k, v in published.items() if "tests" not in Path(k).parts},
                "Session plan source changed.")
    else:
        require(all(pins.get(k) == v for k, v in report["plugins"][SESSION]["entrypoints"].items()),
                "Session entrypoints changed.")
    for name in data["package_omitted_paths"]:
        del pins[name]
    pins["hooks/hooks.json"] = sha(text_json(data["installed_hook_configuration"]).encode())
    report["startup"]["plan_sha256"] = digest
    report.setdefault("published_files", {})[SESSION] = pins


def compare(report, expected, target, key, omit, what):
    """Include entrypoint digests even when comparing a private, unlisted edition."""
    actual = package(target, key, omit, receiver=True)
    detail = {"version": actual["version"], "skills": actual["skills"]}
    if expected.get("version") != actual["version"]:
        issue(report, key, what + " version differs", "Review the selected edition before updating.")
    if sorted(expected.get("skills", [])) != sorted(actual["skills"]):
        issue(report, key, what + " Skill selectors differ", "Inspect Skill names in the selected edition.")
    pins = expected.get("entrypoints", {}).copy()
    if "hooks" in expected:
        pins["hooks/hooks.json"] = expected["hooks"]
    if expected.get("version") != actual["version"]:
        detail["coverage"] = "identities"
        return detail
    if key in report.get("published_files", {}):
        pins = report["published_files"][key]
        names = set(members(target, omit))
        detail["coverage"] = "published package"
        if key == SESSION and "plan_sha256" in report["startup"]:
            detail["coverage"] = "Session plan"
    else:
        names = set(pins)
        detail["coverage"] = "selected entrypoints"
    if key == SESSION and "plan_sha256" not in report["startup"] and (expected.get("projected") or
            "plugin.json" not in actual["entrypoints"]):
        expected["projected"] = True
        names = {x for x in names if x != "hooks/hooks.json"}
        pins = {k: v for k, v in pins.items() if k != "hooks/hooks.json" and "tests" not in Path(k).parts
                and (k != "plugin.json" or k in actual["entrypoints"])}
        if detail["coverage"] == "selected entrypoints":
            names = set(pins)
        detail["coverage"] = "unconfirmed Session projection"
        if what == "Registered package":
            issue(report, SESSION, "transformed Session files", "Use --session-plan with the matching setup plan.", "unverified")
    changes = sorted(names.symmetric_difference(pins))
    for leaf in sorted(names.intersection(pins)):
        if fingerprint(child(target, leaf, omit)) != pins[leaf]:
            changes.append(leaf)
    detail["different"] = changes
    if changes:
        issue(report, key, what + " bytes differ at the same version", "Compare the changed files against the review or receipt.")
    return detail


def inspect(report, args, roots, omit):
    """Join installation, effective selection and cache observations by marketplace."""
    workspace, home = checked(args.workspace, omit), checked(args.codex_home, omit)
    require(workspace.is_dir() and home.is_dir(), "Supply the receiving workspace and Codex home.")
    workspace_summary(report, workspace, args, omit)
    flags, candidates = registry(report, home, workspace, roots, omit)
    requests = {}
    for name, row in report["plugins"].items():
        choices = {k for n, k in set(flags) | set(candidates) if n == name}
        enabled = [k for k in choices if flags.get((name, k)) is True]
        row["configured"] = sorted(enabled)
        if len(enabled) > 1:
            issue(report, name, "multiple enabled selectors", "Resolve the intended marketplace in this workspace.")
            continue
        if not enabled:
            issue(report, name, "disabled or unselected" if choices else "missing registration",
                  "Confirm the intended selector and reviewed setup.")
            if len(choices) != 1:
                continue
        key = enabled[0] if enabled else next(iter(choices))
        row["selector"] = name + "@" + key
        pair = candidates.get((name, key))
        if pair is None:
            issue(report, name, "missing local entry", "Check marketplace registration and the selected local package.")
            continue
        requests[name] = pair[0]
        if name == SESSION:
            row["projected"] = pair[1].is_relative_to(workspace / ".codex/session-protocols/packages")
            if args.session_plan:
                try:
                    session_projection(args, workspace, pair[1], report, omit)
                except ERRORS:
                    issue(report, name, "setup plan does not match", "Compare the selected Session plan with its sources and features.")
        try:
            row["registered"] = compare(report, row, pair[1], name, omit, "Registered package")
        except ERRORS:
            issue(report, name, "unreadable registered package", "Check the registered source and original receipt.")
    if args.codex:
        require(Path(args.codex).is_absolute(), "Supply the absolute path of the reviewed native executable.")
    if args.codex and requests:
        from collection_native import observe
        try:
            observations = observe(args.codex, workspace, home, requests, omit)
        except ERRORS:
            observations = {}
        for name in requests:
            row, seen = report["plugins"][name], observations.get(name)
            if not seen:
                issue(report, name, "native selection unavailable", "Check the reviewed runtime and local registration.", "unverified")
                continue
            row["native"] = seen
            if not seen["installed"] or not seen["enabled"]:
                issue(report, name, "not enabled in fresh runtime", "Resolve the selected native setup.")
            if seen["version"] != row.get("version"):
                issue(report, name, "runtime version differs", "Review the actual native version and selector.")
            if seen["skills"] != sorted(row.get("skills", [])):
                issue(report, name, "runtime Skill list differs", "Compare native discovery with the reviewed Skill entries.")
            if "visible_skills" not in seen:
                issue(report, name, "workspace visibility unknown", "Confirm skills/list support.", "unverified")
            elif seen["visible_skills"] != sorted(row.get("skills", [])):
                issue(report, name, "workspace Skills differ", "Check disabled Skills and Workspace policy.")
    else:
        issue(report, SCOPES[0], "no fresh runtime observation", "Use --codex with a reviewed local executable for discovery.", "unverified")
    for name, row in report["plugins"].items():
        if "selector" not in row:
            continue
        version = row.get("native", {}).get("version") if "native" in row else row.get("registered", {}).get("version")
        if not isinstance(version, str) or not VERSION.fullmatch(version):
            continue
        try:
            target = child(home, "plugins/cache/" + row["selector"].split("@")[1] + "/" + name + "/" + version, omit)
            row["cache"] = compare(report, row, target, name, omit, "Cache")
        except ERRORS:
            issue(report, name, "missing or invalid selected cache", "Inspect native installation at the selected version.")
    for name, row in report["plugins"].items():
        problems = [x for x in report["findings"] if not x.get("entry_scope") and x["component"] in (name, SCOPES[0])]
        row["state"] = ("unavailable" if any(x["severity"] == "problem" for x in problems) else
                        "unresolved" if problems or "native" not in row else "observed")


def render(report):
    """Lead with the action. Keep the complete evidence in the JSON form."""
    title = "Start" if "startup" not in report else "Diagnosis"
    print(f"{title} · {report['scope']} · {report['mode']} · {report['status']}")
    print(" → ".join(report["collections"]))
    if title == "Start":
        print(report["model_guidance"])
    if title == "Start" and report["status"] == "attention":
        print("Resolve the selected source findings before preparing a plan.")
    elif title == "Start":
        print("Review Security Intake, Installer and User Profile. Plan Session Protocols separately.")
        if report["mode"] == "normal":
            print("Include the other listed declarative packages in review.")
        for group in ("templates", "applications"):
            for name, row in report.get(group, {}).items():
                if row.get("entry_checked"):
                    print(f"  {name}  {row['entry']}")
        for check in report["owner_checks"]:
            if check["owner"] in (SCOPES[1], "wb-notebook", "wb-client"):
                print(f'  {check["entry"]} · {check["step"]}')
        print(FIRST)
        print(report["handoff"]["finish"])
    else:
        print("First check the differences below." if report["status"] == "attention" else
              "Fresh discovery or some evidence remains open." if report["status"] == "partial" else
              "The selected versions and visible Skills agree.")
        for name, row in report["plugins"].items():
            if row["state"] == "observed":
                continue
            def version(field):
                return row.get(field, {}).get("version") or "?"
            label = "check differences" if row["state"] == "unavailable" else "evidence incomplete"
            print(f"{name}  source {row.get('version', '?')}  registered {version('registered')}  "
                  f"cache {version('cache')}  Codex {version('native')}  · {label}")
        if any(f["finding"].endswith("version differs") for f in report["findings"]):
            print("Confirm the expected edition before updating. A difference alone does not mean a Plugin is broken.")
        print("Visible summary and terminal guide (reported) ·", report["startup"]["summary"], "/", report["startup"]["connection"])
        print("Admin confirmation, trust, actual use and application readiness need separate checks. Use --json for all Skills.")
    printed = set()
    for issue_row in report["findings"]:
        if title == "Diagnosis" and issue_row["finding"] in ("Registered package version differs",
                                                               "Cache version differs", "runtime version differs"):
            continue  # Edition columns above give both values.
        scope = issue_row.get("entry_scope")
        prefix = scope + "/" if scope else ""
        message = f"- {prefix}{issue_row['component']} · {issue_row['finding']}."
        if issue_row["action"] not in printed:
            message += " " + issue_row["action"]
            printed.add(issue_row["action"])
        print(message)


def run(args):
    """Resolve the same selection for an initial plan and a receiving check."""
    result, roots, omit = selection(args)
    guidance(result)
    if args.command == "doctor":
        inspect(result, args, roots, omit)
    result.pop("published_files", None)
    if any(f["severity"] == "problem" for f in result["findings"]):
        status, rc = "attention", 2
    elif result["findings"]:
        status, rc = "partial", 3
    else:
        status, rc = ("observed" if args.command == "doctor" else "planned"), 0
    result["status"] = status
    if getattr(args, "graph", None):
        from collection_graph import export
        export(result, checked(args.graph, omit), [*roots.values(), checked(args.codex_home, omit)])
    if args.json:
        print(text_json(result), end="")
    else:
        render(result)
    return rc
