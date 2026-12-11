"""Preserve the Connection guide above the inline composer's first native resume."""
import errno
import json
import os
import pty
import re
import signal
import subprocess
import sys
import termios
import tty

from session_protocols import local, owned_path, owner_record_index

BEGIN_UPDATE = b"\x1b[?2026h"
END_UPDATE = b"\x1b[?2026l"
# Codex 0.167 inserts complete history rows in a top-aligned scrolling region.
HISTORY = re.compile(rb"(\x1b\[1;\d+r\x1b\[\d+;1H\r\n)(.*?)\x1b\[r", re.DOTALL)
STYLE = re.compile(rb"\x1b\[[0-9;:]*[mK]|\x1b\]8;[^\x07\x1b]*?(?:\x07|\x1b\\)")
# Native inline reflow starts by clearing the display and saved lines.
RESET = b"\x1b[r\x1b[0m\x1b[H\x1b[2J\x1b[3J\x1b[H"
FRAME_OR_RESET = re.compile(re.escape(BEGIN_UPDATE) + b"|" + re.escape(RESET))
MAX_NOTICE = 32 * 1024
MAX_UPDATE = 4 * 1024 * 1024


def plain(row):
    return STYLE.sub(b"", row).strip()


def saved_notice(root, config, record):
    """Snapshot the last closing notice for this ordinary Main before native exec."""
    owner = local(root, record["owner_path"], config, exists=True)
    records = json.loads(owner_record_index(root, config, owner).read_bytes())["records"]
    for row in reversed(records):
        if row.get("state") != "PARKED" or row.get("thread_id") != record["thread_id"]:
            continue
        handoff = root / row["handoff_path"]
        if handoff.name != "HANDOFF.org" or handoff.parent.parent != owner.parent / "parking":
            continue
        receipt = json.loads(owned_path(root, config, handoff, "PARKING.json", exists=True).read_bytes())
        if (receipt.get("state") != "PARKED" or receipt.get("handoff_path") != row["handoff_path"]
                or receipt.get("profile") != record["profile"] or receipt.get("thread_id") != record["thread_id"]
                or receipt.get("ui_closure", {}).get("requested") is not True):
            continue
        path = owned_path(root, config, handoff, "PARKING_NOTICE.txt")
        if path.is_file():
            with path.open("rb") as stream:
                notice = stream.read(MAX_NOTICE + 1)
            compact = b"".join(notice.split())
            status = b"".join(("PARKED — " + record["profile"]).encode().split())
            if len(notice) <= MAX_NOTICE and row["handoff_path"].encode() in compact and status in compact:
                return notice
        break
    return b""


