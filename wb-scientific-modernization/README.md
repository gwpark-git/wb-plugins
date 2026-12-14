# wb Scientific Modernization

[AI-generated text](references/protocol.org#ai-generation-details)

[English](#english), [Deutsch](#deutsch), [한국어](#한국어)

Part of **Workbench (wb)**, directed by **Gunwoo Park**. Package
`wb-scientific-modernization` 0.2.0. The translations are maintained manually.
The English Org reference owns the detailed procedure.

## English

Convert an existing scientific code/model into a reusable template while
preserving its scientific contract. Distinguish comments, structure, I/O,
numerics and deliberate model changes; choose only relevant checks and reuse
unchanged evidence with declared source/input/oracle/environment identities.
This method does not prescribe a language, a class hierarchy or repeated trials.

- **Modernization Level** describes how far the implementation changes.
- **User-defined Verification Scope** names what the researcher wants checked,
  the conditions, references and acceptance criteria.
- **Verification Evidence** records what was established and where to find it.

Follow the [level sequence and cumulative matrix](references/code-modernization.org).
[Level 1](references/modernization-level-1.org) establishes the baseline and
scientific contract. [Level 2](references/modernization-level-2.org) preserves the
architecture while verifying affected operations, state and ordering.
[Level 3](references/modernization-level-3.org) redesigns selected components for
**Scientific Composability for Multiscale Simulation**. It exercises a real
producer and consumer, for example with a validated transport table and
qualified interpolation. Future ML integration can use the same contract
after separate validation.

The [verification reference](references/verification.org) distinguishes **Unit
Verification**, **Result Verification** and **Physical Quantity Verification**.
For physical quantities, record legacy regression and independent physical
validation as separate reference roles. Carry earlier applicable requirements
forward and reuse evidence only when it still supports the named scope.

### Practical start

In a diffusion study, an unchanged trajectory can give a different slope if the fitting window changes. Match the window and time units before attributing the difference to the new solver.

For a fictional equilibrium Brownian dynamics project, enter one scope ID
in the [evaluation worksheet](assets/code-modernization-evaluation.org).
Name the original solver, matched conditions, reference and acceptance for
each check. At Level 1, check a position update, reproduce the original time
series and compare mean squared displacement (MSD) with the legacy estimate
and a suitable independent reference. At Level 2, retain the same scope and
add checks for the affected update order and intermediate state. For each
requirement record the reference role, evidence locator, origin and status.
The worksheet's example rows are marked `NOT_RUN`.

Read the [skill](skills/scientific-modernization/SKILL.md) and explicitly open
[the protocol](references/protocol.org). The optional Python 3.11+ standard-library
[planner](references/planner.org) hashes named inputs and prepares a plan; it
executes no model/test and grants no scientific, legal or publication approval.
After source review, run this fixture from the package root. It writes its
plan to a fresh location outside its source.

```sh
scratch_dir=$(mktemp -d) &&
  scratch_dir=$(cd "$scratch_dir" && pwd -P) &&
  python3 -B scripts/modernization.py plan --request assets/request.example.json --output "$scratch_dir/modernization-plan.json" &&
  TMPDIR="$scratch_dir" python3 -B -m unittest discover -s tests
```

Expect `PLANNED`, `executed=false`, `publication_approved=false` and the
selected `comment-accuracy` check in the fresh plan. For a symlink-prefix
or existing-output refusal, choose a fresh, physically resolved output path.

Use `check-reuse --receipt receipt.json --current current.json` for declared PASS
evidence identities. [Installation/removal](INSTALLATION.org) distinguishes
source catalog discovery from native installation. No hooks, automatic agents,
network, dependency downloads or services. Companion testing, audit, intake and
publication procedures retain their own responsibilities. Templates remain
independently runnable without this plugin. Tests demonstrate scoped contracts,
not full scientific validity or universal client behavior.

Org is Emacs org-mode plain text, readable in any editor. The headings
`*` / `**` correspond to Markdown `#` / `##`. Org uses `[[file:path][label]]`
for local links and `#+title:` for title metadata. Open linked sources explicitly. Project-owned generic code/docs use the [MIT license](LICENSE);
scientific originals and third-party rights keep their own terms. This local
preparation does not publish anything.

Version 0.1.1 rejects output names beneath configured excluded roots before output probes or writes. Output paths containing symbolic links are refused without following their targets; choose a direct path. Existing source/protected-root and no-overwrite checks still apply.

When preparing a release, report checks for the original behavior, added
capabilities and post-processing at their respective scopes. State which
component was ported when a solver still uses multiple languages.
[Publication evidence policy](references/verification.org#publication-evidence-scope)

## Deutsch

Teil von **Workbench (wb)** unter der Leitung von **Gunwoo Park**. Paket
`wb-scientific-modernization` 0.2.0. Das englische Org-Protokoll ist die
maßgebliche Verfahrensquelle. Die Übersetzungen werden manuell gepflegt.

Bestehenden wissenschaftlichen Code oder ein Modell unter Erhaltung des
wissenschaftlichen Vertrags in eine wiederverwendbare Vorlage überführen.
Kommentare, Struktur, Ein-/Ausgabe, Numerik und bewusste Modelländerungen werden
getrennt. Nur passende Prüfungen auswählen; unveränderte Nachweise anhand ihrer
Quell-, Eingabe-, Prüfkriteriums- und Umgebungsidentität wiederverwenden. Keine
vorgeschriebene Sprache, Klassenhierarchie oder Wiederholung von Experimenten.

- Die **Modernisierungsstufe (Modernization Level)** beschreibt, wie weit die
  Implementierung geändert wird.
- Der **vom Forschenden festgelegte Prüfumfang (User-defined Verification Scope)**
  legt Prüfgegenstände, Bedingungen, Referenzen und Akzeptanzkriterien fest.
- Die **Prüfnachweise (Verification Evidence)** halten fest, was geprüft wurde
  und wo die Ergebnisse stehen.

Die [Stufenfolge und kumulative Prüfmatrix (Englisch)](references/code-modernization.org)
verbindet die drei Verfahren. [Level 1 (Englisch)](references/modernization-level-1.org)
sichert Ausgangsstand und wissenschaftlichen Vertrag.
[Level 2 (Englisch)](references/modernization-level-2.org) erhält die Architektur
und prüft betroffene Operationen, Zustände und Reihenfolge.
[Level 3 (Englisch)](references/modernization-level-3.org) gestaltet ausgewählte
Komponenten für die wissenschaftliche Kopplung über mehrere Skalen neu
(**Scientific Composability for Multiscale Simulation**). Es erprobt einen
tatsächlichen Produzenten und Verbraucher, zum Beispiel mit einer validierten
Transporttabelle und geprüfter Interpolation. Eine spätere ML-Anbindung kann
denselben Vertrag nach eigener Validierung nutzen.

Die [Prüfmethodik (Englisch)](references/verification.org) unterscheidet
**Prüfung von Rechenoperationen oder Schnittstellen (Unit Verification)**, **Ergebnisprüfung (Result
Verification)** und **Prüfung physikalischer Größen (Physical Quantity
Verification)**. Für physikalische Größen werden der Regressionsvergleich mit
dem Original und die unabhängige physikalische Validierung getrennt belegt.
Zutreffende Anforderungen früherer Stufen gelten weiter. Nachweise werden nur
wiederverwendet, wenn sie den benannten Prüfumfang weiterhin abdecken.

### Praktischer Einstieg

Bei einer Diffusionsstudie kann dieselbe Trajektorie eine andere Steigung ergeben, wenn sich das Zeitfenster der Anpassung ändert. Gleichen Sie Zeitfenster und Zeiteinheit ab, bevor Sie die Abweichung dem neuen Löser zuschreiben.

Tragen Sie für ein fiktives Gleichgewichtsprojekt zur Brownschen Dynamik
eine ID für den Prüfumfang in das [Arbeitsblatt (Englisch)](assets/code-modernization-evaluation.org)
ein. Benennen Sie den ursprünglichen Löser, die abgeglichenen Bedingungen,
die Referenz und das Kriterium für jede Prüfung. Prüfen Sie in Level 1 eine
Positionsaktualisierung, reproduzieren Sie die ursprüngliche Zeitreihe und
vergleichen Sie die mittlere quadratische Verschiebung (MSD) mit dem
ursprünglichen Schätzwert und einer geeigneten unabhängigen Referenz. In Level 2
bleibt der Prüfumfang gleich. Ergänzen Sie Prüfungen der betroffenen
Aktualisierungsreihenfolge und Zwischenzustände. Notieren Sie je Anforderung
Referenzrolle, Nachweisort, Herkunft und Status. Für die Beispielzeilen steht
`NOT_RUN`.

Den [Skill (Englisch)](skills/scientific-modernization/SKILL.md) und ausdrücklich das
[Protokoll (Englisch)](references/protocol.org) lesen. Der optionale Python-3.11+-
[Planer (Englisch)](references/planner.org) verwendet nur die Standardbibliothek, hasht
benannte Eingaben und erstellt Pläne; er führt keine Modelle/Tests aus und
bestätigt weder Wissenschaft noch Rechte oder Veröffentlichung. Nach Quellprüfung
führen Sie das Beispiel im Paketverzeichnis aus. Es schreibt den Plan an
einen neuen Ort außerhalb der Eingabequelle.

```sh
scratch_dir=$(mktemp -d) &&
  scratch_dir=$(cd "$scratch_dir" && pwd -P) &&
  python3 -B scripts/modernization.py plan --request assets/request.example.json --output "$scratch_dir/modernization-plan.json" &&
  TMPDIR="$scratch_dir" python3 -B -m unittest discover -s tests
```

Im neuen Plan stehen `PLANNED`, `executed=false`, `publication_approved=false`
und die ausgewählte Prüfung `comment-accuracy`. Bei Ablehnung wegen eines
symbolischen Links oder einer vorhandenen Ausgabe wählen Sie einen neuen,
physisch aufgelösten Ausgabepfad.

`check-reuse --receipt receipt.json --current current.json` vergleicht deklarierte
PASS-Nachweise. [Installation/Entfernung (Englisch)](INSTALLATION.org) unterscheidet Katalog
und native Installation. Keine Hooks, automatischen Agenten, Netzwerkaufrufe,
Downloads oder Dienste. Test-, Audit-, Intake- und Publikationsverfahren behalten
ihre Zuständigkeit. Vorlagen laufen unabhängig vom Plugin. Tests belegen nur
geprüfte Verträge. Wissenschaftliche Gültigkeit und das Verhalten aller
Clients brauchen jeweils eigene Nachweise.

Org ist Klartext aus Emacs org-mode und in jedem Editor lesbar. Die Überschriften
`*` / `**` entsprechen Markdown `#` / `##`. `[[file:path][label]]` ist ein lokaler
Link und `#+title:` kennzeichnet den Titel. Öffnen Sie verlinkte Quellen ausdrücklich. Generischer projekteigener Code/Text steht unter der [MIT-Lizenz (Englisch)](LICENSE);
Originale und Fremdrechte behalten ihre Bedingungen. Lokale Vorbereitung ist
keine Veröffentlichung.

Version 0.1.1 verweigert Ausgaben unter konfigurierten ausgeschlossenen Verzeichnissen vor Dateisystemprüfungen oder Schreibzugriffen. Ausgabepfade mit symbolischen Links werden ohne Verfolgung des Ziels abgelehnt; einen direkten Pfad verwenden. Quellschutz und Überschreibschutz bleiben bestehen.

Für die Publikationsvorbereitung werden die geprüften Originalfunktionen,
Erweiterungen sowie die Auswertung mit ihrem jeweiligen Prüfbereich
dokumentiert. Bei einer teilweisen Portierung wird die übertragene
Komponente genannt.
[Nachweise für die Publikation (Englisch)](references/verification.org#publication-evidence-scope)

## 한국어

**Gunwoo Park**이 이끄는 **Workbench (wb)**의
`wb-scientific-modernization` 0.2.0 패키지입니다. 번역은 수동으로 관리하며
자세한 절차의 기준 문서는 영어 Org 프로토콜입니다.

기존 과학 코드, 모델의 과학적 계약을 보존하면서 재사용 템플릿을 만듭니다.
주석, 구조, 입출력, 수치 구현, 명시적 모델 변경을 구분하고 관련 검사만 선택합니다.
소스, 입력, 판정 기준, 환경이 같은 검증 결과를 재사용합니다. 언어, 클래스 구조나
반복 실험을 일괄 강제하지 않습니다.

- **현대화 수준(Modernization Level)**은 구현을 어디까지 바꾸는지 나타냅니다.
- **연구자 지정 검증 범위(User-defined Verification Scope)**는 검증 대상과
  적용 조건, 참조, 판정 기준을 정합니다.
- **검증 근거(Verification Evidence)**는 실제로 무엇을 확인했는지와 결과를
  어디에서 볼 수 있는지를 기록합니다.

[Level 순서와 누적 검증표(영문)](references/code-modernization.org)를 따릅니다.
[Level 1(영문)](references/modernization-level-1.org)은 기준선과 과학적 계약을
확립합니다. [Level 2(영문)](references/modernization-level-2.org)는 아키텍처를
유지하면서 영향받은 연산, 상태, 갱신 순서를 검증합니다.
[Level 3(영문)](references/modernization-level-3.org)은 여러 스케일의 모델을
연결할 수 있도록 필요한 컴포넌트를 재설계합니다(**Scientific Composability
for Multiscale Simulation**). 예를 들어 검증된 수송 물성표와 검증 범위 내의
보간값으로 실제 producer–consumer를 시험합니다. 향후 ML 연동은 별도 검증을
거쳐 같은 계약을 사용할 수 있습니다.

[검증 기준 문서(영문)](references/verification.org)는 **계산 단위 검증(Unit
Verification)**, **수치 결과 검증(Result Verification)**, **물리량 검증(Physical
Quantity Verification)**을 구분합니다. 물리량의 원본 대비 회귀 비교와 독립 물리
검증에는 각각의 참조를 기록합니다. 이전 Level의 적용 가능한 요구는 계승하고,
해당 범위에 여전히 유효한 근거는 재사용합니다.

### 사용 시작 예시

확산을 분석할 때 같은 궤적도 피팅 구간에 따라 기울기가 달라집니다. 차이의 원인을 새 솔버에서 찾기 전에 시간 구간과 단위를 맞추세요.

가상의 평형 브라운 동역학 연구에서 [평가 양식(영문)](assets/code-modernization-evaluation.org)에
검증 범위 ID를 하나 만들고 원본 솔버, 비교 조건, 참조와 판정 기준을 적습니다.
Level 1에서는 위치 갱신, 원본 시계열 재현, 평균제곱변위(MSD)의 원본 추정치
비교와 적절한 독립 참조 비교를 기록합니다. Level 2에서도 같은 범위를 유지하며
영향받은 갱신 순서와 중간 상태 검사를 추가합니다. 요구사항마다 참조의 역할,
근거 위치, 출처와 상태를 적습니다. 평가 양식의 예시 행 상태는 `NOT_RUN`입니다.

[스킬(영문)](skills/scientific-modernization/SKILL.md)과
[프로토콜(영문)](references/protocol.org)을 명시적으로 읽으세요. 선택적 Python 3.11+
표준 라이브러리 [계획 도구 명세(영문)](references/planner.org)는 지정 파일의 해시와 계획만
만듭니다. 모델, 테스트를 실행하거나 과학, 법률, 공개 승인을 판정하지 않습니다.
소스 검토 후 패키지 루트에서 실행하세요. 예제는 입력 위치 밖의 새 파일에
계획을 기록합니다.

```sh
scratch_dir=$(mktemp -d) &&
  scratch_dir=$(cd "$scratch_dir" && pwd -P) &&
  python3 -B scripts/modernization.py plan --request assets/request.example.json --output "$scratch_dir/modernization-plan.json" &&
  TMPDIR="$scratch_dir" python3 -B -m unittest discover -s tests
```

새 계획에는 `PLANNED`, `executed=false`, `publication_approved=false`와
선택한 `comment-accuracy` 검사가 표시됩니다. 심볼릭 링크나 기존 출력 때문에
거부되면 링크를 해소한 새 출력 경로를 사용하세요.

`check-reuse --receipt receipt.json --current current.json`은 선언된 PASS 근거의
동일성을 비교합니다. [설치·제거(영문)](INSTALLATION.org)는 소스 카탈로그 등록과 네이티브
설치를 구분합니다. 훅, 자동 에이전트, 네트워크, 다운로드, 서비스를 추가하지 않습니다.
검사, 감사, 보안 검토, 출판 절차는 기존 담당을 유지하고, 템플릿은 이 플러그인 없이
실행됩니다. 테스트는 확인한 동작 계약의 근거입니다. 과학적 타당성과 모든 클라이언트의
동작에는 각각 별도의 근거가 필요합니다.

Org는 Emacs org-mode의 일반 텍스트이며 어느 편집기에서나 읽을 수 있습니다.
`*` / `**`는 Markdown `#` / `##`에 대응합니다. `[[file:path][label]]`는 로컬
링크, `#+title:`은 제목 정보입니다. 연결된 문서는 직접 열어 읽습니다. 프로젝트 소유 범용 코드, 문서에는 [MIT 라이선스(영문)](LICENSE)를
적용하고 과학 원본, 제3자 권리는 유지합니다. 로컬 준비는 공개 배포가 아닙니다.

0.1.1은 제외 경로 안의 출력을 파일시스템 조회나 쓰기 전에 거부합니다. 출력 경로에 심볼릭 링크가 있으면 대상 경로를 따라가지 않고 거부하므로 실제 경로를 지정하세요. 기존 원본 보호와 덮어쓰기 거부도 유지합니다.

공개 준비 문서에는 기존 기능, 추가 개발과 후처리의 검증 범위를 각각 기록합니다.
일부 루틴만 다른 언어로 옮긴 경우 해당 루틴을 명시합니다.
[공개 문서의 검증 근거 기준(영문)](references/verification.org#publication-evidence-scope)

## Author and project information · Autor und Projekt · 저자와 프로젝트

Gunwoo Park directs Workbench (wb). The author and AI-assistance record is
maintained with the method. [Project and generation details](references/protocol.org#ai-generation-details)

Gunwoo Park leitet Workbench (wb). Das Protokoll dokumentiert die Urheberschaft
und den KI-Einsatz. [Projekt- und Generierungsangaben (Englisch)](references/protocol.org#ai-generation-details)

Gunwoo Park이 Workbench (wb)를 이끌며, 프로토콜에 저자 정보와 AI 지원 범위를
기록합니다. [프로젝트 및 AI 지원 기록(영문)](references/protocol.org#ai-generation-details)
