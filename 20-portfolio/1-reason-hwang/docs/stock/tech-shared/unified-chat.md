# Deep Agent Chat

## UNIFIED-CHAT-001 실행 경계

Host의 `/deep-agent-chat`은 FastAPI 런타임의 `unified_chat_agent`에 고정된다. 가격·기술적 지표, SEC 원문·수집, 게시 모델링 조회와 실행 관리를 같은 메시지 스레드에서 다룬다. 시작 질문은 가격·기술 지표, SEC 조사, SEC 모델링, 시장과 공시를 함께 보는 예를 제공한다. Host는 `/api/fastapi-langgraph`로 assistant·thread·run·stream을 호출하고 기록은 런타임과 그래프 범위로 조회한다.

이전 Host 경로 `/technical-analysis`, `/technical-analysis/canvas`, `/talib-chat`, `/sec-chat`, `/sec-api-agent`, `/sec-modeling-chat`은 `/deep-agent-chat`으로 이동한다. `/fastapi-chat`과 `/langgraph-dev-chat`은 런타임별 그래프 탐색 화면이다. `/research-canvas`의 그래프·작업본·발행본은 [리서치 캔버스 계약](../research-canvas/INDEX.md)을 따른다.

통합 화면의 기록은 현재 그래프와 이전 FastAPI 채팅 그래프의 `source=host-chat` 기록을 조회한다. 이전 그래프 ID는 `technical_analysis_agent`, `technical_analysis_canvas_agent`, `talib_agent`, `sec_deep_agent`, `sec_modeling_agent`이며 FastAPI는 이 ID를 통합 그래프로 해석한다. 기록은 원래 thread ID로 열고 최신 순으로 중복 없이 표시한다. 이전 기록의 메시지와 차트 프로그램도 대화 본문에 표시한다.

이전 SEC Intelligent Research Chat의 브라우저 localStorage 기록과 SEC API Agent의 페이지 메모리 기록은 FastAPI 통합 기록으로 이관하지 않는다.

Deep Agent Chat, LangGraph dev chat, FastAPI 채팅은 같은 `ChatLayout`과 OpenUI 대화 컴포넌트를 쓴다. 화면 왼쪽에서 새 대화를 시작하고 기록을 탐색한다. 데스크톱에서는 사이드바를 접을 수 있고, 좁은 화면에서는 왼쪽 패널로 연다. 48px 헤더에서 디버깅 화면의 그래프를 선택한다. 채팅 모드는 OpenUI 시작 질문을, JSON 모드는 스키마 기반 입력과 실행 기록을 표시한다.

모바일 대화 기록 패널을 열 때 최신 기록을 조회한다.

## UNIFIED-CHAT-002 업무 도구와 화면 출력

하나의 Deep Agent 모델이 질문을 보고 업무 도구를 선택한다. 같은 턴에서 여러 도메인의 도구를 쓸 수 있다. TA20은 `get_price_ohlcv`와 `analyze_ohlcv_with_talib`를, 네이티브 TA-Lib는 카탈로그 도구와 `get_talib_price_ohlcv`, `run_talib_functions`를 사용한다. 명시적 재분석은 `analysis_request`로 종목·기간·지표를 전달한다. 일반 후속 질문은 같은 스레드의 메시지로 이어진다.

SEC 분석은 확인한 CIK와 접수번호를 사용한다. `read_latest_sec_filing_items`는 저장된 최신 원본 10-K에서 요청한 Item 발췌와 원문 메타데이터를 제공한다. 특정 양식·날짜·정정 공시는 목록에서 확인한 문서를 조회한다. SEC 도구를 쓴 응답은 기존 관리자 API와 공유하는 금융 인용·수치 검산을 거친다. 수집과 모델링 시작·재시도·취소는 범위를 확인한 명시적 요청에 한해 실행하도록 모델에 지시한다. 모델링 실행 상태와 게시 결과는 각각의 도구에서 확인한다.

업무 실행 결과로 공통 OpenUI 프로그램을 생성하고 Host 검증을 거쳐 표시한다. 차트·표는 해당 답변 안에서 조작한다. 블록 추가·배치·작업본 저장·발행은 `/research-canvas`가 담당한다. 차트·카탈로그 조회는 기존 모델 없는 HTTP API를 사용한다. 후속 질문은 답변 이후 별도로 생성한다.

