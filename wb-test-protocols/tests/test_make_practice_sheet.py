"""Exercise the worksheet renderer using synthetic inputs and temporary files."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/make_practice_sheet.py"
SPEC = importlib.util.spec_from_file_location("make_practice_sheet", SCRIPT)
worksheet = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worksheet)


def case(mode="offline", kind="fixture"):
    return {
        "id": f"plot-{mode}",
        "title": f"{mode} 확인",
        "mode": mode,
        "evidence_kind": kind,
        "prerequisites": ["선택한 Session Profile의 범위를 확인합니다."],
        "action": "위치와 색상을 비교합니다.",
        "reference": "sin(x) 그래프를 #2563EB 색상으로 그려 주세요.",
        "oracle": "sin(0) = 0, sin(π/2) = 1, line color = #2563EB",
        "refusal_recovery": "프로필이 없으면 선택 화면으로 돌아갑니다.",
    }


class PracticeWorksheetContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="wb-practice-sheet-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "practice.json"
        self.manifest = {
            "schema": "wb-test-protocols.practice.v1",
            "title": "그래프 워크시트",
            "language": "ko",
            "cases": [case()],
        }

    def run_cli(self, *, write=True):
        if write:
            self.path.write_text(json.dumps(self.manifest, ensure_ascii=False), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.path)],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=5, check=False,
        )

    def assert_rejected(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_each_mode_has_visible_criteria_and_blank_result_fields(self):
        live = case("live-approved", "model")
        live["approval"] = "선택한 테스트 엔드포인트에서 모델 요청 1회 범위를 확인합니다."
        self.manifest["cases"].extend((case("sandbox-local", "unit"), case("host-read", "native"), live))
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(result.stdout.startswith("# 그래프 워크시트\n\n실행하지 않는 워크시트입니다."))
        cases = result.stdout.split("\n## ")[1:]
        self.assertEqual(len(cases), 4)
        for content, mode, kind in zip(cases, ("offline", "sandbox-local", "host-read", "live-approved"),
                                       ("fixture", "unit", "native", "model")):
            with self.subTest(mode=mode):
                self.assertIn(f"**수행 모드** `{mode}`", content)
                self.assertIn(f"**수집할 근거 유형** `{kind}`", content)
                self.assertIn("sin(x) 그래프를 #2563EB 색상으로 그려 주세요.", content)
                self.assertIn("### 예상 관찰 결과와 통과 기준\n\n~~~text\nsin(0) = 0, sin(π/2) = 1", content)
                self.assertIn("### 거부 또는 복구 절차", content)
                self.assertIn("- 실제 관찰 결과 ____________________\n- 근거 위치 ____________________", content)
        self.assertNotIn("필요한 승인", "\n".join(cases[:-1]))
        self.assertIn(live["approval"], cases[-1])

    def test_reads_only_the_manifest_and_keeps_action_and_reference_inert(self):
        reference = self.root / "unselected.txt"
        reference.write_text("UNSELECTED CONTENT", encoding="utf-8")
        marker = self.root / "ran.txt"
        self.manifest["cases"][0]["action"] = f"printf ran > {marker}"
        self.manifest["cases"][0]["reference"] = str(reference)
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")

        with mock.patch.object(worksheet.os, "open", wraps=os.open) as open_file:
            loaded = worksheet.read_manifest(self.path)
        self.assertEqual(loaded, self.manifest)
        self.assertEqual(len(open_file.call_args_list), 1)
        self.assertEqual(open_file.call_args.args[0], self.path)

        result = self.run_cli(write=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"printf ran > {marker}", result.stdout)
        self.assertIn(str(reference), result.stdout)
        self.assertNotIn("UNSELECTED CONTENT", result.stdout)
        self.assertFalse(marker.exists())

    def test_rejects_offline_native_or_model_claims_before_any_output(self):
        for kind in ("native", "model"):
            with self.subTest(kind=kind):
                mislabeled = case(kind=kind)
                mislabeled["id"] = f"mislabeled-{kind}"
                self.manifest["cases"] = [case(), mislabeled]
                self.assert_rejected(self.run_cli(), f"case 2 cannot plan {kind} evidence in offline mode")

    def test_checks_approval_scope_fields_before_output(self):
        self.manifest["cases"] = [case("live-approved", "model")]
        self.assert_rejected(self.run_cli(), "case 1.approval must be a nonempty string")
        self.manifest["cases"] = [case()]
        self.manifest["cases"][0]["approval"] = "Unrelated past approval"
        self.assert_rejected(self.run_cli(), "case 1.approval is only supported in live-approved mode")

    def test_rejects_unrecognized_fields_and_ambiguous_identity(self):
        self.manifest["cases"][0]["execute"] = True
        self.assert_rejected(self.run_cli(), "case 1 has unsupported fields")
        self.manifest["cases"] = [case(), case()]
        self.assert_rejected(self.run_cli(), "case 2.id duplicates an earlier case")
        self.path.write_text('{"cases": [], "cases": []}', encoding="utf-8")
        self.assert_rejected(self.run_cli(write=False), "Duplicate JSON field")

    def test_markdown_significant_reference_stays_fenced_and_headings_stay_literal(self):
        self.manifest["title"] = "[name](somewhere) <em>title</em>"
        reference = "Keep these exact lines:\n~~~~\n<img src=somewhere>\n```\n"
        self.manifest["cases"][0]["reference"] = reference
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(r"# \[name\]\(somewhere\) \<em\>title\<\/em\>", result.stdout)
        self.assertIn(f"### 참고 입력 또는 프롬프트\n\n~~~~~text\n{reference}\n~~~~~", result.stdout)
        self.manifest["cases"][0]["action"] = "\u001b[2J"
        self.assert_rejected(self.run_cli(), "case 1.action contains an unsupported control character")

    @unittest.skipUnless(hasattr(os, "mkfifo") and hasattr(os, "O_NOFOLLOW"), "POSIX file boundary")
    def test_rejects_nonregular_input_and_final_symlink(self):
        os.mkfifo(self.path)
        self.assert_rejected(self.run_cli(write=False), "Manifest must be a regular file")
        self.path.unlink()
        target = self.root / "unselected.json"
        target.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.path.symlink_to(target)
        self.assert_rejected(self.run_cli(write=False), "Could not open and read the selected manifest")

    def test_rejects_oversized_input_before_parsing(self):
        self.path.write_bytes(b" " * (256 * 1024 + 1))
        self.assert_rejected(self.run_cli(write=False), "Manifest exceeds 262144 bytes")


if __name__ == "__main__":
    unittest.main()
