# RC-SKILL-001 리서치 스킬

홈과 분석 대화에서 질문 입력란에 `/`를 입력하거나 **스킬** 버튼을 누르면 서버 카탈로그를 조회한다. 입력란 바로 위에 입력란과 같은 너비로 목록을 열고, 각 항목에 스킬 이름과 `/스킬-ID`를 표시한다. 입력 시작이나 공백 뒤에 `/검색어`를 입력하면 이름·ID·설명에서 대소문자 구분 없이 부분 일치하는 항목을 표시한다. 입력란에서 위·아래 방향키로 항목을 옮기고 Enter로 선택하며, Escape로 목록을 닫을 수 있다.

스킬을 선택하면 해당 `/검색어`를 제거하고 입력란에 아이콘, 이름, 제거 버튼이 있는 둥근 칩을 추가한다. 목록과 선택된 칩은 같은 아이콘을 사용한다. 시나리오 비교, 근거 브리핑, 가정 점검에는 각각 다른 아이콘과 테마 색상을 적용하며 새 카탈로그 항목에는 기본 문서 아이콘을 표시한다. 기존 질문은 유지되며 같은 입력란에 계속 쓸 수 있다. 스킬은 최대 3개를 선택하거나 개별 제거할 수 있고 해당 요청에만 적용된다. 요청이 완료되면 선택을 비우며 실패한 질문을 재시도할 때는 선택을 유지한다.

## 서버 계약

- [서버 스킬 디렉터리](../../../3-langgraph-fast/src/domains/research_canvas/skills/)의 각 `SKILL.md`가 단일 원천이다. 디렉터리명과 frontmatter의 `name`은 스킬 ID로 일치시킨다. `description`과 `metadata.label`은 목록에 쓰고 본문에는 모델 지침을 둔다. 배포 후 FastAPI 프로세스를 재시작하면 카탈로그 메타데이터를 다시 읽는다.
- `GET /research-canvas/data/skills`는 `id`, `label`, `description` 배열을 반환한다. Host는 기존 `/api/fastapi-langgraph` 프록시를 사용한다.
- 그래프 실행 입력의 `skillIds`는 선택 순서대로 보낸다. FastAPI는 형식이 잘못되었거나 등록되지 않았거나 중복된 ID를 HTTP 422로 거절한다. 질문 원문은 기존 `question`으로 전송하고 대화에도 그대로 저장한다.
- [스킬 카탈로그 어댑터](../../../3-langgraph-fast/src/domains/research_canvas/skill_catalog.py)는 Deep Agents `SkillsMiddleware`로 메타데이터를 읽고 `pinned_skills`를 모델용 `HumanMessage`로 변환한다. 조사 루프는 질문과 스킬 메시지를 함께 받고, 분석 대화의 설명·편집·생성 경로는 선택 지침을 해당 모델 입력에 전달한다. 스킬을 선택한 턴은 일반 템플릿 단축 경로 대신 모델 실행 경로를 탄다. 스킬 본문은 현재 실행의 모델 입력에 사용하며 저장 대화에는 질문과 답변을 기록한다.

## 검증

- [Prompt Input Storybook](../../../1-fe-host/src/_pages/research-canvas/ui/ResearchCanvasPromptInput.stories.tsx)의 `SelectedSkills`와 `MobileDark`를 `pnpm -C 1-fe-host storybook`으로 열어 격리 Chrome에서 확인했다. 라이트 화면의 아이콘·색상·제거 버튼, 제거 후 입력 포커스와 본문 유지, 320px 다크 화면의 긴 이름 줄바꿈·기본 아이콘·비활성 제거 버튼을 검증했다. Host 타입 검사와 변경 파일 ESLint를 통과했으며 Playwright는 생략했다.
- [Bruno](../../../3-langgraph-fast/bruno-api-tests/51-research-canvas-skills/)는 메타데이터 목록, 미등록·중복 ID 거절, 선택 순서대로의 본문 전달, 원문 보존, 같은 스레드의 후속 턴을 확인한다. 정상 응답은 기존 [결정적 모델 픽스처](../../../3-langgraph-fast/tests/fixtures/research_canvas_agent_tools_app.py)를 사용한다.
- [Chromium 회귀](../../../1-fe-host/tests/e2e/research-canvas-skills.spec.ts)는 선택과 제거, 선택 후 텍스트 추가, 전송과 선택 초기화를 확인한다.
- 슬래시 검색 변경에서는 위 회귀에 입력란 위 목록 위치, ID 부분 검색, 검색어 제거, 빈 결과와 Escape 동작을 추가했다. `pnpm -C 1-fe-host typecheck --incremental false`와 변경 파일 ESLint를 통과했다. 로컬 Host의 `/research-canvas` 응답에서 변경된 번들을 확인했고 프록시로 카탈로그 3개를 조회했다. Playwright CLI 및 MCP 브라우저 검증은 사용자 요청에 따라 생략했다.
- 리서치 캔버스 Python 회귀 307건, Bruno 3요청, Chromium 스킬·채팅 스크롤 회귀 2건, Host 타입 검사·변경 파일 ESLint를 통과했다. Python wheel에 세 `SKILL.md`가 포함됨을 확인했다. 관련 Python 파일의 Ruff 진단 5건은 이 변경 전에도 같은 코드에서 재현됐다.
- 격리 Playwright 브라우저와 OAuth 프록시의 `gpt-6.2-sol`로 가상 비용 비교 질문을 실행했다. 사전에 정한 기준은 12개월 단위 환산, 두 금액의 근거 구분, 설치비 가정과 손익분기점 표시였다. 화면과 답변에 B의 연환산 96만 원, A와의 차이 24만 원, 계약서·견적서 구분, 미확정 설치비가 모두 표시돼 이 문항은 통과했다. 입력 사례는 사용자가 제공한 가상 숫자만 사용한다.
