# RC-SKILL-001 리서치 스킬

홈과 분석 대화에서 질문 입력란에 `/`를 입력하거나 **스킬** 버튼을 누르면 서버 카탈로그를 조회한다. 입력란 바로 위에 입력란과 같은 너비로 목록을 열고, 각 항목에 스킬 이름과 적용 효과를 설명하는 문장, `/스킬-ID`를 함께 표시한다. 터치 화면에서도 선택 전에 설명을 읽을 수 있다. 입력 시작이나 공백 뒤에 `/검색어`를 입력하면 이름·ID·설명에서 대소문자 구분 없이 부분 일치하는 항목을 표시한다. 입력란에서 위·아래 방향키로 항목을 옮기고 Enter로 선택하며, Escape로 목록을 닫을 수 있다.

스킬을 선택하면 해당 `/검색어`를 제거하고 입력란에 아이콘, 이름, 제거 버튼이 있는 둥근 칩을 추가한다. 목록과 선택된 칩은 같은 아이콘을 사용한다. 시나리오 비교, 근거 브리핑, 가정 점검에는 각각 다른 아이콘과 테마 색상을 적용하며 새 카탈로그 항목에는 기본 문서 아이콘을 표시한다. 기존 질문은 유지되며 같은 입력란에 계속 쓸 수 있다. 스킬은 최대 3개를 선택하거나 개별 제거할 수 있고 해당 요청에만 적용된다. 요청이 완료되면 선택을 비우며 실패한 질문을 재시도할 때는 선택을 유지한다.

## 서버 계약

- [서버 스킬 디렉터리](../../../3-langgraph-fast/src/domains/research_canvas/skills/)의 각 `SKILL.md`가 단일 원천이다. 디렉터리명과 frontmatter의 `name`은 스킬 ID로 일치시킨다. `description`과 `metadata.label`은 목록에 쓰고 본문에는 모델 지침을 둔다. 배포 후 FastAPI 프로세스를 재시작하면 카탈로그 메타데이터를 다시 읽는다.
- `GET /research-canvas/data/skills`는 `id`, `label`, `description` 배열을 반환한다. Host는 기존 `/api/fastapi-langgraph` 프록시를 사용한다.
- 그래프 실행 입력의 `skillIds`는 선택 순서대로 보낸다. FastAPI는 형식이 잘못되었거나 등록되지 않았거나 중복된 ID를 HTTP 422로 거절한다. 질문 원문은 기존 `question`으로 전송하고 대화에도 그대로 저장한다.
- [스킬 카탈로그 어댑터](../../../3-langgraph-fast/src/domains/research_canvas/skill_catalog.py)는 `SKILL.md` 본문을 모델 입력 메시지로 추가한다. 작업본 턴의 [자동 선택](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/node/skill_selection.py)은 기존 시작 질문과 정형 요청 패턴을 사용한다. 명시 스킬을 선택 순서대로 추가하고, 같은 ID를 한 번만 적용하며, 일치한 자동 스킬을 함께 전달한다. 예를 들어 분기 매출에 근거 브리핑을 지정하면 분기 재무 조회 지침과 브리핑 지침이 모두 들어간다. 공개 입력의 3개 제한은 명시 선택에 적용한다.
- Deep Agent가 지침을 읽고 등록된 도구를 고른다. `read_sec_quarters`는 일반 공시 응답에 충분히 들어있지 않은 분기 연결 순이익·희석 EPS의 조회를 지원한다. `add_canvas_template`은 검증된 시작 예제와 고정 워크북을 등록 ID로 추가한다. SEC 파일럿, 시세, FRED, 계산, 일반 OpenUI 편집은 기존 도구를 사용한다. 결과의 OpenUI 검증과 턴의 리비전 저장은 공통 경로에서 처리한다. [도구 연결](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/node/deep_research.py)

