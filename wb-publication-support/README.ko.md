# wb Publication Support

[AI 생성 텍스트 (AI-generated text)](#ai-생성-상세-정보)

[English(영어)](README.md), [Deutsch(독일어)](README.de.md), [한국어](README.ko.md)

독립 프로젝트 Workbench(`wb`)의 일부입니다. 패키지 ID: `wb-publication-support`.
소스 버전: **0.5.9**.
소스 준비만으로 기존 설치본이 갱신되지는 않습니다.

전체 다국어 저장소 문서, 저자, AI 출처, 예시, 면책 설명과 라이선스 범위를
준비합니다. 새 `documentation-system` 스킬은 재사용할 매뉴얼, 튜토리얼, 참조
문서, 웹사이트, 슬라이드, 근거 보고서와 선택적 동작 검증을 추가합니다.
기존 `publication-support` 스킬과 선택자(selector)는 계속 사용할 수 있습니다.

공개 후보 준비 전 [소스 단위 문서 검토(영문)](references/documentation-system.org#source-unit-documentation-review)를 코드, 스크립트, 설정, 데이터에 적용합니다.

Git으로 관리하는 공개 준비에서는 프로젝트 권한 범위에서 정본과 공개 후보의 로컬 커밋을 검증하고 정확한 식별자를 기록합니다. [Git](references/protocol.org#git-commit-and-candidate-identity)

공개 후 Workbench는 공개 커밋을 검증하고, 이전 대상을 보존하면서 로컬 `publish` 태그를 갱신합니다. [publish](references/protocol.org#verified-publication-tag)

독자가 내려야 하는 판단부터 설명합니다. 개념과 작동 조건을 실제 사용 예, 실패 시 조치, 결과의 한계와 연결합니다. 관계를 명확히 보여줄 때 그림을 넣습니다. [기술 설명과 독자 점검 방법(영어)](references/documentation-system.org#technical-explanation).

먼저 wb-templates에서 알맞은 양식을 찾습니다. 일반 분석에는 Quarto 비교 예시를 활용합니다. 끝의 [소프트웨어 인용과 라이선스 표](references/protocol.org#software-notices)에 기여자, 용도, 원본 스냅숏, 실제 사용 판본과 적용 고지를 적습니다. 본문에는 짧은 식별자, 마지막 표에는 전체 해시를 적습니다.

## 절차 선택

- [publication-support(영문)](skills/publication-support/SKILL.md)는
  [공개 문서 규약(영문)](references/protocol.org)과
  [문서 출처 정책(영문)](references/documentation-sources.org)을 안내합니다.
  선택한 공개 언어, 저자 표기, 라이선스와 공개 준비에 사용합니다.
- [documentation-system(영문)](skills/documentation-system/SKILL.md)은
  [문서 시스템 절차(영문)](references/documentation-system.org)도 필수로 읽습니다.
  반복 가능한 프로젝트 문서와 선택적 근거 평가에 사용합니다.
- [유한한 다관점 검토(영문)](references/multi-perspective-review.org)는 요청과
  위임 권한이 있을 때 적용합니다. 독자, 기술, AI 법률, 라이선스 관점은 동의나
  전문적 승인을 대신할 수 없습니다.

Markdown 스킬 진입 문서는 관련 Org 파일 전체를 읽도록 요구합니다. 링크만으로
내용이 로드되지는 않습니다. Org는 Emacs org-mode의 일반 텍스트 형식으로,
읽는 데 Emacs가 필요하지 않습니다. Markdown의 `# Heading` / `## Heading`은
Org의 `* Heading` / `** Heading`에 대응합니다. Org 로컬 링크는
`[[file:path][label]]`, 제목 메타데이터는 `#+title:`을 사용합니다.
코드, 예시 블록은 비활성 텍스트이며 실행 요청이 아닙니다.

## 모드, 입력, 출력

모든 모드에서 동일한 작업, 템플릿 구조를 사용합니다. 명시적 출처, 제외 범위,
템플릿과 판본, 문서 판본, 언어, 에셋, 주장, 근거, 출력 위치를 지정합니다.
기본 동작은 원본 출처와 로컬 작업을 보존합니다.

| 모드 | 수행 범위 |
| --- | --- |
| `documentation-only`(기본) | 선택한 출처를 읽고 문서를 준비, 렌더링합니다. 동작 주장은 `not-evaluated`로 유지하며 제품 예시나 테스트를 실행하지 않습니다. |
| `evidence-review` | 선택한 기존 테스트, 로그, 근거를 검토합니다. 새 런타임 실행 없이 일치하는 근거로 주장을 뒷받침할 수 있습니다. |
| `executable-verification` | 사전 점검 후 명시적으로 허용된 유한 실행 절차만 실행합니다. 권한이나 필수 특권이 없으면 시작 전에 `blocked`로 기록하며 자동 수정하지 않습니다. |

공개 문서 품질 검사(Publication QA)는 동작 근거와 독립적입니다. 링크, 렌더링,
번역 검사를 통과해도 문서 대상 제품의 동작이 검증되지는 않습니다.
요구사항 → 테스트 → 실제 결과 → 구현 출처 핀(source pins)을 안정적인 ID로
연결합니다. 출처 인용, 근거, 스크린샷을 구분하며 근거 부재는 결함이 아닙니다.
AI 문서나 Agent 간 동의는 자체 주장을 입증하지 못합니다.

주장 상태는 `not-evaluated`, `supported-by-existing-evidence`,
`verified-by-executed-test`, `failed`, `blocked`,
`requires-researcher-review`입니다. 실제 평가한 소스 판본과 환경,
근거의 시점, 동일성 한계, 독립된 Publication QA를 기록합니다.

비활성 [작업 예시(JSON)](assets/documentation-task.example.json),
[요구사항 예시(JSON)](assets/documentation-requirements.example.json),
[보고서 예시(JSON)](assets/documentation-report.example.json),
[공개 문서 기록 템플릿(영문)](assets/publication-record.org)은 예시, 템플릿이며
근거나 실행 절차가 아닙니다. 작성한 기록은 사용하는 프로젝트에 보관합니다.

## 사용, 의존성

이미 만들어진 문서를 다룰 때는 [로컬 문서 명령 예시](references/document-utility-examples.org)(영문)를
참고하세요. 플러그인 호출 없이 Markdown 슬라이드를 렌더링하고, HTML을 미리 보고,
슬라이드를 PDF로 저장하고, 복사한 파일을 검증할 수 있습니다.

소스 0.5.9 판본을 설치한 뒤 사용할 요청 예시입니다.

```text
$wb-publication-support:publication-support ./my-package의 전체 영어, 독일어, 한국어 README를 준비하고 프로젝트 저자를 표기하고 중앙 문서 출처를 연결하며 선택한 라이선스를 설명해주세요. 공개하지 마세요.
$wb-publication-support:documentation-system ./my-doc-task에 명시한 출처의 사용자 안내서를 documentation-only 모드로 준비해주세요. 동작 주장은 not-evaluated로 유지하고 Publication QA를 별도로 보고해주세요.
```

소스를 직접 사용할 때는 선택한 소스 스킬과 필수 Org 참조를 명시적으로 읽고,
설치본 적용이 아닌 소스 직접 적용으로 보고합니다. 일반적인 허용된 수동
문서 작업에 native 설치가 필수인 것은 아닙니다.

선택적 동반 프로젝트 **wb-templates**는 일반 템플릿, 기준 기계 스키마, 검증,
렌더링 CLI를 소유합니다. 실제 catalog와 명령을 확인하며, 이 플러그인은
엔진이나 중복 검증기를 제공하지 않습니다. **wb-applications**는 애플리케이션
내용과 등록을 소유합니다. 사용하는 프로젝트는 근거, 과학적 판단, 경로, 제외 범위,
권한, 비공개 기록을 소유합니다. 같은 의미 필드를 유지하며 수동 적용도 가능합니다.

출처, 공개 경계와 통합 후 검토에는 **wb Security Intake**, 추출, 패키징에는
**wb Protocol to Plugin**, 요청된 설치에는 **wb Plugin Installer**를 사용합니다.
없는 도구는 공백으로 보고하고 의존성을 조용히 내려받거나 설치하지 않습니다.
위임은 선택 사항이며 실제 권한이 필요하고, 설치되어 있다면 사용하는
프로젝트의 Agent Profile 수명주기를 따릅니다.

이 선언형 패키지는 스크립트, 렌더러, hook, MCP 서버, 서비스, 검색 데이터베이스,
네트워크, 모델 호출, 자동 테스트, 자동 위임을 포함하지 않습니다. 호스트 설정과
신뢰 상태도 바꾸지 않습니다. 실제 렌더링, 테스트 도구에는 별도 의존성과 영향이
있을 수 있으므로 그 범위를 따로 검토하고 허용해야 합니다.

## 설치, 확인, 한계

구체적인 계획과 실제 사용자 허용 범위에 따라
[설치, 제거 절차(영문)](INSTALLATION.org)를 사용합니다. 복사본에는 LICENSE,
숨김 호환 manifest, 스킬과 리소스, 대상이 지원하는 등록 방식이 필요합니다.
복사는 설치가 아니며 기존 설치 판본은 검토된 native 업데이트가 필요합니다.
Native 제거는 작성한 문서와 사용 프로젝트의 기록을 보존합니다.

Manifest 일치, 로컬 링크, 선택 언어의 주제, 명령 일치, 라이선스, 출처 고지,
격리된 독립 복사본을 확인합니다. 유한한 작업에서 실제 출력과 모드 경계를
검토합니다. 구조 검사, 렌더링, 소스 적용, native 검색, 동작 검증은 서로 다른
근거입니다. 이 패키지는 일반 텍스트의 선언형 지침이며, 렌더러나 클라이언트
지원은 실제 환경에서 확인해야 합니다. 이번 소스 판본은 새로운 native 설치를
주장하지 않습니다. 효과와 컨텍스트, 토큰 절감은 한정된 실제 비교 없이는
측정되지 않은 것으로 남습니다.

문서, 번역, 예시, 근거 판단에 오류나 누락이 있을 수 있습니다. 이 절차는
접근 경계를 강제하거나 보안, 과학적 정확성, 원어민 번역, 법적 권리를 인증하지
않습니다. 준비, 설치만으로 공개, 업로드,
Git 작업이나 선택 범위 밖 실행이 허용되지는 않습니다. 정한 작업 경계에서
마치며 지속 감시 서비스를 요구하지 않습니다.

## 언어별 판본과 라이선스

영어가 이 README의 유지 원문입니다. 독일어, 한국어는 전체 내용을 수동 관리하는
번역이며 주제와 명령의 일치를 검토했으며, 원어민 검토를 뜻하지 않습니다.
연결한 상세 절차는 영문입니다.

포함한 표준 [MIT LICENSE(영문)](LICENSE)는 명시적으로 더 좁은 범위를 정한
고지가 없는 한 이 패키지 전체의 프로젝트 소유 문서, 스킬, 템플릿, 에셋, 숨김
metadata에 적용됩니다. 제3자 조건은 보존하며 저자가 소유하지 않은 권리를
이 허가로 재부여할 수 없습니다. 독립 복사본에는 LICENSE를 유지합니다.
영문 허가문이 기준이며 번역 설명은 이를 바꾸지 않습니다. 소프트웨어는
**AS IS**, 해당 라이선스의 무보증 조건으로 제공됩니다. 소스 준비는 공개가
아닙니다.

## 탐색과 애플리케이션에서 열기

[출판물 탐색과 애플리케이션 통합 기준(영문)](references/publication-navigation.org)은 장표와 연속 문서의 페이지, 절을 구분합니다. 실제 앱에서 검색하고 여는 경로, 개발 소스와 설치 버전, 렌더링 품질과 승인된 동작 검증을 따로 기록합니다. 문서만 만드는 작업이 앱 테스트를 자동 실행하지 않습니다.

## 기능 도움말과 전체 범위 확인

앱 기능이나 문맥별 도움말을 문서화하기 전에
[기능 도움말 절차(영문)](references/feature-help.org)를 전체 읽습니다. 세 층을
구분합니다. 짧은 코드, 레이아웃 안내는 용도와 현재 대상을, 문서 요약은 작업의
맥락과 시작 경로를 설명합니다. 상세 기능 도움말은 단계, 결과, 사용 불가 상태,
원출처 링크를 소유합니다. 종합 안내서는 더 넓은 자기 주제의 소유권을 유지합니다.
코드 도움말 문자열 → 상세 도움말 → 요약 → 종합 소유 문서로 이어지는 경로와
상호 링크를 제공합니다. 코드에는 안정적인 기능 ID와 짧은 글을 두며 매뉴얼
전체를 중복해서 넣지 않습니다.

관련 변경 뒤에는 선언한 현재 목록의 모든 기능을 확인합니다. 탐색, 명령, 독립된
패널, 편집기, 주요 컨트롤, 정확한 anchor, 원출처, 세 층과 명시적인 `scaffold`,
도움말 누락 상태를 포함합니다. `documented`는 내용 범위 표기이며 동작 검증이
아닙니다. 선택한 모드에 따라 산출물 QA, 앱 전달, 제품 동작을 따로 기록하고,
documentation-only 작업은 앱 테스트를 실행하지 않습니다. 선택적인 문서
템플릿은 metadata 연결을 설명할 수 있습니다. 이 플러그인은 resolver, 서비스,
hook, 모델 호출, 자동 감사를 추가하지 않습니다.

## 짧은 문서화 요청

**“현재 프로젝트를 문서화해 주세요.”**처럼 간단히 요청하면 현재 프로젝트에
[documentation-system 스킬](skills/documentation-system/SKILL.md)을 적용하고
[짧은 요청 처리 기준(영문)](references/documentation-request.org)을 따릅니다.
확인된 맥락과 기존 기준을 재사용해 읽기 시작 페이지와 연속형 매뉴얼, 웹 문서를
제공하며, 요청되었거나 기존 기준에 포함된 경우 상세 브라우저 매뉴얼과 선택된 Reveal.js, PDF, PPTX 요약을 제공합니다.
결과에 영향을 미치는 미확정 선택만 확인합니다.
[문서화 담당 및 검토 절차(영문)](references/protocol.org#documentation-agent-review)는
프로젝트 지침을 따릅니다. Workbench에서는 지정된 Communication Agent가
문서 작업을 맡고 별도의 Publication Support Agent가 기본으로 검토합니다.
프로젝트 책임자는 두 역할 중 하나를 명시적으로 제외할 수 있습니다.

[플러그인 절차 — 영어](references/documentation-system.org#documentation-environments)로
현재 프로젝트에서 바로 시작합니다. **wb-templates**는 선택해서 쓸 문서 구조,
예제와 Quarto, Reveal.js, PPTX 도구를 제공합니다. 제품에 별도의 UI나 연동이
있으면 해당 제품의 진입점을 사용합니다. 기본 모드는
`documentation-only`이며 선택한 기존 근거 검토는 `evidence-review`입니다.
제품 테스트, 의존성 설치, 공개와 Agent 지정에는 프로젝트의 권한 범위를
따릅니다. 실제 산출물을 확인하고 바로 읽을 수 있는 링크를 제공합니다.

## 실제 사용할 수 있는 애플리케이션 매뉴얼

[실사용 매뉴얼 소유 절차(영문)](references/documentation-system.org#practical-application-manuals)는 첫 유용한 결과까지 연결된 경로, 기본 지원 기능의 완전한 최소 실행 예시, 실행 위치, 준비 조건, 예상 출력과 복구 방법을 요구합니다. 한 흐름이 여러 기능을 포함할 수 있습니다. 여러 환경을 사용하는 매뉴얼에는 수행, 데이터 흐름 다이어그램을 넣고 개념과 현재 구현체를 구분합니다. 운영자, Host 설정의 조건과 검증 한계를 명시합니다. 실행 가능한 예시 자체는 실행 권한, 실제 연동 검증이나 사람의 수용성을 뜻하지 않습니다.

[탐색과 출판 검증(영문)](references/publication-navigation.org)에서 판본 정보, PDF 상대 링크, 목차 항목과 예제 복사를 다룹니다.

## 저자 및 프로젝트 정보

Gunwoo Park은 Workbench 프로젝트 저자이자 책임자(Project Director)입니다. 이
Workbench 패키지의 개념과 방향을 정했습니다. 프로젝트 페이지에 저자의 소개
편지가 있습니다. [Workbench 프로젝트 페이지(영문)](https://github.com/gwpark-git/agentic-workbench#readme)

## AI 생성 상세 정보

이 패키지 문서의 초안과 수정 작업에 Gunwoo Park의 지휘 아래 AI를 사용했습니다.
패키지의 출처 기록에는 작성 환경과 소스 이력이 있습니다.
[상세 출처 기록(영문)](PROVENANCE.org#ai-generation-details)
