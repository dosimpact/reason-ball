# 2026-12-08 리서치 캔버스 공통 종목 저장 통합

편집 화면의 헤더, OpenUI Query의 초기 상태, AI 턴이 공통 종목을 읽는 경로를 대조했다. 기존 작업 화면과 AI는 유효한 최상위 종목을 사용했으며, 읽기 전용 발행본의 단일 프로그램 조회는 발행 당시 저장된 바인딩 또는 DSL 기본값을 사용했다.

[RC-TICKER-001](../stock/research-canvas/INDEX.md#rc-ticker-001-공통-종목-바인딩)에 따라 새 작업본·편집·AI 커밋·신규 발행에서 공통 종목을 `state["$ticker"]`로 저장한다. 기존 편집본을 정규화할 때는 최상위 값이 우선하며, 상태를 편집하는 PATCH를 적용하기 전에 이 호환 처리를 수행한다. 이 순서로 과거 최상위 값이 새 사용자 입력을 덮는 일을 방지한다. 기존 발행본은 저장된 바인딩, 단일 프로그램의 DSL 기본값, 최상위 값 순으로 읽으며 기존 블록별 조회값을 보존한다. 과거 체크포인트와 공유 행을 일괄 재작성하지 않는다.

## 검증 결과

- Python `pnpm test tests/test_research_canvas*.py tests/server/test_research_canvas_drafts_api.py`에서 307건 통과. 최상위 종목 전용 및 충돌 체크포인트 읽기, 쓰기 전 원본 유지, 상태 교체, 종목 없는 AI 요청, 고정·독립 조회 인자를 확인했다. 변경 파일 Ruff 검사에서 기존 `FURB167` 한 건을 확인했다.
- 격리 FastAPI와 실제 Host 검증기를 연결한 Bruno `31-research-canvas-drafts`에서 12요청, 테스트 6건, 상태 단언 12건 통과. 오래된 리비전의 409, 호환 초기 저장, 새 리비전 복원과 체크포인트의 최상위 필드 제거를 확인했다.
- Host `vitest run --project=generative-ui src/_pages/research-canvas` 85건, TypeScript, ESLint·Steiger, 프로덕션 빌드와 OpenUI 카탈로그 동기화 확인을 통과했다.
- Chromium `test:e2e --project=chromium --workers=3 research-canvas` 첫 실행은 47건 통과, 3건 실패, 8건 건너뜀이다. 종목 회귀의 AI 요청 단언이 중첩 블록의 동일 조회를 중복으로 세어, 선언별 조회 결과를 단언하도록 수정했다. 최종 `research-canvas.spec.ts` 8건, 공유 3건, 인라인 경계 2건을 각각 순차 재실행해 통과했다. 재실행을 합산하면 49건 통과, 1건 실패, 8건 건너뜀이다. 남은 실패는 Sankey 예제의 넓은 SVG 선택자가 숨겨진 핀 아이콘을 찾는 경우로, 변경 전 HEAD 격리 실행에서도 재현했다. 건너뛴 항목은 선택 실행 워크북 7건과 드래그 벤치마크 1건이다.
- Playwright MCP와 격리된 실제 작업본 API에서 MSFT를 NVDA로 바꿨다. 리비전 2의 `state`에 NVDA와 비교 종목 AMD가 저장됐고, 다시 연 헤더의 NVDA, 고정 AAPL·비교 AMD의 조회를 확인했다. 격리 SQLite의 기존 공개 발행본 두 건은 각각 저장 바인딩 NVDA와 DSL 기본값 MSFT를 표시했다. 두 발행본의 실시간 종목 조회는 0회였다. 조회 응답은 고정 데이터로 검사했고, AI에는 그래프 입력·요청 인자 회귀를 적용했다.
- 검증용 브라우저·서버·스레드·SQLite를 정리했다. BFF 2980, FastAPI 2981, LangGraph dev 2982, Host 2983을 재시작했고 HTTP 200을 확인했다. FastAPI의 PostgreSQL 준비 상태와 Host를 통한 FastAPI 프록시 응답도 확인했다.
