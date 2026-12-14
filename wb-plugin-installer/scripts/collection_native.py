"""Opt-in observation through the operator's reviewed local Codex executable.

No model turn, project command, hook approval or marketplace mutation.
Codex itself may maintain logs or refresh local metadata in its own home.
"""
import json
import os
from pathlib import Path
import selectors
import subprocess
import time

from plugin_installer import parsed, regular, require
from collection_scan import CATALOG, LIMIT, checked


def observe(executable, workspace, home, requests, omit):
    """Use one short-lived local app-server. Do not copy native errors into a report."""
    binary = checked(executable, omit)
    regular(binary)
    require(os.access(binary, os.X_OK), "Select the reviewed local runtime executable.")
    env = dict(os.environ, CODEX_HOME=str(home))
    deadline = time.monotonic() + 40
    process = subprocess.Popen([str(binary), "app-server", "--listen", "stdio://"],
                               cwd=workspace, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, bufsize=0)
    buffer = bytearray()

    def send(method, params, index=None):
        data = {"method": method, "params": params}
        if index is not None:
            data["id"] = index
        process.stdin.write(json.dumps(data).encode() + b"\n")
        if index is None:
            return
        while time.monotonic() < deadline:
            while b"\n" not in buffer:
                if not selector.select(max(0, deadline - time.monotonic())):
                    raise TimeoutError
                block = os.read(process.stdout.fileno(), 65536)
                require(block and len(buffer) + len(block) <= LIMIT, "Incomplete native reply.")
                buffer.extend(block)
            line, _, extra = buffer.partition(b"\n")
            buffer[:] = extra
            reply = parsed(line)
            if reply.get("id") == index and "method" not in reply:
                return reply.get("result")
        raise TimeoutError

    answer = {}
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            result = send("initialize", {"clientInfo": {"name": "wb_doctor", "version": "1"},
                                         "capabilities": {"experimentalApi": True}}, 1)
            require(isinstance(result, dict), "Initialization unavailable.")
            send("initialized", {})
            for i, (name, root) in enumerate(requests.items(), 2):
                result = send("plugin/read", {"pluginName": name,
                                               "marketplacePath": str(root / CATALOG)}, i)
                if not result:
                    continue
                plugin = result["plugin"]
                summary = plugin["summary"]
                answer[name] = {"version": summary.get("localVersion"),
                                "installed": summary.get("installed") is True,
                                "enabled": summary.get("enabled") is True,
                                "skills": sorted(s["name"] for s in plugin["skills"]),
                                "hook_entries": len(plugin.get("hooks", []))}
            # A package may describe Skills which the effective Workspace omits.
            result = send("skills/list", {"cwds": [str(workspace)]}, len(requests) + 2)
            if result:
                for group in result["data"]:
                    if Path(group["cwd"]) != workspace:
                        continue
                    for name, row in answer.items():
                        row["visible_skills"] = sorted(s["name"] for s in group["skills"]
                                                       if s.get("enabled") is True and
                                                       s["name"].startswith(name + ":"))
                    break
    finally:
        process.stdin.close()
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stdout.close()
    return answer
