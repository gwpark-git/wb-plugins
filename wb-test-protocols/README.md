# wb Test Protocols

[English](#english), [Deutsch](#deutsch), [한국어](#한국어)

Part of **Workbench (`wb`)**, directed by project author **Gunwoo Park**.
Package: `wb-test-protocols` **0.1.5**. The translations are maintained manually.
The named Org references own the procedure.

The 0.1.1 revision introduced guidance on [composed-workflow evidence](references/protocol.org).
Observe the requested effect through its normal entry point and record the
scope of each scripted, local and live test. The checker and evidence schema
retain their current contracts.

## English

Start with the effect a user can observe. Keep the operation ID fixed across readback. A fresh attempt can yield a second observation of one logical effect. Check the owner and acceptance rule before counting it twice. The [evidence guide](references/evidence.org) also explains how to compare proposed test reuse while the required checks still run.

To review a prior check, compare its frozen inputs with the current dependency closure. A changed oracle or expired validity returns `rerun`. A `reuse-candidate` still requires the verifier to run the applicable suite during shadow evaluation. [Evidence contract](references/evidence.org)

Design tests around independent observable contracts, challenge weak oracles
with plausible faults, and connect verification claims to exact source, executed
snapshots and logs. A test count is an inventory, not a quality metric.

The [skill entry](skills/test-protocols/SKILL.md) requires explicit reading of
[the protocol](references/protocol.org). The
[skeptical inspector](references/inspector.org) challenges consequential claims
with counterexamples, actual replies and a bounded revision check. Requested
agent collaboration uses separate designers and an inspector; an ordinary edit
does not create an automatic panel. Keep rejection and forbidden side-effect
checks together when they establish the same contract.

The optional standard-library [checker](scripts/check_evidence.py) checks only
declared structure, references, file hashes and evidence-scope consistency.
`CONSISTENT` is not proof of truthful execution, effective tests, release
readiness or user permission. Fixture/native/model/user-report evidence remain
distinct. Preserve failed, incomplete, skipped and unrun outcomes.

After a reviewed native installation, an example request is:

```text
$wb-test-protocols:test-protocols Review this change's behavior contracts; repair weak oracles, challenge one material contract, and retain scoped evidence.
```

After source review, from the package directory, inspect the deliberately
**NOT_RUN** example plan without executing any tests:

```sh
python3 scripts/check_evidence.py --root . --manifest assets/evidence.example.json
```

Use the [practical-example protocol](references/practical-examples.org) to prepare
hands-on cases and blank outcome forms. The standard-library renderer reads
a manifest and prints a Markdown worksheet with explicit boundaries and criteria.

```sh
python3 scripts/make_practice_sheet.py --manifest assets/practice.example.json > practice-sheet.md
```

Read [the evidence contract](references/evidence.org) before preparing actual
records. [Plan](assets/test-plan.org) and [inspection](assets/inspection-record.org)
templates keep consumer records outside the package. The method is framework
independent; the optional checker requires Python 3.11+ on POSIX with no third-party
runtime dependency. There are no hooks, automatic command execution, watchers,
model/network calls, installer effects or uploads. See
[installation/removal](INSTALLATION.org); source creation alone is not installation.

Org is plain text from Emacs org-mode; Emacs is optional. `* Heading` corresponds
to Markdown `# Heading`, `**` to `##`, and `[[file:path][label]]` is an Org link.
Links and example blocks do not execute or load themselves. Current tests target
Python on Docker/Linux; other runtime environments need their own evidence.

This is an AI-assisted testing method, not a safety or release certification.
The independent package carries the unchanged [MIT license](LICENSE) for its
project-owned code, docs, skills and templates; third-party rights remain intact.
Preparing a package or evidence does not publish a release.

## Deutsch

Beim Vergleich eines früheren Tests mit den aktuellen Abhängigkeiten führen ein geändertes Prüfkriterium oder ein abgelaufener Gültigkeitszeitraum zu `rerun`. Bei `reuse-candidate` führt der Prüfer im Schattenbetrieb die erforderlichen Tests weiterhin aus. [Evidenzvertrag, Englisch](references/evidence.org)

Tests orientieren sich an unabhängig beobachtbaren Verhaltensverträgen
(behavior contracts). Plausible Fehler stellen schwache Prüfkriterien (oracles)
infrage; Aussagen werden mit Quellfassung, tatsächlich ausgeführten Snapshots
und Protokollen verbunden. Die Testanzahl ist eine Bestandsangabe, kein Qualitätsmaß.

Der [Skill-Einstieg](skills/test-protocols/SKILL.md) verlangt das ausdrückliche
Lesen des [Protokolls](references/protocol.org). Der
[skeptische Inspektor](references/inspector.org) prüft wichtige Aussagen anhand
von Gegenbeispielen, tatsächlichen Antworten und einer begrenzten Nachprüfung.
Bei angeforderter Agentenzusammenarbeit arbeiten Entwurf und Inspektion getrennt;
eine gewöhnliche Änderung startet kein automatisches Gremium. Ablehnung und
Ausbleiben verbotener Nebenwirkungen dürfen denselben Vertrag gemeinsam prüfen.

Der optionale [Checker](scripts/check_evidence.py) der Python-Standardbibliothek
prüft nur deklarierte Struktur, Referenzen, Dateihashes und Nachweisumfang.
`CONSISTENT` beweist weder wahrheitsgemäße Ausführung noch wirksame Tests,
Freigabereife oder Zustimmung. Fixtures, native Beobachtungen, Modellabläufe und
Nutzerbestätigungen bleiben getrennt. Fehlgeschlagene, unvollständige,
übersprungene und nicht ausgeführte Ergebnisse bleiben erhalten.

Beispiel nach geprüfter nativer Installation:

```text
$wb-test-protocols:test-protocols Prüfe die Verhaltensverträge dieser Änderung, verbessere schwache Prüfkriterien, prüfe einen wichtigen Vertrag anhand eines Gegenbeispiels und bewahre den begrenzten Nachweisumfang.
```

Nach Quellprüfung im Paketverzeichnis den ausdrücklich **NOT_RUN** markierten
Beispielplan prüfen, ohne Tests auszuführen:

```sh
python3 scripts/check_evidence.py --root . --manifest assets/evidence.example.json
```

Das [Protokoll für Praxisbeispiele](references/practical-examples.org) beschreibt
Übungsfälle und leere Ergebnisfelder. Das Werkzeug verwendet die Python-Standardbibliothek
und gibt aus dem Manifest ein Markdown-Arbeitsblatt mit Grenzen und Prüfkriterien aus.

```sh
python3 scripts/make_practice_sheet.py --manifest assets/practice.example.json > practice-sheet.md
```

Vor echten Aufzeichnungen den [Nachweisvertrag](references/evidence.org) lesen.
[Plan](assets/test-plan.org) und [Inspektionsvorlage](assets/inspection-record.org)
halten Verbraucheraufzeichnungen außerhalb des Pakets. Die Methode ist unabhängig
vom Testframework; der optionale Checker benötigt Python 3.11+ ohne zusätzliche
Laufzeitpakete auf POSIX. Keine Hooks, automatischen Befehle, Überwachungsdienste,
Modell-/Netzwerkaufrufe, Installationsänderungen oder Uploads. Siehe
[Installation/Entfernung](INSTALLATION.org); Quellerstellung ist keine Installation.

Org ist Klartext aus Emacs org-mode; Emacs ist zum Lesen nicht nötig.
`* Heading` entspricht Markdown `# Heading`, `**` entspricht `##`, und
`[[file:path][label]]` ist ein Org-Link. Links/Beispiele werden nicht automatisch
geladen oder ausgeführt. Die Tests betreffen Python unter Docker/Linux;
andere Umgebungen benötigen eigene Nachweise.

KI-gestützte Methode, keine Sicherheits- oder Freigabezertifizierung. Die
unveränderte [MIT-Lizenz](LICENSE) begleitet das unabhängige Paket einschließlich
projektzugehöriger Texte, Skills und Vorlagen; Fremdrechte bleiben erhalten.
Paket- oder Nachweisvorbereitung bewirkt keine Veröffentlichung.

## 한국어

이전 검사의 입력과 현재 의존성을 비교합니다. 판정 기준이 바뀌거나 유효기간이 지나면 `rerun`을 반환합니다. 병행 평가 중에는 `reuse-candidate`가 나와도 검증자가 필요한 검사를 실행합니다. [증거 계약, 영어](references/evidence.org)

독립적으로 관찰할 수 있는 동작 계약(behavior contract)을 기준으로 테스트를
설계하고, 그럴듯한 결함으로 약한 판정 기준(oracle)을 반박하며, 검증 주장을
정확한 소스, 실행 사본, 로그와 연결합니다. 테스트 개수는 목록 정보이며 품질
지표가 아닙니다.

[스킬 진입 문서](skills/test-protocols/SKILL.md)는
[프로토콜](references/protocol.org)을 명시적으로 읽도록 합니다.
[까다로운 검사관](references/inspector.org)은 중요한 주장에 반례를 제시하고
실제 응답과 수정 후 확인을 남깁니다. 다중 에이전트를 요청한 경우 설계자와
검사관을 분리하며 일반 수정마다 자동으로 패널을 만들지 않습니다. 같은
거부 계약을 증명하는 오류와 금지된 부작용의 부재는 함께 검사할 수 있습니다.

선택적 표준 라이브러리 [검사 도구](scripts/check_evidence.py)는 선언된 구조,
참조, 파일 해시, 근거 범위의 일치만 검사합니다. `CONSISTENT`는 실제 실행의
진실성, 테스트 실효성, 배포 준비 완료나 사용자 승인을 뜻하지 않습니다.
시험 구성(fixture), 네이티브 런타임 관찰(native), 모델 대화(model), 사용자 확인(user report)을
구분하고 실패, 미완료, 건너뜀, 미실행 결과를 보존합니다.

검토된 네이티브 설치 후 사용 예시:

```text
$wb-test-protocols:test-protocols 이번 변경의 동작 계약과 약한 판정 기준을 검토하고, 중요한 계약 하나를 반례로 시험한 뒤 범위가 명확한 근거를 남겨주세요.
```

소스 검토 후 패키지 폴더에서 **NOT_RUN**인 예시 계획의 구조만 확인할 수
있습니다. 이 명령은 테스트를 실행하지 않습니다.

```sh
python3 scripts/check_evidence.py --root . --manifest assets/evidence.example.json
```

[실무 예시 프로토콜](references/practical-examples.org)은 직접 수행할 사례와
결과 기록 양식을 만드는 절차를 안내합니다. Python 표준 라이브러리 도구가
매니페스트를 읽어 수행 범위와 판정 기준이 담긴 Markdown 워크시트를 출력합니다.

```sh
python3 scripts/make_practice_sheet.py --manifest assets/practice.example.json > practice-sheet.md
```

실제 기록 전 [근거 형식](references/evidence.org)을 읽으세요.
[계획](assets/test-plan.org), [검사 기록](assets/inspection-record.org) 양식을
이용하되 개별 프로젝트 기록은 패키지 밖에 둡니다. 방법은 테스트 프레임워크와
독립적이며 선택적 검사 도구는 POSIX에서 추가 의존성 없는 Python 3.11+를 요구합니다.
훅, 자동 명령 실행, 상시 감시, 모델/네트워크 호출, 설정 설치, 업로드는 없습니다.
[설치, 제거](INSTALLATION.org)를 참고하세요. 소스 작성은 네이티브 설치와 다릅니다.

Org는 Emacs org-mode의 일반 텍스트이며 읽는 데 Emacs가 필요하지 않습니다.
`* Heading`은 Markdown의 `# Heading`, `**`는 `##`에 대응하고
`[[file:path][label]]`은 Org 링크입니다. 링크, 예시는 자동으로 읽히거나 실행되지
않습니다. 현재 검사는 Docker/Linux의 Python을 대상으로 하며 다른 환경은
별도 근거가 필요합니다.

AI가 돕는 검사 방법이며 안전, 배포 인증은 아닙니다. 독립 패키지에는 프로젝트
소유 코드, 문서, 스킬, 양식을 위한 원문 [MIT 라이선스](LICENSE)가 포함되며
제3자 권리는 유지됩니다. 패키지나 근거 준비가 원격 릴리스 발행을 뜻하지 않습니다.

## Practical start

Define a staged practice manifest with prerequisites, exact input, independent expected result and recovery. Render a blank worksheet.

Run the selected approved case separately and retain the scope of the observed evidence.
[Maintained protocol](references/practical-examples.org)
