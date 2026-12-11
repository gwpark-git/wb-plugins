#!/usr/bin/env python3
"""Linux branch worker confinement and operator-held, per-Thread admission.

The general-purpose Workspace, a browser flag, and a previous qualification
are never substitutes for the current writer processes. No provider, kernel
or network service is started by importing this module.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct
import sys
import tempfile


NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,79}")
THREAD = re.compile(r"[A-Za-z0-9_-]{1,100}")
RO_SYSTEM = ("/usr/bin", "/usr/lib", "/usr/lib64", "/usr/share/zoneinfo", "/etc/alternatives")
DEVICE_FILES = {"/dev/null", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom", "/dev/tty"}
BWRAP = "/usr/bin/bwrap"
MAX_BYTES = 256 * 1024


def checked(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked_location(root, config, relative, *, tree=False):
    """Check lexical ownership before inspecting a named file or walking a tree."""
    checked(isinstance(relative, str) and relative and not Path(relative).is_absolute()
            and ".." not in Path(relative).parts, "Expected a workspace-relative location")
    path = root / relative
    for entry in config.get("excluded_paths", []):
        excluded = root / entry
        checked(not path.is_relative_to(excluded) and not (tree and excluded.is_relative_to(path)),
                "Excluded runtime location")
    for parent in reversed([path, *path.parents]):
        if parent.is_relative_to(root):
            checked(not parent.is_symlink(), "Indirect paths are not accepted for runtime control")
    return path


def read_regular(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        checked(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
                "Invalid or oversized runtime file")
        raw = stream.read(limit + 1)
    checked(len(raw) <= limit, "Runtime file exceeds its limit")
    return raw


def read_object(path):
    data = json.loads(read_regular(path, MAX_BYTES))
    checked(isinstance(data, dict), "Expected a runtime record object")
    return data


def location(root, config, profile):
    checked(NAME.fullmatch(profile or ""), "Invalid Profile name")
    base = Path(config["profiles_root"]) / profile
    relation = read_object(checked_location(root, config, str(base / "relation.json")))
    work = checked_location(root, config, str(base / "work"), tree=True)
    checked(relation.get("kind") == "branch" and relation.get("child") == profile
            and relation.get("work_root") == str(base / "work")
            and work.is_dir(), "A Branch with its own local work folder is required")
    state = read_object(checked_location(root, config, str(base / "disposition.json")))
    checked(state.get("status") == "ACTIVE", "Branch does not accept research writes")
    return work


def runtime_mounts(root, config):
    mounts = {p: p for p in RO_SYSTEM if Path(p).is_dir()}
    for item in config.get("branch_runtime_dependencies", []):
        checked(isinstance(item, dict) and set(item) == {"source", "target"},
                "Invalid operator-defined runtime dependency")
        source, target = Path(item["source"]), Path(item["target"])
        # The operator stages a reviewed runtime distribution under /opt.
        # Inspect ordinary members before projecting it into the worker.
        checked(all(p.is_relative_to("/opt") and p != Path("/opt") and ".." not in p.parts
                    for p in (source, target)) and not source.is_relative_to(root)
                and not root.is_relative_to(source) and not source.is_relative_to(Path.home()),
                "Use a dedicated runtime distribution under /opt")
        checked(source.resolve() == source, "Indirect runtime binary")
        checked(not any(Path(path).is_relative_to(source) for path, _, _ in mount_rows("self")),
                "Runtime distributions may not contain nested mounts")
        for ancestor in source.parents:
            info = ancestor.stat()
            checked(info.st_uid == 0 and not info.st_mode & 0o022, "Runtime directory ownership is required")
        def verify(path):
            info = path.lstat()
            checked(info.st_uid == 0 and not info.st_mode & 0o022
                    and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                    "Runtime members require protected ownership and regular independent files")
            if stat.S_ISDIR(info.st_mode):
                for member in path.iterdir():
                    verify(member)
        verify(source)
        checked(not any(target.is_relative_to(old) or Path(old).is_relative_to(target)
                        for old in mounts), "Overlapping read-only mounts")
        mounts[str(target)] = str(source)
    return mounts


def mount_rows(pid):
    # Linux mountinfo encodes whitespace and backslash as octal sequences.
    rows = []
    for line in Path(f"/proc/{pid}/mountinfo").read_text().splitlines():
        details, rest = line.split(" - ", 1)
        fields = details.split()
        name = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
        rows.append((name, fields[5].split(","), rest.split()[0]))
    return rows


def sandbox_argv(root, config, profile, argv):
    """Build the operator's offline worker command with exactly one persistent writer."""
    root = Path(root).resolve()
    work = location(root, config, profile)
    checked(sys.platform.startswith("linux") and os.access(BWRAP, os.X_OK), "Linux bubblewrap is unavailable")
    checked(argv and all(isinstance(s, str) and "\x00" not in s for s in argv),
            "An explicit worker command is required")
    checked(not any(Path(path).is_relative_to(work) for path, _, _ in mount_rows("self")),
            "A branch work tree may not contain nested mounts")
    # Reject pre-existing aliases (including hard links to parent-owned files)
    # and special files before projecting an existing work tree.
    def walk_error(error):
        raise error
    for folder, dirs, files in os.walk(work, followlinks=False, onerror=walk_error):
        for name in dirs + files:
            info = (Path(folder) / name).lstat()
            checked(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                    "Branch work contains an indirect or special object")
    args = [BWRAP, "--unshare-all", "--unshare-user", "--disable-userns", "--cap-drop", "ALL",
            "--die-with-parent", "--new-session", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "HOME", "/tmp", "--setenv", "LC_ALL", "C.UTF-8",
            "--setenv", "PYTHONNOUSERSITE", "1", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for target, source in runtime_mounts(root, config).items():
        args.extend(("--ro-bind", source, target))
    for alias in ("bin", "lib", "lib64"):
        if Path("/usr", alias).is_dir():
            args.extend(("--symlink", "usr/" + alias, "/" + alias))
    return args + ["--dir", str(root), "--bind", str(work), str(work), "--chdir", str(root),
                   "--remount-ro", "/", "--", *argv]


def worker_identity(root, config, work, pid):
    checked(type(pid) is int and pid > 1, "Invalid writer PID")
    proc = Path("/proc") / str(pid)
    namespaces = {}
    for kind in ("mnt", "pid", "net", "user"):
        value = os.readlink(proc / "ns" / kind)
        checked(value != os.readlink(Path("/proc/self/ns") / kind), "Writer shares an operator namespace")
        namespaces[kind] = value
    expected = runtime_mounts(root, config)
    seen = set()
    for path, flags, filesystem in mount_rows(pid):
        seen.add(path)
        view = proc / "root" / path.lstrip("/")
        if path == "/":
            ok = filesystem == "tmpfs" and "ro" in flags
        elif path == str(work):
            ok = "rw" in flags and view.samefile(work)
        elif path in expected:
            ok = "ro" in flags and view.samefile(expected[path])
        else:
            ok = ((path == "/proc" and filesystem == "proc") or
                  (path == "/dev/pts" and filesystem == "devpts") or
                  (path in {"/tmp", "/dev"} and filesystem == "tmpfs") or
                  (path in DEVICE_FILES and stat.S_ISCHR(view.stat().st_mode)
                   and view.stat().st_rdev == Path(path).stat().st_rdev))
        checked(ok, "Writer mount scope does not match the restricted research route")
    checked({"/", "/proc", "/dev", "/tmp", str(work)} <= seen and expected.keys() <= seen,
            "Incomplete writer mount scope")
    # Keep PID recycling, process replacement and restarts visible on every use.
    stamp = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
    exe = (proc / "exe").stat()
    return {"pid": pid, "start_time": stamp, "namespaces": namespaces,
            "executable": [exe.st_dev, exe.st_ino]}


def socket_owner(path):
    path = Path(path)
    checked(path.is_absolute() and path.resolve() == path and stat.S_ISSOCK(path.stat().st_mode),
            "A canonical local native socket is required")
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(1)
        peer.connect(str(path))
        return struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]


