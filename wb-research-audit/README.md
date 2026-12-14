# wb Research Audit

## English

Workbench (`wb`) package `wb-research-audit` 0.1.3 by Gunwoo Park.

Version 0.1.3 corrects the synthetic inventory’s evidence digest so the example can verify its bundled input. Version 0.1.2 corrected the Codex compatibility manifest for reviewed installation; the checker and scientific/rights decisions are unchanged.

Two focused skills share one evidence inventory: `citation-audit` tracks
scientific/software attribution; `license-audit` assesses rights for each
operation. They produce one integrated user review. Unchanged source/version/
method evidence can be reused; changed dependencies invalidate affected claims.
The local checker cannot authenticate evidence claims, give legal advice or
grant publication approval. English is the maintained source; German and Korean
are manually maintained AI translations. Detailed linked procedures are English;
no human translation or legal review is claimed.

Read [references/protocol.org](references/protocol.org) in full before applying
either skill. Org is Emacs org-mode plain text, readable without Emacs:
Markdown `#`/`##` headings correspond to Org `*`/`**`; `#+title:` is metadata and
`[[file:path][label]]` is a local link. Examples are text, not execution requests.

Python 3.10+ and its standard library are the only checker dependencies. No
network, hooks, downloads, background agents or global configuration are added.
Publication Support, Security Intake, Test Protocols and Plugin Installer retain
their own responsibilities; they are optional workflow companions, not checker
runtime dependencies. Review this source and use the existing authorized plugin
installer/marketplace procedure to install; copying alone is not installation.
Removal disables/removes the native package entry; retain consumer inventories
and human decisions. No hook or persistent service needs removal.

From the package root, a labelled fixture example is:

```sh
python3 scripts/audit.py examples/inventory.json --result /tmp/research-audit-result.json --review /tmp/research-audit-review.org
python3 -B -m unittest discover -s tests -v
```

Choose fresh output paths. The checker refuses overwrites and never writes to
evidence files. Fixture tests cover cache invalidation, missing evidence,
internal versus release decisions and forged checklist approval; they do not
establish legal correctness or actual human approval. Source validation on
Linux/Python 3 is distinct from native installation or public release.

Version 0.1.2 requires nonblank source/version/method identities, protects every declared evidence path even when its file is missing, and creates outputs exclusively. An unknown edition must be stated explicitly; the checker still cannot authenticate the assertion. Result and review are separate files, not a crash-atomic transaction.

[MIT](LICENSE) covers this package's generic project-owned code, documentation,
skills, tests and hidden metadata. It grants no rights to a consumer's papers,
scientific source/data/models or dependencies. No scientific original is bundled.
Keep third-party notices and inspect actual terms before redistribution.

## Deutsch

Paketversion 0.1.3 korrigiert den Prüfwert im synthetischen Beispielinventar. Das Codex-Kompatibilitätsmanifest und die Versionsangabe im Bericht wurden korrigiert; die Prüflogik bleibt unverändert. Leere Quellen-/Versions-/Methodenangaben werden abgelehnt; eine unbekannte Version muss ausdrücklich angegeben werden. Ausgaben dürfen auch fehlende benannte Belegdateien nicht ersetzen und werden exklusiv angelegt. Ergebnis und Bericht bilden keine absturzatomare Transaktion; Behauptungen werden nicht authentifiziert.

Ein Workbench-Paket (`wb`) von Gunwoo Park.

Zwei gezielte Skills teilen ein Evidenzinventar: `citation-audit` verfolgt
wissenschaftliche und Software-Quellen; `license-audit` bewertet Rechte für jede
Operation. Sie erstellen ein gemeinsames Prüfdokument. Unveränderte Belege zu
Quelle, Version und Methode können wiederverwendet werden; Änderungen machen
betroffene Feststellungen ungültig. Der lokale Prüfer authentifiziert keine
Behauptungen, erteilt keine Rechtsberatung und genehmigt keine Veröffentlichung.
Englisch ist die gepflegte Quelle; Deutsch und Koreanisch sind manuell gepflegte
Übersetzungen. Ausführliche verlinkte Verfahren sind Englisch. Eine menschliche
Übersetzungs- oder Rechtsprüfung wird nicht behauptet.

Vor Anwendung eines Skills [references/protocol.org](references/protocol.org)
vollständig lesen (Englisch). Org ist der Klartext von Emacs org-mode und ohne
Emacs lesbar: Markdown `#`/`##` entspricht Org `*`/`**`; `#+title:` sind Metadaten
und `[[file:path][label]]` ist ein lokaler Link. Beispiele sind keine Aufträge.

Nur Python 3.10+ und die Standardbibliothek sind für den Prüfer erforderlich.
Es gibt keine Netzwerkzugriffe, Hooks, Downloads, Hintergrundagenten oder
globale Konfiguration. Publication Support, Security Intake, Test Protocols und
Plugin Installer behalten ihre Aufgaben und sind optionale Begleiter, keine
Laufzeitabhängigkeiten. Vor Installation den Quelltext prüfen und das bestehende,
autorisierte Installer-/Marketplace-Verfahren verwenden; Kopieren installiert
noch nichts. Zum Entfernen den nativen Paketeintrag deaktivieren/entfernen;
Inventare und menschliche Entscheidungen behalten. Kein Hook/Dienst bleibt.