| 스킬 | 업무 및 연결 |
| --- | --- |
| `quarterly-financials` | 분기 매출은 `read_company_filings`의 `revenue_quarters` 옵션으로 단독 분기 자료를 읽고, 연결 순이익과 희석 EPS는 `read_sec_quarters`를 사용한다. TTM PER은 최신 완료 비수정 종가와 그날까지 공시된 연속 4분기 희석 EPS를 사용한다. 편집에는 같은 관측값을 전달해 설명용 패널에서 재조회하지 않는다. |
| `market-data` | 가격·거래량·기술지표, 단순 원자재 시세, FRED WTI·VIX, CFTC 포지션, 코스피 낙폭 요청을 기존 시세·계산·편집 도구에 연결한다. |
| `macro-data` | FRED 기준금리와 기대 인플레이션, CPI·PCE, 연준 순유동성, 비용 전가 요청에서 기존 관측·계산 도구를 사용한다. |
| `company-overview` | SEC 10-K 사업 설명을 읽고, 같은 기업의 검증된 회계연도 실적에서 차트와 출처가 있는 표를 함께 구성한다. |
| `canvas-templates` | 시작 예제 5종과 삼성전자 거래량 지지·저항, OECD 경기 체크리스트, 원유 운송, 가치평가 폭포 차트, Tiger Cub·Fundsmith 워크북을 고정 ID로 연다. |
| `sec-filing-pilot` | 명시 선택 또는 기존 파일럿 진입 조건이 지정 검색 도구를 활성화한다. 기존 답변 지침과 함께 적용할 수 있다. |
| `evidence-brief`, `compare-scenarios`, `review-assumptions` | 동일한 턴의 조사·작성 지침으로 적용한다. |

## RC-PROMPT-001 조사 규칙 작성과 탐색

[프롬프트 디렉터리](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/prompts/)에서 다음 순서로 관리한다.

| 용도 | 편집 위치 | 모델이 받는 시점 |
| --- | --- | --- |
| 조사 역할과 공통 계약 | `research.md` | 조사 시스템 프롬프트의 첫 부분 |
| 매번 필요한 기본 지침 | `defaults/*.md` | 메인 파일 뒤에 파일명 오름차순으로 결합 |
| 특정 주제의 상세 규칙 | `catalog/<주제>/<규칙>.md` | 모델이 해당 파일을 요청한 턴 |
| 계획과 주제별 지침 | `planning.md`, `profiles/*.md` | 기존 계획 단계와 질문 유형 선택에 따라 추가 |

기본 규칙을 추가할 때는 `defaults/25-example.md`처럼 적용 순서를 나타내는 이름으로 UTF-8 Markdown을 저장하고 FastAPI를 재시작한다. 상세 규칙은 주제 디렉터리 아래 내용이 드러나는 이름으로 저장한다. 하위 디렉터리를 더 나눌 수 있으며 별도 등록 코드는 필요 없다. 사용자에게 제공하는 `/스킬`은 기존 스킬 카탈로그가 관리한다.

일반 조사 루프에서 에이전트는 `canvas_prompt_catalog(action="list")`로 주제 목록을 보고, 관련 경로를 다시 목록 조회한 뒤 `action="read"`로 선택한 본문을 읽는다. `name_contains`는 현재 디렉터리의 이름에서 대소문자를 구분하지 않고 후보를 좁힌다. 목록은 20개, 본문은 4,000자씩 반환한다. 다음 페이지가 있으면 응답의 `nextOffset`을 같은 경로의 `offset`으로 전달한다. 파일당 한도는 64 KiB다. 탐색 전용 호출은 턴당 여섯 번까지 별도로 집계해 공시 조회와 편집에 필요한 조사 예산을 확보한다. 카탈로그는 로컬 Markdown 전용이며 숨김 파일과 심볼릭 링크를 제외한다. 조회한 규칙은 방법론으로 사용하고, 차트와 인용은 별도의 데이터 조회 결과에 연결한다. LangGraph 조사 모델은 도구를 직접 호출하며 Codex CLI와 AGY ACP는 같은 도구를 턴 전용 MCP로 호출한다. 단일 전용 검색기로 고정된 SEC 어휘 파일럿은 기존 범위를 유지한다.

## SEC 기반 기업 소개

1. [회사 분석 기본 규칙](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/prompts/defaults/20-company-analysis.md)에 따라 미국 국내 발행사의 최근 10-K 한 건에서 Item 1·1A·7·8의 사업, 위험, 경영진 설명, 연결 재무제표를 확인한다. 최신 8-K 한 건의 제출일과 실제 Item에서 무엇이 달라졌는지 확인하고 공시 링크를 붙인다. 로컬 자료만 확인했거나 원문이 없으면 조회 범위를 밝힌다.
2. `read_company_filings(annual_years=3)`로 최근 완료 회계연도의 연결 매출과 영업이익 금액을 확인한다. 같은 통화·배율로 차트를 작성하고 원문 링크를 표에 제공한다. 결측은 비워 두고 손실은 음수로 표시한다. 사용자가 영업이익률을 요청하면 금액과 단위를 구분한다.
3. 캔버스에는 확보한 관측 ID를 하나의 생성 작업에 전달해 공시 요약과 차트·출처를 함께 작성한다. 작업본이 연결된 포괄적 공시 분석은 여러 공시와 재무 차트를 렌더링할 수 있도록 기존 조사·편집의 전체 시간 한도를 150초로 적용한다. 일반 조사와 전용 SEC 어휘 파일럿은 90초다. 특정 공시·기간·단일 지표나 표·대화 전용 요청은 지정 범위에 맞춘다.

