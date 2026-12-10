# Deep Agent Chat

## UNIFIED-CHAT-001 실행 경계

Host의 `/deep-agent-chat`은 FastAPI 런타임의 `unified_chat_agent`에 고정된다. 가격·기술적 지표, SEC 원문·수집, 게시 모델링 조회와 실행 관리를 같은 메시지 스레드에서 다룬다. 시작 질문은 가격·기술 지표, SEC 조사, SEC 모델링, 시장과 공시를 함께 보는 예를 제공한다. Host는 `/api/fastapi-langgraph`로 assistant·thread·run·stream을 호출하고 기록은 런타임과 그래프 범위로 조회한다.

이전 Host 경로 `/technical-analysis`, `/technical-analysis/canvas`, `/talib-chat`, `/sec-chat`, `/sec-api-agent`, `/sec-modeling-chat`은 `/deep-agent-chat`으로 이동한다. `/fastapi-chat`과 `/langgraph-dev-chat`은 런타임별 그래프 탐색 화면이다. `/research-canvas`의 그래프·작업본·발행본은 [리서치 캔버스 계약](../research-canvas/INDEX.md)을 따른다.

통합 화면의 기록은 현재 그래프와 이전 FastAPI 채팅 그래프의 `source=host-chat` 기록을 조회한다. 이전 그래프 ID는 `technical_analysis_agent`, `technical_analysis_canvas_agent`, `talib_agent`, `sec_deep_agent`, `sec_modeling_agent`이며 FastAPI는 이 ID를 통합 그래프로 해석한다. 기록은 원래 thread ID로 열고 최신 순으로 중복 없이 표시한다. 같은 브라우저에서 원래 thread ID로 저장한 차트 배치를 복원한다.

이전 SEC Intelligent Research Chat의 브라우저 localStorage 기록과 SEC API Agent의 페이지 메모리 기록은 FastAPI 통합 기록으로 이관하지 않는다.

Deep Agent Chat, LangGraph dev chat, FastAPI 채팅은 같은 `ChatLayout`과 OpenUI 대화 컴포넌트를 쓴다. 화면 왼쪽에서 새 대화를 시작하고 기록을 탐색한다. 데스크톱에서는 사이드바를 접을 수 있고, 좁은 화면에서는 왼쪽 패널로 연다. 48px 헤더에서 디버깅 화면의 그래프를 선택한다. 채팅 모드는 OpenUI 시작 질문을, JSON 모드는 스키마 기반 입력과 실행 기록을 표시한다.

모바일 대화 기록 패널을 열 때 최신 기록을 조회한다.

## UNIFIED-CHAT-002 업무 도구와 화면 출력

하나의 Deep Agent 모델이 질문을 보고 업무 도구를 선택한다. 같은 턴에서 여러 도메인의 도구를 쓸 수 있다. TA20은 `get_price_ohlcv`와 `analyze_ohlcv_with_talib`를, 네이티브 TA-Lib는 카탈로그 도구와 `get_talib_price_ohlcv`, `run_talib_functions`를 사용한다. 차트 조건 변경과 선택 요소 후속 질문에는 구조화된 `analysis_request` 또는 `canvas_context`를 사용한다.

SEC 분석은 확인한 CIK와 접수번호를 사용한다. `read_latest_sec_filing_items`는 저장된 최신 원본 10-K에서 요청한 Item 발췌와 원문 메타데이터를 제공한다. 특정 양식·날짜·정정 공시는 목록에서 확인한 문서를 조회한다. SEC 도구를 쓴 응답은 기존 관리자 API와 공유하는 금융 인용·수치 검산을 거친다. 수집과 모델링 시작·재시도·취소는 범위를 확인한 명시적 요청에 한해 실행하도록 모델에 지시한다. 모델링 실행 상태와 게시 결과는 각각의 도구에서 확인한다.

업무 실행 결과로 공통 OpenUI 프로그램을 생성하고 Host 검증을 거쳐 표시한다. 차트 보고서에 등록된 요소는 사용자가 골라 Canvas에 추가하고 원본 보고서에 질문할 수 있다. 차트·카탈로그 조회는 기존 모델 없는 HTTP API를 사용한다. 후속 질문은 답변 이후 별도로 생성한다.

