"""Trusted local writer for frozen Branch proposals and scoped parent Org updates."""

from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
import zipfile


ACTIONS = ("branch-finalize", "branch-propose", "branch-review",
           "branch-integrate", "branch-disposition")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}")
SHA = re.compile(r"[a-f0-9]{64}")
BODY_LIMIT = 16384
DOCUMENT_LIMIT = 1024 * 1024
MARKER = "# wb-branch-effect "
CLASSIFICATIONS = {"addition", "correction", "redundant", "contradiction"}


def add_commands(sub):
    for action in ACTIONS:
        part = sub.add_parser(action)
        part.add_argument("--thread", required=True)
        part.add_argument("--branch", required=True)


def run(root, config, args, api=None):
    raw = sys.stdin.buffer.read(DOCUMENT_LIMIT + 1)
    if len(raw) > DOCUMENT_LIMIT:
        raise ValueError("Request exceeds reconciliation limit")
    return execute(root, config, args.action, args.thread, args.branch, json.loads(raw), api)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def key(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode())


def token(value, pattern=TOKEN):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("Invalid reconciliation identity or fingerprint")
    return value


def short(value, limit=1024):
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > limit or "\x00" in value:
        raise ValueError("Expected bounded, nonempty text")
    return value


def choices(values, pattern=TOKEN):
    if not isinstance(values, list) or not 1 <= len(values) <= 16:
        raise ValueError("Select between one and sixteen items")
    result = [token(value, pattern) for value in values]
    if len(set(result)) != len(result):
        raise ValueError("Duplicate item selection")
    return result


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def mkdirs(path):
    if not path.exists():
        mkdirs(path.parent)
        path.mkdir()
        fsync_dir(path.parent)