## 검증

- RC-PROMPT-001은 Python 캔버스 회귀 406건과 Bruno 도구·스킬 회귀 5요청으로 확인했다. wheel에 조사 프롬프트와 규칙 Markdown 25개가 포함됐고 별도 환경에서 설치된 FastAPI 기동과 OpenAPI 조회가 성공했다. Codex CLI·AGY ACP는 모의 모델 실행기와 실제 턴 MCP 연결로 같은 카탈로그 도구 제공을 검증했다.
- 격리 Host와 GPT OAuth 실모델에 NVIDIA 기본 회사 분석을 요청했다. 모델이 루트와 공시 디렉터리를 차례로 조회하고 8-K 규칙 본문을 읽은 뒤, 저장소에서 확인한 10-K·8-K와 연간 재무를 조사했다. 브라우저의 매출·영업이익 차트와 공시 출처 표가 같은 세 회계기간을 사용했고 83.1초에 작업본 리비전 2로 저장됐다. 공시 본문에 연간 관측을 함께 전달하며, 이미 본문이 해석한 자료로 재무 수치만 보는 별도 자동 요약을 덧붙이지 않는다.

- Python은 `3-langgraph-fast`에서 `pnpm test tests/test_research_canvas*.py tests/server/test_research_canvas*.py tests/test_sec_lexical_pilot.py tests/server/test_threads_runs_api.py tests/server/test_postgres_runtime_contract.py`로 재현한다. 자동·명시 지침 병합, 원문 보존, 분기 자료 필터링, SEC 파일럿의 1회 검색·해석, 인용, 정형 예제, 기존 체크포인트와 저장 직전 재개, 커밋 실패 롤백을 확인했다. 382건이 통과했으며 wheel에 카탈로그의 `SKILL.md` 9개가 포함된다.
- [Bruno](../../../3-langgraph-fast/bruno-api-tests/01-langgraph/research-canvas/51-research-canvas-skills/) 5요청은 공개 메타데이터, 잘못된 ID 거절, 자동·명시 스킬의 공존, 원문·후속 턴 저장, SSE 조회·편집 기록을 검증한다. 분기 매출 픽스처에 연간 값과 다른 지표를 섞어 표·차트에 섞이지 않는지 확인한다.
- 격리한 Playwright MCP 브라우저는 실제 Host와 결정적 모델 FastAPI를 사용해 시작 질문 클릭, 같은 질문 직접 입력, 분기 재무와 근거 브리핑 명시 선택을 실행했다. 세 경로의 분기 수치·USD 단위·SEC 링크·표·차트와 저장 질문을 확인했다. 작성 영역의 칩 동작은 [Chromium 회귀](../../../1-fe-host/tests/e2e/research-canvas-skills.spec.ts)에서 다룬다.
- 기업 소개 실모델 검증은 “NVDA에 대해서 소개하는 캔버스 만들어주세요.”를 실행해 10-K의 사업 설명과 연결 매출 차트·표를 대조했다. 2024·2025·2026 회계연도 매출 60.922·130.497·215.938십억 USD가 같은 관측에서 표시되고 원문 링크가 열리는 것을 확인했다.
- [실모델 회귀 절차](../../../1-fe-host/llm-e2e/README.md)에 따라 정한 문항 중 AAPL 분기 매출·순이익 및 TTM PER을 별도 Host·FastAPI와 OAuth 모델로 수집했다. 분기 매출은 확인된 두 분기의 111.184·109.417십억 USD가 표와 막대 차트에 일치했다. 공시 링크와 확인 가능한 범위는 별도 블록에 표시했다. 분기 순이익은 4개 분기와 행별 공시 링크를 확인했다. TTM PER은 2026-12-08 비수정 종가 354.05 USD와 연속 4분기 희석 EPS 합계 8.97 USD/주로 계산한 39.47배가 표·계산 설명·답변에서 일치했다. 세 문항의 기준을 모두 충족했으며 실행 활동과 실제 UI·저장 프로그램을 각각 대조했다. 이 검증 환경에는 SEC 어휘 그래프 파일럿 세대가 설정되어 있지 않아 파일럿은 지정 검색·해석·인용을 검증하는 결정적 그래프 회귀로 확인했다.
