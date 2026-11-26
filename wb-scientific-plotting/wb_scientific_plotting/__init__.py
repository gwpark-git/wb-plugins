"""Agent-internal plotting contract and readable Python generation.

Natural language is interpreted by the capable Agent using the bundled skill.
This module validates that interpretation; it is deliberately not an NLP parser.
"""
from dataclasses import asdict, dataclass, field, fields
import ast
import codecs
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

__version__ = "0.2.0"
SCHEMA = "wb.scientific-plot.v1"


@dataclass
class Dataset:
    """Select one CSV series, its explicit columns, panel and optional appearance."""
    path: str
    x: str
    y: str
    label: str | None = None
    kind: str = "line"
    panel: int = 0
    xerr: str | None = None
    yerr: str | None = None
    delimiter: str = ","
    encoding: str = "utf-8"
    missing: str = "error"
    marker: str | None = None
    color: str | None = None
    linestyle: str | None = None
    linewidth: float | None = None
    markersize: float | None = None
    units: dict = field(default_factory=dict)


@dataclass
class Panel:
    """Declare axis labels, scales and legend behavior for one panel."""
    xlabel: str | None = None
    ylabel: str | None = None
    title: str | None = None
    xscale: str = "linear"
    yscale: str = "linear"
    legend: bool = True


@dataclass
class PlotSpec:
    """Describe an internal figure request, output paths and execution mode."""
    datasets: list
    output: str
    script: str = "plot.py"
    style: str = "personal"
    overrides: dict = field(default_factory=dict)
    panels: list = field(default_factory=lambda: [Panel()])
    nrows: int = 1
    ncols: int = 1
    figsize: tuple | None = None
    dpi: float | None = None
    bbox_inches: str | None = None
    overwrite: bool = False
    mode: str = "code-only"
    defer_missing: bool = False
    style_version: str | None = None
    schema: str = SCHEMA
    color_mode: str = "color"


def _coerce(cls, value):
    """Accept the declared record type or an exact field mapping."""
    if isinstance(value, cls):
        return value
    if not isinstance(value, dict):
        raise ValueError(f"Expected {cls.__name__} or an internal mapping")
    allowed = {f.name for f in fields(cls)}
    unknown = set(value) - allowed
    if unknown:
        raise ValueError(f"Unsupported {cls.__name__} fields: {sorted(unknown)}")
    try:
        return cls(**value)
    except TypeError as error:
        raise ValueError(str(error)) from error


def coerce_spec(value):
    """Normalize an Agent-authored in-memory contract, never a user requirement."""
    spec = _coerce(PlotSpec, value)
    # Reconstruct rather than mutate the caller's specification.
    return PlotSpec(**(asdict(spec) | {"datasets": [_coerce(Dataset, d) for d in spec.datasets], "panels": [_coerce(Panel, p) for p in spec.panels]}))


def _text(value, field_name, *, optional=False):
    """Require nonblank text, with None accepted only for optional fields."""
    if optional and value is None:
        return
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be nonblank text")