- [기술 분석 계산·차트 계약](../technical-analysis/system-design.md)
- [SEC 조사·모델링 도메인 계약](../us-corporate-filings/intelligent-ui.md)
- [통합 그래프 구현](../../../3-langgraph-fast/src/graph/primary_graphs/unified_chat_agent/workflow.py)

## UNIFIED-CHAT-003 호환 API

FastAPI는 기존 `/api/sec-chat/*`의 기업 조회, 저장 공시 준비, 수집, 실패 설명, 대화·세션 삭제와 `/api/sec-deep-agent/research`, `/api/sec-deep-agent/chat`을 계속 제공한다. Host의 `/api/sec-chat/[...path]`와 `/api/sec-api-agent` 프록시도 유지한다. 이 경로는 기존 SEC HTTP·AG-UI 소비자와의 호환 경계다. 공시 수집과 모델링 운영은 기존 BFF와 FastAPI API에 연결한다.

## 검증

Studio에서는 `pnpm -C 3-langgraph-fast dev:langgraph`로 개발 서버를 열고 `unified_chat_agent`를 선택한다. CLI는 그래프를 Python 패키지 경로로 불러온다. 터널을 통한 그래프 조회에서 노드 8개와 간선 9개를 확인했다.

대화 사이드바, 48px 헤더와 OpenUI 시작 화면은 Storybook과 Chromium에서 검증한다. 실제 Host의 Playwright MCP에서 데스크톱 접기·펼치기, 저장 대화 복원, 새 대화로 전환, 390px 화면의 패널 열기 및 Escape로 닫은 뒤 초점 복귀를 확인했다. 세 경로의 공통 셸과 디버깅 화면의 JSON 실행은 `shared-chat-design.spec.ts`와 `development-graph-modes.spec.ts`에서 확인한다. Chromium 회귀의 모델 응답은 고정된 테스트 데이터를 사용한다. 재현 명령은 Host에서 `pnpm test:e2e --project=chromium deep-agent-chat.spec.ts shared-chat-design.spec.ts canvas-wrapper.spec.ts chat-history.spec.ts`이다.

`deep-agent-chat.spec.ts`와 Playwright MCP에서 초기 조회 이후 다른 세션에 대화가 저장되면 모바일 패널을 열 때 해당 항목을 표시하는지 확인했다. 두 실행 모두 기록 API의 고정 응답을 사용했다.

격리한 FastAPI와 실제 모델을 연결한 Bruno [23-unified-chat](../../../3-langgraph-fast/bruno-api-tests/23-unified-chat/) 9개 요청을 통과했다. 통합 그래프 탐색, AAPL 인라인 분석과 MSFT Canvas 분석, 별도 스레드의 결과 격리와 정리를 확인했다. Host는 Storybook 5건과 타입 검사·린트를 통과했다. 리서치 캔버스·기술 분석 Python 회귀 404건과 격리 시세 fixture의 차트 HTTP 4건을 통과했다. 차트 검증은 v1 지표, v2 가격 전용, 잘못된 봉 수, 리서치 캔버스 120일봉 조회를 포함한다.

Chromium 회귀 14건에서 기존 주소 이동, 같은 스레드의 시장·SEC 후속 질문, 이전 그래프 기록 복원, 차트 고정·인용을 확인했다. 일반 대화는 빈 Canvas 선택값을 보내지 않으며 서버도 빈 선택을 일반 질문으로 처리한다. 실제 모델을 사용한 Playwright MCP 검사에서 AAPL 일봉 분석과 차트 고정 버튼을 확인했다. 실데이터 SEC 브라우저 검사에서는 AAPL 10-K 원문 링크와 모델링 단계 조회 도구 활동을 확인했다. SEC 금융 검산은 고정 원문과 모델 응답으로 Bruno 10건을 통과했다. 모델링 작업 생성·재시도·취소는 격리 도구 테스트로 검증했다.

Python 전체 검사는 1,473건 통과, 22건 건너뜀이다. 기존 SEC 벤치마크 테스트의 환경변수가 다음 테스트로 넘어가는 것을 방지하려면 `3-langgraph-fast`에서 아래와 같이 실행한다.

```sh
SEC_BENCHMARK_USAGE_DIR='' SEC_CLASSIFICATION_PROVIDER=openai-decisions \
SEC_CLASSIFICATION_MODEL=gpt-6-luna SEC_EXTRACTION_BASE_URL=http://127.0.0.1:2890/v1 \
pnpm test -q
```
