# wb FEM Model Extraction

## English

Recover an evidence-backed mathematical specification before rebuilding a legacy
FEM model. Read the [procedure](references/protocol.org) and invoke the focused
`fem-model-extraction` skill. It distinguishes recovered equations, an executed
open-source solver and quantitative original-result agreement.

Python 3.11+ stdlib is the only helper dependency. Run from this package:

```sh
python3 scripts/model_spec.py inspect /path/to/model.mph --output /isolated/new-metadata.json
python3 scripts/model_spec.py check /path/to/model-spec.json --require-executable
python3 -B -m unittest discover -s tests -v
```

The input's parent directory is protected by default: output inside it is
rejected. Set `--protected-root /path/to/protected-input-tree` to protect a wider
existing tree containing the input. Select an output outside that tree; an
existing output is never overwritten.

The bounded helper reads selected ZIP/XML metadata and never evaluates model
expressions or binary solutions. A non-ZIP file produces an explicit opaque
result. Full COMSOL exports/API and the chosen open-source solver remain separate
dependencies of a specific reconstruction. Metadata inspection is not COMSOL
execution or proof of publication identity. See the procedure for schema/status
requirements, limits and failure boundaries.

Matching portable and `.codex-plugin` manifests are included. Copy this whole
directory including hidden manifest, license and notices, then use your client's
supported plugin installation workflow after reviewing it. No setup script,
hook, model service, network request or automatic installation is added. Removal
removes only the client registration/package copy and preserves consumer records.
This source package has been locally tested on Linux/Python; fresh native runtime
installation is a separate verification state.

MIT applies to this generic package; original research files and solver libraries
retain their terms. See [NOTICE](NOTICE.md). Citation, legal review, security and
test methods stay with the consumer's selected owners and are not duplicated here.

Gunwoo Park directed the project. Performed checks are scoped evidence and do
not establish line-by-line review or scientific certification.

## Deutsch

wb FEM Model Extraction gehört zu Agentic Workbench (wb), geleitet von Gunwoo
Park. Das Paket rekonstruiert eine quellenbelegte mathematische Spezifikation,
bevor ein altes FEM-Modell neu implementiert wird. Die ausführliche
[Verfahrensbeschreibung in Englisch](references/protocol.org) und der Skill
`fem-model-extraction` unterscheiden wiedergewonnene Gleichungen, einen tatsächlich
ausgeführten offenen Solver und quantitative Übereinstimmung mit Originaldaten.

Der Helfer benötigt nur die Python-Standardbibliothek ab Python 3.11. Im Paket:

```sh
python3 scripts/model_spec.py inspect /path/to/model.mph --output /isolated/new-metadata.json
python3 scripts/model_spec.py check /path/to/model-spec.json --require-executable
python3 -B -m unittest discover -s tests -v
```

Standardmäßig ist das Elternverzeichnis der Eingabe geschützt; eine Ausgabe
darin wird abgewiesen. Mit `--protected-root /path/to/protected-input-tree`
schützen Sie einen größeren vorhandenen Baum, der die Eingabe enthält. Die
Ausgabe muss außerhalb liegen; bestehende Ausgaben werden nie überschrieben.

Er liest begrenzte ZIP/XML-Metadaten und wertet weder Modellausdrücke noch binäre
Lösungen aus. Eine Datei ohne ZIP-Format wird ausdrücklich als undurchsichtig
gemeldet. Unterstützte COMSOL-Exporte/API und der gewählte offene Solver sind
separate Anforderungen einer konkreten Rekonstruktion. Metadatenprüfung bedeutet
weder COMSOL-Ausführung noch Nachweis der Publikationsidentität. Das englische
Verfahren erläutert Schema, Status, Grenzen und Abbruchbedingungen.

Portable und `.codex-plugin`-Manifeste stimmen überein. Kopieren Sie das ganze
Verzeichnis mit verstecktem Manifest, Lizenz und Hinweisen und verwenden Sie
nach Prüfung den unterstützten Installationsweg Ihres Clients. Es werden keine
Setup-Skripte, Hooks, Netzwerkaufrufe, Modelldienste oder automatischen Installationen
hinzugefügt. Beim Entfernen werden nur Client-Registrierung/Paketkopie entfernt;
eigene Arbeitsnachweise bleiben erhalten. Lokal auf Linux/Python geprüft;
native Installation und Prüfung in einer frischen Laufzeit sind separate Zustände.
Lokale Vorbereitung bedeutet keine Veröffentlichung.