def durable(path, data):
    mkdirs(path.parent)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".reconcile-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            if path.exists():
                os.fchmod(handle.fileno(), stat.S_IMODE(path.stat().st_mode))
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save(path, data):
    durable(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    if load(path) != data:
        raise ValueError("Control record failed readback")


def load(path):
    return json.loads(path.read_bytes())


def path_parts(value):
    if (not isinstance(value, str) or not value or len(value) > 400
            or any(ord(char) < 32 for char in value) or "\\" in value):
        raise ValueError("Invalid scoped relative path")
    path = PurePosixPath(value)
    if (path.is_absolute() or path.as_posix() != value or not path.parts
            or set(path.parts) & {".", "..", "external_references"}):
        raise ValueError("Invalid scoped relative path")
    return path.parts


@contextmanager
def scoped_parent(directory, relative):
    """Anchor a worker-controlled path to opened directories, refusing links at each step."""
    parts = path_parts(relative)
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    with ExitStack() as stack:
        parent = os.open(directory, flags)
        stack.callback(os.close, parent)
        for part in parts[:-1]:
            parent = os.open(part, flags, dir_fd=parent)
            stack.callback(os.close, parent)
        yield parent, parts[-1]


def read_regular(directory, relative, limit):
    with scoped_parent(directory, relative) as (parent, name):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
                raise ValueError("Expected a bounded, singly owned regular file")
            data = handle.read(limit + 1)
            if len(data) > limit or len(data) != info.st_size:
                raise ValueError("File edition changed or exceeds bound")
            return data


def scientific_body(value):
    """This receiver accepts plain Org paragraphs, lists and tables in one leaf heading."""
    if (not short(value, BODY_LIMIT).endswith("\n") or "\r" in value
            or re.search(r"^(?:\*+\s|\s*(?:#|:[\w@#%:]+:|\[fn:))", value, re.M | re.I)
            or re.search(r"\[\[|\{\{\{|(?:^|\s)(?:src_\w+|call_\w+)", value, re.I)):
        raise ValueError("Use a bounded inert Org body with an LF ending")
    return value


def section(doc, heading):
    """Return exact section offsets/body and retained provenance for an unambiguous leaf."""
    matches = list(re.finditer(r"^(\*+) ([^\r\n]+)\n", doc, re.M))
    hits = [i for i, match in enumerate(matches) if match[2] == heading]
    if len(hits) != 1 or "\r" in doc:
        raise ValueError("Expected a unique LF-delimited destination heading")
    pos = hits[0]
    start = matches[pos].end()
    end = len(doc)
    if pos + 1 < len(matches):
        if len(matches[pos + 1][1]) > len(matches[pos][1]):
            raise ValueError("Only leaf Org sections can receive findings")
        end = matches[pos + 1].start()
    body = doc[start:end]
    rows = body.splitlines(keepends=True)
    split = next((i for i, row in enumerate(rows) if row.startswith(MARKER)), len(rows))
    content, markers = "".join(rows[:split]), rows[split:]
    if any(not re.fullmatch(re.escape(MARKER) + r"[a-f0-9]{64}\n", row) for row in markers):
        raise ValueError("Invalid retained effect provenance")
    if len(body.encode()) > BODY_LIMIT * 4 or (content and not content.endswith("\n")):
        raise ValueError("Destination section needs manual receiving review")
    return start, end, content, "".join(markers)


class Reconciliation:
    def __init__(self, root, config, api, branch, thread, principal, action):
        parent_action = action in {"branch-review", "branch-integrate", "branch-disposition"}
        self.root, self.config, self.api = root, config, api
        self.branch, self.thread, self.principal = branch, thread, principal
        self.policy = api.derived_policy(root, config)
        api.derived_principal(root, config, thread, principal)
        relation = api.derived_relation(root, config, branch)
        if not relation or relation.get("kind") != "branch" or relation["child"] != branch:
            raise ValueError("A registered Branch is required")
        self.parent = relation["source"]
        api.require_legacy(root, config, self.parent, thread)
        self.relation = relation
        if relation["workspace_id"] != self.policy["workspace_id"] or relation["policy"] != config["derived_policy"]:
            raise ValueError("Branch authority differs from its registered workspace")
        if {"principal": principal, "source": self.parent, "child": branch,
                "kind": "branch"} not in self.policy["destinations"]:
            raise ValueError("Branch destination permission was withdrawn")
        binding = api.bound(root, config, thread)
        required = self.parent if parent_action else branch
        if not binding or binding["profile"] != required:
            raise ValueError("This operation requires the currently bound owner Thread")
        api.require_activation(root, config, required, thread, api.profiles(root, config)[required])
        self.activation = api.binding_digest(binding)
        self.child_owner = self.canonical(relation["owner"], exists=True)
        self.work = self.child_owner.parent / "work"
        if self.work != self.canonical(relation["work_root"]):
            raise ValueError("Invalid Branch work root")
        self.control = self.child_owner.parent / "reconciliation"
        self.status_file = self.named(self.child_owner.parent / "disposition.json")
        self.status = load(self.status_file)["status"]
        if self.status not in {"ACTIVE", "ARCHIVED", "REMOVED"}:
            raise ValueError("Unknown Branch disposition")
        if not parent_action and self.status != "ACTIVE":
            raise ValueError("Branch research writes require an active Branch")
        self.rules = self.policy.get("reconciliation", {})
        self.parent_rules = self.rules.get("parents", {}).get(self.parent, {})
        if parent_action:
            role = "reviewers" if action == "branch-review" else "writers"
            if principal not in self.parent_rules.get(role, []):
                raise ValueError("Operator has not designated this parent researcher or writer")
            known = api.profiles(root, config)
            if known.get(self.parent, {}).get("entry") != relation["source_owner"]:
                raise ValueError("Parent owner registration changed")
            self.parent_owner = self.canonical(relation["source_owner"], exists=True)

    def canonical(self, relative, exists=False):
        path_parts(relative)
        actual = self.api.local(self.root, relative, self.config, exists=exists)
        if self.root / relative != actual:
            raise ValueError("Scoped record changed its canonical path")
        return actual

    def named(self, path):
        return self.canonical(path.relative_to(self.root).as_posix())

    def item_path(self, group, identity):
        return self.named(self.control / group / (identity + ".json"))

    def freeze(self, group, data):
        identity = key(data)
        path = self.item_path(group, identity)
        if path.exists():
            if load(path) != data:
                raise ValueError("Frozen record identity mismatch")
        else:
            save(path, data)
        return identity

    def frozen(self, group, identity):
        path = self.item_path(group, token(identity, SHA))
        data = load(path)
        if key(data) != identity:
            raise ValueError("Frozen evidence differs from its identity")
        return data

    def finalize(self, request):
        items = request["items"]
        if not isinstance(items, list):
            raise ValueError("Expected an item list")
        choices([item["id"] for item in items])
        findings = {}
        for item in items:
            target = token(item["target"])
            local_file = item["local_file"]
            if not isinstance(local_file, str) or not local_file.endswith(".org") or item["classification"] not in CLASSIFICATIONS:
                raise ValueError("Unsupported scientific finding")
            raw = read_regular(self.work, local_file, BODY_LIMIT)
            if digest(raw) != token(item["local_sha256"], SHA):
                raise ValueError("Branch finding changed before finalization")
            base = item["base"]
            if not isinstance(base, str) or len(base.encode()) > BODY_LIMIT * 4:
                raise ValueError("Expected the bounded consulted base")
            findings[item["id"]] = {
                "target": target, "local_file": local_file, "local_sha256": digest(raw),
                "body": scientific_body(raw.decode()), "classification": item["classification"],
                "base": base, "base_sha256": digest(base.encode()),
                "evidence_sha256": token(item["evidence_sha256"], SHA),
                **{k: short(item[k]) for k in ("author", "assumptions", "applicability")},
            }
        cut = self.freeze("cuts", {"schema": "wb.branch-cut.v1", "branch": self.branch,
                                   "parent": self.parent, "principal": self.principal,
                                   "thread": self.thread, "items": findings})
        return {"state": "FINALIZED", "cut": cut}

    def propose(self, request):
        if "proposal" in request:
            proposal = token(request["proposal"], SHA)
            offer = self.frozen("proposals", proposal)
            outcomes = {}
            for item in offer["items"]:
                pointer = self.latest(proposal, item)
                if not pointer.exists():
                    outcomes[item] = "PENDING"
                    continue
                review = load(pointer)["review"]
                result_path = self.item_path("outcomes", token(review, SHA))
                if result_path.exists():
                    outcomes[item] = load(result_path)["state"]
                else:
                    decision = self.frozen("reviews", review)["decision"]
                    outcomes[item] = {"approve": "APPROVED", "defer": "DEFERRED", "decline": "DECLINED"}[decision]
            return {"state": "PROPOSAL_STATUS", "proposal": proposal, "items": outcomes}
        cut = self.frozen("cuts", request["cut"])
        selected = choices(request["items"])
        if any(item not in cut["items"] for item in selected):
            raise ValueError("An offered item must belong to this cut")
        proposal = self.freeze("proposals", {"schema": "wb.branch-proposal.v1", "cut": request["cut"],
                                             "items": selected, "branch": self.branch})
        return {"state": "PROPOSED", "proposal": proposal}

    def target(self, selector):
        entry = self.policy.get("sources", {}).get(selector, {})
        if (selector not in self.parent_rules.get("targets", []) or entry.get("owner") != self.parent
                or entry.get("coordination") != "session-protocols-lock"):
            raise ValueError("Destination lacks a designated single parent writer")
        path = self.canonical(entry["path"], exists=True)
        area = self.parent_owner.parent / "research"
        controls = [self.root / self.config[name] for name in ("registry", "bindings", "state_root", "derived_policy")]
        if (not path.is_relative_to(area) or path.suffix != ".org" or path.name == "INDEX.org"
                or any(part.startswith(".") for part in path.relative_to(area).parts)
                or any(path.is_relative_to(control) for control in controls)
                or not short(entry["section"], 200) or "\n" in entry["section"]):
            raise ValueError("Destination must be a designated parent research Org section")
        return path, entry["section"]

    def comparison(self, proposal, name):
        offered = self.frozen("proposals", proposal)
        if token(name) not in offered["items"]:
            raise ValueError("Only an explicitly proposed item is visible for review")
        item = self.frozen("cuts", offered["cut"])["items"][name]
        path, heading = self.target(item["target"])
        doc = read_regular(path.parent, path.name, DOCUMENT_LIMIT).decode()
        start, end, current, markers = section(doc, heading)
        if current.strip():
            scientific_body(current)
        proposed = current + item["body"] if item["classification"] == "addition" else item["body"]
        destination = {"parent": self.parent, "path": path.relative_to(self.root).as_posix(),
                       "heading": heading}
        effect = key({"destination": destination, "change": item["classification"],
                      "payload": item["local_sha256"], "evidence": item["evidence_sha256"]})
        view = {"state": "REVIEW", "proposal": proposal, "item": name, "destination": destination,
                "classification": item["classification"], "selector": item["target"], "source": item["local_file"],
                "base": item["base"], "base_basis": "branch-reported consulted content",
                "current": current, "proposed": proposed,
                "base_changed": current != item["base"], "base_sha256": item["base_sha256"],
                "before": digest(doc[start:end].encode()), "effect": effect,
                "proposed_sha256": digest(proposed.encode()),
                **{k: item[k] for k in ("evidence_sha256", "assumptions", "applicability", "author")}}
        view["fingerprint"] = key(view)
        return view, path, doc, start, end, markers

    def latest(self, proposal, name):
        return self.item_path("decisions", key([proposal, name]))

    def review(self, request):
        view = self.comparison(request["proposal"], request["item"])[0]
        if "decision" not in request:
            return view
        decision = request["decision"]
        if self.status != "ACTIVE":
            raise ValueError("New decisions require an active Branch")
        if decision not in {"approve", "decline", "defer"} or request.get("fingerprint") != view["fingerprint"]:
            raise ValueError("Review the current exact item and destination before deciding")
        if decision == "approve":
            if view["classification"] in {"contradiction", "redundant"}:
                raise ValueError("Submit a resolved revision before approving this classification")
            if view["base_changed"] and request.get("acknowledge_changed_base") is not True:
                raise ValueError("Recheck changed parent content before approval")
        data = {"schema": "wb.branch-review.v1", "decision": decision, "view": view,
                "reason": short(request["reason"]), "principal": self.principal,
                "thread": self.thread, "activation": self.activation}
        review = self.freeze("reviews", data)
        save(self.latest(view["proposal"], view["item"]), {"review": review})
        return {"state": {"approve": "APPROVED", "defer": "DEFERRED", "decline": "DECLINED"}[decision],
                "review": review}

    def parent_file(self, group, effect):
        return self.named(self.parent_owner.parent / "reconciliation" / group / (token(effect, SHA) + ".json"))

    def apply_one(self, review, operation):
        decision = self.frozen("reviews", review)
        approved = decision["view"]
        identity = approved["effect"]
        if decision["decision"] != "approve":
            return {"state": {"decline": "DECLINED", "defer": "DEFERRED"}[decision["decision"]], "review": review}
        path, heading = self.target(approved["selector"])
        if approved["destination"] != {"parent": self.parent, "path": path.relative_to(self.root).as_posix(),
                                       "heading": heading}:
            return {"state": "STALE", "review": review}
        receipt_file = self.parent_file("accepted", identity)
        intent_file = self.parent_file("intents", identity)
        if receipt_file.exists():
            prior = load(receipt_file)
            if (prior["effect"] != identity or prior["destination"] != approved["destination"]
                    or prior["evidence_sha256"] != approved["evidence_sha256"]
                    or prior["intent_sha256"] != key(load(intent_file))):
                raise ValueError("Receiving evidence is inconsistent")
            return {"state": "ACCEPTED", "effect": identity, "review": review, "receipt": key(prior)}
        current, path, doc, start, end, markers = self.comparison(approved["proposal"], approved["item"])
        if current["effect"] != identity:
            return {"state": "STALE", "review": review}
        marker = MARKER + identity + "\n"
        intent = load(intent_file) if intent_file.exists() else None
        if intent and (intent["effect"] != identity or intent["destination"] != current["destination"]):
            raise ValueError("Receiving intent differs from the designated effect")
        # A visible, exact committed replacement must be acknowledged even if a later
        # decision now bars new writes. Its original approval remains in the intent.
        committed = intent and current["before"] == intent["after"] and marker in markers
        if not committed:
            if self.status != "ACTIVE":
                return {"state": "INACTIVE", "review": review}
            reviewer = decision["principal"]
            if (reviewer not in self.parent_rules.get("reviewers", [])
                    or decision["thread"] not in self.policy["principals"].get(reviewer, [])
                    or {"principal": reviewer, "source": self.parent, "child": self.branch,
                        "kind": "branch"} not in self.policy["destinations"]):
                return {"state": "APPROVAL_WITHDRAWN", "review": review}
            if load(self.latest(approved["proposal"], approved["item"]))["review"] != review:
                return {"state": "SUPERSEDED", "review": review}
            if intent and intent["review"] != review:
                raise ValueError("Reconcile the previously prepared item before a different approval")
        if not intent:
            if current["fingerprint"] != approved["fingerprint"] or marker in markers:
                return {"state": "STALE", "review": review}
            addition = current["proposed"][len(current["current"]):]
            if (current["current"] == current["proposed"] or
                    (current["classification"] == "addition" and
                     ("\n" + addition) in ("\n" + current["current"]))):
                return {"state": "REDUNDANT", "review": review}
            replacement = current["proposed"] + markers + marker
            if (len(replacement.encode()) > BODY_LIMIT * 4 or
                    len((doc[:start] + replacement + doc[end:]).encode()) > DOCUMENT_LIMIT
                    or len(current["proposed"].encode()) > BODY_LIMIT):
                raise ValueError("Result exceeds supported section or owner size")
            intent = {"schema": "wb.branch-effect-intent.v1", "effect": identity,
                      "destination": current["destination"], "before": current["before"],
                      "after": digest(replacement.encode()), "replacement": replacement,
                      "evidence_sha256": current["evidence_sha256"], "review": review,
                      "branch": self.branch, "proposal": approved["proposal"],
                      "item": approved["item"], "operation": operation, "writer": self.principal,
                      "thread": self.thread, "approval": decision, "created_at": self.api.now()}
            save(intent_file, intent)
        if not committed:
            if (current["before"] != intent["before"] or marker in markers
                    or current["fingerprint"] != approved["fingerprint"]):
                return {"state": "STALE", "review": review}
            durable(path, (doc[:start] + intent["replacement"] + doc[end:]).encode())
        observed = read_regular(path.parent, path.name, DOCUMENT_LIMIT).decode()
        first, last, _, effects = section(observed, current["destination"]["heading"])
        if digest(observed[first:last].encode()) != intent["after"] or marker not in effects:
            raise ValueError("Receiving section/provenance failed readback")
        receipt = {"schema": "wb.branch-accepted.v1", "effect": identity,
                   "destination": intent["destination"], "before": intent["before"], "after": intent["after"],
                   "document_sha256": digest(observed.encode()), "evidence_sha256": intent["evidence_sha256"],
                   "intent_sha256": key(intent), "review": intent["review"], "accepted_at": self.api.now()}
        save(receipt_file, receipt)
        return {"state": "ACCEPTED", "effect": identity, "review": review, "receipt": key(receipt)}

    def integrate(self, request):
        operation, reviews = token(request["operation"]), choices(request["reviews"], SHA)
        path = self.item_path("operations", operation)
        batch = {"schema": "wb.branch-integration.v1", "operation": operation, "reviews": reviews,
                 "principal": self.principal, "thread": self.thread, "activation": self.activation}
        if path.exists():
            stored = load(path)
            if stored["request"] != batch:
                raise ValueError("Operation already identifies a different request")
        else:
            if self.status != "ACTIVE":
                raise ValueError("New integrations require an active Branch")
            for review in reviews:
                self.frozen("reviews", review)
            stored = {"request": batch, "items": {}}
            save(path, stored)
        items = []
        for review in reviews:
            if review in stored["items"]:
                items.append(stored["items"][review])
                continue
            try:
                result = self.apply_one(review, operation)
            except (ValueError, FileNotFoundError) as exc:
                # Missing or ambiguous evidence can recover. Keep the durable intent open.
                items.append({"state": "PENDING", "review": review, "reason": str(exc)})
                continue
            save(self.item_path("outcomes", review), result)
            stored["items"][review] = result
            save(path, stored)
            items.append(result)
        return {"state": "INTEGRATED" if all(item["state"] == "ACCEPTED" for item in items)
                else "PARTIAL", "items": items, "operation": operation}

    def accepted(self):
        directory = self.named(self.control / "operations")
        effects = {}
        if directory.exists():
            for path in directory.glob("*.json"):
                for item in load(self.named(path))["items"].values():
                    if item["state"] == "ACCEPTED":
                        effects[item["effect"]] = item["receipt"]
        if not effects:
            raise ValueError("This disposition requires at least one completed integration")
        return effects

    def check_provenance(self, effects):
        for effect, receipt_hash in effects.items():
            receipt = load(self.parent_file("accepted", effect))
            intent = load(self.parent_file("intents", effect))
            if key(receipt) != receipt_hash or key(intent) != receipt["intent_sha256"]:
                raise ValueError("Parent receipt or retained approval evidence changed")
            path = self.canonical(receipt["destination"]["path"], exists=True)
            if not path.is_relative_to(self.parent_owner.parent / "research"):
                raise ValueError("Invalid parent provenance destination")
            doc = read_regular(path.parent, path.name, DOCUMENT_LIMIT).decode()
            markers = section(doc, receipt["destination"]["heading"])[3]
            if MARKER + effect + "\n" not in markers:
                raise ValueError("Parent provenance requires receiving review")

    def change_status(self, choice, status, reason, **details):
        record = {"schema": "wb.branch-disposition.v1", "branch": self.branch, "parent": self.parent,
                  "choice": choice, "status": status, "principal": self.principal, "thread": self.thread,
                  "reason": short(reason), **details}
        identity = self.freeze("dispositions", record)
        data = load(self.status_file)
        data.update(status=status, disposition_receipt=identity)
        save(self.status_file, data)
        return {"state": status, "choice": choice, "disposition": identity}

    def disposition(self, request):
        choice, reason = request["choice"], short(request["reason"])
        if choice not in {"retain", "integrate-retain", "integrate-archive",
                          "preview-remove", "integrate-remove"}:
            raise ValueError("Unknown Branch disposition")
        if self.status == "REMOVED":
            existing = self.frozen("dispositions", load(self.status_file)["disposition_receipt"])
            if (choice == "integrate-remove" and request.get("operation") == existing["operation"]
                    and reason == existing["reason"] and self.principal == existing["principal"]):
                return {"state": "REMOVED", "choice": choice, "disposition": key(existing)}
            raise ValueError("Branch has a retained removal record")
        if choice in {"retain", "integrate-retain"}:
            if self.status != "ACTIVE":
                raise ValueError("Retention cannot reopen archived research")
            effects = self.accepted() if choice == "integrate-retain" else {}
            return self.change_status(choice, "ACTIVE", reason, effects=effects)
        effects = self.accepted()
        if choice == "integrate-archive":
            return self.change_status(choice, "ARCHIVED", reason, effects=effects)
        if self.status != "ARCHIVED":
            raise ValueError("Archive and close the Branch before reviewing removal")
        self.check_provenance(effects)
        if choice == "preview-remove":
            manifest = inventory(self.work)
            return {"state": "REMOVAL_REVIEW", "branch": self.branch, "scope": self.relation["work_root"],
                    "inventory_sha256": key(manifest), "inventory": manifest, "accepted_effects": effects}
        return self.remove(request, effects)

    def remove(self, request, effects):
        operation = token(request["operation"])
        clearances = [entry for entry in self.rules.get("removals", [])
                      if entry.get("branch") == self.branch and entry.get("principal") == self.principal
                      and entry.get("operation") == operation and entry.get("work_root") == self.relation["work_root"]]
        if len(clearances) != 1:
            raise ValueError("Separate operator removal clearance for this scope is required")
        clearance = clearances[0]
        if (clearance.get("outstanding_references") != [] or clearance.get("jobs_closed") is not True
                or clearance.get("writers_revoked") is not True or not short(clearance.get("retention_review"))
                or not short(clearance.get("replay_review"))):
            raise ValueError("Outstanding retention, writer, or job clearance")
        for session in self.api.runtime_status(self.root, self.config, self.branch)["sessions"]:
            if any(job["execution_state"] != "STOPPED" for job in session["jobs"]):
                raise ValueError("A registered Branch job is live or unverified")
        inventory_hash = token(clearance["inventory_sha256"], SHA)
        path = self.item_path("removals", operation)
        backup = self.named(self.control / "backups" / (inventory_hash + ".zip"))
        observed = inventory(self.work)
        if path.exists():
            intent = load(path)
            manifest = intent["inventory"]
            if (key(manifest) != inventory_hash or intent["clearance"] != clearance
                    or intent["reason"] != request["reason"] or intent["effects"] != effects):
                raise ValueError("Removal request differs from the durable intent")
            # A crash may leave an exact subset of the verified payload and changed directory mtimes.
            for name, info in observed.items():
                previous = manifest.get(name)
                if (previous is None or info["kind"] != previous["kind"] or
                        (info["kind"] == "file" and info != previous)):
                    raise ValueError("Remaining local inventory changed; retain for review")
        else:
            manifest = observed
            if key(manifest) != inventory_hash:
                raise ValueError("Removal inventory changed after its separate clearance")
            prepare_backup(self.work, backup, manifest)
            intent = {"schema": "wb.branch-removal-intent.v1", "operation": operation,
                      "inventory": manifest, "clearance": clearance, "effects": effects,
                      "reason": short(request["reason"]), "backup": backup.relative_to(self.root).as_posix()}
            save(path, intent)
        verify_backup(backup, manifest)
        for name in sorted(observed, key=lambda member: (-len(PurePosixPath(member).parts), member)):
            info = observed[name]
            if info["kind"] == "file":
                data = read_regular(self.work, name, REMOVAL_BYTES)
                if digest(data) != info["sha256"]:
                    raise ValueError("A local payload changed before retirement")
            with scoped_parent(self.work, name) as (parent, leaf):
                if info["kind"] == "directory":
                    os.rmdir(leaf, dir_fd=parent)
                else:
                    os.unlink(leaf, dir_fd=parent)
                os.fsync(parent)
        if inventory(self.work):
            raise ValueError("A local writer remains; retain for receiving review")
        self.check_provenance(effects)
        return self.change_status("integrate-remove", "REMOVED", request["reason"], operation=operation,
                                  backup=intent["backup"], inventory_sha256=inventory_hash, effects=effects)


REMOVAL_BYTES = 16 * 1024 * 1024


def inventory(directory):
    """Bounded first-stage archive of quiescent regular payloads, excluding special metadata."""
    rows, total = {}, 0
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW

    def visit(parent, prefix):
        nonlocal total
        with os.scandir(parent) as entries:
            for entry in entries:
                name = (prefix + "/" if prefix else "") + entry.name
                if len(path_parts(name)) > 12 or len(rows) >= 512:
                    raise ValueError("Manual retention review required for this work tree")
                obj = entry.stat(follow_symlinks=False)
                info = {"mode": stat.S_IMODE(obj.st_mode), "mtime_ns": obj.st_mtime_ns}
                if stat.S_ISDIR(obj.st_mode):
                    rows[name] = dict(info, kind="directory")
                    child = os.open(entry.name, flags, dir_fd=parent)
                    try:
                        if os.listxattr(child):
                            raise ValueError("Directory metadata needs manual archiving")
                        visit(child, name)
                    finally:
                        os.close(child)
                elif stat.S_ISREG(obj.st_mode) and obj.st_nlink == 1:
                    total += obj.st_size
                    if total > REMOVAL_BYTES:
                        raise ValueError("Manual retention review required for this payload size")
                    data = read_regular(directory, name, REMOVAL_BYTES)
                    with scoped_parent(directory, name) as (fd, leaf):
                        reference = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                        try:
                            if os.listxattr(reference):
                                raise ValueError("File metadata needs manual archiving")
                        finally:
                            os.close(reference)
                    rows[name] = dict(info, kind="file", size=len(data), sha256=digest(data))
                else:
                    raise ValueError("Link or special payload requires manual retention review")

    if not hasattr(os, "listxattr"):
        raise ValueError("Filename metadata checks unavailable on this route")
    handle = os.open(directory, flags)
    try:
        visit(handle, "")
    finally:
        os.close(handle)
    return rows


def verify_backup(path, manifest):
    expected = {name: info for name, info in manifest.items() if info["kind"] == "file"}
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) != len(expected) or set(archive.namelist()) != set(expected):
            raise ValueError("Retained backup member inventory differs")
        for member in members:
            info = expected[member.filename]
            if member.file_size != info["size"] or digest(archive.read(member)) != info["sha256"]:
                raise ValueError("Retained backup failed content readback")


def prepare_backup(directory, path, manifest):
    if path.exists():
        verify_backup(path, manifest)
        return
    mkdirs(path.parent)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".backup-")
    try:
        with os.fdopen(descriptor, "w+b") as output:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, info in manifest.items():
                    if info["kind"] == "file":
                        archive.writestr(name, read_regular(directory, name, REMOVAL_BYTES))
            output.flush()
            os.fsync(output.fileno())
        verify_backup(temporary, manifest)
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def execute(root, config, action, thread, branch, request, api=None):
    if api is None:
        import session_protocols as api
    if action not in ACTIONS or not isinstance(request, dict):
        raise ValueError("Unknown action or malformed request")
    principal = token(request["principal"])
    with api.locked(root, config):
        session = Reconciliation(root, config, api, token(branch), thread, principal, action)
        return getattr(session, action.removeprefix("branch-"))(request)
