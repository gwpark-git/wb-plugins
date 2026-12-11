"""Requalify the selected direct Codex executable in an isolated terminal."""

import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import tempfile
import termios
import time

from session_protocols import atomic, local


VERSION = re.compile(rb"codex-cli (\S+)")


def identity(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def inline_composer(binary, env, work, version):
    pid, terminal = pty.fork()
    if pid == 0:
        try:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            os.chdir(work)
            os.execve(binary, [binary, "--no-daemon", "--no-alt-screen"], env)
        finally:
            os._exit(127)
    query = b"\x1b[6n"
    output = bytearray()
    answered = 0
    deadline = time.monotonic() + 6
    try:
        while time.monotonic() < deadline and len(output) < 256 * 1024:
            if not select.select([terminal], [], [], 0.1)[0]:
                continue
            try:
                block = os.read(terminal, 8192)
            except OSError as error:
                if error.errno == errno.EIO:
                    return False
                raise
            if not block:
                return False
            output.extend(block)
            count = output.count(query)
            if count > answered:
                os.write(terminal, b"\x1b[1;1R" * (count - answered))
                answered = count
            if b"OpenAI Codex" in output and b"v" + version in output and "›".encode() in output:
                return b"\x1b[?1047h" not in output and b"\x1b[?1049h" not in output
        return False
    finally:
        os.close(terminal)
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)


def probe(binary):
    with tempfile.TemporaryDirectory(prefix="wb-cli-check-") as work:
        Path(work, "config.toml").write_text(
            'check_for_update_on_startup = false\nmodel = "fixture"\nmodel_provider = "fixture"\n'
            '[model_providers.fixture]\nname = "Fixture"\nbase_url = "http://127.0.0.1:1/v1"\n'
            'wire_api = "responses"\nrequires_openai_auth = false\n[features]\nhooks = false\n',
            encoding="utf-8",
        )
        env = {"HOME": work, "CODEX_HOME": work, "PATH": os.defpath,
               "TERM": "xterm-256color", "LANG": "C.UTF-8", "NO_COLOR": "1"}
        try:
            opts = {"env": env, "cwd": work, "timeout": 4, "stderr": subprocess.PIPE}
            version = VERSION.fullmatch(subprocess.check_output([binary, "--version"], **opts).strip())
            help_text = subprocess.check_output([binary, "--help"], **opts)
            return bool(version and b"--no-alt-screen" in help_text and b"--no-daemon" in help_text
                        and inline_composer(binary, env, work, version[1]))
        except (OSError, subprocess.SubprocessError):
            return False


def qualified(root, config, binary):
    cache = local(root, config["state_root"] + "/native-startup.json", config)
    lock = local(root, config["state_root"] + "/native-startup.lock", config)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        path = Path(binary)
        key = {"binary": binary, "identity": identity(path), "checker": identity(Path(__file__))}
        try:
            result = json.loads(cache.read_bytes())
        except (OSError, ValueError):
            result = {}
        if result.get("key") != key or type(result.get("inline")) is not bool:
            result = {"key": key, "inline": probe(binary)}
            if key["identity"] != identity(path):
                raise ValueError("Selected Codex changed during startup qualification")
            atomic(cache, json.dumps(result) + "\n")
        if key["identity"] != identity(path):
            raise ValueError("Selected Codex changed after startup qualification")
        return result["inline"]