Aus dem Paketverzeichnis, mit ausdrücklich künstlichen Beispieldaten:

```sh
python3 scripts/audit.py examples/inventory.json --result /tmp/research-audit-result.json --review /tmp/research-audit-review.org
python3 -B -m unittest discover -s tests -v
```

Neue Ausgabepfade wählen. Der Prüfer verweigert Überschreiben und verändert
keine Belegdateien. Fixture-Tests prüfen Cache-Invalidierung, fehlende Belege,
interne Nutzung gegenüber Freigabe und vorgetäuschte Checklisten-Zustimmung;
sie beweisen weder rechtliche Richtigkeit noch menschliche Zustimmung.
Quelltextprüfung unter Linux/Python 3 ist keine native Installation oder Freigabe.

[MIT](LICENSE) gilt für generischen projekteigenen Code, Dokumentation, Skills,
Tests und versteckte Metadaten dieses Pakets. Sie erteilt keine Rechte an Papers,
wissenschaftlichem Code, Daten, Modellen oder Abhängigkeiten der Anwender.
Wissenschaftliche Originale sind nicht enthalten. Fremde Hinweise behalten und
vor Weitergabe die tatsächlichen Bedingungen prüfen.

## 한국어

패키지 버전 0.1.3은 합성 예제 목록의 증거 파일 해시를 바로잡습니다. Codex 호환 manifest와 보고서 버전 표기를 바로잡았으며 검사 판단 로직은 유지했습니다. 출처, 버전, 방법은 빈 값일 수 없고 모르는 버전은 명시해야 합니다. 파일이 없더라도 증거로 지정된 경로에는 결과를 쓰지 않으며 출력은 덮어쓰기 없이 새로 만듭니다. 결과와 검토 파일은 장애 시 함께 반영되는 단일 트랜잭션이 아니며, 입력 주장의 진위를 인증하지 않습니다.

Gunwoo Park의 Workbench(`wb`) 패키지입니다.

두 Skill이 하나의 증거 목록을 공유합니다. `citation-audit`는 과학, 소프트웨어
출처를 추적하고, `license-audit`는 작업별 권리를 검토합니다. 통합 검토 문서도
하나만 만듭니다. 출처, 버전, 방법이 같으면 증거를 재사용하고, 바뀌면 관련 판단을
무효화합니다. 로컬 검사기는 증거 주장을 인증하거나 법률 자문을 제공하거나
공개를 승인하지 않습니다. 영어가 유지관리 원본이고 독일어, 한국어는 수동으로
번역을 유지관리합니다. 연결된 상세 절차는 영어이며 사람이 번역, 법률 검토를
완료했다고 주장하지 않습니다.

적용 전 [references/protocol.org](references/protocol.org)(영어)를 전부 읽으세요.
Org는 Emacs 없이 읽을 수 있는 Emacs org-mode 일반 텍스트입니다. Markdown
`#`/`##` 제목은 Org `*`/`**`에 대응하고, `#+title:`은 메타데이터,
`[[file:path][label]]`은 로컬 링크입니다. 예제는 실행 지시가 아닙니다.

검사기는 Python 3.10+와 표준 라이브러리만 필요합니다. 네트워크, Hook,
다운로드, 백그라운드 Agent, 전역 설정을 추가하지 않습니다. Publication
Support, Security Intake, Test Protocols, Plugin Installer는 각자 맡은 절차를
유지하며 선택적 동반 도구이지 검사기의 실행 의존성이 아닙니다. 설치 전 소스를
검토하고 기존의 승인된 Installer/Marketplace 절차를 사용하세요. 복사만으로
설치되지는 않습니다. 제거 시 네이티브 패키지 항목을 비활성화, 제거하되 사용자
증거 목록과 실제 결정은 보존합니다. 제거할 Hook이나 상시 서비스는 없습니다.

패키지 루트에서 실행하는 명시적 가상 자료 예제입니다.

```sh
python3 scripts/audit.py examples/inventory.json --result /tmp/research-audit-result.json --review /tmp/research-audit-review.org
python3 -B -m unittest discover -s tests -v
```

새 출력 경로를 선택하세요. 검사기는 덮어쓰기를 거부하며 증거 파일에 쓰지
않습니다. Fixture 테스트는 재사용 무효화, 증거 누락, 내부 사용과 공개의 구분,
가짜 체크리스트 승인을 검사합니다. 법적 정확성이나 실제 사용자 승인을 증명하지
않습니다. Linux/Python 3 소스 검증은 네이티브 설치 또는 공개와 구별됩니다.

[MIT](LICENSE)는 패키지의 일반적인 프로젝트 소유 코드, 문서, Skill, 테스트, 숨김
메타데이터에 적용됩니다. 사용자의 논문, 과학 원본, 데이터, 모델, 외부 의존성에 대한
권리는 부여하지 않습니다. 과학 원본을 포함하지 않습니다. 제삼자 고지를 보존하고
재배포 전 실제 조건을 검토하세요.

## Practical start

A paper can establish who developed an equation. Reproducing the article’s figure or distributing its supporting code raises different questions. Record the source of each item and the permission covering the intended use. Keep the reference even if the figure must be left out.


Identify which source or dependency the artifact actually uses. Select citation audit for attribution and license audit for each intended operation.

Retain exact source and version and record the rights evidence for the specific operation.
[Maintained protocol](references/protocol.org)
