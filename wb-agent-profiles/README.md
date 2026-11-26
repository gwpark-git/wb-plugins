# wb Agent Profiles

Part of **Workbench (wb)**, directed by **Gunwoo Park**. Package `wb-agent-profiles` 0.1.2. The English Org references own the detailed procedures. The German and Korean introductions below are maintained translations. Generic package code and documents use the [MIT license](LICENSE). Consumer records and research rights remain separate. Local preparation does not approve publication.

## English

Use an **Agent Profile** for a recurring specialty. For example, ask a data reviewer to check units on two supplied figures. The invocation records the assigned scope, the specialist’s profile snapshot and its own findings. For a correction to one figure, the original caller can resume that invocation and check what changed. A Session Profile keeps the project’s saved work; the Agent Profile supplies the specialist’s method and limits.

Keep reusable agent personas such as `P-FEM` and `P-Prompt`, with separate numbered memory for every new invocation. Original callers can resume their own context; completed experience becomes reviewed advisory master lessons only when every instance is done. A short SQLite transaction protects IDs, versions and completion receipts. Read the [skill](skills/agent-profiles/SKILL.md), [lifecycle protocol](references/protocol.org) and, for annotated user feedback, [feedback to execution](references/feedback-to-execution.org).

The [helper](scripts/agent_profiles.py) uses Python 3.11+ standard-library SQLite on POSIX. Select an explicit consumer store outside this package. It has no model calls, network, agent scheduler, process-control code, hooks or background service. Caller identities are provenance associations, not OS authentication. It cannot grant approval or establish scientific correctness. [Installation/removal](INSTALLATION.org) keeps source discovery, native installation and actual use distinct.

```sh
python3 scripts/agent_profiles.py --help
python3 -m unittest discover -s tests -v
```

## Deutsch

Ein **Agentenprofil (Agent Profile)** eignet sich für eine wiederkehrende Fachrolle. Eine beauftragte Fachrolle kann beispielsweise die Einheiten in zwei ausgewählten Abbildungen prüfen. Der Aufruf hält den Auftragsumfang, die verwendete Profilausgabe und die Ergebnisse fest. Nach einer Korrektur kann derselbe Aufrufer den Auftrag fortsetzen und die Änderung prüfen. Das Arbeitsprofil (Session Profile) hält den Projektstand fest. Das Agentenprofil beschreibt Methode und Grenzen der Fachrolle.

Wiederverwendbare Agentenperspektiven wie `P-FEM` und `P-Prompt` erhalten bei jedem neuen Aufruf eine eigene nummerierte Erinnerung. Der ursprüngliche Aufrufer kann seinen Kontext fortsetzen. Erst wenn alle Instanzen abgeschlossen sind, können überprüfte, beratende Erfahrungen in die Masterfassung einfließen. Kurze SQLite-Transaktionen schützen Kennungen, Versionen und Abschlussnachweise. Den [Skill](skills/agent-profiles/SKILL.md), das englische [Lebenszyklusprotokoll](references/protocol.org) und bei kommentierten Nutzerunterlagen den [Feedback-Ablauf](references/feedback-to-execution.org) ausdrücklich lesen.

Der [Helfer](scripts/agent_profiles.py) benötigt Python 3.11+ mit Standardbibliotheks-SQLite auf POSIX und einen ausdrücklich gewählten Speicher außerhalb dieses Pakets. Keine Modellaufrufe, Netzwerkzugriffe, Agentenplanung, Prozesssteuerung, Hooks oder Hintergrunddienste. Aufruferkennungen dienen der Herkunftszuordnung, nicht der Betriebssystemauthentifizierung. Gespeicherte Erfahrungen gewähren weder Zustimmung noch wissenschaftliche Bestätigung. [Installation und Entfernung](INSTALLATION.org) unterscheiden Quellverfügbarkeit, native Installation und tatsächliche Nutzung. Generischer Code/Text steht unter [MIT](LICENSE); Verbraucherunterlagen und Forschungsrechte bleiben getrennt. Lokale Vorbereitung erlaubt keine Veröffentlichung.

## 한국어

**에이전트 프로필(Agent Profile)**은 반복해서 쓰는 전문가 역할입니다. 데이터 검토자에게 지정한 그림 두 장의 단위를 확인해 달라고 하면, 해당 호출에 작업 범위, 사용한 프로필 판본과 결과가 기록됩니다. 그림 하나를 수정한 뒤 원래 호출자가 같은 호출을 재개해 달라진 점을 확인할 수 있습니다. 세션 프로필(Session Profile)은 프로젝트 작업 기록을 보존하고, 에이전트 프로필은 전문가의 방법과 한계를 정합니다.

`P-FEM`, `P-Prompt` 같은 재사용 페르소나에 새 호출마다 독립된 번호와 기억을 부여합니다. 원래 호출자는 자신의 작업 맥락을 이어갈 수 있습니다. 모든 인스턴스가 완료된 뒤 검토한 경험만 참고용 마스터 교훈으로 통합합니다. 짧은 SQLite 트랜잭션으로 번호, 판본, 완료 근거를 관리합니다. [스킬](skills/agent-profiles/SKILL.md), 영어 [수명주기 규약](references/protocol.org), 사용자 코멘트 후속 업무의 [피드백 실행 절차](references/feedback-to-execution.org)를 명시적으로 읽으세요.

[도구](scripts/agent_profiles.py)는 POSIX의 Python 3.11+ 표준 라이브러리 SQLite를 사용하며 패키지 밖의 명시적인 기록 위치가 필요합니다. 모델 호출, 네트워크, 에이전트 스케줄러, 프로세스 제어, 훅, 상주 서비스를 추가하지 않습니다. 호출자 식별자는 맥락 연결용이며 운영체제 인증 수단이 아닙니다. 기억은 실행 허가나 과학적 검증을 대신하지 않습니다. [설치, 제거](INSTALLATION.org)는 소스 검색, 네이티브 설치, 실제 사용을 구분합니다. 범용 코드, 문서는 [MIT](LICENSE)이며 소비자 기록과 연구 권리는 별개입니다. 로컬 준비는 공개 승인이 아닙니다.

Human feedback cycles are owned by the optional `wb-user-in-loop-review` companion. This package retains a standalone compatibility route and persona-specific Communication/Monitoring responsibilities. Version 0.1.1 changes instructions and responsibility routing; the tested Python helper and database schema are unchanged. Source 0.1.2 adds a bounded assignment handoff and explicit native history-inheritance guidance in the [lifecycle protocol](references/protocol.org). The helper, database schema and installation steps are unchanged.

## Practical start

After authorizing delegation, allocate the selected Agent Profile, read its snapshot and associate the actual native runtime.

Keep the caller-bound identity for continuation. Save outcome and evidence before marking the invocation DONE.
[Maintained protocol](references/protocol.org)
