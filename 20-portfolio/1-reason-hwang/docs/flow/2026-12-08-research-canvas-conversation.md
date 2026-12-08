# 2026-12-08 리서치 캔버스 대화 저장 통합

[RC-CONVERSATION-001](../stock/research-canvas/INDEX.md#rc-conversation-001-대화-메시지와-실행-응답)의 대화 텍스트를 `MessagesState`로 이전했다. 안정적인 메시지 ID로 턴을 연결하고 `turnMetadata`에 인라인 DSL·입력 상태, 선택 당시의 블록 제목·ID, 상태, 활동과 오류를 보존한다. 저장형 턴은 검증이 끝난 캔버스 변경과 대화를 동일 리비전에 커밋한다.

기존 작업본은 읽을 때 이전 대화와 인라인 필드 이름을 해석한다. 같은 ID의 턴이 두 형식에 있으면 메시지와 메타데이터를 사용한다. 현재 작업본을 다음에 쓸 때 이전 턴을 정규화하며, 읽기 요청과 과거 체크포인트·발행본에는 일괄 갱신이 없다. Host는 기존 `conversation[]` 응답과 인라인 입력 PATCH를 계속 사용한다. 공유 조회는 종전의 읽기 전용 스냅샷 계약을 유지한다.

작업본 없이 호출하는 Bruno `28-research-canvas/19-selected-evidence`는 `values.result.inlineChatProgram`을 확인하므로 이 경로의 네이티브 그래프 결과를 유지했다. 저장형 Bruno `40-research-canvas-compatible-root/04-selected-answer`는 `/runs/wait`의 `canvasDocument.conversation`을 읽는다. FastAPI는 `wait`와 `values`용 결과 묶음과 대화를 응답 경계에서 구성한다. 재개 가능한 호환 실행 응답과 체크포인트·스레드 상태를 따로 기록한다. 브라우저가 사용하는 `custom` 스트림의 이벤트와 활동 표시는 기존 형식을 사용한다.

## 검증 결과

- `pnpm test tests/test_research_canvas*.py tests/server` 358건 통과. 최근 네 완료 턴의 텍스트 이력, 동일 턴 중복 거절, 기존 인라인 필드, 혼합 체크포인트의 중복 제거, 편집 전후 대화와 실행 응답을 확인했다.
- 격리 PostgreSQL의 `tests/test_runtime_queue_postgres.py` 12건 통과. 호환 응답과 스레드 상태 투영이 별도로 기록되며 취소한 실행이 스레드 상태를 덮지 않는 것을 확인했다.
- 격리 FastAPI·Host의 Bruno 작업본 12요청, 테스트 6건, HTTP 상태 단언 12건 통과. 호환 초기 입력, 리비전 충돌, 직접 편집과 작업본 복원, 원시 체크포인트를 확인했다. 실제 FastAPI에 결정적 예제 질문을 보내 저장형 `wait`·`values`와 작업본 없는 `values`의 패치 5개, 답변, 인라인 DSL을 확인했다.
- Chromium 작업본·공유·선택·인라인 입력 19건, Host 모델 85건, TypeScript 및 변경 파일 ESLint가 통과했다. 연결이 끊긴 뒤 같은 턴 ID로 저장된 질문·답변을 한 번 표시하고, 인라인 변경값을 다시 열 때 복원하는 회귀를 추가했다.
- Playwright MCP는 실제 Host·FastAPI와 결정적 예제를 사용해 상태 2개, 패치 5개, 답변과 완료 이벤트를 관측했다. 재열기 후 질문·인라인 답변과 단일 턴을 확인했다. 원시 체크포인트에 메시지 두 개와 턴 메타데이터가 있었고, 캔버스 제목만 PATCH할 때 대화 채널은 동일했다. 이전 SQLite 공유 행을 넣어 발행 화면과 가져오기도 확인했다.
- 공유 Bruno는 HTTP 상태 단언 13건과 발행 테스트 2건이 통과했다. 기존 공유 조회 스크립트에는 종목 저장 통합 이전의 최상위 `snapshot.ticker`를 기대하는 단언 1건이 남아 있다. 해당 단언은 이번 대화 저장 변경 범위에서 제외했다.
- 검증용 브라우저, Host, FastAPI, SQLite 및 PostgreSQL 컨테이너를 정리했다.
