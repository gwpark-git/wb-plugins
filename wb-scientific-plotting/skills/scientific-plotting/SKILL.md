---
name: scientific-plotting
description: Interpret natural-language scientific plotting requests, inspect actual CSV data and generate validated, portable Matplotlib Python using reusable personal style and I/O templates.
---

# Scientific plotting

The user describes the figure in ordinary language. Do not ask them to author JSON/YAML or learn the internal Plot Specification. Read [the interpretation and execution procedure](../../references/protocol.org); read [the developer interface](../../references/developer.org) when composing or changing a specification. Natural language is interpreted by you, the capable Agent, rather than a deterministic keyword parser.

Inspect the actual selected data with the declared I/O template. Recover known variables, units, style and output choices from current context. Presentation omissions can use template defaults; scientific ambiguity requires a focused question or an explicit unresolved disposition. Do not invent a physical meaning from a filename or assign units that were not established. Do not normalize, fit, smooth, average, interpolate or silently drop data.

Compose an in-memory `PlotSpec` using the [implementation](../../wb_scientific_plotting/__init__.py). It is an actual consumed interface, not a user form. Initial support is CSV with exact named numeric columns, line/scatter/errorbar, multiple datasets, basic panels, linear/log scales and PNG/PDF/SVG. Unsupported formats, analysis transforms or plot types must be reported rather than silently ignored.

Use `validate_spec()` and `write_code()` with a chosen existing project root. Reuse `wb_plot_styles` and `wb_scientific_io.csv_table`; do not duplicate style settings or CSV parsing in the plugin. Code-only requests stop after Python generation. Only an actual figure-generation request selects `mode='execute'` and permits the separate `execute_script()` step. Code-only missing files may be explicitly deferred; execution cannot defer validation. Preserve source data and require an explicit overwrite policy. Respect consumer exclusions before inspecting any file, including source aliases.

Generated Python uses standard Matplotlib calls, imports only the declared templates and can run without this plugin. Explain the input/output mapping, dependencies and command. Use English technical comments. Inspect a representative rendered figure and check the requested files when execution occurs; distinguish appearance verification from scientific correctness or historical reproduction.

Keep ordinary one-off work small: script and requested figure normally suffice. Persist internal specification/provenance only when the user requests it or reproducibility, a repeatable Application or regression evidence needs it. Use the consumer's actual Agent Profile association for bounded outcome memory, its existing citation/license review for changed dependencies and its normal user-comment protocol for feedback. No new Application, hook, service, native installation or public release follows from this skill.
