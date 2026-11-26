"""Functional requested plots and observable refusal/no-write boundaries.

Run with the declared style and IO templates importable. Figures are generated
only in disposable test roots; no publication data or original scripts are read.
"""
import ast
import contextlib
import importlib.util
from importlib import metadata
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wb_scientific_plotting import Dataset, Panel, PlotSpec, coerce_spec, execute_script, generate_code, validate_spec, write_code


class PlottingContracts(unittest.TestCase):
    """Check script generation, real rendering and refusals on synthetic data."""
    def setUp(self):
        """Allocate an isolated project with finite CSV fixture data."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "data").mkdir()
        (self.root / "data/A.csv").write_text("time,pressure,error,note\n1,2,0.2,first\n2,4,0.3,second\n3,8,0.4,third\n")
        (self.root / "data/B.csv").write_text("time,pressure,error,note\n1,3,0.1,other\n2,6,0.2,other\n3,9,0.3,other\n")
        self.spec = PlotSpec([Dataset("data/A.csv", "time", "pressure", label="A")], "figures/A.png", script="scripts/plot.py", mode="execute", dpi=300, panels=[Panel(xlabel="time", ylabel="pressure")])

    def environment(self):
        """Select controlled Matplotlib config and current companion source paths."""
        import wb_plot_styles, wb_scientific_io
        env = dict(os.environ)
        paths = [str(Path(module.__file__).resolve().parents[1]) for module in (wb_plot_styles, wb_scientific_io)]
        paths.append(str(metadata.distribution("cmcrameri").locate_file("")))
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths))
        env["MPLCONFIGDIR"] = str(self.root / ".mpl-cache")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return env

    def render(self):
        """Generate and execute a script for a validated fixture."""
        result = write_code(self.spec, self.root)
        receipt = execute_script(result, env=self.environment())
        self.assertEqual(receipt["exit_code"], 0, receipt["stderr"])
        self.assertTrue(receipt["output_exists"])
        return Path(result["output"])

    def assert_no_outputs(self):
        """Require the selected output and script paths to remain absent."""
        self.assertFalse((self.root / "scripts").exists())
        self.assertFalse((self.root / "figures").exists())

    def test_csv_png_300dpi(self):
        """Check the actual PNG signature and raster DPI for the chosen fixture."""
        output = self.render()
        with Image.open(output) as picture:
            self.assertGreater(picture.width, 100)
            self.assertAlmostEqual(picture.info["dpi"][0], 300, delta=0.1)

    def test_csv_pdf_default_style_and_default_dpi(self):
        """Require the current personal default and a valid PDF header."""
        self.spec.output = "figures/A.pdf"
        self.spec.dpi = None
        self.assertTrue(self.render().read_bytes().startswith(b"%PDF-"))

    def test_multiple_datasets_and_actual_raw_arrays(self):
        """Compare generated selections with untransformed raw array values."""
        self.spec.datasets.append(Dataset("data/B.csv", "time", "pressure", label="B", marker="s"))
        self.spec.datasets[0].marker = "o"
        result = write_code(self.spec, self.root)
        import matplotlib.axes
        original = matplotlib.axes.Axes.plot
        observed = []
        def record(axis, x, y, *args, **kwargs):
            observed.append((np.asarray(x).copy(), np.asarray(y).copy()))
            return original(axis, x, y, *args, **kwargs)
        with patch.object(matplotlib.axes.Axes, "plot", record), patch.object(sys, "argv", [result["script"]]), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(result["script"], run_name="__main__")
        self.assertEqual(len(observed), 2)
        np.testing.assert_array_equal(observed[0][1], [2, 4, 8])
        np.testing.assert_array_equal(observed[1][1], [3, 6, 9])

    def test_errorbar_plot(self):
        """Verify selected error columns produce a readable rendering."""
        self.spec.datasets[0].kind = "errorbar"
        self.spec.datasets[0].yerr = "error"
        self.render()

    def test_missing_file_refused_before_code_creation(self):
        """Require rejection with no output when a selected CSV does not exist."""
        self.spec.datasets[0].path = "data/missing.csv"
        with self.assertRaises(FileNotFoundError):
            write_code(self.spec, self.root)
        self.assert_no_outputs()

    def test_missing_requested_column_refused_before_writes(self):
        """Check a missing header is detected before writing the script."""
        self.spec.datasets[0].y = "invented_quantity"
        with self.assertRaisesRegex(ValueError, "absent"):
            write_code(self.spec, self.root)
        self.assert_no_outputs()

    def test_invalid_numeric_data_and_later_dataset_refused_before_writes(self):
        """Check every selected dataset before generating output."""
        (self.root / "data/B.csv").write_text("time,pressure\n1,not-a-number\n")
        self.spec.datasets.append(Dataset("data/B.csv", "time", "pressure"))
        with self.assertRaisesRegex(ValueError, "invalid numeric"):
            write_code(self.spec, self.root)
        self.assert_no_outputs()

    def test_personal_override_preserves_other_template_defaults(self):
        """Compare effective overrides with the rest of the baseline style."""
        self.spec.overrides = {"lines.markersize": 12}
        self.spec.datasets[0].marker = "o"
        result = write_code(self.spec, self.root)
        import matplotlib.axes
        original = matplotlib.axes.Axes.plot
        observed = []
        def record(axis, *args, **kwargs):
            artists = original(axis, *args, **kwargs)
            observed.extend(a.get_markersize() for a in artists)
            return artists
        with patch.object(matplotlib.axes.Axes, "plot", record), patch.object(sys, "argv", [result["script"]]), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(result["script"], run_name="__main__")
        self.assertEqual(observed, [12])

    def test_monochrome_generated_code_uses_common_style_and_black_artists(self):
        """Verify portable monochrome execution and black line artists."""
        self.spec.color_mode = "monochrome"
        result = write_code(self.spec, self.root)
        import matplotlib.axes
        original = matplotlib.axes.Axes.plot
        observed = []
        def record(axis, *args, **kwargs):
            artists = original(axis, *args, **kwargs)
            observed.extend(artist.get_color() for artist in artists)
            return artists
        with patch.object(matplotlib.axes.Axes, "plot", record), patch.object(sys, "argv", [result["script"]]), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(result["script"], run_name="__main__")
        self.assertEqual(observed, ["black"])

    def test_invalid_mode_and_retired_style_are_refused_without_writes(self):
        """Refuse unsupported selectors before generating artifacts."""
        self.spec.color_mode = "unrecognized"
        with self.assertRaises(ValueError):
            write_code(self.spec, self.root)
        self.assert_no_outputs()
        self.spec.color_mode = "color"
        self.spec.style = "2026"
        with self.assertRaises(ValueError):
            write_code(self.spec, self.root)
        self.assert_no_outputs()

    def test_existing_output_and_script_require_explicit_overwrite(self):
        """Protect existing output and code bytes absent explicit overwrite."""
        output = self.root / self.spec.output
        output.parent.mkdir()
        output.write_bytes(b"original-output")
        with self.assertRaises(FileExistsError):
            write_code(self.spec, self.root)
        self.assertEqual(output.read_bytes(), b"original-output")
        self.assertFalse((self.root / "scripts").exists())
        self.spec.overwrite = True
        self.render()
        self.spec.overwrite = False
        with self.assertRaises(FileExistsError):
            write_code(self.spec, self.root)

    def test_panels_scatter_log_and_svg(self):
        """Exercise scatter panel selection, log axes and a readable SVG."""
        self.spec.output = "figures/panels.svg"
        self.spec.ncols = 2
        self.spec.panels = [Panel(xlabel="time", ylabel="pressure", xscale="log"), Panel(xlabel="time", ylabel="pressure", yscale="log")]
        self.spec.datasets.append(Dataset("data/B.csv", "time", "pressure", kind="scatter", panel=1, marker="^", markersize=7))
        self.assertIn("<svg", self.render().read_text())

    def test_log_nonpositive_and_negative_errors_refused(self):
        """Reject invalid logarithmic values and error-bar intervals."""
        (self.root / "data/A.csv").write_text("time,pressure,error\n0,2,-0.1\n")
        self.spec.panels[0].xscale = "log"
        with self.assertRaisesRegex(ValueError, "positive"):
            write_code(self.spec, self.root)
        self.spec.panels[0].xscale = "linear"
        self.spec.datasets[0].kind = "errorbar"
        self.spec.datasets[0].yerr = "error"
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            write_code(self.spec, self.root)
        self.assert_no_outputs()

    def test_code_only_no_figure_and_explicit_missing_deferral(self):
        """Keep code-only deferral explicit and produce no figure."""
        self.spec.mode = "code-only"
        self.spec.defer_missing = True
        self.spec.datasets[0].path = "data/future.csv"
        result = write_code(self.spec, self.root)
        self.assertEqual(result["deferred_inputs"], ["data/future.csv"])
        self.assertFalse((self.root / "figures").exists())
        self.assertTrue(Path(result["script"]).is_file())
        with self.assertRaisesRegex(ValueError, "Execution requires"):
            execute_script(result)

    def test_portable_rerun_without_plugin_import(self):
        """Run the generated script using only its declared portable dependencies."""
        result = write_code(self.spec, self.root)
        code = Path(result["script"]).read_text()
        self.assertNotIn("wb_scientific_plotting", code)
        ast.parse(code)
        destination = self.root / "relocated"
        (destination / "data").mkdir(parents=True)
        shutil.copyfile(self.root / "data/A.csv", destination / "data/A.csv")
        (destination / "scripts").mkdir()
        shutil.copyfile(result["script"], destination / "scripts/plot.py")
        relocated = dict(result, script=str(destination / "scripts/plot.py"), project_root=str(destination), output=str(destination / "figures/A.png"))
        receipt = execute_script(relocated, env=self.environment())
        self.assertEqual(receipt["exit_code"], 0, receipt["stderr"])
        self.assertTrue(receipt["output_exists"])

    def test_hardlink_alias_and_symlink_escape_refused(self):
        """Refuse same-file aliases and escape links before writes."""
        output = self.root / self.spec.output
        output.parent.mkdir()
        os.link(self.root / "data/A.csv", output)
        self.spec.overwrite = True
        with self.assertRaisesRegex(ValueError, "alias"):
            write_code(self.spec, self.root)
        self.assertFalse((self.root / "scripts").exists())
        other = self.root / "outside-target"
        other.mkdir()
        (self.root / "linked").symlink_to(other, target_is_directory=True)
        self.spec.output = "linked/A.png"
        with self.assertRaisesRegex(ValueError, "symlink"):
            write_code(self.spec, self.root)
        self.assertEqual(list(other.iterdir()), [])

    def test_unsupported_format_transform_and_literal_injection(self):
        """Refuse unsupported data/transform fields and emit only plain literals."""
        mapping = {"datasets": [{"path": "data/A.csv", "x": "time", "y": "pressure", "transform": "smooth"}], "output": "figures/A.png"}
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            write_code(mapping, self.root)
        self.spec.datasets[0].path = "data/A.txt"
        with self.assertRaisesRegex(ValueError, "CSV only"):
            write_code(self.spec, self.root)
        self.spec.datasets[0].path = "data/A.csv"
        self.spec.datasets[0].label = "'); __import__('pathlib').Path('INJECTED').touch(); #"
        source = generate_code(self.spec, self.root)
        ast.parse(source)
        self.assertIn(repr(self.spec.datasets[0].label), source)
        self.assertFalse((self.root / "INJECTED").exists())
        self.assert_no_outputs()

    def test_internal_spec_persistence_is_opt_in(self):
        """Require an explicit path to persist an internal specification."""
        self.spec.mode = "code-only"
        result = write_code(self.spec, self.root)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["data", "scripts"])
        self.spec.overwrite = True
        write_code(self.spec, self.root, persist_spec="evidence/plot-spec.json")
        record = json.loads((self.root / "evidence/plot-spec.json").read_text())
        self.assertEqual(record["spec"]["schema"], "wb.scientific-plot.v1")
        self.assertEqual(record["spec"]["datasets"][0]["y"], "pressure")
        self.assertFalse((self.root / "figures").exists())

    def test_unwritable_output_parent_refuses_before_code_creation(self):
        """Simulate inaccessible output access and require no code writes."""
        with patch("wb_scientific_plotting.os.access", return_value=False), self.assertRaises(PermissionError):
            write_code(self.spec, self.root)
        self.assert_no_outputs()


if __name__ == "__main__":
    unittest.main()