def receipt_path(root, config, thread):
    checked(THREAD.fullmatch(thread or ""), "Invalid Thread")
    return checked_location(root, config, str(Path(config["state_root"]) / "branch-admissions" / (thread + ".json")))


def evidence_files(root, config, files):
    checked(isinstance(files, list) and 0 < len(files) <= 16, "Supply the qualification evidence file(s)")
    for item in files:
        relative = item["path"]
        path = checked_location(root, config, relative)
        checked(not path.is_relative_to(root / config["profiles_root"]), "Store operator evidence outside Profile work areas")
        checked(hashlib.sha256(read_regular(path, 4 * 1024 * 1024)).hexdigest() == item["sha256"],
                "Qualification evidence has changed")



def admit(root, config, profile, thread, session_id, processes, evidence):
    """Record an operator's completed qualification, checking the actual live writers."""
    root = Path(root).resolve()
    work = location(root, config, profile)
    path = receipt_path(root, config, thread)
    checked(set(processes) in ({"native", "contents"}, {"native", "contents", "kernel"}),
            "Account for native tools, contents and any enabled kernel")
    checked(evidence.get("kernel_enabled") is ("kernel" in processes),
            "Kernel availability differs from the writer inventory")
    for role in processes:
        checks = evidence.get("writers", {}).get(role, {})
        checked(all(checks.get(k) is True for k in ("local_write", "parent_refused", "sibling_refused", "protected_unchanged")),
                "Positive and negative writer evidence is required")
    evidence_files(root, config, evidence["files"])
    native_socket = evidence["native_socket"]
    checked(Path(native_socket).is_absolute() and ".." not in Path(native_socket).parts
            and not Path(native_socket).is_relative_to(root / config["profiles_root"]),
            "Native control socket must be outside research records")
    if Path(native_socket).is_relative_to(root):
        checked_location(root, config, str(Path(native_socket).relative_to(root)))
    checked(socket_owner(native_socket) == processes["native"], "Native listener differs from qualified process")
    writers = {role: worker_identity(root, config, work, pid) for role, pid in processes.items()}
    # This optional dependency is used only by the operator's qualification
    # command. It pins the native protocol and fetches metadata without turns.
    from wb_python._native import NativeClient
    client = NativeClient(native_socket, timeout=4)
    try:
        actual = client.read_thread(thread)
        checked(isinstance(session_id, str) and actual.get("id") == thread
                and actual.get("sessionId") == session_id and actual.get("cwd") == str(root),
                "Native Profile destination does not match the inspected Thread")
        checked(all(env.get("id", env.get("environmentId")) == "local"
                    for env in (actual.get("environments") or [])),
                "Remote execution environments require separate qualification")
    finally:
        client.close()
    record = {"schema": "wb.branch-admission.v1", "profile": profile, "thread": thread,
              "session_id": session_id, "native_socket": native_socket, "writers": writers,
              "evidence": evidence["files"]}
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(record, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {"state": "ADMITTED", "profile": profile, "thread": thread}


def verify_admission(root, config, profile, thread, *, contents_pid=None, native_socket=None, session_id=None):
    """Fail closed on stale evidence, a replaced socket, any changed mount or dead writer."""
    try:
        root = Path(root).resolve()
        work = location(root, config, profile)
        record = read_object(receipt_path(root, config, thread))
        writers = record["writers"]
        if (record["schema"] != "wb.branch-admission.v1" or record["profile"] != profile
                or record["thread"] != thread or set(writers) not in ({"native", "contents"}, {"native", "contents", "kernel"})
                or (contents_pid is not None and writers["contents"]["pid"] != contents_pid)
                or (native_socket is not None and record["native_socket"] != str(native_socket))
                or (session_id is not None and record["session_id"] != session_id)):
            return False
        evidence_files(root, config, record["evidence"])
        return (all(worker_identity(root, config, work, item["pid"]) == item for item in writers.values())
                and socket_owner(record["native_socket"]) == writers["native"]["pid"])
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return False


def main():
    from session_protocols import configuration
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="Run an offline worker with only branch-local persistent writes")
    run.add_argument("--profile", required=True)
    run.add_argument("command", nargs=argparse.REMAINDER)
    qualify = sub.add_parser("admit", help="Register independently checked, live operator qualification evidence")
    qualify.add_argument("--profile", required=True)
    qualify.add_argument("--thread", required=True)
    qualify.add_argument("--session-id", required=True)
    qualify.add_argument("--evidence-file", type=Path, required=True)
    args = parser.parse_args()
    root, config = configuration(args.workspace)
    if args.action == "run":
        command = args.command
        if command[:1] == ["--"]:
            command = command[1:]
        argv = sandbox_argv(root, config, args.profile, command)
        os.execv(argv[0], argv)
    evidence_path = checked_location(root, config, str(args.evidence_file))
    data = read_object(evidence_path)
    print(json.dumps(admit(root, config, args.profile, args.thread, args.session_id, data["processes"], data)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, ImportError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
