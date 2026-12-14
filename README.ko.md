# Workbench Plugins

[AI 생성 텍스트 · 출처 기록(영문 JSON)](DOCUMENTATION_PROVENANCE.json)

**프로젝트 저자 및 운영 방향: Gunwoo Park**

[English](README.md), [Deutsch](README.de.md), [한국어](README.ko.md)

[현재 플러그인 안내서(영문)](USAGE_GUIDE.md) · [브라우저 안내서](USAGE_GUIDE.html), [슬라이드](SUMMARY.html), [PDF](SUMMARY.pdf)

**처음 설치하시나요?** 플러그인만 쓰려면 `wb-plugins`, 템플릿까지 쓰려면 `wb-templates`, 전체 Workbench는 `wb-applications`를 선택하세요. 앞 단계는 자동으로 포함됩니다. 작은 실습으로 시작하려면 `minimum`, 일반 구성을 준비하려면 `normal`을 선택하세요. [설치 범위 고르기](USAGE_GUIDE.md#first-installation)와 [설치 후 진단](wb-plugin-installer/references/first-use.org#doctor)은 영문입니다.

**같은 규칙을 다른 사람에게도 적용할 수 있을까요?** 파일 내용이 같아도 받는 사람이 바뀌면 허용되는 용도가 달라질 수 있습니다. [로컬 비교 실습](wb-security-intake/references/protocol.org#compare), [빠진 확인 절차 찾기](wb-periodic-audit/README.md#which-check-do-i-need), [마지막 공개 이후 변경 사항](CHANGES-2026-12-14.md)은 영문입니다.

**어떤 기록이 중요할까요?** [지도 범례가 사라진 경우](ONTOLOGY.md)를 살펴보세요. 관계도에 화살표로 표시되지 않은 사용 조건도 검토에 꼭 필요할 수 있습니다. [온톨로지 안내](USAGE_GUIDE.md#wb-ontology)

**요청 처리 과정** — 에이전트가 원문을 보존하고 무엇을 확인할지 알린 뒤 기존 도구부터 살핍니다. `(request bypass)`처럼 명시적으로 지시하면 요청문 작성을 생략합니다. 원문 첫 글자부터 `[urgent]`로 시작할 때만 선택적 도구 검토를 생략합니다. 어떤 절차를 생략했는지 각각 알립니다. [두 도구 오프라인 실습](REQUEST_WORKFLOW.md) · [12월 12일 기록](CHANGES-2026-12-12.md)

[Periodic Audit 예제(영문)](USAGE_GUIDE.md#wb-periodic-audit)는 프로젝트 기반 수립과 승인된 감사의 재개 절차를 설명합니다.

**세션 프로필(Session Profile)**은 한 작업의 결정, 검사 결과와 다음 단계를 저장하는 기록 묶음입니다. 새 대화에서 “Flow study를 이어서 하자”고 요청하고 그 프로필을 선택하면, 검증된 인계 기록에서 남은 비교 작업을 찾을 수 있습니다. **에이전트 프로필(Agent Profile)**은 반복해서 맡길 수 있는 전문가 역할입니다. 지정한 그림 두 장의 단위를 검토해 달라고 하면 해당 작업의 결과를 별도로 확인할 수 있습니다. 같은 대화에서 두 프로필을 함께 활용할 수 있습니다.

Session Protocols로 작업을 이어가거나 Agent Profiles로 전문가에게 업무를 맡길 수 있습니다. 현재 영문 안내서에서 패키지별 사용 예를 확인할 수 있습니다.

이 문서는 영문 `README.md` 전체를 한국어로 옮긴 번역본이며, 영문 원문과
함께 관리합니다. 기술적 명칭과 실행 식별자는 영문 표기를 유지합니다.
링크에 영문이라고 표시한 프로토콜, 검증자료, 법률 문서는 별도로 관리되는 원문입니다.

카탈로그, 문서, 검증 범위는 공개 사본 확인 내역에서 볼 수 있습니다. [공개 사본 확인 내역(영문)](PUBLIC_CHECKS.org)

> [!NOTE]
> **테스트 단계**
>
> 이전 테스트 기록은 **GPT-6.1 Sol의 Extra High(`xhigh`) 추론 설정**을 사용했습니다. 프로필 복원(Profile recovery)과 대화 종료(Conversation closure) 전 기록 저장에는 긴 추론 과정이 필요해 시간과 사용량이 상당히 소모될 수 있습니다. 로컬 접속 안내(Connection guide)는 모델 응답을 시작하지 않습니다. 현재 런타임은 해당 판본의 검증 기록을 확인하세요. 패키지가 어느 정도 안정화된 뒤 최적화를 진행할 예정이며, 프로필 정보(Profile information)의 보존과 안정적인 복원을 우선합니다. [최적화 계획(영문)](wb-session-protocols/OPTIMIZATION.org)을 참고하세요.

## 11월 공개판 이후의 변화

| 하려는 일 | 시작할 곳 |
| --- | --- |
| 위임한 결과가 누구에게 돌아가는지 확인 | [Main/Sub 인계와 방문자의 복귀](USAGE_GUIDE.md#trace-a-research-operation) |
| 여러 절을 함께 읽거나 검사 결과를 다시 조회 | [세 절 읽기](USAGE_GUIDE.md#read-three-selected-passages) · [원래 작업으로 검사 결과 복구](USAGE_GUIDE.md#recover-a-grouped-check) |
| 기존 소프트웨어 검증 근거가 아직 유효한지 평가 | [입력·판정 기준·승인 주체 확인](USAGE_GUIDE.md#decide-what-a-successful-check-establishes) |

[영문 변경 요약](CHANGES-2026-12.md)에서 전문가 소속, 맥락 전달, 실행, 검증 근거, 로컬 관리의 변화를 확인할 수 있습니다.

## 한국어

문서 역할: 영문 `README.md`가 공개 소개의 기준 문서이며, 이 문서는 그 전체
한국어 번역본입니다. `README.org`는 탐색용 진입 문서입니다. 내부 프로토콜은
Org를 우선합니다. AI용 Markdown 진입 문서는 관련 Org 원문을 명시적으로
읽도록 요구하며, 링크만으로 내용이 자동 로드되지는 않습니다.
[문서별 기준과 관리(영문)](PACKAGING.org#documentation-owners-and-formats)를 보세요.

일상적인 소통은 기본적으로 통합자(integrator)가 맡습니다. Workbench에서는
지정된 Communication Agent가 문서 작업을 맡고 별도의 Publication Support
Agent가 검토합니다. 프로젝트 책임자는 두 역할 중 하나를 명시적으로 제외할 수
있습니다.
[Communication Agent 규약(영문)](COMMUNICATION.org)을 먼저 읽고 필요한
절차를 사용하는 프로젝트의 지침에 반영합니다.

Org 파일은 **Emacs org-mode**의 일반 텍스트 문법으로 작성합니다.
Markdown처럼 `.org`도 텍스트 편집기나 AI가 원문 그대로 읽을 수 있으며,
읽는 데 Emacs 설치가 필요하지 않습니다. 대표적인 표기 차이는 다음과 같습니다.

| 의미 | Markdown | Org |
| --- | --- | --- |
| 1단계 제목 | `# 제목` | `* 제목` |
| 2단계 제목 | `## 제목` | `** 제목` |
| 로컬 파일 링크 | `[이름](경로)` | `[[file:경로][이름]]` |
| 문서 제목 메타데이터 | 보통 제목으로 표시 | `#+title: 제목` |

Org의 소스, 예시 블록도 문서 내용이며, 읽는 것 자체가 실행 요청은 아닙니다.

이 컬렉션은 저자의 독자적인 프로젝트 **Workbench(`wb`)**의 일부입니다.
플러그인 패키지 식별자 앞의 **`wb-`**는 해당 프로젝트에서 나온 패키지임을 나타냅니다.

연구 동기와 wb-plugins, wb-templates, wb-applications 사이의 관계는
저자가 격식 없이 쓴 [Workbench 소개 편지(영문)](https://github.com/gwpark-git/agentic-workbench#readme)에서 설명합니다.

재사용할 프로토콜을 독립적으로 설치할 수 있는 Agent 플러그인으로 구성한
컬렉션입니다. 소스 검토, 명시적 설치, 실제 적용, 결과 재검수와 수정을
연결합니다. 저자의 요구를 바탕으로 명시적 프로필 선택(Profile selection),
검증된 프로필 인계(Profile handoff), 검토를 거친 설치와 재사용 가능한
프로토콜 패키징을 구성했습니다. Native 설치는 Linux/POSIX의 Codex에서
확인했습니다. 비공개 Workbench 기록과 프로필(Profile)은 사용하는 프로젝트에
남깁니다. 이 폴더를 독립 저장소로 사용할 수 있으며, 파일 준비 자체가
GitHub 저장소나 릴리스의 공개 완료를 뜻하지는 않습니다.

### 공통 용어

**프로필(Profile)**은 `management`처럼 이름을 붙인 기록 묶음이며, 여러 접속과
대화에 걸쳐 유지됩니다. **프로젝트(Project)**는 작업 대상, **작업 폴더(Workspace)**는
그 폴더, **Docker sandbox**는 이를 실행하는 격리 환경입니다. 현재는 프로젝트마다
sandbox를 사용하지만 폴더와 sandbox는 서로 다른 대상입니다.
**접속(Connection session)**은 현재 흐름에서 `sbx run`으로 들어오는 한 번의
접속이고, **대화(Conversation/Thread)**는 개별 Codex 채팅입니다. 재접속한 뒤
기존 대화를 이어갈 수도 있습니다. 정의와 영어, 독일어, 한국어 표기의 기준은
[용어 안내(영문)](wb-session-protocols/TERMINOLOGY.org)에서 관리합니다.

이전 디버깅에서 “세션 시작”은 접속 시작과 프로필 선택, 복원(Profile selection/recovery)을
함께 가리켰습니다. 이 모호함이 의사소통과 완료 기준의 혼선을 일으킨 배경 중
하나였음을 기록합니다. 모든 기술적 장애의 원인이 입증됐다는 뜻은 아닙니다.
첫 입력 전 접속 안내(Connection guide)와 프로필 선택 후 최신 기록 요약
(Profile recovery summary)을 별도로 확인합니다. 기술적 훅 이벤트 이름
`SessionStart`는 유지하며, 이벤트 이름 자체가 첫 입력 전 화면 표시를 입증하지는 않습니다.

### 포함된 패키지

| 플러그인 | 소스 버전 | 기능 |
| --- | --- | --- |
| [wb Session Protocols(영문)](wb-session-protocols/README.org) | 0.12.3 | 관리용 Session Profile을 초기화하고, 저장한 작업을 재개하고, 보호된 Main 및 Sub Thread를 관리합니다. |
| [wb Security Intake(영문)](wb-security-intake/README.org) | 0.3.0 | 새 패키지, 스킬, 프롬프트, 지침의 도입 전 검토와 통합 후 재검수. |
| [wb Plugin Installer(영문)](wb-plugin-installer/README.org) | 0.4.0 | 승인 범위에 맞는 설치 계획, 스테이징(staging) 및 실제 native 설치, 설치본 적용 검증. |
| [wb Protocol to Plugin(영문)](wb-protocol-to-plugin/README.org) | 0.2.2 | 허용된 맥락에서 재사용할 절차를 추출하여 독립 패키지로 제작. |
| [wb Periodic Audit(영문)](wb-periodic-audit/README.md) | 0.2.0 | 변경의 영향을 독립 관찰과 비교합니다. 전면 점검에서는 현재 권한에 따라 Monitor와 Historian이 참여하는 15단계를 수행합니다. |
| [wb Publication Support(영문)](wb-publication-support/README.org) | 0.5.9 | 독자용 문서를 준비하고 정본과 공개 후보의 로컬 Git 커밋을 검증. |
| [wb Test Protocols](wb-test-protocols/README.md) | 0.1.5 | 동작 계약 중심의 테스트, 반례를 통한 판정 기준 검토, 재현 가능한 로그와 검증 주장 연결. |
| [wb Docker Migration(영문)](wb-docker-migration/README.md) | 0.1.2 | 교체 전후의 Docker Sandbox에서 같은 기능 목록을 검사해 유지·회귀·미검증 항목을 확인합니다. |
| [wb Project Knowledge](wb-project-knowledge/README.md) | 0.1.3 | 선택한 연결과 로컬 판본을 확인하고 지식 이관이나 업데이트를 준비합니다. |
| [wb Ontology](wb-ontology/README.md) | 0.1.0 | 용어와 관계의 의미를 정하고, 자료가 바뀌면 어떤 질문을 다시 검토해야 하는지 추적합니다. |
| [wb Scientific Modernization](wb-scientific-modernization/README.md) | 0.2.0 | 과학적 계약을 보존하고 변경 종류에 맞는 검증을 선택하며 독립 템플릿으로 인계. |
| [wb Research Audit](wb-research-audit/README.md) | 0.1.3 | 인용 출처와 작업별 권리를 분리하고 변경된 근거를 무효화하며 하나의 통합 검토 문서 작성. |
| [wb FEM Model Extraction](wb-fem-model-extraction/README.md) | 0.1.0 | 접근 가능한 모델 정보를 솔버 독립 명세로 정리하고 추론, 누락을 구분. |
| [wb Agent Profiles](wb-agent-profiles/README.md) | 0.7.1 | 전문가 배정과 역할 스냅샷을 기록합니다. 보호된 환경에서는 소속 에이전트(Affiliated Agent)의 구성원 자격도 관리할 수 있습니다. |
| [wb Multiagent System(영문)](wb-multiagent-system/README.md) | 0.1.5 | 여러 런타임의 작업 인계와 수락, 독립 검증, 작업 건별 쓰기권 조정. |
| [wb User Profile(영문)](wb-user-profile/README.md) | 0.1.1 | 안정적인 사람 식별자, 명시적으로 지정한 최초 관리자, 주석 출처와 프로젝트 거버넌스. |
| [wb User-in-Loop Review(영문)](wb-user-in-loop-review/README.org) | 0.2.5 | 모든 실제 요청의 정확한 원문, 처리 순서, 상태, 근거와 같은 언어의 응답을 기록하며, 주석 리뷰와 승인 전 준비 상태 설명을 보존합니다. |
| [wb Scientific Plotting](wb-scientific-plotting/README.md) | 0.2.0 | 자연어 plotting 요청을 내부 명세로 검증하고 템플릿 스타일을 사용하는 읽기 쉬운 Matplotlib 코드 생성. |
| [wb Active Development](wb-active-development/README.org) | 0.2.12 | 변경 범위를 평가하고 스크립트 결과를 기준과 대조하며 승인된 개발 작업을 조정합니다. |

새 작업 공간은 [Session 설정 절차(영문)](wb-session-protocols/INSTALLATION.org)와 [최초 사용자 Admin 등록 절차(영문)](wb-user-profile/INSTALLATION.org)를 따릅니다. User Profile에는 실제 사용자가 확인한 역할을 기록합니다. 보호된 관리 기능에는 해당 Admin이 서명한 결정과 운영체제로 격리된 쓰기 프로세스가 추가로 필요합니다. 기존 작업 공간은 등록된 Profile과 바인딩을 보존합니다.

Manager의 문서 유지 관리는 기존 [Active Development 규약(영문)](wb-active-development/references/protocol.org#documentation-freshness)을 따릅니다.
관련 변경, 완료 시 현재 목록을 유한한 범위로 확인하고, 기준 원본과 연결된
진입 문서, 목록, 번역을 갱신하며 소스 판본, 실제 검토 범위, 남은 미비점을
기존 작업 기록에 남깁니다. 정적 문서 검사는 제품 실행, 설치본 갱신, 상주
서비스 추가를 뜻하지 않습니다.

표는 소스 버전입니다. 기존 설치본은 검토된 업데이트 전까지 이전 버전을 유지할
수 있습니다. 요청한 `publication_support`는 컬렉션의 이름 규칙에 따라
`wb-publication-support`로 등록합니다.

Session Protocols는 같은 대화(Conversation/Thread)에서 명시적으로 요청한 프로필 전환
(Profile switch)을 지원합니다. 현재 프로필(Profile)을 저장, 검증, Parking한 뒤
연결(binding)을 바꾸고 선택한 프로필을 복원하며, 대화는 종료하지 않습니다.
[전환 규약(영문)](wb-session-protocols/PROFILE_SWITCH.org)을 읽어야 하며,
기존 설치본은 이 기능을 받으려면 별도의 검토된 업데이트가 필요합니다.

### 설치

필요한 플러그인을 고른 뒤 Agent에게 “로컬 ./candidate와 설치 도구를 실행 전에
검토하고, 저장 위치, 설정, 선택적 훅(optional hooks)을 보여주는 현재 프로젝트의
설치 계획을 준비해주세요”라고 요청합니다. 구체적인 계획을 검토하고 합의된
범위에서 설치한 뒤 설치된 절차를 사용해 봅니다. 개별 패키지만 복사하면 대상
catalog 등록과 명시된 동반 의존성도 필요합니다. 일반 문서 작업은 native 설치가
요청 범위 밖이라면 절차를 직접 읽어 적용할 수 있습니다.

준비된 계획을 제시하기 전에 소스 해시(source hashes)와 `AGENTS.md`를 포함한
현재 작업 폴더(Workspace), native 설정, 시작 경로(entrypoint)의 기준 상태를
확인합니다. 상태가 바뀌면 이후 편집 내용과 기존 승인을 보존하며 재계획합니다.

처음 설치할 때는 설정, 훅(hooks), 시작 경로 변경의 구체적인 통합 목록을 보여준
뒤 한 번에 승인할지 묻습니다. 기본 선택은 **아니오 — 개별 질문으로 진행**입니다.
60초 동안 응답이 없으면 개별 질문 방식으로 전환하지만, 시간이 지났다는 이유로
승인하거나 설치하지 않습니다. 실제 “예” 응답은 표시한 계획에만 적용합니다.
이미 받은 승인은 유지하며, native hook의 신뢰 설정은 지원되는 개별 검토
절차로 처리하고 일괄 신뢰(trust-all)로 우회하지 않습니다.

1. 검토한 배포용 복사본에 필요한 숨김 `.agents/`, 패키지 `.codex-plugin/`
   metadata, LICENSE와 리소스를 보존합니다. `.git`, `__pycache__`, `*.pyc`, `*.pyo`와
   비공개 소비자 기록은 제외하고, 공유하기 전에 실제 포함 파일을 확인합니다.
   `.gitignore`는 일반 파일 복사를 걸러주지 않습니다.
   [복사 경계(영문)](PACKAGING.org#copy-and-verify)를 참고하세요. 개별 패키지만
   복사할 때도 포함된 `LICENSE`, 리소스와 명시된 의존성이 필요합니다.
2. 후보 코드를 실행하기 전에 [wb Security Intake 절차(영문)](wb-security-intake/references/protocol.org)를
   읽고 후보와 설치 도구를 검토합니다. 처음에는 검토한 비활성 소스(inert source)로
   시작할 수 있으며, 설치 도구 자체가 먼저 설치되어 있을 필요는 없습니다.
3. [설치 안내(영문)](wb-plugin-installer/INSTALLATION.org)와
   [명령, 증명 형식 참조(영문)](wb-plugin-installer/references/installation.org)에 따라
   소스 판본에 연결된 감사와 구체적 계획을 준비하고 실제 승인 범위를 보존합니다.
   스테이징(staging), 출력된 native 명령 실행, 새 런타임(runtime) 확인,
   설치된 진입점(entrypoint)의 실제 적용까지 진행합니다. 템플릿은 승인이나
   감사 완료를 뜻하지 않습니다.
4. wb Session Protocols는 [전용 설정 절차(영문)](wb-session-protocols/INSTALLATION.org)에서
   Profile, 시작 요약(startup-summary), Parking 기능과 훅(hooks)을 명시적으로
   선택합니다. 일반 선언형 스테이징 도구(generic declarative staging helper)는
   활성 hook, MCP 패키지를 처리하지 않습니다. 선택한 hook은 지원되는 제어
   절차로 각각 검토, 검증합니다. 패키지가 발견된 것만으로 설정이 완료되지는
   않습니다. 선택 기능, 신뢰한 이벤트(trusted events), 평소의 시작 경로,
   프로필 선택, 복원 후 화면에 보이는 요약을 각각 확인합니다.

현재 프로젝트는 **Docker sandbox 안에서 Codex CLI를 실행하는 Linux/POSIX 환경**을
기준으로 합니다. `startup_summary`를 선택하면 설정 도구는 인식된 sandbox에서
평소 쓰는 `codex` 시작 경로의 검토된 등록을 기본으로 계획합니다. 설치 Agent는
출력된 활성화 명령을 실행하고 PTY에서 일반 `codex` 경로를 검증해야 합니다.
첫 입력 전 안내, 준비된 입력란(composer), 스크롤백(scrollback) 보존을 확인합니다.
사용자에게 별도 `launch.py` 명령을 넘기는 것으로 설치를 마치지 않습니다.
채팅의 일반 shell 실행 도구에 터미널이 없으면 Agent가 이 검사에 필요한 PTY를
제공합니다. [시작 경로 연결(영문)](wb-session-protocols/STARTUP_GUIDE.org)을 참고하세요.

프로젝트 전용 수동 실행은 기본 통합에서 명시적으로 빠지는 선택(opt-out)입니다.
알 수 없는 환경은 실제 시작 경로를 조정, 검증할 때까지 미완료 상태입니다.
다른 환경에서는 실행 파일 경로, 터미널 처리, 재접속 연결 방식이 달라질 수
있습니다. 로컬의 일반 `codex` 검사만으로 호스트의 `sbx run` 재접속이 확인되는
것은 아니므로, 필요한 경우 실제 재접속 경로에서 별도로 검증합니다.

검토한 로컬 소스 복사본에서 목록을 확인하는 예시입니다.

```sh
cd /path/to/wb-plugins
python3 wb-plugin-installer/scripts/plugin_installer.py inventory \
  --source ./wb-publication-support
```

이 명령은 소스 목록만 확인하며, 설치하거나 신뢰하지 않습니다. Native 등록, 활성화는
선택한 `CODEX_HOME`에 적용되어 여러 작업 폴더(Workspace)에서 보일 수 있습니다.
로컬 컬렉션이 클라이언트의 모든 네트워크 동작이 없다는 보장은 아닙니다.

### 사용 예시

설치한 뒤 해당 스킬(skill)을 사용해 다음처럼 요청할 수 있습니다.

```text
$wb-security-intake:security-intake ./candidate의 지침을 도입하기 전에 검토해주세요.
$wb-plugin-installer:plugin-installer 검토한 ./candidate를 현재 소비자 프로젝트에 설치해주세요. 구체적인 영향을 계획하고 선택적 훅(optional hooks)은 추가하지 마세요.
$wb-protocol-to-plugin:protocol-to-plugin 허용한 맥락에서 재사용할 검토 절차를 추출해주세요. 비공개 기록은 패키지 밖에 남겨주세요.
$wb-publication-support:publication-support ./my-package의 영문, 독일어, 한국어 문서를 작성하고 프로젝트 저자 표기, 중앙 출처 링크, 선택한 라이선스와 예시를 포함해주세요.
$wb-session-protocols:session-lifecycle 현재 대화(Conversation/Thread)를 확인된 프로필(Profile)에 저장하고 검사를 통과한 뒤 대화를 종료해주세요.
```

마지막 문장은 실제 종료 요청의 예시이며, 이 README를 검토하는 대화를
종료하라는 요청은 아닙니다.

### 요구사항과 한계

Native 설치, 검색(discovery)은 Linux/POSIX의 Codex 0.167.2에서 확인했습니다.
다른 클라이언트, 플랫폼은 검증이 필요합니다. 도구별 문서에 따라 Python 3.10+
또는 3.11+가 필요하며, 프로필 기록 잠금(Profile record locking)은 POSIX를
사용합니다. 대화 종료(Conversation closure) 시에는 주차 표지판과 자동차,
복구 경로, 영어와 최근 대화 언어의 종료 안내를 터미널 텍스트로 표시합니다.
영어, 독일어, 한국어는 프리셋(presets)이며, 다른 언어에는 AI 생성 번역임을
표시합니다. 영어는 한 번만 표시하며, 텍스트 출력에는 이미지 라이브러리가
필요하지 않습니다.
선택 가능한 기존 PNG renderer에는 Pillow와 폰트(fonts)가 추가로 필요하며,
기본 폰트 설정은 Linux 기준입니다. wb Publication Support는 편집 지침을 제공합니다.
wb Security Intake는 검토 시 승인 범위를 비교하는 선택 도구를 제공합니다.
실행 권한은 수신 환경에서 관리합니다.
갑작스러운 종료 시 최종 Profile 인계를 보장하지 않습니다.
[패키징 규약(영문)](PACKAGING.org)을 함께 확인하세요.

### 저자, 면책, 라이선스

텍스트, 번역, 예시에 오류나 누락이 있을 수 있으므로 실제 패키지와 환경에서
확인해야 합니다. [전체 면책 고지(영문)](DISCLAIMER.md)를 확인하세요.

**MIT 라이선스는 폴더명과 관계없이 이 컬렉션의 루트와 모든 하위 폴더**에 있는
프로젝트 소유 코드, 문서, 스킬, 스크립트, 템플릿, 에셋, 테스트, 숨김 metadata에
적용됩니다. 명시적으로 더 좁은 범위를 정한 라이선스가 있으면 그 범위에는
해당 명시가 적용됩니다. 개별 패키지의 동일한 MIT `LICENSE`는 독립 복사 시
허가문을 보존하기 위한 것입니다. 제3자 자료와 의존성의 기존 조건은 유지됩니다.
[LICENSE](LICENSE)의 표준 영문 허가문이 라이선스이며 번역 설명은 이를
변경하지 않습니다. [적용 범위, 예외(영문)](LICENSE_SCOPE.md)를 참고하세요.
소프트웨어는 **AS IS**, MIT에 따른 무보증 조건으로 제공됩니다.

소통 규약에는 코멘트 언어의 별도 피드백과 요청된 승인 전 기능 설명이 포함됩니다. User-in-Loop Review는 재사용 리뷰 절차를, Agent Profiles는 페르소나 상태와 유한한 소통, Monitoring 책임을 맡습니다. 소스 준비와 native 설치는 구분합니다.

소스 묶음에는 검토용으로 준비한 소스가 들어 있습니다. 수신 환경 설치와 공개 승인은 별도 기록에서 확인합니다.
