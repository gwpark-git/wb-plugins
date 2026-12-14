# wb Scientific Plotting

Part of **Workbench (wb)**, directed by **Gunwoo Park**. Package `wb-scientific-plotting` 0.2.0. Generic new code and documentation use the [MIT license](LICENSE); data, libraries and reused templates retain their own rights. Local preparation does not authorize public release.

## Ask for the figure in ordinary language

“Read `data/A.csv`, plot `time` against `pressure` in my default style, save a 300 dpi PNG to `figures/A.png`, and give me the Python code.”

Or: “Compare these three datasets using the personal monochrome style, with different markers. Make a PDF.” You do not need to write JSON, YAML or a plotting configuration. The Agent inspects actual data, resolves known context, builds and validates an internal specification, then produces normal Matplotlib Python. It asks only about consequential missing scientific meaning. An omitted DPI uses the style template's documented fallback; unknown units remain unknown.

Initial support: CSV with named numeric columns, line/scatter/errorbar, several datasets, basic panels, linear/log axes, one personal style with color/monochrome modes and PNG/PDF/SVG. Unsupported data formats or transformations are reported. Plotting does not silently normalize, fit, smooth, interpolate or invent errors. Originals remain unchanged and overwrite is explicit.

## Code and execution are separate

Ask for code only to receive a portable Python script without a figure. Ask for a figure to also execute and verify it. Generated scripts use direct Matplotlib calls and run without this plugin; they retain the declared NumPy, Matplotlib, plotting-style and I/O dependencies. Paths resolve from the script's project layout, with `--project-root` available after relocation. Replacing an existing figure requires `--overwrite`.

Ordinary one-off output is just the requested script and figure. Internal specifications and provenance are saved only when requested or needed for a repeatable workflow or regression evidence. A successful plot does not independently validate the scientific model or prove exact publication reproduction; font/rendering differences are reported.

## Agent and developer entry

Read [the skill](skills/scientific-plotting/SKILL.md) and [workflow](references/protocol.org). The [developer reference](references/developer.org) documents the actual consumed in-memory `PlotSpec` interface, validation, generation and extension points. It is not a researcher-facing input requirement. Natural-language understanding comes from the capable Agent; no toy keyword parser or separate model service is represented as that understanding.

Python 3.11+, NumPy, Matplotlib, `wb_plot_styles` and `wb_scientific_io.csv_table` are required. The style template owns its companion dependencies, including authentic cmcrameri data for the personal palette. Author/year style selectors are retired in 0.2.0; choose the common `personal` style and `color_mode="color"` or `"monochrome"`. [Installation/removal](INSTALLATION.org) distinguishes source availability, native installation and actual application. The plugin contains no style copy, CSV parser, hook, network service, dependency downloader or automatic public upload.

With the declared templates/dependencies importable, run the local tests:

```sh
python3 -B -m unittest discover -s tests -v
```

## Deutsch

Beschreiben Sie die gewünschte Abbildung in natürlicher Sprache, zum Beispiel: „Lies `data/A.csv`, zeichne `time` gegen `pressure` in meinem Standardstil und speichere ein PNG mit 300 dpi; gib mir auch den Python-Code.“ Der Agent untersucht die echten Spalten, erstellt intern einen geprüften PlotSpec und erzeugt lesbaren Matplotlib-Code. Sie müssen kein JSON/YAML verfassen. Fehlende wissenschaftliche Bedeutung wird geklärt; Einheiten, Glättung oder Normierung werden nicht erfunden.

Unterstützt sind zunächst CSV, Linien/Punkte/Fehlerbalken, mehrere Datensätze, einfache Teilabbildungen, lineare/logarithmische Achsen, den gemeinsamen persönlichen Stil mit Farb-/Monochrommodus und PNG/PDF/SVG. Code-only erzeugt keine Abbildung; tatsächliche Ausführung ist getrennt. Erzeugter Code läuft ohne dieses Plugin mit den angegebenen NumPy-, Matplotlib-, Stil- und I/O-Abhängigkeiten. Überschreiben ist ausdrücklich; Konfiguration/Provenienz wird nur bei Bedarf gespeichert. [Skill](skills/scientific-plotting/SKILL.md), englischer [Ablauf](references/protocol.org), [Entwicklervertrag](references/developer.org) und [Installation](INSTALLATION.org) erklären den Umfang. Generischer Code/Text unter [MIT](LICENSE), fremde Rechte bleiben erhalten. Keine automatische Veröffentlichung oder umfassende wissenschaftliche Bestätigung.

## 한국어

“`data/A.csv`의 `time`과 `pressure`를 기본 스타일로 그려 300 dpi PNG로 저장하고 Python 코드도 주세요”처럼 자연어로 요청하세요. JSON/YAML을 직접 작성할 필요가 없습니다. 에이전트가 실제 열과 맥락을 확인해 내부 PlotSpec을 구성, 검증하고 읽기 쉬운 Matplotlib 코드를 만듭니다. 불명확한 물리량만 확인하며, 단위, 정규화, 평활화를 임의로 만들어내지 않습니다.

초기 지원 범위는 CSV, 선, 산점도, 오차막대, 여러 데이터, 기본 패널, 선형, 로그 축, 공통 personal 스타일의 컬러, 흑백 모드과 PNG/PDF/SVG입니다. 코드만 요청하면 그림을 생성하지 않고, 실행 요청은 별도로 처리합니다. 생성 코드는 명시된 NumPy, Matplotlib, 스타일, I/O 의존성을 갖추면 플러그인 없이 재실행할 수 있습니다. 덮어쓰기는 명시적이며 내부 설정, 출처 기록은 필요할 때만 보존합니다. [스킬](skills/scientific-plotting/SKILL.md), 영어 [절차](references/protocol.org), [개발자 계약](references/developer.org), [설치](INSTALLATION.org)에 범위가 설명되어 있습니다. 범용 코드, 문서는 [MIT](LICENSE), 제3자 권리는 별개입니다. 자동 공개나 포괄적 과학 검증을 뜻하지 않습니다.

Runtime source and package manifests remain at 0.2.0.

## Practical start

For a time series, inspect the chosen time and pressure columns before styling. A missing note in an unrelated column need not affect numeric selection. If a selected pressure is missing, report the gap before plotting. A label in pascals requires a source for the unit. For a comparison of two series, verify one point and its uncertainty against the table and distinguish both series in grayscale.


Choose an authorized dataset or synthetic series. State columns, axes, units and color/monochrome mode. Resolve the style from the maintained template.

Check the series, colors and axes against the selected inputs. Confirm execution separately from source generation.
[Maintained protocol](references/protocol.org)
