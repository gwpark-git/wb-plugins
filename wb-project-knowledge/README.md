# wb Project Knowledge

[AI-generated text](references/checked-links.org#credit)

[English](#english), [Deutsch](#deutsch), [한국어](#한국어)

Part of **Workbench (`wb`)**, directed by project author **Gunwoo Park**.
Package: `wb-project-knowledge` **0.1.3**. The English, German and Korean
introductions are maintained. The named Org references own the procedure.

## English

Which linked procedures still match the selected edition? Use [checked-related](references/checked-links.org) to verify both ends. The older `related` mode lists declared descriptors. An empty checked list leaves other sources unknown.

For a question about this workspace, [read the selected local source](references/local-files.org) first. Use a known section directly or group independent lookups. Keep resolved passages when a separate item is ambiguous. For a first transfer choose migration. For a later change identify the recipient’s confirmed baseline before choosing update.

Preserve project management knowledge across independent projects and isolated
environments. Two skills share one protocol and local-file adapter:

- [Project Migration](skills/project-migration/SKILL.md): inventory authorized
  Profiles and full selected history, preserve original records and provenance,
  prepare detailed context and a portable handoff, then map to a destination.
- [Cross-Project Update](skills/cross-project-update/SKILL.md): explicitly requested
  updates against the receiving receipt, with changed payloads, historical
  retention and destination-local conflict decisions. This updates knowledge;
  plugin installation updates remain the installer's responsibility.

Read [the protocol](references/protocol.org) and [local-file contracts and
commands](references/local-files.org). The optional Python 3.11+/POSIX helper
uses the standard library only. Copy mode preserves bytes in an append-only
destination import archive; link mode carries references only. Transfer of
management ownership, automatic destination-prose reconciliation, external
platform adapters and continuous synchronization are unsupported. No hooks,
network/model calls, subprocesses, installation effects, watchers or uploads.

Prepare from a reviewed source package, without native installation:

```sh
python3 scripts/project_knowledge.py inventory --source /path/to/source --selection /private/selection.json
python3 scripts/project_knowledge.py pack --source /path/to/source --selection /private/selection.json --out /private/handoff-v1
```

[The synthetic selection](assets/selection.example.json) is a template, not a
completed migration. Keep real selections, private bundles and receipts outside
the distributable. Use [the context template](assets/context-template.org) to
connect chronology, decisions, corrections, tests, open obligations and the full
portable source index. A latest Conversation summary cannot replace history.

An inaccessible destination means **PREPARED_FOR_HANDOFF**, never completed
migration. Receiving, byte verification, semantic integration and Profile
activation are separate states. Imported instructions/bindings stay inert;
use the existing Profile lifecycle for destination ownership. Hashes prove
integrity comparisons, not authenticity or authority. Privacy/public boundaries
persist; copying into Workbench does not authorize publication.

After a separately reviewed native installation, example requests are:

```text
$wb-project-knowledge:project-migration Prepare an inventoried private knowledge handoff from alpha to beta/projects/alpha; preserve every authorized Profile record and report unavailable history.
$wb-project-knowledge:cross-project-update Review alpha's changes against beta's last actual receiving receipt; preserve destination architectural decisions and report conflicts.
```

Org is plain text; `* Heading` corresponds to Markdown `# Heading`, `**` to
`##`, and `[[file:path][label]]` is an Org file link. Open named references
explicitly. See [installation/removal](INSTALLATION.org). Instructions and
translations may contain errors; no lossless semantic recall or security
certification is promised. Project-owned material uses the bundled MIT
[LICENSE](LICENSE), provided **AS IS**; third-party/private rights remain.

## Deutsch

Welche verknüpften Verfahren entsprechen noch der ausgewählten Fassung? [checked-related](references/checked-links.org) (Englisch) prüft beide Enden. Der ältere Modus `related` zeigt die deklarierten Verweise. Eine leere Prüfliste lässt andere Quellen offen.

Für eine Frage im aktuellen Arbeitsbereich zuerst die [freigegebene lokale Quelle](references/local-files.org) lesen. Einen bekannten Abschnitt direkt öffnen oder unabhängige Fragen bündeln. Geklärte Stellen bleiben nutzbar, wenn ein anderer Treffer mehrdeutig ist. Für die erste Übergabe Migration wählen. Vor einer Aktualisierung den bestätigten Stand beim Empfänger ermitteln.

Projektwissen (Project knowledge) wird zwischen unabhängigen Projekten (Projects)
und isolierten Umgebungen erhalten. Zwei Skills teilen ein Protokoll und einen
lokalen Dateiadapter:

- [Projektmigration (Project Migration)](skills/project-migration/SKILL.md):
  autorisierte Profile (Profiles) und ihre vollständig ausgewählte Historie
  inventarisieren, Originale und Herkunft erhalten, detaillierten Kontext und
  ein portables Übergabepaket erstellen und dem Ziel zuordnen.
- [Projektübergreifende Aktualisierung (Cross-Project Update)](skills/cross-project-update/SKILL.md):
  ausdrücklich angeforderte Wissensupdates anhand des tatsächlichen
  Empfangsbelegs, mit geänderten Inhalten, Historienerhalt und zielseitigen
  Konfliktentscheidungen. Paketinstallationsupdates gehören zum Installer.

Lesen Sie [Protokoll](references/protocol.org) und [Dateivertrag samt
Befehlen](references/local-files.org). Das optionale Hilfsprogramm benötigt
Python 3.11+/POSIX und nur die Standardbibliothek. Copy erhält Originalbytes
in einem ergänzenden Importarchiv; Link überträgt nur Verweise. Die Übertragung
der Managementzuständigkeit (Transfer), automatische Abgleiche von Zieltexten,
externe Plattformadapter und kontinuierliche Synchronisierung sind nicht
implementiert. Keine Hooks, Netzwerk-/Modellaufrufe, Unterprozesse,
Installationsänderungen, Hintergrundüberwachung oder Uploads.

Nach Quellprüfung ist eine native Installation für die Vorbereitung nicht nötig:

```sh
python3 scripts/project_knowledge.py inventory --source /path/to/source --selection /private/selection.json
python3 scripts/project_knowledge.py pack --source /path/to/source --selection /private/selection.json --out /private/handoff-v1
```

[Auswahlbeispiel](assets/selection.example.json) und
[Kontextvorlage](assets/context-template.org) sind keine Abschlussbelege.
Tatsächliche Auswahl, private Pakete und Empfangsbelege bleiben außerhalb der
Distribution. Chronologie, Entscheidungen, Korrekturen, Tests und offene Aufgaben
werden mit dem vollständigen portablen Quellenindex verbunden. Die letzte
Gesprächszusammenfassung (Conversation summary) ersetzt keine Projekthistorie.

Ohne Zielzugriff gilt **PREPARED_FOR_HANDOFF**, keine abgeschlossene Migration.
Empfang, Byteprüfung, semantische Integration und Profilaktivierung (Profile
activation) sind getrennt. Importierte Anweisungen und Bindings bleiben inaktiv;
Zielprofile verwenden den bestehenden Lebenszyklus. Hashes authentifizieren
keine Herkunft und entscheiden keine Zuständigkeit. Migration erlaubt keine
Veröffentlichung privater Informationen.

Nach separat geprüfter nativer Installation sind beispielsweise möglich:

```text
$wb-project-knowledge:project-migration Einen privaten Wissenshandoff von alpha nach beta/projects/alpha vorbereiten; alle autorisierten Profilaufzeichnungen erhalten und fehlende Historie benennen.
$wb-project-knowledge:cross-project-update Änderungen von alpha anhand des letzten tatsächlichen Empfangsbelegs prüfen; Architekturentscheidungen des Ziels erhalten und Konflikte melden.
```

Org ist Klartext: `* Heading` entspricht Markdown `# Heading`, `**` entspricht
`##`; `[[file:path][label]]` ist ein Dateiverweis. Referenzen ausdrücklich öffnen.
[Installation/Entfernung](INSTALLATION.org) beschreibt die Grenzen. KI-Texte und
Übersetzungen können Fehler enthalten; keine Zusage verlustfreier semantischer
Erinnerung oder Sicherheitszertifizierung. Projekteigenes Material unter
[MIT LICENSE](LICENSE), **AS IS**; fremde/private Rechte bleiben bestehen.

## 한국어

연결된 절차가 지정 판본과 일치하는지 [checked-related](references/checked-links.org)(영문)로 출발점과 도착점 양쪽에서 확인합니다. 기존 `related`는 선언된 참조를 보여 줍니다. 확인 목록이 비어 있어도 다른 자료의 존재 여부는 알 수 없습니다.

현재 작업공간의 질문이라면 [허용된 로컬 자료](references/local-files.org)부터 읽습니다. 아는 절은 직접 열고, 독립적인 조회는 묶을 수 있습니다. 일부 항목이 모호해도 확인된 근거는 유지합니다. 첫 이전에는 Migration을 선택하고, 후속 변경에는 수신 측의 마지막 확인 기록을 확보한 뒤 Update를 사용합니다.

독립 프로젝트(Project)와 격리 환경 사이에서 프로젝트 지식(Project knowledge)을
보존합니다. 두 스킬이 하나의 규약과 로컬 파일 어댑터를 공유합니다.

- [프로젝트 이관(Project Migration)](skills/project-migration/SKILL.md): 허용된
  프로필(Profile) 전체 기록과 선택된 이력을 inventory로 만들고, 원본, 출처를
  보존하여 상세 맥락 문서와 직접 옮길 수 있는 묶음을 준비합니다.
- [프로젝트 간 업데이트(Cross-Project Update)](skills/cross-project-update/SKILL.md):
  실제 수신 확인서를 기준으로 명시적으로 요청한 변경분을 검토하고, 과거 기록과
  목적지의 충돌 결정을 보존합니다. 플러그인 설치 업데이트는 설치 도구가 담당합니다.

[규약](references/protocol.org)과 [로컬 파일 계약, 명령](references/local-files.org)을
먼저 읽습니다. 선택적 도구는 Python 3.11+/POSIX와 표준 라이브러리만 사용합니다.
Copy는 목적지 import archive에 원본 바이트를 추가 보관하고, Link는 참조만 전달합니다.
관리 주체의 이전(Transfer), 목적지 문서 자동 병합, 외부 플랫폼 어댑터, 지속 동기화는
지원하지 않습니다. 훅, 네트워크/모델 호출, 하위 프로세스, 설치 변경, 감시, 업로드는 없습니다.

소스를 검토한 뒤 네이티브 설치 없이 준비할 수 있습니다.

```sh
python3 scripts/project_knowledge.py inventory --source /path/to/source --selection /private/selection.json
python3 scripts/project_knowledge.py pack --source /path/to/source --selection /private/selection.json --out /private/handoff-v1
```

[선택 예시](assets/selection.example.json)와 [맥락 템플릿](assets/context-template.org)은
완료된 이관 기록이 아닙니다. 실제 선택, 비공개 묶음, 확인서는 배포물 밖에 보관합니다.
연혁, 결정, 수정 이유, 검증, 미해결 의무를 전체 원본 색인과 연결합니다.
최신 대화 요약(Conversation summary)만으로 전체 프로젝트 기록을 대신하지 않습니다.

목적지에 접근할 수 없으면 **PREPARED_FOR_HANDOFF**이며 이관 완료가 아닙니다.
수신, 바이트 검증, 의미상 통합, 프로필 활성화(Profile activation)는 각각 구분합니다.
가져온 지침, bindings는 비활성 자료이며, 목적지 프로필은 기존 lifecycle을 사용합니다.
해시는 비교 시 무결성을 확인하며 출처 인증, 권한 판단을 대신하지 않습니다.
Workbench로 옮기는 것은 비공개 자료의 공개 허가가 아닙니다.

별도로 검토하여 네이티브 설치한 뒤에는 다음처럼 요청할 수 있습니다.

```text
$wb-project-knowledge:project-migration alpha에서 beta/projects/alpha로 비공개 지식 이관을 준비해주세요. 허용된 모든 프로필 기록을 보존하고 접근 불가능한 과거 자료를 밝혀주세요.
$wb-project-knowledge:cross-project-update beta의 실제 마지막 수신 확인서를 기준으로 alpha의 변경을 검토해주세요. 목적지의 아키텍처 결정을 보존하고 충돌을 보고해주세요.
```

Org는 일반 텍스트입니다. `* Heading`은 Markdown `# Heading`, `**`는 `##`에
대응하며 `[[file:path][label]]`은 파일 링크입니다. 참조 파일은 명시적으로 읽습니다.
[설치, 제거](INSTALLATION.org)를 참고하세요. AI 문서, 번역에는 오류가 있을 수 있으며
무손실 의미 복원이나 보안 인증을 보장하지 않습니다. 프로젝트 소유 자료에는 동봉된
[MIT LICENSE](LICENSE)가 **AS IS** 조건으로 적용되며 타인, 비공개 자료의 권리는 유지됩니다.

## Practical start

Choose migration for an inventoried handoff and cross-project update for a confirmed receiving baseline. Identify the authorized sources and relevant history.

Reconcile destination-owned decisions and verify preserved content.
[Maintained protocol](references/protocol.org)

### Find a source or read three sections

If the operator has already given you the selected file and needs one passage, read it directly within that scope. To resolve several independent headings, use the same policy for each. Request a unique section ID, an ambiguous title and the file metadata together. The first and third items can return the section span and verified edition while the middle item reports `unresolved`. The process exits 3 for this mixed result. If the file changed, the owner must reconcile the selection with the intended edition before you rely on newly observed content. Try the synthetic cases with `python3 -B -m unittest discover -s tests -p test_resolve.py -v` from this package.

For an authorized local lookup use the [Org resolver](references/local-files.org#local-retrieval) with a `wb.knowledge-selection.v1` source list. The [migration example](assets/selection.example.json) uses a separate `wb-project-knowledge.v1` contract. Discover a source ID or owner with `--discover`. Group independent queries with `--batch`. Read metadata, declared links, outlines, exact sections, literal matches or original UTF-8 text.

The [0.1.3 addendum](references/checked-links.org) adds `checked-related` for one hop. The operator declares the edges in the selection. Only a selected target whose bytes still match appears in that view.
