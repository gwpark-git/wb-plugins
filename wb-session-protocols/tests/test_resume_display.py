"""Presentation of the native inline history on an ordinary Main attachment."""
import json
from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from resume_display import BEGIN_UPDATE, END_UPDATE, RESET, ResumeDisplay, saved_notice


def paint(*rows):
    painted = b"\r\n".join(b"\x1b[39;49m\x1b[K" + row + b"\x1b[0m" for row in rows)
    return BEGIN_UPDATE + b"\x1b[1;19r\x1b[16;1H\r\n" + painted + b"\x1b[r" + END_UPDATE


class ResumeDisplayTests(unittest.TestCase):
    def setUp(self):
        self.guide = b"All Profiles\nRecently used Profiles\nSelect a Profile\n"
        self.header = b"  >_ OpenAI Codex (v0.167.0)"
        self.archive = paint(self.header, b"     workspace", b"", b"Prior science", b"Closing notice")
        self.display = ResumeDisplay(self.guide)

    def test_fragmented_resume_leaves_guide_and_native_header_above_composer(self):
        output = self.guide + b"".join(self.display.feed(bytes([byte])) for byte in self.archive)
        self.assertIn(self.header, output)
        self.assertEqual(output.count(b"All Profiles"), 1)
        self.assertNotIn(b"Prior science", output)
        self.assertNotIn(b"Closing notice", output)
        self.assertNotIn(b"\r\n" * 10, output)
        self.assertEqual(self.display.feed(paint(b"Live science", b"New closing notice")),
                         paint(b"Live science", b"New closing notice"))

    def test_only_a_native_history_reset_rebuilds_the_guide(self):
        self.display.feed(self.archive)
        self.assertEqual(self.display.feed(self.archive), self.archive)
        repaint = RESET + paint(b"Prior science", b"Closing", b"notice", b"New question", b"Live reply")
        out = b"".join(self.display.feed(bytes([byte])) for byte in repaint)
        self.assertIn(b"All Profiles\r\nRecently used Profiles", out)
        self.assertIn(self.header, out)
        self.assertNotIn(b"Closing", out)
        self.assertIn(b"New question", out)
        self.assertIn(b"Live reply", out)

    def test_unknown_output_queries_and_unmatched_repaints_pass_through(self):
        for chunk in (b"\x1b[6n", paint(b"Warning before attaching"), b"\x1b[?1049h"):
            self.assertEqual(self.display.feed(chunk), chunk)
        self.display.feed(self.archive)
        new_history = RESET + paint(b"Another Thread", b"Unrelated work")
        self.assertEqual(self.display.feed(new_history), new_history)

    def test_ambiguous_endpoint_preserves_native_rows_on_resize(self):
        self.display.feed(self.archive)
        duplicate = RESET + paint(b"Prior science", b"Closing notice", b"New evidence",
                                  b"Prior science", b"Closing notice")
        self.assertEqual(self.display.feed(duplicate), duplicate)

    def test_native_update_banner_precedes_identity_header(self):
        banner = [b"", b"top border", b"Update available!", b"release link", b"", b"bottom border", b""]
        data = paint(*banner, self.header, b"  workspace", b"", b"Archived closing turn")
        out = self.display.feed(data)
        self.assertIn(b"Update available!", out)
        self.assertIn(self.header, out)
        self.assertNotIn(b"Archived closing turn", out)

    def test_exact_parking_block_in_a_separate_headerless_history_insertion(self):
        notice = ".-------.\n| P |\nPARKED — sample\nRead:\nprofiles/s/packet/HANDOFF.org\n한국어\n이제 종료하셔도 안전합니다.".encode()
        display = ResumeDisplay(self.guide, notice)
        display.feed(paint(self.header, b"  workspace", b""))
        wrapped = [b"    .-------.", b"    | P |", "  PARKED — sample".encode(), b"", b"Read:",
                   b"\x1b]8;;file:///example\x07profiles/s/packet/HANDOFF.o\x1b]8;;\x07", b"rg",
                   "한국어".encode(), "이제 종료하셔도".encode(), "  안전합니다.".encode()]
        replay = paint(b"Adjacent work", *wrapped, b"Next result")
        out = b"".join(display.feed(replay[i:i+7]) for i in range(0, len(replay), 7))
        self.assertEqual(out, paint(b"Adjacent work", b"Next result"))
        different = paint(*[r.replace(b"packet", b"new-packet") for r in wrapped])
        self.assertEqual(display.feed(different), different)
        truncated = paint(*wrapped[:-1], b"Unrelated work")
        self.assertEqual(display.feed(truncated), truncated)
        display.feed(paint("› New request".encode()))
        self.assertEqual(display.feed(replay), replay)

    def test_notice_belongs_to_previous_close_of_the_attaching_main(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            owner = root / "profiles" / "sample" / "INDEX.org"
            packet = owner.parent / "parking" / "previous"
            packet.mkdir(parents=True)
            owner.touch()
            main = dict(profile="sample", thread_id="one", owner_path=str(owner.relative_to(root)))
            path = str((packet / "HANDOFF.org").relative_to(root))
            parked = dict(state="PARKED", thread_id="one", handoff_path=path)
            rows = [parked, dict(parked, thread_id="two", handoff_path="unused"), dict(parked, state="SAVED")]
            owner.with_name("SESSION_RECORDS.json").write_text(json.dumps({"records": rows}))
            receipt = dict(parked, profile="sample", ui_closure={"requested": True})
            (packet / "PARKING.json").write_text(json.dumps(receipt))
            notice = (".-------.\nPARKED —\nsample\n" + path + "\nSafe.").encode()
            (packet / "PARKING_NOTICE.txt").write_bytes(notice)
            self.assertEqual(saved_notice(root, {}, main), notice)
            (packet / "PARKING_NOTICE.txt").unlink()
            self.assertEqual(saved_notice(root, {}, main), b"")
