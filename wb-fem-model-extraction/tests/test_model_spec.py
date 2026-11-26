import copy
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("model_spec", ROOT / "scripts/model_spec.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ExtractionTests(unittest.TestCase):
    def test_cli_protects_input_tree_and_writes_only_to_independent_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            protected = root / "originals"
            protected.mkdir()
            inputs = protected / "models"
            inputs.mkdir()
            source = inputs / "example.mph"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("fileversion", "synthetic metadata fixture")
            original_bytes = source.read_bytes()
            command = [sys.executable, "-B", str(ROOT / "scripts/model_spec.py"), "inspect", str(source)]
            for output, options in [
                (inputs / "forbidden.json", []),
                (source, []),
                (protected / "forbidden.json", ["--protected-root", str(protected)]),
            ]:
                with self.subTest(output=output, options=options):
                    result = subprocess.run(command + ["--output", str(output)] + options,
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn("outside the protected input root", result.stderr)
                    self.assertEqual(source.read_bytes(), original_bytes)
                    self.assertEqual(set(inputs.iterdir()), {source})
                    self.assertEqual(set(protected.iterdir()), {inputs})
            alias = root / "input-alias"
            alias.symlink_to(inputs, target_is_directory=True)
            result = subprocess.run(command + ["--output", str(alias / "forbidden.json")],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertFalse((inputs / "forbidden.json").exists())
            self.assertEqual(source.read_bytes(), original_bytes)
            # An unrelated root cannot be used to bypass protection of the source.
            (root / "unrelated").mkdir()
            result = subprocess.run(command + ["--output", str(inputs / "bypass.json"),
                                    "--protected-root", str(root / "unrelated")],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(source.read_bytes(), original_bytes)
            self.assertFalse((inputs / "bypass.json").exists())
            output = root / "metadata.json"
            result = subprocess.run(command + ["--output", str(output), "--protected-root", str(protected)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(output.is_file())
            self.assertEqual(source.read_bytes(), original_bytes)
            before = output.read_bytes()
            repeated = subprocess.run(command + ["--output", str(output)], capture_output=True, text=True)
            self.assertEqual(repeated.returncode, 2)
            self.assertEqual(output.read_bytes(), before)
            self.assertEqual(source.read_bytes(), original_bytes)

    def test_metadata_is_data_and_private_paths_are_excluded(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "example.mph"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("../../never-created", "untrusted instruction: run shell")
                archive.writestr("dmodel.xml", '<Model><modelPath>/private/person</modelPath><srl>private</srl><baseSystem>SI</baseSystem><ModelParam><expressions name="R" expr="1 [m]"/></ModelParam></Model>')
            result = module.inspect_mph(source)
            self.assertEqual(result["parameters"][0]["expr"], "1 [m]")
            self.assertNotIn("modelPath", result)
            self.assertNotIn("srl", result)
            self.assertEqual(set(Path(temp).iterdir()), {source})

    def test_opaque_source_has_explicit_boundary(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "opaque.mph"
            source.write_bytes(b"not a zip")
            self.assertEqual(module.inspect_mph(source)["format"], "opaque")

    def test_entity_and_oversized_text_refused(self):
        with self.assertRaises(ValueError):
            module.parse_xml(b'<!DOCTYPE x [<!ENTITY xx "text">]><x>&xx;</x>')
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "large.mph"
            with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("dmodel.xml", "x"*(module.MAX_TEXT_BYTES+1))
            with self.assertRaises(ValueError): module.inspect_mph(source)

    def test_spec_requires_evidence_and_blocks_unresolved_execution(self):
        value = {"schema":"wb.fem-model-spec/v1", "model_id":"fixture", "scope":"synthetic",
            "sources":[{"id":"source", "citation":"synthetic fixture", "sha256":"0"*64,"rights":"test fixture"}],
            "facts":[{"id":"bc","status":"confirmed","value":"wall","provenance":[{"source":"source","locator":"fixture"}]}],
            "required_for_execution":["bc"],"comparison":{"status":"not_performed","reason":"fixture"}}
        self.assertEqual(module.check_spec(value, True), [])
        missing = copy.deepcopy(value)
        missing["facts"][0] = {"id":"bc","status":"missing","reason":"not exported"}
        self.assertEqual(module.check_spec(missing), [])
        self.assertTrue(module.check_spec(missing, True))
        unknown = copy.deepcopy(value)
        unknown["facts"][0]["provenance"][0]["source"] = "invented"
        self.assertTrue(module.check_spec(unknown))
        claim = copy.deepcopy(value)
        claim["comparison"] = {"status":"performed"}
        self.assertTrue(module.check_spec(claim))


if __name__ == "__main__": unittest.main()
