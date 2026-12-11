"""Terminal notice behavior, including isolated receipts and no-Pillow startup."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
import parking_text
import session_protocols as core


class TextNoticeTests(unittest.TestCase):
    def setUp(self):
        self.entries = json.loads((PACKAGE / "assets/notice-text.json").read_text())
        self.temp = tempfile.TemporaryDirectory(prefix="parking-text-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = {"schema": "agent-plugins.session-protocols.config.v1",
            "registry": "records/profiles.json", "bindings": "records/bindings.json",
            "profiles_root": "records", "state_root": "records/state",
            "enabled_features": ["parking", "profile_gate"], "excluded_paths": ["excluded"]}
        core.write_json(self.root / core.CONFIG, self.config)
        (self.root / "README.org").write_text("#+title: Synthetic workspace\n")

    def run_cli(self, *args):
        # -S removes site packages; importing Pillow would fail in this process.
        return subprocess.run([sys.executable, "-S", str(PACKAGE / "scripts/render_parking_notice.py"),
             "--workspace", str(self.root), *args], capture_output=True, text=True, timeout=10)

    def test_ordinary_latin_cjk_and_combining_widths_match_fixed_cell_counts(self):
        # Independent expected values anchor the width helper used by the sweep
        # below; this does not define arbitrary emoji/grapheme terminal behavior.
        for text, expected in (("", 0), ("ASCII", 5), ("가", 2), ("Ａ", 2),
                               ("e\u0301", 1), ("A가e\u0301", 4)):
            with self.subTest(text=text):
                self.assertEqual(expected, parking_text.columns(text))

    def test_all_supported_widths_fit_latin_cjk_and_long_paths(self):
        path = "records/" + "아주긴경로/" * 24 + "HANDOFF.org"
        for width in range(16, 241):
            with self.subTest(width=width):
                text = parking_text.render(self.entries, path, "alpha", False, width, language="ko")
                self.assertLessEqual(max(map(parking_text.columns, text.splitlines())), min(width, 96))
                self.assertTrue(text.rstrip().endswith(self.entries["ko"]["safe"])
                                or width < parking_text.columns(self.entries["ko"]["safe"]))
                self.assertIn("P", text)
                self.assertIn("(o)" if width < 54 and width >= 20 else "(O)" if width >= 54 else "_o_", text)

    def test_default_preview_works_without_pillow_or_saved_output(self):
        result = self.run_cli("--preview", "--columns", "24")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("PREVIEW", result.stdout)
        self.assertNotIn("PARKED", result.stdout)
        for entry in self.entries.values():
            self.assertNotIn(entry["safe"], result.stdout)
        self.assertFalse((self.root / "records").exists())

    def test_signpost_stays_aligned_when_stacked(self):
        for width in (16, 20, 24, 32, 53):
            art = parking_text.artwork(width)
            junction = next(line.index("+") for line in art if "+" in line)
            for line in art:
                if line.strip() == "|":
                    self.assertEqual(junction, line.index("|"))

    def test_control_characters_cannot_reach_terminal(self):
        result = parking_text.render(self.entries, "record\x1b[2J.org", "alpha\x07", True, 40)
        self.assertNotIn("\x1b", result)
        self.assertNotIn("\x07", result)

    def test_checked_text_notice_and_changed_handoff_rejection(self):
        core.bind(self.root, self.config, "synthetic-thread", "alpha", "Synthetic explicit choice", True)
        (self.root / "body.org").write_text("* Decisions\nSynthetic fixture only.\n")
        saved = core.save(self.root, self.config, "synthetic-thread", "body.org", "Fixture")
        checks = {"verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
            "startup_guide_available": True}, "blocking_issues": [],
            "evidence_paths": [saved["handoff_path"]], "ui_closure_requested": True}
        core.write_json(self.root / "checks.json", checks)
        output = self.root / "notice.txt"
        args = ("--receipt", str(self.root / saved["receipt"]), "--output", str(output),
                "--columns", "60", "--language", "ko")
        incomplete = self.run_cli(*args)
        self.assertNotEqual(0, incomplete.returncode)
        self.assertFalse(output.exists())
        core.park(self.root, self.config, "synthetic-thread", saved["receipt"], "checks.json")
        result = self.run_cli(*args)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(result.stdout, output.read_text())
        self.assertLess(result.stdout.index("|   P   |"), result.stdout.index("Profile wrap-up"))
        self.assertTrue(result.stdout.rstrip().endswith(self.entries["ko"]["safe"]))
        self.assertNotIn(self.entries["de"]["label"], result.stdout)
        self.assertNotEqual(0, self.run_cli(*args).returncode)
        handoff = self.root / saved["handoff_path"]
        handoff.write_text(handoff.read_text() + "Changed after parking.\n")
        rejected = self.run_cli("--receipt", str(self.root / saved["receipt"]))
        self.assertNotEqual(0, rejected.returncode)
        self.assertNotIn("PARKED", rejected.stdout)

    def test_notice_requires_explicit_closing_intent(self):
        thread = "synthetic-thread"
        core.bind(self.root, self.config, thread, "alpha", "Synthetic explicit choice", True)
        (self.root / "body.org").write_text("* Decisions\nContinuing Conversation.\n")
        saved = core.save(self.root, self.config, thread, "body.org", "Transition fixture")
        checks = {
            "verification": {"owner_links_checked": True, "task_jobs_accounted_for": True,
                             "startup_guide_available": True},
            "blocking_issues": [],
            "evidence_paths": [saved["handoff_path"]],
            "ui_closure_requested": False,
        }
        core.write_json(self.root / "checks.json", checks)
        core.park(self.root, self.config, thread, saved["receipt"], "checks.json")
        receipt_path = self.root / saved["receipt"]
        parked = json.loads(receipt_path.read_text())
        for index, closure in enumerate((parked["ui_closure"], None, {}, {"requested": 1})):
            with self.subTest(closure=closure):
                receipt = dict(parked)
                if closure is None:
                    del receipt["ui_closure"]
                else:
                    receipt["ui_closure"] = closure
                core.write_json(receipt_path, receipt)
                output = self.root / f"notice-{index}.txt"
                result = self.run_cli("--receipt", str(receipt_path), "--output", str(output))
                self.assertNotEqual(0, result.returncode)
                self.assertIn("closing intent", result.stderr)
                self.assertEqual("", result.stdout)
                self.assertFalse(output.exists())

        core.write_json(receipt_path, parked)
        recovery = core.startup(self.root, self.config, thread)
        self.assertEqual("alpha", recovery["profile"])
        self.assertEqual("PARKED", recovery["record_state"])

    def test_excluded_and_outside_outputs_are_rejected_without_writes(self):
        for output in (self.root / "excluded/notice.txt", self.root.parent / "outside-notice.txt"):
            result = self.run_cli("--preview", "--output", str(output))
            self.assertNotEqual(0, result.returncode)
            self.assertFalse(output.exists())

    def test_english_is_once_and_only_recent_preset_is_added(self):
        for language, expected in (("en", ("en",)), ("en-US", ("en",)),
                                   ("ko-KR", ("en", "ko")), ("de_DE", ("en", "de"))):
            with self.subTest(language=language):
                text = parking_text.render(self.entries, "HANDOFF.org", "alpha", False, 96,
                                           language=language)
                for code in self.entries:
                    self.assertEqual(int(code in expected), text.count(self.entries[code]["heading"]))
                self.assertNotIn("AI-generated translation", text)
                self.assertTrue(text.rstrip().endswith(self.entries[expected[-1]]["safe"]))
        default = self.run_cli("--preview")
        self.assertEqual(0, default.returncode, default.stderr)
        self.assertIn(" ".join(self.entries["en"]["preview"].split()), " ".join(default.stdout.split()))
        self.assertNotIn(self.entries["de"]["label"], default.stdout)
        self.assertNotIn(self.entries["ko"]["label"], default.stdout)

    def french_translation(self):
        return {"language": "fr", "label": "Français", "heading": "Session terminée.",
                "body": "Vos notes sont enregistrées. Utilisez le chemin de récupération.",
                "safe": "Vous pouvez maintenant fermer cette session.",
                "preview": "Aperçu uniquement. Cette session reste ouverte."}

    def test_nonpreset_translation_is_disclosed_in_notice_and_preview(self):
        translation = self.french_translation()
        (self.root / "translation.json").write_text(json.dumps(translation))
        result = self.run_cli("--preview", "--language", "fr", "--translation-file",
                              str(self.root / "translation.json"), "--columns", "96")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Français (AI-generated translation)", result.stdout)
        self.assertIn(translation["preview"], result.stdout)
        self.assertNotIn(translation["safe"], result.stdout)
        self.assertNotIn("PARKED", result.stdout)
        text = parking_text.render(self.entries, "HANDOFF.org", "alpha", False, 96,
                                   language="fr", translation=translation)
        self.assertIn("AI-generated translation", text)
        self.assertTrue(text.rstrip().endswith(translation["safe"]))
        for code in ("de", "ko"):
            self.assertNotIn(self.entries[code]["label"], text)

    def test_translation_validation_fails_without_emitting_or_saving_notice(self):
        invalid = [None, {**self.french_translation(), "language": "ja"},
                   {**self.french_translation(), "language": None},
                   {**self.french_translation(), "safe": ""},
                   {**self.french_translation(), "preview": 7}]
        for translation in invalid:
            with self.subTest(translation=translation):
                args = ["--preview", "--language", "fr", "--output", str(self.root / "notice.txt")]
                if translation is not None:
                    (self.root / "translation.json").write_text(json.dumps(translation))
                    args += ["--translation-file", str(self.root / "translation.json")]
                result = self.run_cli(*args)
                self.assertNotEqual(0, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertFalse((self.root / "notice.txt").exists())
        with self.assertRaises(ValueError):
            parking_text.select_entries(self.entries, "ko", self.french_translation())

    def test_translation_paths_respect_workspace_and_exclusions(self):
        excluded = self.root / "excluded/translation.json"
        excluded.parent.mkdir()
        excluded.write_text(json.dumps(self.french_translation()))
        outside = self.root.parent / (self.root.name + "-translation.json")
        outside.write_text(json.dumps(self.french_translation()))
        self.addCleanup(outside.unlink)
        symlink = self.root / "translation-link.json"
        symlink.symlink_to(outside)
        for path in (excluded, outside, symlink):
            result = self.run_cli("--preview", "--language", "fr", "--translation-file", str(path))
            self.assertNotEqual(0, result.returncode)
            self.assertEqual("", result.stdout)

    def test_translation_cannot_inject_terminal_controls(self):
        translation = self.french_translation()
        translation["label"] = "Français\x1b[2J"
        translation["body"] += "\x07"
        text = parking_text.render(self.entries, "HANDOFF.org", "alpha", False, 96,
                                   language="fr", translation=translation)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\x07", text)
        self.assertIn("AI-generated translation", text)


if __name__ == "__main__":
    unittest.main()
