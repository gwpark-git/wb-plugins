"""Explicit POSIX file selection. All stored editions are new directories."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat

from .contract import EDITION, LIMIT, check, decode, digest, encode, fields
from .model import Model

FILES = ("template.json", "records.json", "receipt.json")


@contextmanager
def directory(path):
    check(os.name == "posix", "local store requires POSIX")
    path = Path(path)
    check(".." not in path.parts, "choose a direct path without parent traversal")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(path.anchor or ".", flags)
    try:
        for part in path.parts[bool(path.anchor):]:
            following = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = following
        yield fd
    finally:
        os.close(fd)


def read_at(fd, name):
    flags = os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK
    file = os.open(name, flags, dir_fd=fd)
    try:
        before = os.fstat(file)
        check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= LIMIT,
              "expected a single regular file up to 8 MiB")
        with os.fdopen(file, "rb", closefd=False) as stream:
            raw = stream.read(LIMIT + 1)
        after = os.fstat(file)
        check(before.st_size == len(raw) and before.st_ctime_ns == after.st_ctime_ns,
              "input changed during read")
        return raw
    finally:
        os.close(file)


def load(path):
    path = Path(path)
    with directory(path.parent) as fd:
        return decode(read_at(fd, path.name))


def receipt(template, records, parent):
    if parent is not None:
        check(isinstance(parent, str) and re.fullmatch("[0-9a-f]{64}", parent), "invalid parent")
    meta = dict(schema=EDITION, template=hashlib.sha256(template).hexdigest(),
                records=hashlib.sha256(records).hexdigest(), parent=parent)
    return dict(meta, edition=digest(meta))


def open_edition(path):
    with directory(path) as fd:
        t, d, r = (read_at(fd, name) for name in FILES)
    meta = fields(decode(r), "schema edition parent template records")
    check(meta == receipt(t, d, meta["parent"]), "edition changed, recover the original files")
    return Model(decode(t), decode(d)), meta


def difference(old, new):
    def identity(m, k):
        row = m.entries[k]
        return ("item" if k in m.items else "link" if k in m.links else "question",
                row["scope"], row["owner"], row.get("kind"), row.get("subject"),
                row.get("predicate"), row.get("object"))

    check(all(old.records[k] == new.records[k] for k in ("project", "audience")),
          "project or audience changed, select a separate project")
    check(old.template["id"] == new.template["id"], "choose an explicit migration for a new template")
    if old.template["version"] == new.template["version"]:
        check(old.template == new.template, "changed template must have a new version")
    prior = {encode(r) for r in old.records["history"]}
    check(prior <= {encode(r) for r in new.records["history"]}, "append a correction to history")
    high_water = {}
    for row in old.records["history"]:
        scope = row["scope"]
        high_water[scope] = max(high_water.get(scope, -1), row["recorded"])
    for row in new.records["history"]:
        if encode(row) not in prior:
            check(row["recorded"] > high_water.get(row["scope"], -1), "do not backdate recorded order")
    common = old.entries.keys() & new.entries.keys()
    check(all(identity(old, k) == identity(new, k) for k in common), "do not reassign an identity")
    return dict(added=sorted(new.entries.keys() - old.entries.keys()),
                removed=sorted(old.entries.keys() - new.entries.keys()),
                changed=sorted(k for k in common if old.entries[k] != new.entries[k]),
                sections=sorted(k for k in new.records if old.records[k] != new.records[k]),
                template_changed=old.template != new.template)


def create(destination, model, prior=None):
    """No updates in place. A partial write has no valid receipt and cannot be read."""
    model = Model(model.template, model.records)
    if prior is not None:
        difference(prior[0], model)
    t, d = (encode(v) + b"\n" for v in (model.template, model.records))
    check(max(len(t), len(d)) <= LIMIT, "oversize edition")
    meta = receipt(t, d, None if prior is None else prior[1]["edition"])
    path = Path(destination)
    check(path.name not in ("", ".", ".."), "choose a new edition directory")
    with directory(path.parent) as root:
        os.mkdir(path.name, mode=0o700, dir_fd=root)
        fd = os.open(path.name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=root)
        try:
            for name, content in zip(FILES, (t, d, encode(meta) + b"\n"), strict=True):
                out = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                              0o600, dir_fd=fd)
                with os.fdopen(out, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(root)
    check(open_edition(path)[1] == meta, "verify new edition")
    return meta