class ResumeDisplay:
    def __init__(self, guide, notice=b""):
        self.notice = b"".join(notice.split())
        self.art = notice.lstrip().splitlines()[0].strip() if self.notice else b""
        self.awaiting_history = bool(self.notice)
        self.guide = guide.rstrip(b"\n").replace(b"\n", b"\r\n")
        self.tail = b""
        self.initial = True
        self.reflow = False
        self.boundary = b""
        self.header = b""

    def omit_notice(self, rows):
        # Compare whole painted rows with the saved artwork, packet path and
        # translations. Native wrapping may divide a word or the handoff path.
        if not self.art or not any(self.art in row for row in rows):
            return rows
        kept = []
        start = 0
        while start < len(rows):
            if plain(rows[start]) == self.art:
                offset = 0
                end = start
                while end < len(rows):
                    part = b"".join(plain(rows[end]).split())
                    if not self.notice.startswith(part, offset):
                        break
                    offset += len(part)
                    end += 1
                    if offset == len(self.notice):
                        break
                if offset == len(self.notice):
                    start = end
                    continue
            kept.append(rows[start])
            start += 1
        return kept

    def history(self, match):
        if b"\x1b[K" not in match[2]:
            return match[0]  # The layout can also reserve a region with blank lines.
        rows = match[2].split(b"\r\n")
        replay = self.initial or self.reflow
        shown = self.project(rows)
        if replay or self.awaiting_history:
            shown = self.omit_notice(shown)
        if not replay and any(plain(r).startswith("› ".encode()) for r in rows):
            self.awaiting_history = False
        return match[1] + b"\r\n".join(shown) + b"\x1b[r"

    def project(self, rows):
        if self.initial:
            header = next((i for i, row in enumerate(rows)
                           if plain(row).startswith(b">_ OpenAI Codex (")), None)
            if header is None:
                return rows
            end = header + 1
            while end < min(len(rows), header + 16) and plain(rows[end]):
                end += 1
            # Keep the native identity/permissions header. The guide already
            # occupies the terminal above this insertion, as on a fresh entry.
            shown = rows[:end]
            self.header = b"\r\n".join(rows[header:end])
            # Reflow can discard the native header and wrap every row anew.
            # Locate the old endpoint by printable content, regardless of wrap.
            history = rows[end:] if any(plain(r) for r in rows[end:]) else rows[header:end]
            self.boundary = b"".join(b"".join(plain(r).split()) for r in history)[-192:]
            self.initial = False
        elif self.reflow and self.boundary:
            running = b""
            boundary_row = None
            for index, row in enumerate(rows):
                content = b"".join(plain(row).split())
                if content:
                    running = (running + content)[-len(self.boundary):]
                    if running == self.boundary:
                        if boundary_row is not None:
                            self.reflow = False
                            return rows  # An ambiguous endpoint cannot divide old and live rows.
                        boundary_row = index
            if boundary_row is None:
                self.reflow = False
                return rows  # Unknown repaint: preserve all native output.
            # Native reflow erased the screen and scrollback. Restore the guide
            # and every row added during this connection, including live replies.
            shown = [self.guide, self.header, *rows[boundary_row + 1:]]
        else:
            return rows
        self.reflow = False
        return shown

    def feed(self, chunk):
        if not (self.initial or self.reflow or self.tail) and b"\x1b" not in chunk:
            return chunk
        data = self.tail + chunk
        self.tail = b""
        output = bytearray()
        while data:
            markers = (RESET, BEGIN_UPDATE) if self.initial or self.reflow or self.awaiting_history else (RESET,)
            if len(markers) == 1:
                marker = RESET
                start = data.find(marker)
            else:
                found = FRAME_OR_RESET.search(data)
                start, marker = (found.start(), found[0]) if found else (-1, b"")
            if start < 0:
                for size in range(min(max(map(len, markers)) - 1, len(data)), 0, -1):
                    if any(data.endswith(marker[:size]) for marker in markers if size < len(marker)):
                        self.tail = data[-size:]
                        data = data[:-size]
                        break
                output.extend(data)
                break
            output.extend(data[:start])
            data = data[start:]
            if marker == RESET:
                output.extend(marker)
                data = data[len(marker):]
                self.reflow = True
                continue
            stop = data.find(END_UPDATE)
            if stop > MAX_UPDATE:
                self.initial = self.reflow = self.awaiting_history = False
                output.extend(data)
                break
            if stop < 0:
                if len(data) <= MAX_UPDATE:
                    self.tail = data
                else:
                    output.extend(data)
                    self.initial = self.reflow = self.awaiting_history = False
                break
            stop += len(END_UPDATE)
            output.extend(HISTORY.sub(self.history, data[:stop]))
            data = data[stop:]
        return output


def relay(master, guide, notice):
    display = ResumeDisplay(guide, notice)
    target = sys.stdout.buffer

    def resize(*_):
        try:
            size = termios.tcgetwinsize(target.fileno())
            if size != termios.tcgetwinsize(master):
                termios.tcsetwinsize(master, size)
                parent = os.getppid()
                if parent > 1:
                    os.kill(parent, signal.SIGWINCH)
        except OSError:
            pass

    signal.signal(signal.SIGWINCH, resize)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    resize()
    while True:
        try:
            chunk = os.read(master, 65536)
        except OSError as exc:
            if exc.errno != errno.EIO:
                raise
            break
        if not chunk:
            break
        target.write(display.feed(chunk))
        target.flush()
    target.write(display.tail)
    target.flush()


def attach(guide, notice):
    """Keep the original foreground process, controlling TTY, stdin and stderr."""
    master, slave = pty.openpty()
    try:
        tty.setraw(slave)
        termios.tcsetwinsize(slave, termios.tcgetwinsize(1))
        child = subprocess.Popen([sys.executable, "-B", __file__, str(master)],
                                 stdin=subprocess.PIPE, pass_fds=(master,))
        with child.stdin:
            child.stdin.write(guide.encode() + b"\0" + notice)
        os.dup2(slave, 1)
    finally:
        os.close(slave)
        os.close(master)


if __name__ == "__main__":
    guide, notice = sys.stdin.buffer.read().split(b"\0", 1)
    relay(int(sys.argv[1]), guide, notice)
