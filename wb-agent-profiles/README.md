# wb Agent Profiles

[AI-generated text](#ai-assistance)

Part of **Workbench (wb)**, directed by **Gunwoo Park**. Package `wb-agent-profiles` 0.7.1. The English Org references own the detailed procedures. The German and Korean introductions below are maintained translations. Generic package code and documents use the [MIT license](LICENSE). Consumer records and research rights remain separate. Local preparation does not approve publication.

A Global master defines a reusable role. A numbered invocation reserves one caller’s snapshot of that role. An affiliated individual has its own identity and experience. Membership belongs to a particular Profile, and a scoped assignment admits that individual to a specific task and audience. A host invitation can bring an eligible individual into the host’s workspace. The three-role offline exercise in the companion wb-templates collection is at `examples/affiliated-agents/README.md`. It can be read without provisioning a host.

A visiting individual can carry released source background into another Session Profile. The host owns the visit and its results. Explicit return records one experience for each participant and an account in the source Profile. See the [visiting-agent procedure](references/visits.org).

## English

Choose a role assignment when the method matters. For a named person, check [membership and assignment](references/affiliations.org). For work in your current Thread with someone from another group, use an authorized [visit](references/visits.org). A visit keeps the answer with the host. On return the individual keeps the cleared experience. The source Profile receives a separately cleared account.

Use an **Agent Profile** for a recurring specialty. For example, ask a data reviewer to check units on two supplied figures. The invocation records the assigned scope, the specialist’s profile snapshot and its own findings. For a correction to one figure, the original caller can resume that invocation and check what changed. A Session Profile keeps the project’s saved work; the Agent Profile supplies the specialist’s method and limits.

Keep reusable agent personas such as `P-FEM` and `P-Prompt`, with separate numbered memory for every new invocation. Original callers can resume their own context; completed experience becomes reviewed advisory master lessons only when every instance is done. A short SQLite transaction protects IDs, versions and completion receipts. Read the [skill](skills/agent-profiles/SKILL.md), [lifecycle protocol](references/protocol.org) and, for annotated user feedback, [feedback to execution](references/feedback-to-execution.org).

The [helper](scripts/agent_profiles.py) uses Python 3.11+ standard-library SQLite on POSIX. Select an explicit consumer store outside this package. It has no model calls, network, agent scheduler, process-control code, hooks or background service. Caller identities are provenance associations, not OS authentication. It cannot grant approval or establish scientific correctness. [Installation/removal](INSTALLATION.org) keeps source discovery, native installation and actual use distinct.

Version 0.2.0 adds caller-scoped `instance-status`. An independent Session
uses its Session UUID as caller and keeps the actual runtime handle. The
existing SQLite store and its schema are shared across supported callers.
Runtime liveness is obtained separately from the applicable observer.

```sh
python3 scripts/agent_profiles.py --help
python3 -m unittest discover -s tests -v
```

## Deutsch

Für eine fachliche Methode genügt ein Rollenauftrag. Bei einer bestimmten Person [Mitgliedschaft und Auftrag](references/affiliations.org) prüfen. Für die Zusammenarbeit im aktuellen Thread mit einer Person aus einer anderen Gruppe einen autorisierten [Besuch](references/visits.org) nutzen. Die Antwort bleibt beim Gastgeber. Bei der Rückkehr erhält die Person ihre freigegebene Erfahrung und das Herkunftsprofil einen gesondert freigegebenen Bericht.

Ein **Agentenprofil (Agent Profile)** eignet sich für eine wiederkehrende Fachrolle. Eine beauftragte Fachrolle kann beispielsweise die Einheiten in zwei ausgewählten Abbildungen prüfen. Der Aufruf hält den Auftragsumfang, die verwendete Profilausgabe und die Ergebnisse fest. Nach einer Korrektur kann derselbe Aufrufer den Auftrag fortsetzen und die Änderung prüfen. Das Arbeitsprofil (Session Profile) hält den Projektstand fest. Das Agentenprofil beschreibt Methode und Grenzen der Fachrolle.

Wiederverwendbare Agentenperspektiven wie `P-FEM` und `P-Prompt` erhalten bei jedem neuen Aufruf eine eigene nummerierte Erinnerung. Der ursprüngliche Aufrufer kann seinen Kontext fortsetzen. Erst wenn alle Instanzen abgeschlossen sind, können überprüfte, beratende Erfahrungen in die Masterfassung einfließen. Kurze SQLite-Transaktionen schützen Kennungen, Versionen und Abschlussnachweise. Den [Skill](skills/agent-profiles/SKILL.md), das englische [Lebenszyklusprotokoll](references/protocol.org) und bei kommentierten Nutzerunterlagen den [Feedback-Ablauf](references/feedback-to-execution.org) ausdrücklich lesen.

Version 0.2.0 ergänzt die aufruferbezogene Abfrage `instance-status`. Eine
unabhängige Ausführungssitzung (Session) verwendet ihre UUID als Aufrufer und
behält ihre tatsächliche Laufzeitkennung. Den Betriebszustand liefert die
zuständige Laufzeitbeobachtung. Das vorhandene SQLite-Schema bleibt gültig.

Version 0.3.0 ergänzt die vom zuständigen Projektverantwortlichen geprüfte
Profilrevision mit `revise`. Sie hält die Vorgängerversion und die Nachweise
fest. Profilidentität, beratende Erkenntnisse und bestehende Aufruf-Snapshots
bleiben erhalten. Neue Aufrufe verwenden die aktuelle Profilversion.

Der [Helfer](scripts/agent_profiles.py) benötigt Python 3.11+ mit Standardbibliotheks-SQLite auf POSIX und einen ausdrücklich gewählten Speicher außerhalb dieses Pakets. Keine Modellaufrufe, Netzwerkzugriffe, Agentenplanung, Prozesssteuerung, Hooks oder Hintergrunddienste. Aufruferkennungen dienen der Herkunftszuordnung, nicht der Betriebssystemauthentifizierung. Gespeicherte Erfahrungen gewähren weder Zustimmung noch wissenschaftliche Bestätigung. [Installation und Entfernung](INSTALLATION.org) unterscheiden Quellverfügbarkeit, native Installation und tatsächliche Nutzung. Generischer Code/Text steht unter [MIT](LICENSE); Verbraucherunterlagen und Forschungsrechte bleiben getrennt. Lokale Vorbereitung erlaubt keine Veröffentlichung.

## 한국어

전문가의 방법이 필요하면 역할을 배정합니다. 특정 개인이 필요하면 [소속과 배정](references/affiliations.org)을 확인합니다. 다른 그룹의 개인과 현재 대화(Thread)에서 일할 때는 허가된 [방문](references/visits.org)을 사용합니다. 답변은 초대 측에 남습니다. 복귀 시 개인에게는 공유가 허용된 경험이, 원소속 Session Profile에는 별도로 허용된 기록이 남습니다.

**에이전트 프로필(Agent Profile)**은 반복해서 쓰는 전문가 역할입니다. 데이터 검토자에게 지정한 그림 두 장의 단위를 확인해 달라고 하면, 해당 호출에 작업 범위, 사용한 프로필 판본과 결과가 기록됩니다. 그림 하나를 수정한 뒤 원래 호출자가 같은 호출을 재개해 달라진 점을 확인할 수 있습니다. 세션 프로필(Session Profile)은 프로젝트 작업 기록을 보존하고, 에이전트 프로필은 전문가의 방법과 한계를 정합니다.

`P-FEM`, `P-Prompt` 같은 재사용 페르소나에 새 호출마다 독립된 번호와 기억을 부여합니다. 원래 호출자는 자신의 작업 맥락을 이어갈 수 있습니다. 모든 인스턴스가 완료된 뒤 검토한 경험만 참고용 마스터 교훈으로 통합합니다. 짧은 SQLite 트랜잭션으로 번호, 판본, 완료 근거를 관리합니다. [스킬](skills/agent-profiles/SKILL.md), 영어 [수명주기 규약](references/protocol.org), 사용자 코멘트 후속 업무의 [피드백 실행 절차](references/feedback-to-execution.org)를 명시적으로 읽으세요.

0.2.0은 호출자 범위의 `instance-status`를 제공합니다. 독립 실행 세션(Session)은
자신의 UUID를 호출자로 쓰고 실제 런타임 핸들을 기록합니다. 배정 상태는 기존
SQLite 스키마에 보존하고, 작업 프로세스의 현재 상태는 해당 런타임에서 별도로 관측합니다.

0.3.0의 `revise`는 프로젝트 담당자가 검토한 프로필 개정에 이전 판본과
근거를 기록합니다. 프로필 식별자, 참고용 교훈, 기존 호출 스냅샷을
보존합니다. 새 호출에는 현재 프로필 판본이 적용됩니다.

[도구](scripts/agent_profiles.py)는 POSIX의 Python 3.11+ 표준 라이브러리 SQLite를 사용하며 패키지 밖의 명시적인 기록 위치가 필요합니다. 모델 호출, 네트워크, 에이전트 스케줄러, 프로세스 제어, 훅, 상주 서비스를 추가하지 않습니다. 호출자 식별자는 맥락 연결용이며 운영체제 인증 수단이 아닙니다. 기억은 실행 허가나 과학적 검증을 대신하지 않습니다. [설치, 제거](INSTALLATION.org)는 소스 검색, 네이티브 설치, 실제 사용을 구분합니다. 범용 코드, 문서는 [MIT](LICENSE)이며 소비자 기록과 연구 권리는 별개입니다. 로컬 준비는 공개 승인이 아닙니다.

Human feedback cycles are owned by the optional `wb-user-in-loop-review` companion. This package retains a standalone compatibility route and persona-specific Communication/Monitoring responsibilities. Version 0.1.1 changes instructions and responsibility routing; the tested Python helper and database schema are unchanged. Source 0.1.2 adds a bounded assignment handoff and explicit native history-inheritance guidance in the [lifecycle protocol](references/protocol.org). The helper, database schema and installation steps are unchanged.

## Source changes


Version 0.5.0 supports replayable Global guest invocations with an exact native binding and atomic terminal memory. It also supports Affiliated Agents, checked closure of an unused assignment and proof-bound settlement after membership withdrawal. Rejoining a Profile requires a fresh assignment for new research. A researcher can enrol the same individual in two Session Profiles, assign separate Sub studies and reuse a reviewed method only where its source and receiving owner allow it. The original Global role remains available as a guest. Read the [Global guest invocation contract](references/protocol.org), [Affiliated owner interface and worked verification](references/affiliations.org) and [installation procedure](INSTALLATION.org).

Source 0.3.0 adds [owner-reviewed persona revision](references/protocol.org#persona-revision).
A revision records the previous edition and evidence while retaining the
profile's identity, advisory lessons and existing invocation snapshots.
Fresh invocations receive the current edition.

Source 0.2.1 clarifies the [role in a specialized API task](references/protocol.org).
Use a Profile and actual Instance for contextual judgment. Use an admitted
direct adapter when the request is complete and needs no agent judgment.
The helper, record schema and installation procedure are unchanged.

## Practical start

After authorizing delegation, allocate the selected Agent Profile, read its snapshot and associate the actual native runtime.

If the caller loses a reply, inspect the allocated invocation and resume its original ID under the same caller. Its immutable snapshot fixes the loaded master edition. A new task or different caller needs its own invocation. Keep the caller-bound identity for continuation. Save outcome and evidence before marking the invocation DONE.
[Maintained protocol](references/protocol.org)

## AI assistance

OpenAI Codex assisted with the procedure, implementation and documentation under Gunwoo Park’s direction. File-level model provenance is recorded where available.

OpenAI Codex unterstützte Verfahren, Implementierung und Dokumentation unter der Leitung von Gunwoo Park. Verfügbare Modellangaben werden pro Datei erfasst.

OpenAI Codex는 Gunwoo Park의 지휘 아래 절차, 구현, 문서 작성에 참여했습니다. 확인된 모델 정보는 파일별로 기록합니다.