MIT gilt für dieses generische Paket. Wissenschaftliche Originaldateien und
Solverbibliotheken behalten ihre Bedingungen. Siehe [NOTICE](NOTICE.md).
Zitation, Lizenzprüfung, Sicherheit und Testmethodik bleiben bei den vom Nutzer
gewählten Verfahren. Gunwoo Parks Projektleitung und die durchgeführten Prüfungen
belegen keine menschliche Einzelprüfung oder wissenschaftliche Zertifizierung.

## 한국어

Gunwoo Park이 이끄는 Agentic Workbench (wb)의 FEM Model Extraction은 기존
FEM 모델을 다시 구현하기 전에 출처가 확인되는 수학적 명세를 만듭니다.
[영문 상세 절차](references/protocol.org)와 `fem-model-extraction` 스킬은
복구한 방정식, 실제 실행한 오픈소스 solver, 원본 결과와의 정량 비교를
구분합니다.

보조 도구는 Python 3.11 이상 표준 라이브러리만 사용합니다. 패키지 폴더에서:

```sh
python3 scripts/model_spec.py inspect /path/to/model.mph --output /isolated/new-metadata.json
python3 scripts/model_spec.py check /path/to/model-spec.json --require-executable
python3 -B -m unittest discover -s tests -v
```

기본 보호 범위는 입력 파일의 부모 폴더이며 그 안의 출력 생성은 거부합니다.
더 넓은 기존 입력 트리는 `--protected-root /path/to/protected-input-tree`로
지정할 수 있으며 입력 파일을 포함해야 합니다. 출력은 보호 트리 밖으로
지정하고, 기존 출력 파일은 덮어쓰지 않습니다.

읽는 범위를 제한한 ZIP/XML 메타데이터를 확인하며 모델 수식이나 바이너리
해를 실행, 해석하지 않습니다. ZIP이 아닌 파일은 내부를 해석할 수 없다는
결과를 명시합니다. 지원되는 COMSOL export/API와 실제 재구현에 사용할 solver는
별도 요구사항입니다. 메타데이터 확인은 COMSOL 실행이나 최종 논문 모델의
동일성 확인을 뜻하지 않습니다. 스키마, 상태 구분, 한계와 중단 경계는 영문
상세 절차에 있습니다.

portable 및 `.codex-plugin` manifest의 이름과 버전은 일치합니다. 숨김 manifest,
LICENSE와 고지를 포함해 폴더 전체를 복사한 뒤 검토하고 해당 client가 지원하는
설치 절차를 사용합니다. 이 패키지는 setup script, hook, 네트워크 요청, model
service나 자동 설치를 추가하지 않습니다. 제거할 때는 client 등록과 패키지
사본만 제거하고 소비자 기록은 보존합니다. Linux/Python에서 로컬 확인했으며,
새 runtime의 native 설치, 검증과 실제 공개는 별도 상태입니다.

MIT는 이 일반 절차 패키지에 적용됩니다. 연구 원본과 solver 라이브러리의
권리는 각각 유지됩니다. [NOTICE](NOTICE.md)를 참고하십시오. 인용, 라이선스,
보안, 테스트 일반 절차는 소비자가 선택한 소유 절차를 사용합니다. Gunwoo Park의
프로젝트 지시와 수행한 확인은 사람의 행별 검토나 과학적 인증을 입증하지 않습니다.

## Practical start

A labelled boundary in a mesh gives its location. To reconstruct a pressure condition you also need its type, value, units and reference. If only a screenshot survives, cite the label, flag the condition as unresolved and seek the corresponding input or export. A converging substitute would test an assumed model.


Choose an authorized legacy source and supported exports. Inventory geometry, materials, conditions, mesh and analysis settings where evidence exists.

Label observed, inferred and unavailable fields separately. Use the model specification as the starting point for later reconstruction.
[Maintained protocol](references/protocol.org)