def _positive(value, name):
    """Check a real finite positive appearance size, excluding bool."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be positive and finite")


def _literal_value(value):
    """Accept plain finite data only; custom repr/code objects never reach source."""
    if type(value) in (str, int, bool, type(None)):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) in (list, tuple):
        for item in value:
            _literal_value(item)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for item in value.values():
            _literal_value(item)
        return
    raise ValueError("Specification values must be finite plain Python literals")


def _path(root, value, *, output=False):
    """Resolve project-relative paths and refuse aliases on the output route."""
    _text(value, "Path")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Paths must be project-root relative without '..'")
    raw = root / relative
    resolved = raw.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Path escapes the selected project root")
    if output:
        for part in [raw, *raw.parents]:
            if part == root:
                break
            if part.is_symlink():
                raise ValueError("Output symlink routes are not supported")
        if raw.exists() and not raw.is_file():
            raise ValueError("Output must be a file")
    return resolved


def _aliases(left, right):
    """Detect identical names and existing paths to the same file."""
    return left == right or (left.exists() and right.exists() and os.path.samefile(left, right))


def _destination_access(path):
    """Require an accessible directory for the nearest existing output ancestor."""
    parent = path.parent
    while not parent.exists():
        parent = parent.parent
    if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
        raise PermissionError(f"Output parent is not an accessible writable directory: {parent}")


def _columns(dataset):
    """List distinct selected value and optional error columns in first-use order."""
    return list(dict.fromkeys(v for v in (dataset.x, dataset.y, dataset.xerr, dataset.yerr) if v is not None))


def _check_values(table, dataset, panel):
    """Verify finite matched vectors, positive log data and physical error bounds."""
    arrays = [np.asarray(table["columns"][column]) for column in _columns(dataset)]
    if not arrays or any(a.ndim != 1 or not a.size or not np.isfinite(a).all() for a in arrays) or len({a.shape for a in arrays}) != 1:
        raise ValueError("Selected columns must be nonempty, finite 1D arrays with matching shapes")
    x, y = table["columns"][dataset.x], table["columns"][dataset.y]
    if panel.xscale == "log" and np.any(x <= 0) or panel.yscale == "log" and np.any(y <= 0):
        raise ValueError("Log axes require positive selected values")
    for axis, reference in (("xerr", x), ("yerr", y)):
        column = getattr(dataset, axis)
        if column is not None:
            errors = table["columns"][column]
            if np.any(errors < 0):
                raise ValueError("Error values must be nonnegative")
            scale = panel.xscale if axis == "xerr" else panel.yscale
            if scale == "log" and np.any(reference - errors <= 0):
                raise ValueError("Log error intervals must remain positive")


def validate_spec(value, project_root):
    """Validate every selected input before any script, spec or figure is written.

    A code-only request may explicitly defer a missing file. Existing files are
    still checked; execution never accepts deferred validation.
    """
    from wb_plot_styles import __version__ as style_version, plot_defaults, style_context
    from wb_scientific_io.csv_table import read_csv

    spec = coerce_spec(value)
    _literal_value(asdict(spec))
    root = Path(project_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("project_root must be an existing directory")
    if spec.schema != SCHEMA or spec.mode not in ("code-only", "execute"):
        raise ValueError("Unsupported schema or execution mode")
    if type(spec.overwrite) is not bool or type(spec.defer_missing) is not bool:
        raise ValueError("overwrite and defer_missing must be booleans")
    if spec.mode == "execute" and spec.defer_missing:
        raise ValueError("Execution cannot defer missing inputs")
    if not spec.datasets or not spec.panels:
        raise ValueError("At least one dataset and panel are required")
    if type(spec.nrows) is not int or type(spec.ncols) is not int or spec.nrows < 1 or spec.ncols < 1 or len(spec.panels) != spec.nrows * spec.ncols:
        raise ValueError("Panel count must match the positive nrows*ncols layout")
    for panel in spec.panels:
        if panel.xscale not in ("linear", "log") or panel.yscale not in ("linear", "log"):
            raise ValueError("Only linear and log axes are supported")
        if type(panel.legend) is not bool:
            raise ValueError("legend must be boolean")
        for name in ("xlabel", "ylabel", "title"):
            _text(getattr(panel, name), name, optional=True)
    if spec.style != "personal":
        raise ValueError("Style must be personal; choose color_mode=color or monochrome")
    if spec.style_version is not None and spec.style_version != style_version:
        raise ValueError("Requested style template version is unavailable")
    if not isinstance(spec.overrides, dict):
        raise ValueError("Style overrides must be an internal mapping")
    defaults = plot_defaults(spec.style)
    # Template validates its own rcParams allowlist; no style is duplicated here.
    with style_context(spec.style, overrides=spec.overrides, color_mode=spec.color_mode):
        pass
    if spec.dpi is not None:
        _positive(spec.dpi, "dpi")
    if spec.figsize is not None:
        if not isinstance(spec.figsize, (tuple, list)) or len(spec.figsize) != 2:
            raise ValueError("figsize must contain width and height in inches")
        for dimension in spec.figsize:
            _positive(dimension, "figsize")
    if spec.bbox_inches not in (None, "tight", "standard"):
        raise ValueError("bbox_inches is tight, standard, or template default")
    output = _path(root, spec.output, output=True)
    script = _path(root, spec.script, output=True)
    _destination_access(output)
    _destination_access(script)
    if output.suffix.lower() not in (".png", ".pdf", ".svg") or script.suffix != ".py":
        raise ValueError("Outputs support PNG/PDF/SVG and generated .py source")
    if _aliases(output, script):
        raise ValueError("Script and figure outputs alias")
    if script.exists() and not spec.overwrite:
        raise FileExistsError(f"Generated script exists: {script}; explicit overwrite required")
    if spec.mode == "execute" and output.exists() and not spec.overwrite:
        raise FileExistsError(f"Figure exists: {output}; explicit overwrite required")
    input_paths = []
    deferred = []
    tables = []
    for dataset in spec.datasets:
        if dataset.kind not in ("line", "scatter", "errorbar"):
            raise ValueError("Supported plot kinds: line, scatter, errorbar")
        if type(dataset.panel) is not int or not 0 <= dataset.panel < len(spec.panels):
            raise ValueError("Dataset panel index is out of range")
        for name in ("x", "y"):
            _text(getattr(dataset, name), name)
        for name in ("xerr", "yerr", "label", "marker", "color", "linestyle"):
            _text(getattr(dataset, name), name, optional=True)
        for name in ("linewidth", "markersize"):
            number = getattr(dataset, name)
            if number is not None:
                _positive(number, name)
        if dataset.kind != "errorbar" and (dataset.xerr is not None or dataset.yerr is not None):
            raise ValueError("Error columns require kind='errorbar'")
        if dataset.kind == "errorbar" and dataset.xerr is None and dataset.yerr is None:
            raise ValueError("errorbar requires an explicit error column")
        if dataset.kind == "scatter" and dataset.linestyle is not None:
            raise ValueError("Scatter has no line style; omit it or use a line plot")
        if not isinstance(dataset.delimiter, str) or len(dataset.delimiter) != 1 or dataset.delimiter in "\r\n":
            raise ValueError("CSV delimiter must be one non-newline character")
        if dataset.missing != "error":
            raise ValueError("Only missing='error' is supported; no implicit dropping/filling")
        codecs.lookup(dataset.encoding)
        from matplotlib.colors import is_color_like
        from matplotlib.markers import MarkerStyle
        from matplotlib.lines import Line2D
        if dataset.color is not None and not is_color_like(dataset.color):
            raise ValueError("Invalid Matplotlib color")
        if dataset.marker is not None:
            MarkerStyle(dataset.marker)
        if dataset.linestyle is not None:
            Line2D([], [], linestyle=dataset.linestyle)
        if not isinstance(dataset.units, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in dataset.units.items()):
            raise ValueError("Units metadata must map explicit column names to text; no inference/conversion")
        path = _path(root, dataset.path)
        if path.suffix.lower() != ".csv":
            raise ValueError("Initial input adapter supports CSV only")
        if any(_aliases(path, destination) for destination in (script, output)):
            raise ValueError("Input and output paths alias")
        input_paths.append(path)
        if not path.exists() and spec.mode == "code-only" and spec.defer_missing:
            deferred.append(dataset.path)
            tables.append(None)
            continue
        table = read_csv(path, columns=_columns(dataset), delimiter=dataset.delimiter, encoding=dataset.encoding, missing=dataset.missing)
        _check_values(table, dataset, spec.panels[dataset.panel])
        tables.append(table)
    return {"spec": spec, "root": root, "script": script, "output": output, "inputs": input_paths, "tables": tables, "deferred": deferred, "defaults": defaults, "style_version": style_version}


RUNTIME_HELPERS = '''
def project_path(root, relative, *, output=False):
    """Resolve a portable path and enforce the generated script output boundary."""
    raw = root / relative
    resolved = raw.resolve()
    if Path(relative).is_absolute() or ".." in Path(relative).parts or not resolved.is_relative_to(root):
        raise ValueError("Path escapes the selected project root")
    if output:
        for part in [raw, *raw.parents]:
            if part == root:
                break
            if part.is_symlink():
                raise ValueError("Output symlink routes are not supported")
        if raw.exists() and not raw.is_file():
            raise ValueError("Output must be a file")
        parent = raw.parent
        while not parent.exists():
            parent = parent.parent
        if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
            raise PermissionError("Output parent is not an accessible writable directory")
    return resolved


def aliases(a, b):
    """Detect two resolved paths naming the same file."""
    return a == b or (a.exists() and b.exists() and os.path.samefile(a, b))


def check_series(x, y, xerr=None, yerr=None, *, xscale="linear", yscale="linear"):
    """Verify matching finite vectors and allow only positive log intervals."""
    arrays = [a for a in (x, y, xerr, yerr) if a is not None]
    if any(a.ndim != 1 or not a.size or not np.isfinite(a).all() for a in arrays) or len({a.shape for a in arrays}) != 1:
        raise ValueError("Selected columns must be finite, nonempty and have matching shapes")
    if (xscale == "log" and np.any(x <= 0)) or (yscale == "log" and np.any(y <= 0)):
        raise ValueError("Log axes require positive values")
    for error, reference, scale in ((xerr, x, xscale), (yerr, y, yscale)):
        if error is not None and (np.any(error < 0) or (scale == "log" and np.any(reference - error <= 0))):
            raise ValueError("Errors must be nonnegative; log error intervals must stay positive")


def save_figure(fig, output, *, overwrite, dpi, bbox_inches):
    """Render to a temporary sibling and publish with the selected overwrite policy."""
    # Render to a temporary sibling first; default publication is exclusive.
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".plot-", suffix=output.suffix, dir=output.parent)
    os.close(fd)
    try:
        fig.savefig(temporary, format=output.suffix[1:].lower(), dpi=dpi, bbox_inches=bbox_inches)
        if overwrite:
            os.replace(temporary, output)
        else:
            os.link(temporary, output)  # Refuses a concurrently created output.
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
'''


def _source(plan):
    """Emit a standalone script with literal selections and a repeatable validation path."""
    spec = plan["spec"]
    root_offset = os.path.relpath(plan["root"], plan["script"].parent)
    lines = ["#!/usr/bin/env python3", '"""Generated readable plotting code; raw selected values are not transformed.', '', 'Dependencies: numpy, matplotlib, wb-plot-styles, wb-scientific-io.', 'Run with --project-root PATH after moving the project, if needed.', 'Existing figures require the explicit --overwrite flag.', '"""', "import argparse", "import os", "from pathlib import Path", "import tempfile", "import numpy as np", "import matplotlib", "matplotlib.use('Agg')", "import matplotlib.pyplot as plt", "from wb_plot_styles import style_context, plot_defaults", "from wb_scientific_io.csv_table import read_csv", "", f"# Style template version at generation: {plan['style_version']!r}.", RUNTIME_HELPERS, "", "def main():", "    parser = argparse.ArgumentParser(description=__doc__)", "    parser.add_argument('--project-root', type=Path)", "    parser.add_argument('--overwrite', action='store_true')", "    args = parser.parse_args()", f"    root = (args.project_root if args.project_root is not None else Path(__file__).resolve().parent / {root_offset!r}).resolve(strict=True)", f"    output = project_path(root, {spec.output!r}, output=True)", "    script = Path(__file__).resolve()", "    if aliases(output, script):", "        raise ValueError('Figure and script paths alias')", "    if output.exists() and not args.overwrite:", "        raise FileExistsError('Figure exists; explicit --overwrite required')", "", "    # Load and validate every selected column before creating any figure/output."]
    for i, dataset in enumerate(spec.datasets):
        panel = spec.panels[dataset.panel]
        lines.extend([f"    input_{i} = project_path(root, {dataset.path!r})", f"    if aliases(input_{i}, output) or aliases(input_{i}, script):", "        raise ValueError('Input and output paths alias')", f"    table_{i} = read_csv(input_{i}, columns={_columns(dataset)!r}, delimiter={dataset.delimiter!r}, encoding={dataset.encoding!r}, missing={dataset.missing!r})", f"    x_{i} = table_{i}['columns'][{dataset.x!r}]", f"    y_{i} = table_{i}['columns'][{dataset.y!r}]"])
        for error in ("xerr", "yerr"):
            column = getattr(dataset, error)
            lines.append(f"    {error}_{i} = " + (f"table_{i}['columns'][{column!r}]" if column else "None"))
        lines.append(f"    check_series(x_{i}, y_{i}, xerr_{i}, yerr_{i}, xscale={panel.xscale!r}, yscale={panel.yscale!r})")
        if dataset.units:
            lines.append(f"    # Explicit source/user units, without conversion: {dataset.units!r}")
    lines.append("")
    if spec.style_version is not None:
        lines.extend(["    from wb_plot_styles import __version__ as current_style_version", f"    if current_style_version != {spec.style_version!r}:", "        raise ValueError('Pinned style template version changed')"])
    lines.extend([f"    with style_context({spec.style!r}, overrides={spec.overrides!r}, color_mode={spec.color_mode!r}) as rendering:", "        defaults = rendering['defaults']", f"        fig, axes = plt.subplots({spec.nrows}, {spec.ncols}, squeeze=False, figsize={spec.figsize!r} or defaults['figsize'])", "        try:"])
    for i, dataset in enumerate(spec.datasets):
        kwargs = {k: getattr(dataset, k) for k in ("label", "marker", "color", "linestyle", "linewidth", "markersize") if getattr(dataset, k) is not None}
        if dataset.kind == "scatter":
            if "markersize" in kwargs:
                kwargs["s"] = kwargs.pop("markersize") ** 2
            if "linewidth" in kwargs:
                kwargs["linewidths"] = kwargs.pop("linewidth")
        params = ", ".join(f"{key}={value!r}" for key, value in kwargs.items())
        if dataset.kind == "errorbar":
            params = f"xerr=xerr_{i}, yerr=yerr_{i}" + (", " + params if params else "")
        lines.append(f"            axes.flat[{dataset.panel}].{dataset.kind if dataset.kind != 'line' else 'plot'}(x_{i}, y_{i}" + (", " + params if params else "") + ")")
    for i, panel in enumerate(spec.panels):
        for key in ("xlabel", "ylabel", "title", "xscale", "yscale"):
            value = getattr(panel, key)
            if value is not None:
                lines.append(f"            axes.flat[{i}].set_{key}({value!r})")
        if panel.legend and any(d.panel == i and d.label for d in spec.datasets):
            lines.append(f"            axes.flat[{i}].legend()")
    dpi = repr(spec.dpi) if spec.dpi is not None else "defaults['dpi']"
    bbox = "None" if spec.bbox_inches == "standard" else repr(spec.bbox_inches) if spec.bbox_inches is not None else "defaults['bbox_inches']"
    lines.extend([f"            save_figure(fig, output, overwrite=args.overwrite, dpi={dpi}, bbox_inches={bbox})", "        finally:", "            plt.close(fig)", "    print(output)", "", "", "if __name__ == '__main__':", "    main()", ""])
    source = "\n".join(lines)
    ast.parse(source)
    return source


def generate_code(value, project_root):
    """Return valid Python text without writing code, configuration or figures."""
    return _source(validate_spec(value, project_root))


def _write_text(path, text, overwrite):
    """Stage output bytes next to the target and replace only with explicit overwrite."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".plot-code-", suffix=path.suffix, dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_code(value, project_root, *, persist_spec=None):
    """Write the validated script; optional internal spec persistence is opt-in."""
    plan = validate_spec(value, project_root)
    spec = plan["spec"]
    source = _source(plan)
    persistence = None
    if persist_spec is not None:
        persistence = _path(plan["root"], persist_spec, output=True)
        _destination_access(persistence)
        if any(_aliases(persistence, p) for p in [plan["script"], plan["output"], *plan["inputs"]]):
            raise ValueError("Persisted specification aliases another input/output")
        if persistence.exists() and not spec.overwrite:
            raise FileExistsError("Persisted specification exists; explicit overwrite required")
    # All data and destination conditions above are checked before any write.
    _write_text(plan["script"], source, spec.overwrite)
    if persistence is not None:
        record = {"implementation_version": __version__, "style_version": plan["style_version"], "spec": asdict(spec)}
        _write_text(persistence, json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n", spec.overwrite)
    return {"script": str(plan["script"]), "output": str(plan["output"]), "project_root": str(plan["root"]), "mode": spec.mode, "overwrite": spec.overwrite, "deferred_inputs": plan["deferred"], "executed": False, "style_version": plan["style_version"]}


def execute_script(result, *, timeout=60, env=None):
    """Execute only an explicitly requested generation result; return real process evidence."""
    if result.get("mode") != "execute" or result.get("deferred_inputs"):
        raise ValueError("Execution requires mode='execute' and fully validated inputs")
    command = [sys.executable, "-B", result["script"], "--project-root", result["project_root"]]
    if result.get("overwrite"):
        command.append("--overwrite")
    completed = subprocess.run(command, cwd=result["project_root"], capture_output=True, text=True, timeout=timeout, env=env)
    return {"argv": command, "exit_code": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr, "executed": True, "output_exists": Path(result["output"]).is_file()}