- [기술 분석 계산·차트 계약](../technical-analysis/system-design.md)
- [SEC 조사·모델링 도메인 계약](../us-corporate-filings/intelligent-ui.md)
- [통합 그래프 구현](../../../3-langgraph-fast/src/graph/primary_graphs/unified_chat_agent/workflow.py)

## UNIFIED-CHAT-003 호환 API

FastAPI는 기존 `/api/sec-chat/*`의 기업 조회, 저장 공시 준비, 수집, 실패 설명, 대화·세션 삭제와 `/api/sec-deep-agent/research`, `/api/sec-deep-agent/chat`을 계속 제공한다. Host의 `/api/sec-chat/[...path]`와 `/api/sec-api-agent` 프록시도 유지한다. 이 경로는 기존 SEC HTTP·AG-UI 소비자와의 호환 경계다. 공시 수집과 모델링 운영은 기존 BFF와 FastAPI API에 연결한다.

## 검증

Studio에서는 `pnpm -C 3-langgraph-fast dev:langgraph`로 개발 서버를 열고 `unified_chat_agent`를 선택한다. CLI는 그래프를 Python 패키지 경로로 불러온다. 업무 흐름은 `prepare → analyze → present → finalize`다.

대화 사이드바, 48px 헤더와 OpenUI 시작 화면은 Storybook과 Chromium에서 검증한다. 실제 Host의 Playwright MCP에서 데스크톱 접기·펼치기, 저장 대화 복원, 새 대화로 전환, 390px 화면의 패널 열기 및 Escape로 닫은 뒤 초점 복귀를 확인했다. 세 경로의 공통 셸과 디버깅 화면의 JSON 실행은 `shared-chat-design.spec.ts`와 `development-graph-modes.spec.ts`에서 확인한다. Chromium 회귀의 모델 응답은 고정된 테스트 데이터를 사용한다. 재현 명령은 Host에서 `pnpm test:e2e --project=chromium deep-agent-chat.spec.ts shared-chat-design.spec.ts chat-history.spec.ts`이다.

`deep-agent-chat.spec.ts`와 Playwright MCP에서 초기 조회 이후 다른 세션에 대화가 저장되면 모바일 패널을 열 때 해당 항목을 표시하는지 확인했다. 두 실행 모두 기록 API의 고정 응답을 사용했다.

실모델과 격리된 FastAPI에서 AAPL과 MSFT의 인라인 차트, 이전 그래프 ID로 보낸 요청, 같은 조건의 차트 재조회를 확인했다. 이전 캔버스 선택을 담은 요청도 명시한 재분석 조건을 사용했다. 채팅 API 검증은 13개 요청과 테스트 14건을 통과했다. 같은 서버에서 리서치 캔버스 예제 5개를 각각 생성·저장·재조회했고, 종료 후 검증 스레드는 0개였다. [채팅 API 시나리오](../../../3-langgraph-fast/bruno-api-tests/01-langgraph/chat/23-unified-chat/) · [리서치 캔버스 저장 시나리오](../../../3-langgraph-fast/bruno-api-tests/01-langgraph/research-canvas/37-research-canvas-examples/)

Chromium 회귀 23건은 채팅·기록 9건과 리서치 캔버스 14건을 포함한다. Playwright MCP로 이전 대화의 본문과 차트 복원, 시장·공시 질문 전환, 별도 리서치 작업본 열기를 확인했다. 브라우저 회귀는 고정 응답을 사용했다.

Python 전체 검사는 1,473건 통과, 22건 건너뜀이다. 기존 SEC 벤치마크 테스트의 환경변수가 다음 테스트로 넘어가는 것을 방지하려면 `3-langgraph-fast`에서 아래와 같이 실행한다.

```sh
SEC_BENCHMARK_USAGE_DIR='' SEC_CLASSIFICATION_PROVIDER=openai-decisions \
SEC_CLASSIFICATION_MODEL=gpt-6-luna SEC_EXTRACTION_BASE_URL=http://127.0.0.1:2890/v1 \
pnpm test -q
```
