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

## SEC 기반 기업 소개

1. `read_filing_report`에서 요청 종목의 10-K와 Item 1 사업 설명을 확인한다. 원문 발췌와 공시 링크를 본문 생성에 전달한다.
2. `read_company_filings(annual_years=3)`로 최근 완료 회계연도의 연결 매출과 확인 가능한 영업이익률을 읽는다. 회계연도 종료일과 단위, 공시 원문을 함께 확인한다.
3. `edit_canvas`에서 사업 소개와 매출 차트, 링크가 있는 표를 한 번에 작성한다. 차트와 표는 같은 연간 관측을 사용한다. 확인 가능한 기간만 표시하고 비교 가능한 수치가 없으면 조회 범위를 설명한다. 명시적인 표 전용·대화 전용·인라인 요청은 요청 범위를 따른다.

## 검증

- Python은 `3-langgraph-fast`에서 `pnpm test tests/test_research_canvas*.py tests/server/test_research_canvas*.py tests/test_sec_lexical_pilot.py tests/server/test_threads_runs_api.py tests/server/test_postgres_runtime_contract.py`로 재현한다. 자동·명시 지침 병합, 원문 보존, 분기 자료 필터링, SEC 파일럿의 1회 검색·해석, 인용, 정형 예제, 기존 체크포인트와 저장 직전 재개, 커밋 실패 롤백을 확인했다. 382건이 통과했으며 wheel에 카탈로그의 `SKILL.md` 9개가 포함된다.
- [Bruno](../../../3-langgraph-fast/bruno-api-tests/01-langgraph/research-canvas/51-research-canvas-skills/) 5요청은 공개 메타데이터, 잘못된 ID 거절, 자동·명시 스킬의 공존, 원문·후속 턴 저장, SSE 조회·편집 기록을 검증한다. 분기 매출 픽스처에 연간 값과 다른 지표를 섞어 표·차트에 섞이지 않는지 확인한다.
- 격리한 Playwright MCP 브라우저는 실제 Host와 결정적 모델 FastAPI를 사용해 시작 질문 클릭, 같은 질문 직접 입력, 분기 재무와 근거 브리핑 명시 선택을 실행했다. 세 경로의 분기 수치·USD 단위·SEC 링크·표·차트와 저장 질문을 확인했다. 작성 영역의 칩 동작은 [Chromium 회귀](../../../1-fe-host/tests/e2e/research-canvas-skills.spec.ts)에서 다룬다.
- 기업 소개 실모델 검증은 “NVDA에 대해서 소개하는 캔버스 만들어주세요.”를 실행해 10-K의 사업 설명과 연결 매출 차트·표를 대조했다. 2024·2025·2026 회계연도 매출 60.922·130.497·215.938십억 USD가 같은 관측에서 표시되고 원문 링크가 열리는 것을 확인했다.
- [실모델 회귀 절차](../../../1-fe-host/llm-e2e/README.md)에 따라 정한 문항 중 AAPL 분기 매출·순이익 및 TTM PER을 별도 Host·FastAPI와 OAuth 모델로 수집했다. 분기 매출은 확인된 두 분기의 111.184·109.417십억 USD가 표와 막대 차트에 일치했다. 공시 링크와 확인 가능한 범위는 별도 블록에 표시했다. 분기 순이익은 4개 분기와 행별 공시 링크를 확인했다. TTM PER은 2026-12-08 비수정 종가 354.05 USD와 연속 4분기 희석 EPS 합계 8.97 USD/주로 계산한 39.47배가 표·계산 설명·답변에서 일치했다. 세 문항의 기준을 모두 충족했으며 실행 활동과 실제 UI·저장 프로그램을 각각 대조했다. 이 검증 환경에는 SEC 어휘 그래프 파일럿 세대가 설정되어 있지 않아 파일럿은 지정 검색·해석·인용을 검증하는 결정적 그래프 회귀로 확인했다.
