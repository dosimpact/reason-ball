# 리서치 캔버스

Host의 `/research-canvas`는 전용 LangGraph 그래프 `research_canvas_agent`의 결과를 공용 OpenUI Lang으로 표시한다. 편집 가능한 작업본은 스레드별 LangGraph 체크포인트에 저장하고 공개 발행본은 Host SQLite에 저장한다. 리서치 캔버스 블록은 갤러리, Library Explorer, Storybook의 리서치 캔버스 분류에서 확인한다.

현재 저장 흐름은 [스레드별 서버 작업본](#rc-draft-001-스레드별-서버-작업본)에서 확인한다. [Dynamic Canvas 통합 런북](../../human-docs/3.dynamic-canvas-openui/runbook/index.html#research-current)은 사용 실습과 코드 지도를 제공한다.

## 에이전트 그래프

**RC-GRAPH-001. 단일 실행 그래프.** `research_canvas_agent`는 `START → prepare_turn → commit_turn → END`로 실행한다. `prepare_turn`은 캔버스 작업본 버전과 대화 ID를 확인한다. `commit_turn`은 전용 처리 경로 또는 모델·도구 반복을 실행한다. 조회·편집·할 일 이벤트는 기존 SSE로 보내고, 검증을 마치면 작업본과 대화 턴을 한 리비전으로 기록한다. 취소나 실행 실패 전에 준비한 변경은 저장하지 않는다. 이전 `desk_agent` 별칭과 체크포인트의 작업본·리비전은 계속 읽으며, 이전 노드 이름으로 전달한 인터럽트는 실행 전후 경계로 연결한다. [실행 그래프](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#agent-graph) · [그래프 구현](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/workflow.py) · [모델·도구 실행](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/node/deep_research.py)

**RC-GRAPH-STRUCTURE-001. 에이전트 패키지 구조.** `workflow.py`는 그래프 노드를 연결하고 기존 실행 진입점을 제공한다. `state.py`와 `schemas.py`는 그래프 입력·체크포인트 상태와 요청·계획 스키마를 정의한다. `node/`는 턴 준비·계획·실행·커밋과 `node/openui/`의 화면 프로그램 구성을 맡는다. `prompts/`는 계획·조사·응답에 쓰는 프롬프트 원문을 담는다. `tools/research/`는 데이터 조회와 계산을, `tools/editing/`은 캔버스 편집 입력과 배치 명령 해석을 맡는다. FastAPI와 그래프는 `draft_document.py`의 작업본 검증을 공유한다.

## 캔버스와 분석 대화

인라인 채팅의 OpenUI 소스와 입력 바인딩은 작업본의 `conversation[]`에 턴별 `inlineChatProgram`·`inlineChatState`로 저장한다. 기존 저장본의 `answerProgram`·`answerState`는 읽을 때 변환한다. 두 이름이 있으면 새 필드를 우선하며 다음 저장부터 새 필드만 기록한다. LangGraph 실행 결과는 `result.inlineChatProgram`을 제공하고, SSE `answer` 이벤트의 `program`은 Host에서 `inlineChatProgram`으로 매핑한다. 작업본의 최상위 필드는 [프로젝트 용어사전](../tech-shared/glossary.md#인라인-채팅과-캔버스)의 캔버스 프로그램·상태 정의를 따른다.

화면 폭이 1024px 이상이면 왼쪽에 분석 캔버스, 오른쪽에 채팅을 표시한다. 더 좁은 화면에서는 두 영역을 세로로 배치하고 바로가기 링크를 제공한다. 기존에 저장한 리서치 캔버스를 다시 열면 ‘분석 대화’에 있던 질문과 답변이 시간순으로 채팅에 나타난다. 채팅 입력창에서는 전송 아이콘 하나로 요청을 보낸다. 선택한 블록 제목은 입력창에 참조로 표시되고 전송한 메시지에도 남는다. 예를 들어 같은 블록을 선택한 채 “이 수치가 무슨 뜻이야?”를 보내면 채팅에 답하고, “이 설명을 한 줄로 줄여줘”를 보내면 그 블록을 수정한다. 캔버스 설명을 요청하면 채팅에 답하고, 블록을 추가하거나 수정하는 요청은 왼쪽 캔버스에 반영한다.

**RC-SELECT-001 · 수정사항 28.** 블록 본문이나 선택 컨트롤을 일반 클릭하면 그 블록만 선택한다. Ctrl 또는 ⌘를 누른 채 클릭하면 클릭한 블록만 추가하거나 해제한다. Shift 클릭은 마지막 선택 기준점에서 클릭한 블록까지 양 끝을 포함해 캔버스 순서대로 선택한다. 연속 Shift 클릭은 같은 기준점에서 범위를 다시 계산한다. 키보드에서는 선택 컨트롤의 Space 또는 Enter로 해당 블록을 추가하거나 해제한다. 선택한 블록은 입력창에 함께 표시되며 한 질문에 최대 8개를 참조로 전송할 수 있다. 질문 말풍선, 참조 칩, 작성 영역은 각각 Host 디자인 시스템의 `muted`, `secondary`, `card` 표면 색상과 대응하는 전경 토큰을 사용한다.

**RC-RUN-LOCK-001 · 수정사항 27.** 채팅 요청을 보내거나 열린 스레드의 서버 상태가 실행 중으로 확인되면 블록 선택·이동·편집, 패널 입력·새로고침과 작업본 도구를 잠근다. 캔버스에 블록이 표시된 상태에서는 상단에 진행 안내를 표시한다. 첫 블록을 기다리는 동안에는 채팅에서 실행 활동을 확인할 수 있다. 실행 중 미리보기와 현재 탭이 시작한 실행의 취소 버튼도 제공한다. 실행을 마치고 최신 작업본을 불러오면 잠금이 풀린다. 현재 탭의 요청은 전송 시점부터 잠그고, 이미 열려 있는 스레드에서 다른 탭의 실행은 약 2초 간격으로 확인한다.

**RC-COMPOSER-001 · 수정사항 29.** 홈과 캔버스 채팅 질문 입력창에서 Enter는 질문을 전송하고 Shift+Enter는 줄바꿈을 추가한다. 한글 등 입력기에서 문자를 조합하는 동안 Enter는 입력기가 처리한다.

**RC-WORKBENCH-001 · 수정사항 30.** 화면 폭이 1024px 이상일 때 캔버스와 분석 대화 사이의 분할선을 드래그하거나 포커스한 뒤 좌우 방향키를 눌러 두 영역의 너비를 조절한다. 기본 비율은 캔버스 70%, 분석 대화 30%다. 최소 너비는 각각 분할선 너비를 제외한 작업 영역의 40%, 30%다. 분할선을 두 번 클릭하면 기본 비율로 돌아간다. 좁은 화면에서는 두 영역을 세로로 배치한다. 너비를 바꾸는 동안 작업본과 작성 중인 질문은 유지된다.

캔버스 블록과 분석 대화의 Markdown 목록은 공용 렌더러에서 글머리표, 번호와 하위 목록을 표시한다. [OpenUI Markdown 목록 표시](../tech-shared/1-fe-host/open-ui.md#openui-markdown-001--markdown-목록-표시)

캔버스 제목과 현재 연결 종목은 작업 영역 맨 위의 전체 너비 도구 막대에 표시한다. 헤더의 상단·좌우 바깥 여백은 0이며, 하단 구분선 아래에서 본문 여백이 시작된다. 종목 배지를 누르면 검색·변경 입력창이 열린다. 폴더 아이콘은 저장된 캔버스 전환, 더보기(⋯)는 되돌리기·다시 실행·PDF 인쇄·공유를 제공한다.

채팅의 각 질문에는 펼치거나 접을 수 있는 실행 활동 기록이 있다. 실행 중에는 현재 작업을 움직이는 글자로 표시한다. 에이전트가 보낸 작업 단계와 실제 데이터 조회의 시작·완료·실패가 순서대로 나타난다. 같은 조회의 시작과 결과는 한 줄에서 갱신한다. 발행본과 별개로 작업본의 대화에 활동을 저장하므로 완료 후에도 다시 열어볼 수 있다.

실행 활동에서 할 일 항목과 완료 개수에는 체크리스트 아이콘을, 도구 호출 항목에는 렌치 아이콘을 표시한다. 실행 중 목록을 접었을 때 최신 활동이 도구 호출이면 요약에도 렌치 아이콘을 표시한다.

**RC-REASONING-001 · 수정사항 33.** 모델 제공자가 요약을 보내면 **실행 활동**의 실행 단계에 항목을 추가한다. 실행 활동을 펼치면 뇌 아이콘 옆에 추론 요약 본문이 바로 보인다. 본문은 마크다운 서식을 적용하고 글자 크기는 다른 실행 단계와 맞춘다. 상태, 도구 호출, 추론 요약은 같은 LangGraph 커스텀 이벤트 기록기를 거치며 첫 이벤트가 전달된 순서대로 쌓인다. SSE `reasoning_summary`의 `id`는 한 턴 내 모델 호출을 구분한다. 같은 호출의 후속 요약은 기존 항목을 갱신한다. 성공한 턴은 `activities`를 저장해 새로고침 후 복원한다. 기존 턴의 `reasoningSummary`는 복원 시 실행 단계 끝에 표시한다. 모델에 전달하는 다음 질문의 대화 기록에는 이전 요약을 포함하지 않는다. 요약을 받지 못한 호출의 항목은 생기지 않는다.

OpenAI Responses에 `reasoning.summary=auto`를 요청한다. OAuth 프록시의 GPT-6 계열 캔버스 요청에는 `effort=medium`을 사용한다. 요약의 `summary_text`만 전달하고 완료 응답의 요약으로 스트리밍 조각을 확정한다. 공급자가 요약 옵션을 명시적으로 거절하면 옵션을 빼고 한 번 재시도한다. [OpenAI의 추론 요약](https://developers.openai.com/ko-KR/api/docs/guides/reasoning?api-mode=responses#reasoning-summaries)

채팅이 맨 아래에 있으면 새 메시지와 실행 활동을 자동으로 따라가며, 화면 크기가 달라져도 최신 메시지를 유지한다. 위로 스크롤해 이전 메시지를 읽는 동안에는 현재 위치를 유지하고, 다시 맨 아래로 내려오면 자동으로 따라간다.

**RC-UI-001. 작업 화면 조작.** 좁은 화면에서 바로가기 링크를 사용하면 스크롤과 키보드 포커스가 함께 이동한다. 블록을 방향키로 옮긴 뒤에는 작업본 저장이 끝나면 같은 핸들에서 편집을 계속할 수 있다. 작은 분석 그룹의 첫 요소가 버튼이면 편집 도구를 버튼 위에 배치한다. 종목 선택에는 현재 입력에 해당하는 검색 결과를 사용한다.

### 단일 프로그램과 편집 경계

**RC-BLOCK-UI-001. 블록 도구와 데이터 근거 표시.** 작업본과 공유 발행본에서 블록의 ‘데이터 근거’ 드롭다운을 숨긴다. 제공되는 출처 링크는 블록에 표시한다. 편집 화면은 이동, 핀, 삭제, 참조 선택을 제공한다. 블록 전체화면 기능은 제거했다.

**RC-DIAGNOSTICS-001 · 수정사항 35.** FastAPI 서버의 `Research Canvas edit_canvas_failed` 로그에는 실행·스레드·도구 호출 ID와 편집 실패 단계가 남는다. 작업 검증 중 실패하면 작업 종류와 목록 내 순번도 남는다. `research_limit_reached`의 `reason`은 조사 전체 시간 초과, 하위 호출 시간 초과, 그래프나 모델 호출 한도를 구분한다. `run_failed`는 그래프 실행 단계와 작업본 커밋 단계의 실패를 구분한다. 진단 로그에는 원문 질문, 모델 출력, 도구 인자나 예외 본문을 기록하지 않는다.

한 캔버스에는 최상위와 중첩 블록을 합해 최대 100개까지 배치할 수 있다. 단일 캔버스 프로그램은 최대 256,000자이며, 한 번에 선택해 편집하는 범위는 최대 8개다. 한 캔버스의 OpenUI 프로그램에는 `root` 하나가 있고 한 Renderer가 상태와 조회를 실행한다. 가격·RSI·거래량이 같은 종목, 조회 기간, 가격 데이터를 참조할 수 있다. RSI 계산 기간을 바꾸면 같은 가격에서 RSI만 다시 계산한다. 편집 화면에서는 최상위 블록에 기본 테두리를 표시한다. 중첩 블록은 1px 자리를 투명하게 유지하고, 해당 블록을 선택하거나 포인터 또는 키보드 포커스가 그 블록에 있을 때 경계를 표시한다. 자식 위의 포인터와 포커스는 조상 경계를 함께 강조하지 않는다. 블록 왼쪽 위로 돌출된 드래그 핸들 옆에 고정 핀과 삭제용 휴지통이 있다. 마우스를 올리거나 키보드로 포커스한 블록에 도구가 나타난다. 선택한 블록과 터치 화면에서는 도구를 계속 표시한다. 핀을 누르면 이동이 잠기고 다시 누르면 풀린다. 각 경계는 부모와 안정적인 ID를 갖는다. 부모 핸들로 자식까지 함께 옮기고, 자식 핸들로 해당 블록만 옮긴다. 차트 툴팁과 입력 컨트롤은 평소대로 조작한다.

생성 중에는 검증된 선언 패치를 받아 미리보기를 채운다. 서버가 AI 실행을 완료하면 작업본과 대화 턴을 같은 체크포인트에 기록한다. 선택 편집은 선택한 선언을 `mergeStatements`로 병합하고 전체 프로그램과 선택 범위를 확인한다. 여러 블록을 편집하면 한 번의 되돌리기로 원래 상태를 복원한다. 선택 블록에 질문하면 오른쪽 채팅에 답변이 나타난다. 인라인 답변의 ‘캔버스에 추가’는 선택한 블록과 그 의존 선언을 가져온다. 자식을 담을 수 있는 블록 하나가 선택되어 있으면 그 안에, 그 외에는 최상위에 추가한다.

### RC-RICH-TEXT-001 · 사용자와 AI가 편집하는 본문

리서치 캔버스의 새 설명, 요약, 해석과 메모는 기본적으로 OpenUI `RichTextEditor`로 작성한다. 표, 차트, 데이터 조회와 상호작용이 필요한 분석은 해당 전용 컴포넌트로 구성한다. 기존 작업본은 저장된 프로그램 형식으로 연다.

사용자는 본문을 클릭해 직접 고칠 수 있다. 편집한 문서는 작업본의 상태 바인딩에 저장한다. AI가 기존 메모를 고칠 때는 해당 편집기의 최신 본문을 기준으로 수정하며, 공개 공유본은 발행 시점의 서식을 읽기 전용으로 표시한다. [공용 편집기 계약](../tech-shared/1-fe-host/open-ui.md#openui-rich-text-001--tiptap-문서-편집기)

### RC-TITLE-001. 캔버스 제목 수정

열려 있는 작업본의 상단 제목 옆 연필 버튼으로 이름을 바꾼다. 저장 버튼 또는 Enter로 적용하고, 취소 버튼 또는 Escape로 입력을 버린다. 앞뒤 공백은 제거하며 공백뿐이거나 기존 제목과 같은 값은 제출할 수 없다. 작업본을 불러오거나 저장하는 동안과 AI 실행 중에는 제목 편집을 잠근다.

저장할 때 현재 작업본 버전과 `title`만 서버에 보내고, 응답에 포함된 제목을 헤더와 저장된 캔버스 목록에 반영한다. 버전 충돌로 최신 작업본을 다시 읽어도 입력 중인 제목이 유지되므로 내용을 확인한 뒤 다시 저장할 수 있다. 공유 발행본 제목은 발행 화면과 라이브러리 관리에서 설정한다.

### RC-DRAFT-001: 스레드별 서버 작업본

- `ResearchCanvasState.canvasDocument`는 OpenUI 프로그램·입력 바인딩·블록 배치·대화를, `canvasRevision`은 작업본 버전을 저장한다. PostgreSQL 체크포인터를 설정하면 서버 재시작 후에도 복원한다. 메모리 체크포인터의 수명은 FastAPI 프로세스와 같다. [FastAPI 실행 모드와 체크포인터](../tech-shared/3-langgraph-fast/fastapi-runtime.md)
- `GET /research-canvas/drafts/{thread_id}`는 최신 `{document, revision}`을 반환한다. `PATCH`는 `{expectedRevision, changes}`를 받고 변경된 최상위 필드만 교체한다. `expectedRevision: 0`은 최초 저장에 사용한다. `program`, `state`, `queryData`는 `null`을 보내 제거할 수 있다. 서버는 버전 비교와 체크포인트 쓰기를 같은 스레드 제어 안에서 수행한다. 오래된 버전이나 AI가 실행 중인 스레드에 대한 편집은 `409`로 거절하고 브라우저는 최신 작업본을 불러온다. 충돌한 편집을 적용하려면 최신 상태에서 다시 시도한다.
- AI 실행은 질문, 턴 ID, 선택 블록, 기준 버전과 필요한 화면 조회 근거를 받는다. 그래프가 체크포인트에서 프로그램·입력값·대화를 읽고 OpenUI 검증기를 거쳐 완료 패치와 대화 턴을 함께 저장한다. 브라우저는 스트림 종료 후 체크포인트를 다시 읽는다. 처리 중 미리보기는 임시이며 커밋 전에 취소하거나 실행이 실패하면 마지막 저장본을 표시한다. 탭 연결 종료 후에도 서버 실행은 계속된다.
- 기존 브라우저 작업본은 처음 열 때 이전한다. 기존 스레드가 있으면 연결하고 사라졌으면 새 스레드를 발급한다. 서버에 저장된 작업본은 `?thread=<thread_id>`로 같은 서버의 다른 브라우저에서 열 수 있다. 로컬 저장소는 최근 작업본 목록과 화면 캐시를 보관한다. 서버에서 삭제된 작업본을 캐시에서 재생성하지 않는다. 이 API는 프로젝트 FastAPI의 신뢰하는 내부 사용자 범위에서 사용한다.

사용자가 버전 `7`의 작업본 제목만 바꾸는 요청이다. 성공하면 서버 응답의 `revision`은 `8`이다.

```http
PATCH /research-canvas/drafts/{thread_id}
Content-Type: application/json

{
  "expectedRevision": 7,
  "changes": { "title": "분기 실적 비교" }
}
```

브라우저는 Host의 `/api/fastapi-langgraph` 경로를 사용한다. [작업본 API](../../../3-langgraph-fast/src/server/research_canvas/drafts.py) · [OpenUI 검증 및 병합](../../../1-fe-host/src/_pages/research-canvas/model/draft-validation.ts)

### 블록의 시각 계층

블록 자체 제목이 있거나 조상 블록과 이름이 같으면 편집 경계에서 반복 제목을 생략한다. 해당 블록은 도구 모음의 선택 버튼과 접근성 이름을 유지한다. 조상에 표시된 동일한 출처는 자식에 반복하지 않으며 다른 출처, 공시 행별 근거, 기준일과 조회 정보를 보존한다. 카드 안의 QueryPanel은 테두리 없이 표시하되 조회 조건과 새로고침은 계속 사용할 수 있다. 이 규칙은 저장된 OpenUI 프로그램에도 렌더링할 때 적용한다.

입력, 저장본 선택, 조회 버튼과 SEC·FRED 표는 공용 UI 프리미티브를 사용한다. 공통 단위는 숫자 열 머리글에 표시한다. 긴 표는 키보드로 접근 가능한 스크롤 영역에서 전체 행을 제공하고 헤더를 고정한다. 인쇄에서는 스크롤 높이 제한을 해제한다.

## 시작 질문

**RC-HOME-001. 캔버스 시작 화면.** 빈 캔버스에서는 상단의 질문 입력창으로 분석을 시작한다. 저장된 캔버스가 있으면 입력 영역 바로 아래에서 열 수 있다. 아래에는 시작 질문과 주제별 캔버스 일곱 개를 나란히 배치한다. 콘텐츠 폭이 좁아지면 두 영역을 세로로 배치하고 각각의 제목으로 이동하는 링크를 제공한다. [홈 View](../../../1-fe-host/src/_pages/research-canvas/ui/ResearchCanvasHome.tsx)

홈 입력창 아래의 **시작 질문**에서 기업과 SEC 공시, 주가·기술지표·거래량, 금리·유동성·경기순환, 원자재·석유 산업, 밸류에이션·퀄리티 투자, 시장 하락과 변동성을 탐색한다. 첫 그룹은 펼쳐져 있다. 질문을 누르면 해당 문장으로 새 캔버스 생성을 시작한다.

질문을 추가할 때는 [질문 목록](../../../1-fe-host/src/_pages/research-canvas/model/starter-groups.ts)의 해당 그룹에 문장을 추가한다. 새 그룹은 고유한 `id`, 화면 이름 `label`, 표시 순서대로 작성한 `questions`를 목록에 추가하면 된다. 화면과 Storybook 상호작용 테스트가 같은 목록을 읽는다.

## 주제별 캔버스

**RC-PROMPT-001. 조사 프로필 조합.** 사용자 질문에서 회사 공시·거시경제·가치평가 중 주 분석 주제와 요청 범위를 고른다. 조사와 화면 계획에는 공통 지침 뒤에 해당 단계의 주 프로필과 필요한 보조 프로필만 붙인다. 회사 공시를 근거로 한 가치평가는 가치평가 지침을 먼저 사용한다. 지표 하나를 요청하면 그 지표의 관측 기간·단위·출처를 중심으로 답한다. [프로필 조합](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/prompts/compose.py) · [단계별 지침](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/prompts/profiles)

**RC-FILING-001. 원문 중심 사업보고서 요약.** 빈 캔버스에서 SEC 10-Q·10-K 한 건의 요약을 요청하면 종목·양식과 정확한 보고 종료일 또는 원문에 표기된 회계연도·분기를 대조한다. 원문의 연결 재무 수치를 같은 회계기간의 전년 값과 비교한다. 기본 차트는 일반 SVG `Chart`의 좌우 축에 매출 막대와 영업이익률 선을 표시하며, 질문에서 영업손익 또는 공시에 표시된 사업부·제품·서비스 매출을 지정하면 확인된 값을 사용한다. 표를 요청하면 차트와 동일한 관측값으로 비교 표를 작성한다. 비교 수치가 부족하면 확보한 범위를 표시한다. 서술은 원문에서 확인되는 근거를 바탕으로 핵심 판단, 중요한 사업부 실적·현금흐름·위험, 판단을 바꿀 확인 지표를 작성한다. 분기 단독 손익과 누적 현금흐름의 기간, 회사의 비GAAP 수치와 보고 수치를 명시한다. 보고 종료일, 제출일과 SEC 원문을 연결한다. [원문 조회](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/tools/research/filing_evidence.py) · [공시 요약 지침](../../../3-langgraph-fast/src/graph/primary_graphs/research_canvas_agent/prompts/filing-brief.md)

**RC-LLM-003. 분기 공시와 원가 전가 근거.** 분기 연결 순이익과 TTM PER은 SEC Company Facts와 최근 제출 이력을 대조한다. 연차 보고서 종료 분기에 분기 단독값이 없으면 SEC 8-K의 Exhibit 99.1에서 해당 종료일의 3개월 연결 손익계산서와 단위를 확인한다. TTM PER은 최근 완료된 비조정 종가와 그 거래일까지 공시된 연속 네 분기의 보고 희석 EPS를 사용한다. FastAPI의 SEC 실조회에는 SEC_USER_AGENT 설정이 필요하다. 미국 원가 전가 비교는 WTI·최종수요 PPI·필라델피아 연은 제조업 가격 설문 두 계열·상품 및 서비스 CPI·민간 시간당 임금을 조회한다. 일별 WTI의 월 관측일 평균과 월별 지표를 공통 관측월에서 비교한다. 전년 동월값이 없으면 결측을 밝히고 전월비를 표시한다. 확산지수와 물가·임금 상승률은 기간 및 단위를 구분하며 동행이나 시차는 인과 근거로 사용하지 않는다.


**RC-LLM-002. 조사 결과와 최종 화면의 일치.** 범위가 분명한 초기 요청은 기존 자료 조회와 정해진 렌더러를 함께 사용한다. 월별 물가 모니터, 13주 연준 순유동성 기여, CFTC 비교, 코스피 전체 연도·상위 10개 표와 단일 FRED 계열은 표시와 요약이 공유하는 관측값에서 계산한다. 단일 편집 준비 안에서 별도 채팅 답변을 다시 생성하지 않는다. 편집 검증 뒤에는 남은 할 일을 한 번 정리한 뒤 최종 답변을 작성한다. 검증·최종 응답 이후에 작업본에 저장한다. RSI는 가격과 같은 기간을 표시하고 계산 준비 기간은 빈 값으로 둔다. 실험용 가정과 날짜가 명시된 보유 내역 스냅샷은 각각 화면에 범위를 표시한다.

**RC-LLM-001. 요청 의도가 명확한 빈 캔버스.** 티커 한 개의 기업 소개는 기존 기업 소개 렌더러와 공시·가격 조회로 처리한다. 단일 미국 기업의 분기 매출 요청은 SEC의 동일한 분기 단독 매출 행을 표와 차트에서 공유하고, 세 번째 블록에 공시 원문과 확보한 범위를 표시한다. 연간·누적 실적과 다른 지표를 표에서 제외한다. 완료 주봉 수를 명시한 시세 요청과 종목·기간이 분명한 주가 및 RSI·ATR은 시세 연결로 전달한다. 새 조회와 완료 패치는 기존 작업본 검증·저장 절차를 따른다. 범위가 넓거나 복합적인 요청에는 모델·도구 반복으로 조사와 편집을 수행한다.

자유 질문에서 조사 도구와 화면 구성을 정하는 기준은 [참조 사례 설계](reference-design.md)에 정리했다. [자유 입력 실행 보고서와 화면](../../human-docs/3.dynamic-canvas-openui/validation-4/deep-agents/index.html)에서 일곱 사례와 별도 비교 질문의 결과를 확인할 수 있다.

자유 입력과 시작 질문은 공통 플래너에서 요청의 주제·시장·기간·비교 대상을 해석한다. 플래너는 FRED 시계열 메타데이터(뜻·지역·빈도·단위)와 가격·기술지표·SEC 조회 기능을 이용해 필요한 패널을 조합한다. 개념 설명에는 내부 지식을 사용할 수 있으며 수치에는 실제 조회 결과와 출처를 사용한다. FRED 기본 카탈로그 밖에서도 제안한 ID의 제목·단위·빈도를 FRED 공식 페이지에서 확인한 뒤 조회할 수 있다. FRED 전체 검색 API 연결은 없다.

예제 카드는 자연어 질문을 입력한다. 자유 입력과 같은 생성 경로를 사용하며, 과거 클라이언트의 워크북 ID도 새 화면 구성을 결정하지 않는다.

새 조사 질문에서는 모델이 질문에 필요한 데이터와 계산 도구를 선택한다. 도구 결과를 보고 추가 조회할 수 있고, 관측일·단위·자료의 한계를 담은 조사 결과를 전달한다. FRED, 공시, 시세 조회 외에 기간 변화, 미국 순유동성 구성요소 기여도, BIS 역외 달러 신용, CFTC 금속 포지션, 코스피 연간 최대낙폭, 지정 시점 Fundsmith 보유 내역을 조회할 수 있다. 여러 근거를 결합하는 질문은 `write_todos`로 조사 항목을 관리할 수 있다. 한 조사에서 최대 자료 조회 16회, 편집 시도 3회, 모델 호출 12회와 90초를 사용한다. 같은 거래일에 관측된 달러 표시 종목의 가격 비율, NFCI 구성, 한미 정책금리차, 내재 주식위험프리미엄 및 선별 공개 자료도 조사할 수 있다. 조사 범위는 연결된 소스에 한정된다.

화면 플래너는 질문과 조사 결과에 따라 패널을 선택한다. 일반 FRED·가격·공시 패널은 기존 Query로 연결하고, 계산 도구의 결과는 이번 조사에서 실제 반환된 행과 필드를 이용해 기준일이 있는 차트와 표로 표시한다. 산업 구조처럼 수치가 필요 없는 질문에는 정성적인 도식을 구성할 수 있다. 기존 캔버스에 대한 질문과 선택 블록 편집은 현재 화면의 자료와 선택 범위를 사용한다.

## 데이터와 발행 시점

작업 화면에서는 가격·기술지표, SEC, FRED 조회 결과와 기준일을 사용한다. 현재 종가와 지표는 완료 봉 기준이다. 공시 실적은 기업의 보고 기간 기준이고 경제지표는 관측일 기준이다. 시계열이 갱신되어도 기존 해설의 작성 시점은 유지한다.

기업 소개에서는 저장된 10-K의 당기·비교연도 매출과 영업이익으로 최대 3개 회계연도의 연결 영업이익률을 산출한다. 사업부 차트에는 사업부 축으로 명시된 연간 매출만 사용한다. SEC Company Facts 대체 경로에서는 연결 연간 실적을 제공하고, 사업부 관측값이 없으면 화면에 표시한다.

발행 시점의 구성·배치·표시값을 복사해 공개 ID를 발급한다. 공개 화면을 볼 때는 원본 스레드 접근이 필요하지 않다. 목록 공개만 끄면 기존 링크는 유지된다. 전체 공유를 중단하면 해당 발행본만 삭제하고 이미 복사해 간 리서치 캔버스는 독립적으로 사용할 수 있다.

라이브러리는 현재 검색 조건의 로딩·오류·결과를 표시하며, 긴 제목은 카드 안에서 줄바꿈한다. 발행 관리 폼은 ‘공유중’ 탭에 속한다. 공유 상세나 라이브러리 미리보기를 기다리다가 다른 화면으로 이동하면 조회를 중단한다. 공유 폼은 공백만 입력한 제목의 발행을 막는다. 링크 복사는 성공 여부를 표시하며 브라우저가 복사를 거절하면 주소를 선택해 직접 복사할 수 있다.

## 공유 API와 저장소

- `POST /api/research-canvas/shares`는 제목·주제·목록 공개 여부·스냅샷을 받고 공개 ID와 관리 키를 반환한다. 서버에는 관리 키의 SHA-256 해시만 저장한다.
- `GET /api/research-canvas/shares`는 공개 항목의 제목 검색, 주제·데이터 종류 필터, 최신순·가져오기순을 지원한다. 상세 조회는 `GET /api/research-canvas/shares/{id}`다.
- `POST /api/research-canvas/shares/{id}/import`는 사본에 사용할 데이터를 반환하고 가져오기 횟수를 증가시킨다.
- `PATCH` 및 `DELETE /api/research-canvas/shares/{id}`는 발행자 관리 키를 Bearer 헤더로 요구한다. 발행 브라우저의 데이터를 삭제하면 관리 키도 사라진다.
- Host Node 런타임의 SQLite에 발행본을 보관한다. 기본 경로는 Host 작업 디렉터리의 `.data/research-canvas-shares.sqlite`다. 배포 시 `RESEARCH_CANVAS_SHARES_DB`를 쓰기 가능한 영구 볼륨 경로로 설정한다. 이 구성은 단일 저장소를 사용하는 Host 인스턴스 기준이다.

기존 `/desk` 링크는 저장 ID와 공유 ID를 유지해 새 경로로 이동한다. 기존 SQLite 파일이나 `DESK_SHARES_DB` 설정이 있으면 같은 저장소에서 공유 테이블을 이관한다.

## 검증

블록 테두리는 Chromium의 Grid Storybook 8건과 실제 포인터 이동으로 검증했다. 카드 → 조회 패널 → 차트에서 최상위 테두리 유지, 중첩 경계의 기본 투명색, 가장 안쪽 hover·포커스, 선택 표시와 강조 전후 동일한 폭을 확인했다.

`RC-RICH-TEXT-001`은 격리 Chromium MCP와 실제 모델(`oauth-proxy`, `gpt-6.1-terra`)로 메모 생성 → 직접 타이핑 → AI 단어 수정 → 저장 목록에서 재열기를 확인했다. 메모에 직접 추가한 ‘실사 메모 RQ47에는 파란 연필을 쓴다.’의 색상만 초록으로 바뀌고 원래 두 문단과 소제목 하나가 복원됐다. 공개 Library Explorer에서도 예제 본문 입력을 확인했다. Storybook 편집기·Explorer 10건, Chromium 관련 시나리오 17건, 프런트 generative-ui 161건, Python 리서치 캔버스 247건이 통과했다. Bruno 작업본 API 12건과 대상 상태 변경 허용·다른 바인딩 거절 2건을 확인했다. 이 실모델 평가는 메모 시나리오 1개를 대상으로 했다. 검증용 Chromium과 Host·FastAPI를 종료하고 전용 포트 해제 및 테스트 스레드 삭제 후 404를 확인했다.

`RC-BLOCK-UI-001`은 `VAL-VIEW-001`의 `ResearchCanvasGrid.stories` 7건과 전용 Host의 Chromium `research-canvas-grid.spec.ts`·`research-canvas-period.spec.ts` 7건을 통과했다. 블록 도구, 출처 링크, 드롭다운 비노출, 공유 스냅샷의 조회 메타데이터를 확인했다. 공개 화면도 브라우저 검증용 작업본으로 확인했다. 전용 브라우저와 서버를 종료하고 포트, 임시 SQLite와 Next 출력을 정리했다.

`RC-UI-001`은 공개 URL과 전용 Host의 Playwright MCP에서 320·390·768·1023·1024·1440px 작업 화면, 모바일 포커스와 채팅 스크롤, 라이브러리 줄바꿈과 늦은 미리보기 응답을 확인했다. 작업본과 지연·실패 응답은 브라우저 픽스처를 사용했다. 공개 URL에서 라이브러리·작업 영역·제목·블록 편집 Chromium 13건, 전용 Host에서 리서치 캔버스 Chromium 31건과 Storybook 10건, 관련 Host 단위 테스트 29건을 통과했다. 전용 Host에서 발행·가져오기·공유 중단은 격리 SQLite로 검증했다. Chromium은 `pnpm -C 1-fe-host test:e2e --project=chromium 'research-canvas(?!-workbooks)'`로 재현할 수 있다. 실모델·외부 데이터 워크북은 이 UI 회귀의 실행 범위에서 제외했다. 검증용 브라우저와 MCP 프로세스를 닫았으며 전용 Host 포트, 임시 SQLite와 Next 출력을 정리했다.

`RC-HOME-001`은 `VAL-VIEW-001`의 Storybook `ResearchCanvasHome.stories`와 `ResearchCanvasStarters.stories` 4건, 전용 Host의 Chromium `research-canvas.spec.ts`, `research-canvas-title.spec.ts`, `research-canvas-sharing.spec.ts` 11건을 통과했다. 격리된 Playwright MCP로 1440·390·320px에서 열 배치, 두 테마, 가로 넘침, 모바일 바로가기의 포커스를 확인했다. 공개 주소에서도 새 화면과 상단 이미지 로드를 확인했다. 전용 Host·브라우저·MCP를 종료했고, 검증 포트와 임시 SQLite 및 Next 출력을 정리했다.

`RC-PROMPT-001`과 `RC-FILING-001`은 `reason-web.flin-ai.com/research-canvas`에서 실제 GPT-6.1 Terra와 SEC 원문으로 검증했다. CPNG 2026년 3분기 10-Q, AAPL·MSFT·NVDA FY2026 10-K, AMZN FY2025 10-K의 차트 5개와 최종 해설을 확인했다. 네 연간 비교 문항은 요청한 수치가 차트와 표에서 일치했다. 검증 기준은 공시 식별, 차트 렌더링, 값·단위, 원문에 근거한 해설, 완료 상태였다. Python 리서치 캔버스 회귀 219건과 Bruno 도구 루프 4건이 통과했다. 검증용 Chromium을 종료하고 생성 작업본 5건의 삭제 후 HTTP 404를 확인했다. 운영 Host·FastAPI·LangGraph를 유지했다. 사진과 문항별 근거는 로컬 `1-fe-host/llm-e2e/reports/runs/2026-12-03-production-filings/RECHECK.md`에 보관한다.

`RC-GRAPH-STRUCTURE-001`은 기존 함수·클래스 본문과 옮긴 프롬프트 7개, 두 그래프 ID의 노드 연결과 요청·입력·출력·설정 스키마가 변경 전과 일치함을 확인했다. `uv run pytest tests/test_research_canvas*.py tests/server/test_research_canvas*.py` 216건, Bruno 작업본·스키마·도구·추론 요약 요청 15건과 Chromium 회귀 7건이 통과했다. Playwright MCP에서 실제 메모리 FastAPI에 예제 질문을 보내고 브라우저 캐시를 지운 뒤 블록·답변 복원을 확인했다. 패키지 wheel에 새 디렉터리가 포함됐으며 Ruff에서 새 진단은 생기지 않았다. 전체 Python 회귀에는 변경 전에도 재현되는 `test_ta20.py` 기술적 분석 테스트 2건 실패가 남아 있다. 검증 스레드·Chrome·MCP와 전용 Host·FastAPI를 종료하고 포트 33171·33172·62384·62385 해제 및 임시 빌드 제거를 확인했다.

`RC-TITLE-001`은 전용 Host·메모리 FastAPI의 Playwright MCP에서 검증했다. 390px 화면에서 공백 입력 차단, Escape·취소, 제목만 저장하는 PATCH와 목록 반영을 확인했다. 1440px 화면에서 새로고침 복원, 버전 충돌 시 입력 유지와 재저장을 확인했다. 제목·기본 사용·공유 Chromium 회귀 11건과 변경 파일 ESLint·TypeScript 검사가 통과했다. 검증 스레드와 Chrome·MCP를 종료하고 전용 서버 포트 32994·32995와 임시 Next 출력을 정리했다. [제목 회귀 시나리오](../../../1-fe-host/tests/e2e/research-canvas-title.spec.ts)

[런북의 개발 투자 수익률](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#executive-roic)은 검증된 UI·액션 재사용의 비용 구조와 도입 판단 기준을 정리한 설명 자료다. 예시의 순편익·회수 기간·수익률·승인 건수를 다시 계산하고, 공개 런북의 Chromium 1440·390·320px에서 직접 링크와 경영진 탭 전환, 표의 가로 넘침을 확인했다. 검증 브라우저는 종료했다.

`RC-REASONING-001`은 실행 활동 순서와 복원을 검증했다. Python 회귀 61건, Host 단위 테스트 2건, Chromium의 `research-canvas.spec.ts` 7건, Storybook `ResearchCanvasActivity.stories` 2건이 통과했다. `VAL-API-001`의 [Bruno 39 API 시나리오](../../../3-langgraph-fast/bruno-api-tests/39-research-canvas-reasoning-summary) 4건은 스트리밍 갱신, 완료 이벤트 요약, 요약 없는 턴, 도구 앞뒤 요약 순서를 실제 FastAPI에서 확인했다. `VAL-BROWSER-001`의 Playwright MCP는 격리된 Host와 FastAPI에 Responses 픽스처를 연결해 실행 중 갱신, 요약 → 도구 → 요약의 저장·복원, 키보드 조작, 모바일 390px, 기존 턴 복원을 확인했다. 화면 증거는 로컬 `.playwright-mcp/research-canvas-reasoning-activity.png`에 저장했다. 검증 스레드, 소유 Chrome 탭, Chromium 러너와 전용 서버를 정리했고 33064·33065 포트 해제를 확인했다. 뇌 아이콘 옆 마크다운 표시는 Running·Settled Storybook 2건과 Chromium 7건을 재실행해 확인했다. Playwright MCP에서 복원 작업본 픽스처로 굵게·제목·코드의 글자 크기가 일반 상태와 같은 12.8px인지, 390px 화면에 들어오는지 확인했다. 캡처는 로컬 `.playwright-mcp/research-canvas-reasoning-inline.png`에 저장했다. 생성 경로 타입 파일을 격리한 Host 소스·테스트 타입 검사와 ESLint를 통과했다. 전용 Chrome 탭과 Host를 정리하고 포트 33068 해제를 확인했다.

`RC-DIAGNOSTICS-001`은 전용 메모리 FastAPI와 Host에서 Bruno 도구 루프 4건을 통과했다. 범위를 벗어난 복합 편집의 두 번째 작업이 거절될 때 로그의 실행·스레드·도구 호출 ID, `stage=check_block_scope`와 작업 순번을 확인했다. Python 리서치 캔버스·작업본 API 회귀 203건이 재실행에서 통과했다. 전체·하위 호출 시간 초과와 반복 도구 호출의 실행 한도를 검증했다. 첫 실행에서 SEC 매출 테스트 한 건이 임의로 생성한 패널 ID의 숫자를 매출 값으로 잘못 판정했다. 전용 서버를 종료하고 포트 32995·32996의 해제를 확인했다.

`RC-WORKBENCH-001`은 전용 Host의 Playwright MCP에서 고정 작업본으로 분할선 드래그, 키보드, 기본 비율 복원, 화면 폭 전환, 작성 중인 입력 유지와 인쇄 배치를 확인했다. 리서치 캔버스 Chromium 회귀 20건과 공용 `Resizable` Storybook 2건이 통과했다. 실조회 워크북 7건은 선택 실행 조건에 따라 제외했다. 변경 파일 ESLint와 TypeScript 검사를 통과했으며 전용 Host·MCP·브라우저를 종료하고 포트 2996 해제를 확인했다.

RC-LLM-003의 [4회차 런북](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#llm-regression-round-04)은 3회차 FAIL 세 문항만 재실행해 Playwright Chromium 수집 3/3, 수동 판정 PASS 3/3을 확인했다. 회귀 기준과 PNG·화면 내용·저장 작업본을 대조했다. Python 리서치 캔버스 190건과 시세·기술분석 55건, 실조회 Bruno 요청 2건의 테스트 4건을 통과했다. 공개 페이지에서 Playwright MCP 및 1440·390px Chromium으로 3회차·4회차 전환과 사진 3장을 확인했다. 검증 작업본 3건의 재조회는 HTTP 404였다. 전용 Host·FastAPI·Chromium·MCP 검증 탭을 닫고 33045·33046 포트와 테스트 빌드를 정리했다. 공개 서버는 유지했다. 3회차 PARTIAL인 글로벌 유동성 비교는 다음 집중 검증 범위다. [4회차 수동 판정](../../../1-fe-host/llm-e2e/reports/rounds/04-2026-12-02-round04-verified.json)


`RC-RUN-LOCK-001`과 `RC-COMPOSER-001`의 변경은 전용 Host의 Playwright MCP에서 고정 작업본과 SSE 응답으로 검증했다. 첫 블록을 기다리는 동안 안내가 숨겨지고 기존 블록이 있는 실행에서는 안내와 잠금이 표시됐다. Enter 전송, Shift+Enter 줄바꿈, 입력기 조합 중 전송 방지와 완료 후 잠금 해제를 확인했다. 리서치 캔버스·선택·스크롤 Chromium 회귀 10건, 변경 파일 ESLint와 TypeScript 검사가 통과했다. 전용 Host·MCP·브라우저를 종료했고 포트 2995가 해제됐다.

[Research Canvas 기술 런북](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#overview)은 고정 상단 탭과 본문 목차, 코드·표·회귀 리포트에 같은 밝은 문서 테마를 적용한다. 공개 페이지의 Playwright Chromium 1440·768·390·320px에서 상단 탭, 회귀 3개 회차의 펼침과 증거 사진, 검증 섹션 바로가기, LangGraph 재생기와 사용 사례 전환을 확인했다. 기존 앵커와 회귀 판정·캡처는 변경 전 HTML과 대조했다. 검증용 Chromium·MCP 탭과 임시 파일을 정리하고 공개 서버를 유지했다.

[LLM 회귀 런북](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#llm-regression)은 테스트 자산과 회차별 리포트에 같은 그룹·질문 순서를 사용한다. 질문을 펼치면 리포트의 기준별 판정, 근거와 실행 사진을 확인할 수 있다. 공개 페이지의 Playwright Chromium 1440·390·320px에서 질문 표시, 키보드 펼침·접기, 회차 이동과 기존 바로가기, 사진 표시와 가로 넘침을 확인했다. 3개 회차의 기준별 판정 594개를 판정 JSON과 대조했고 화면 캡처 99장과 조작 전후 사진 26장을 디코딩했다. 전용 Chromium과 MCP 검증 탭, 임시 파일을 정리했고 기존 공개 서버는 유지했다. [런북 생성 절차](../../../1-fe-host/llm-e2e/README.md#공개-런북-갱신)

RC-LLM-002 실제 브라우저 검증에서는 전용 Host·FastAPI와 실제 공급자를 사용해 33문항 전체와 변경 영향 7문항의 증거를 수집했다. 33문항 최종 수동 판정은 PASS 29, PARTIAL 1, FAIL 3이다. Python 회귀 180건, Bruno 테스트 6건, RSI Storybook 1건과 Host TypeScript가 통과했다. 40개 검증 작업본 재조회는 모두 HTTP 404였고, 전용 브라우저와 서버의 종료를 확인했다. 3회차에서 남긴 AAPL 공시와 원가 전가 FAIL 세 문항은 4회차에 재검증했다. [문항별 판정과 후속 결정](../../../1-fe-host/llm-e2e/reports/rounds/03-2026-12-02-issues-verified.json)

RC-LLM-001의 2026-12-02 재검증은 실제 공급자와 연결한 전용 Host·FastAPI 메모리 체크포인터에서 8개 그룹 33문항의 PNG·화면 내용·작업본을 모두 수집했다. 수동 판정은 PASS 16, PARTIAL 5, FAIL 12였다. NVDA 소개는 기업·실적·사업부·가격·출처 5개 최상위 블록을 저장했다. AAPL은 SEC에서 확인한 FY2026 Q2·Q3의 분기 매출만 3개 카드로 표시하고 가용 범위 2/4를 명시했다. Playwright MCP에서 SPY 완료 주봉 52개와 일봉·ATR 각 60개를 확인했다. Python 회귀 170건, Bruno 2건, Storybook 3건이 통과했다. 전용 Host와 FastAPI를 종료했고 캡처 스레드 33개 재조회가 모두 HTTP 404였다. [런북 전후 보고서](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#llm-regression) · [수동 판정 데이터](../../../1-fe-host/llm-e2e/reports/archive/02-2026-12-02-regression-verified.json)

실제 모델·데이터를 사용하는 시작 질문 품질 회귀는 [LLM E2E 지침](../../../1-fe-host/llm-e2e/README.md)과 [문항별 기준](../../../1-fe-host/llm-e2e/test-assets/cases.md)을 따른다. 입력·PNG·화면과 대화 내용·저장 결과를 수집하고 평가자가 직접 기준별로 판정한다. 최초 라이브 회귀의 Chromium 수집은 8개 그룹 33건을 통과했다. 품질 판정은 PASS 15, PARTIAL 5, FAIL 13이다. NVDA 소개는 조사와 일부 편집이 완료로 표시된 뒤 실행 한도 오류로 최종 블록이 0개였다. AAPL 분기 매출은 원자료가 혼재된 표 1블록이었고 차트가 없었다. 조회 완료 대기를 보강한 수집기는 WTI와 코스피 2건으로 재검증했다. 전용 브라우저와 Host를 닫고 32996 포트 해제와 테스트 스레드 삭제를 확인했다. [수동 판정 기록](../../../1-fe-host/llm-e2e/reports/archive/01-2026-12-02-live.json)

`RC-GRAPH-001`은 실제 그래프의 `get_graph(xray=True)`에서 준비·완료 노드만 확인했다. Python 리서치 캔버스·작업본 API 테스트 202건은 기존 완료·중단 체크포인트 복원, 기존 인터럽트 인자, 새 턴의 저장과 버전 변경을 검증했다. 전용 메모리 FastAPI에 Bruno `31-research-canvas-drafts`, `33-research-canvas-layout-actions`, `38-research-canvas-agent-tools`의 22개 요청을 실행해 모두 통과했다. Chromium 회귀 6건과 Playwright MCP에서 이전 별칭 스레드 복원, 실행 취소 후 리비전 유지, 후속 실행과 새로고침 후 표·할 일 복원을 확인했다. 실제 모델·FRED 연결에서도 조회 활동과 답변을 저장하고 테스트 스레드를 삭제했다. 공개 런북은 1440·390px에서 두 노드의 키보드·클릭 펼침, 실행 재생기와 4회차 사진을 확인했다. 전용 Chromium·MCP 검증 탭·Host·FastAPI를 정리했고 33051–33053 포트 해제를 확인했다.

`VAL-VIEW-001` 실행 활동 아이콘은 프로젝트 루트에서 `pnpm -C 1-fe-host exec vitest run --project storybook --maxWorkers=1 ResearchCanvasActivity.stories`로 검증한다. 전용 headless Chromium에서 `research-canvas-run-activity--running`과 `--settled` 2건이 통과했다. 항목별 아이콘, 할 일 완료 개수, 일반 상태 메시지, 펼침과 접힘, 접힌 실행 중 도구 요약을 확인했다. 러너 종료 후 테스트 브라우저와 리스닝 포트가 남지 않은 것을 확인했다.

`RC-SELECT-001`과 `RC-RUN-LOCK-001`은 `VAL-BROWSER-001`을 적용했다. 전용 Host의 Playwright MCP에서 고정 작업본과 스레드 상태·SSE 응답으로 클릭 키 조합, 실행 중 조작 차단, 모바일 상단 안내와 완료된 작업본 로드 후 잠금 해제를 확인했다. `pnpm -C 1-fe-host test:e2e --project=chromium tests/e2e/research-canvas*.spec.ts` 범위에서 Chromium 회귀 19건을 통과했고 실조회 워크북 7건은 선택 실행 조건에 따라 제외했다. `ResearchCanvasGrid` Storybook 3건, 변경 파일 ESLint와 TypeScript 검사도 통과했다. 전용 MCP·브라우저·Host를 종료하고 검증 포트 2994가 해제된 것을 확인했다.

`RC-DRAFT-001`은 격리된 PostgreSQL과 FastAPI, 실제 Host로 검증했다. [Bruno 작업본 API](../../../3-langgraph-fast/bruno-api-tests/31-research-canvas-drafts)는 요청 12건을 통과했다. 같은 버전의 동시 PATCH에서 한 요청만 성공했다. Playwright MCP에서 기존 작업본 이전, 사라진 이전 스레드의 재연결, 신규 생성, 블록 이동, 별도 브라우저 복원, 오래된 버전과 실행 중 사용자 편집의 `409`, AI 선택 편집과 취소를 확인했다. FastAPI를 재시작한 뒤 PostgreSQL의 블록 순서와 작업본 버전, 완료된 대화가 복원됐다. AI 응답은 결정적 모델 픽스처를 사용했다. 커밋 대상 소스의 Python 회귀 47건과 Chromium 회귀 13건이 통과했다. VAL-API-001과 VAL-BROWSER-001 검증을 마친 뒤 전용 Host·FastAPI·PostgreSQL·검증 브라우저를 종료했다. 테스트 포트 32991–32994가 해제됐으며 공유 Playwright MCP 서버는 유지했다.

인라인 채팅 필드는 Playwright MCP의 검증용 Host에서 이전 키로 저장한 턴을 열고 입력값 변경, 새 키 재저장, 새로고침 복원, 캔버스로 복사를 확인했다. Chromium 회귀 8건과 그래프 대화 테스트 36건이 통과했다. Bruno `18-evidence-thread`·`19-selected-evidence`·`20-delete-evidence-thread` 요청 3건은 결정적 모델 픽스처를 사용한 FastAPI와 Host 검증기에서 SSE의 `answer.program`과 `result.inlineChatProgram`이 동일한지 확인했다. 전용 Host·FastAPI와 검증 브라우저를 종료하고 포트 해제를 확인했다.

채팅 스크롤은 별도 Host(`127.0.0.1:32983`)의 Playwright MCP에서 고정 SSE 응답으로 검증했다. 저장 대화를 열면 최신 메시지가 표시되고, 응답을 기다리는 동안 위로 스크롤하면 답변 도착 후에도 위치가 유지되며, 맨 아래로 돌아오면 다음 답변을 따라간다. `test:e2e --project=chromium research-canvas-scroll.spec.ts research-canvas.spec.ts`로 실행한 Chromium 테스트 4건이 통과했다. 전용 브라우저와 Host를 종료하고 해당 프로세스와 리스닝 포트가 해제된 것을 확인했다.

실제 브라우저에서 ‘쿠팡 사업 개요’를 참조한 채 같은 전송 버튼으로 질문과 본문 수정 요청을 연달아 보냈다. 첫 답변은 캔버스 프로그램을 그대로 유지했고, 두 번째 요청은 지정한 문장만 반영했다. 두 메시지 모두 참조한 블록 제목을 표시했다.

CPNG 예시 캔버스를 데스크톱(1440px)과 모바일(390px)에서 열어 헤더와 첫 블록 사이 배치를 확인했다. 헤더 시작부터 첫 블록까지의 높이는 각각 65px, 95px였으며 가로 스크롤은 발생하지 않았다. Chromium E2E 8건에서 저장본 전환, 키보드 포커스 복원, 종목 변경, 인쇄·공유와 조회 중 작업 잠금을 확인했다. 드롭다운과 팝오버 Storybook 7건도 통과했다.

블록 표시와 데이터 표는 Grid·QueryPanel·ResearchCanvas·Table Storybook과 실제 Host의 리서치 캔버스 Chromium E2E에서 검증했다. Playwright MCP에서 반복된 메타데이터가 있는 저장 프로그램을 활성 FRED·가격 API로 열어 FRED 제목과 링크 각 1개, 카드 내부 조회 테두리 0px, 긴 표의 내부 스크롤, RSI 14→15봉, 다크 테마, 390px 화면의 가로 넘침 없음과 브라우저 종료를 확인했다.

이전 워크북 기반 생성의 화면과 데이터는 [검증 4의 이전 비교 자료](../../human-docs/3.dynamic-canvas-openui/validation-4/index.html)에 보존했다. 새 조사 경로의 검증은 [Deep Agents 검증](deep-agent-validation/INDEX.md)에 기록한다.

시작 질문의 Storybook 검사는 모든 그룹과 질문 표시, 접고 펼치기, 선택 문장의 전달, 비활성 상태를 확인한다. Playwright MCP로 홈에서 NVDA 기업 소개와 코스피 연간 최대낙폭 질문을 각각 눌러 실적 차트와 연도별 순위표가 생성되는 것을 확인했다. 검증 브라우저를 종료했다.

| 범위 | 검증 방법과 관찰 결과 |
| --- | --- |
| 그래프와 데이터 API | `3-langgraph-fast/bruno-api-tests`에서 `bru run 28-research-canvas`를 검증 서버에 실행한다. 실모델·SEC·가격·FRED 경로, 단계별 생성, 선택 편집과 질문, 기존 스레드 호환을 확인했다. 그래프 API 16건과 공유 API 9건이 통과했다. SEC 단위 테스트는 비교 연도, USD 단위, 사업부 축 및 영업이익률의 결측 처리를 검사한다. |
| 실제 사용자 시나리오 | Playwright MCP에서 NVDA 소개를 요청해 사업부 차트와 최근 세 회계연도 연결 실적 차트를 열었다. 요약 블록만 선택해 설명을 줄인 후, 매출·영업이익률 차트에 질문해 오른쪽 채팅에서 실제 공시 수치와 해석을 확인했다. 프로덕션 빌드에서도 같은 세 단계를 재현해 보고서에 화면을 첨부했다. |
| 편집과 공유 회귀 | `1-fe-host/tests/e2e/research-canvas*.spec.ts`를 Chromium에서 실행해 7건이 통과했다. 공유 종목·기간의 조회 횟수, RSI 기간 변경, 중첩 이동, 선택 편집·되돌리기, 인라인 답변 가져오기, 저장 복원과 익명 공유를 검사한다. 가격·채팅 이벤트는 고정 응답을, 공유 API는 임시 SQLite를 사용한다. |
| 실행 활동과 블록 상한 | 실제 브라우저에서 ‘화장품 산업 지도’를 생성하고, NVDA 소개 요청의 SEC 공시·가격 조회 완료를 확인했다. Storybook은 실행·종료 표시를, 브라우저 회귀는 활동 기록 복원을 검사한다. 25·100개 블록의 발행과 재조회에 성공했고 101개 발행은 거절됐다. 그래프 Bruno 모음의 22·23번 요청은 생성 프로그램의 100·101개 경계를 검증한다. |
| 블록 편집 도구 | Storybook의 `research-canvas-block-controls--editable`과 `--read-only`에서 편집·읽기 전용 상태를 검사한다. 실제 유동성 캔버스의 중첩 블록에서 드래그 핸들의 왼쪽 돌출(12px), 핀 고정·해제, 휴지통 삭제를 확인했다. |
| 요소별 화면 | 참고 이미지 11장에 등장하는 13개 시각화 유형을 실제 캔버스에 표시하고 PNG로 캡처했다. 고정 예제와 캡처를 비교하는 [이미지 검증 보고서](../../human-docs/3.dynamic-canvas-openui/수정사항/research-canvas-component-report.zip)의 `index.html`을 연다. RSI를 포함한 리서치 캔버스 Story 17개와 Library Explorer Story 6개도 통과했다. |
| 재현 | Host와 그래프를 시작한 후 `SEC_LIVE_BASE_URL=http://127.0.0.1:PORT pnpm -C 1-fe-host test:e2e --project=chromium research-canvas`를 실행한다. `CANVAS_SCREENSHOT_DIR`를 지정하면 요소별 캡처를 그 폴더에 보관한다. 공유 API만 검증할 때는 Host의 `tests/bruno-research-canvas`에서 `bru run --env-var baseUrl=http://127.0.0.1:PORT`를 실행한다. |

Python 전체 회귀에서는 818건 통과, 20건 건너뜀, 2건 실패를 확인했다. 실패한 두 경우는 기존 기술적 분석 테스트 `test_ta20.py::test_scripted_model_all20_tool_route_through_each_agent`의 두 매개변수 조합이다. 변경 전 커밋에서도 같은 모의 모델 응답 형식 오류가 재현됐다.

참고 화면 20장과 일곱 주제의 Playwright 캡처를 대조한 [사용 사례 검증 보고서](../../validation/research-canvas-use-cases.zip)는 압축을 풀고 `index.html`을 열어 확인한다. 실제 데이터 회귀는 Host에서 `CANVAS_LIVE_WORKBOOKS=1 SEC_LIVE_BASE_URL=http://localhost:2983 pnpm test:e2e --project=chromium research-canvas-workbooks`로 실행한다.

주제별 실제 데이터 Playwright 7건과 기존 캔버스 회귀 7건, 그래프 Bruno 요청 21건이 통과했다. 추가 브라우저 검사에서 자연어로 코스피 캔버스를 생성하고 연간 표를 선택해 1997년 낙폭 −57.61%와 확인 가능한 원자료 링크를 채팅에서 받았다. 검증 브라우저를 종료했다.

브라우저는 자신의 OpenUI 스키마에서 `lineSeries`와 `focusAxis`를 확인해 생성 요청마다 `supportsExtendedCharts`를 보낸다. 값이 없거나 거짓이면 그래프는 유동성 차트의 위치 인자를 8개로 제한한다. Chromium 회귀 테스트는 현재 요청과 이 필드를 생략한 요청에서 모두 마지막 BIS 신용 구간까지 렌더링되는지 검사한다.

### 자유 질문의 비교 기준과 사용자 가정

리서치 캔버스는 기간 비교를 요청받으면 관측 날짜를 맞춰 계산한다. FRED 월별 비교에는 월내 평균이나 마지막 관측값을 쓸 수 있고, 기준월 100 환산과 전년 동월 대비 변환을 지원한다. 연준 순유동성 결과는 각 계정의 잔액 변화와 유동성에 대한 기여를 구분한다. 금속 선물 포지션에는 CFTC 보고 기준일, 참여자별 롱·숏, 순포지션과 전주 대비 증감을 제공한다.

서로 다른 종목을 비교하는 패널은 각자 조회 변수를 유지한다. 연간 공시 비교는 같은 기업의 회계기간과 단위를 맞추고 연간 자료의 범위를 함께 표시한다. 사용자가 제시한 EPS와 목표 배수는 입력 가능한 시나리오로 표현한다. 월별 체크리스트에서는 발표되지 않은 월에도 판단을 저장할 수 있고, 저장 당시의 관측값과 현재 조회한 같은 달의 값을 따로 확인할 수 있다.

문항별 출처, 판정, 사용자 질문과 실행 사진은 [자유 질문 100개 검증 보고서](../../human-docs/3.dynamic-canvas-openui/validation-5/INDEX.md)에 있다.

2026-11-25 자유 입력 100문항의 첫 실행은 충족 14·부분 충족 59·실패 27건이었다. 첫 개선 후 전수 실행은 42·43·15건이었다. 이후 42개 문항을 추가로 검증한 문항별 최신 판정은 **충족 62·부분 충족 36·실패 2건**이다. 실패한 두 문항은 최신 공시의 부문별 비중을 그리는 Q024와 최근 네 분기 EPS의 기간 경계를 설명하는 Q041이다. 각 종목의 최신 공시 범위와 캔버스·채팅 사이의 수치 일관성은 남은 개선 사항이다. 스크린샷과 실행 기록은 로컬 검증 디렉터리에 보관한다.

최종 소스의 캔버스 Python 테스트 123건, Host 모델 16건, Storybook 18건, 기존 Playwright 회귀 5건과 Bruno 요청 3개가 통과했다. 전체 Python 회귀는 929건 통과, 20건 건너뜀, 위에 기록된 기존 TA20 모의 모델 2건 실패다.
