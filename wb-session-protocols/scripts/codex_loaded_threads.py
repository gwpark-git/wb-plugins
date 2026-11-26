"""Read thread IDs from the already-running local Codex app server."""

import base64
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import struct
import time


MAX_FRAME = 65536
WS_ACCEPT_SUFFIX = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class LocalWebSocket:
    """Bounded WebSocket exchange with a same-user Unix socket."""

    def __init__(self, connection):
        self.connection = connection
        self.buffer = bytearray()
        self.deadline = time.monotonic() + 0.6

    def remaining(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("Local Codex activity check timed out")
        return left

    def receive(self, size):
        self.connection.settimeout(self.remaining())
        chunk = self.connection.recv(size)
        if not chunk:
            raise EOFError("Local Codex socket closed")
        self.buffer.extend(chunk)

    def read(self, size):
        while len(self.buffer) < size:
            self.receive(min(4096, size - len(self.buffer)))
        value = bytes(self.buffer[:size])
        del self.buffer[:size]
        return value

    def send(self, data):
        self.connection.settimeout(self.remaining())
        self.connection.sendall(data)

    def handshake(self):
        key = base64.b64encode(os.urandom(16))
        self.send(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\n"
                  b"Upgrade: websocket\r\nSec-WebSocket-Version: 13\r\n"
                  b"Sec-WebSocket-Key: " + key + b"\r\n\r\n")
        while b"\r\n\r\n" not in self.buffer:
            if len(self.buffer) >= 8192:
                raise ValueError("Oversized Codex socket handshake")
            self.receive(1024)
        end = self.buffer.index(b"\r\n\r\n") + 4
        status, *headers = self.read(end).splitlines()
        accept = base64.b64encode(hashlib.sha1(key + WS_ACCEPT_SUFFIX).digest())
        fields = dict((name.lower(), value.strip()) for name, _, value in (line.partition(b":") for line in headers))
        if status.split()[1:2] != [b"101"] or fields.get(b"sec-websocket-accept") != accept:
            raise ValueError("Invalid Codex socket handshake")

    def frame(self, opcode, payload):
        mask = os.urandom(4)
        length = len(payload)
        header = bytes((0x80 | opcode, 0x80 | (length if length < 126 else 126)))
        if length >= 126:
            header += struct.pack("!H", length)
        self.send(header + mask + bytes(value ^ mask[i % 4] for i, value in enumerate(payload)))

    def rpc(self, message):
        self.frame(1, json.dumps(message, separators=(",", ":")).encode())
        if "id" not in message:
            return None
        for _ in range(32):
            opcode, length = self.read(2)
            if opcode not in (0x81, 0x89, 0x8a) or length & 0x80:
                raise ValueError("Unsupported frame from local Codex")
            if length == 126:
                length = int.from_bytes(self.read(2), "big")
            elif length == 127:
                length = int.from_bytes(self.read(8), "big")
            if length > MAX_FRAME:
                raise ValueError("Oversized frame from local Codex")
            payload = self.read(length)
            if opcode == 0x89:
                if length > 125:
                    raise ValueError("Invalid ping from local Codex")
                self.frame(10, payload)
            if opcode != 0x81:
                continue
            response = json.loads(payload)
            if isinstance(response, dict) and response.get("id") == message["id"]:
                return response["result"]
        raise ValueError("Missing response from local Codex")


def loaded_threads():
    """Snapshot live loaded IDs. No daemon start, history reads or model turns."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    path = home / "app-server-control" / "app-server-control.sock"
    try:
        info = path.stat()
    except FileNotFoundError:
        return set()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("Expected a same-user local Codex socket")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(0.25)
        connection.connect(str(path))
        if hasattr(socket, "SO_PEERCRED"):
            credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            if struct.unpack("3i", credentials)[1] != os.getuid():
                raise ValueError("Unexpected local Codex socket peer")
        client = LocalWebSocket(connection)
        client.handshake()
        client.rpc({"id": 0, "method": "initialize", "params": {
            "clientInfo": {"name": "wb-session-protocols", "version": "1"}}})
        client.rpc({"method": "initialized"})
        ids = set()
        params = {"limit": 256}
        for request_id in range(1, 5):
            result = client.rpc({"id": request_id, "method": "thread/loaded/list", "params": params})
            rows = result["data"]
            if not isinstance(rows, list) or len(rows) > 256 or any(not isinstance(row, str) for row in rows):
                raise ValueError("Invalid local Codex thread list")
            ids.update(rows)
            cursor = result.get("nextCursor")
            if cursor is None:
                return ids
            if not isinstance(cursor, str) or len(cursor) > 256:
                raise ValueError("Invalid local Codex thread cursor")
            params["cursor"] = cursor
        raise ValueError("Local Codex thread list exceeds the page limit")
