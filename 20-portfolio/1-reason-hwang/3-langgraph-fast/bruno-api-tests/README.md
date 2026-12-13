# LangGraph and SEC Modeling API tests

| 그룹 | 검증 범위 |
| --- | --- |
| [LangGraph](01-langgraph/) | 런타임과 멀티워커, 통합 채팅과 OpenUI, 리서치 캔버스, 기술 분석 |
| [SEC Modeling](02-modeling/) | SEC 원문 수집·조사, 모델링 1·2·3과 Light, 게시·근거 조회 |

워크스페이스 루트에서 실행 중인 FastAPI의 기본 응답과 모델링 인증 경계를 확인한다.

```sh
pnpm -C 3-langgraph-fast test:api:smoke --env-var baseUrl=http://127.0.0.1:2981
```

`local` 환경 기본값은 FastAPI 2981 및 Host 2983이다. SEC 모델링 묶음은
`pnpm -C 3-langgraph-fast api:run 02-modeling/graph/20-sec-modeling --env local --env-var "modelingKey=$SEC_MODELING_TEST_KEY"`로 실행한다.
인증 요청에는 서버와 동일한 테스트용 키가, 게시 상태 및 조회 요청에는
컬렉션에서 지정한 AAPL·CPNG 테스트 공시 및 게시 결과가 필요하다.

특정 회귀는 컬렉션 디렉터리에서 필요한 서버와 fixture를 준비한 뒤 해당 폴더를 실행한다. 예를 들어 단일 통합 채팅 회귀의 경로는 `01-langgraph/chat/23-unified-chat`이다. 모델링 3의 대표 근거 조회는 `pnpm -C 3-langgraph-fast api:run 02-modeling/graph/21-sec-model3-evidence --env local --env-var baseUrl=http://127.0.0.1:2981`로 실행한다. 게시된 AAPL 표본과 `SEC_MODELING_KEY`가 필요하다.

패키지 안에서 `pnpm api:run <폴더 또는 .bru 경로> --env local`로 대상을 선택한다. 생성형 UI는 `pnpm api:run 01-langgraph/chat/18-generative-ui --env openui-validation`, 모델링 에이전트는 `pnpm api:run 02-modeling/graph/22-sec-modeling-agent --env-var bffBaseUrl=http://127.0.0.1:2980`을 사용한다.

`test:api`는 두 그룹을 재귀 실행한다. 폴더마다 필요한 대화 상태, 서버 모드, fixture, 서비스 키가 다르므로 일반 점검은 스모크 또는 기능별 명령을 사용한다. 수집·모델링 실행과 스레드 생성·삭제 시나리오는 해당 작업을 소유한 검증 서버에서 실행한다.

통합 채팅은 FastAPI의 그래프 등록, 예전 그래프 ID 호환, 인라인 응답 및 스레드 정리를 한 흐름에서 확인한다. SEC 수집은 같은 fixture에서 JSON과 SSE의 성공·실패, 호출 범위와 요청 수를 검증한다. 동일한 API·입력 형태·검증을 종목명만 바꿔 반복하던 샘플은 대표 공시로 통합했다.

재배치 검증에서는 현재 FastAPI에 스모크 3개 요청과 통합 채팅의 그래프 등록 조회를 실행했다. 격리한 수집 fixture에서는 JSON·SSE 및 호출 범위 12개 요청을 실행했다. 전체 컬렉션의 요청 파일은 Bruno 파서로 확인했다.

### 단일 프로세스 이력 정리와 SSE

워크스페이스 루트에서 DB 설정을 상속하지 않는 전용 fixture를 시작한다. 다른 터미널에서 아래 Bruno 명령으로 스레드 생성, 실행, 이벤트 조회, 이력 축소, 후속 실행과 삭제를 확인한다. 종료 후 첫 터미널에서 Ctrl+C로 서버를 닫는다.

```sh
(cd 3-langgraph-fast && env -i PATH="$PATH" HOME="$HOME" FASTAPI_STARTUP_GRAPH_ONLY=true LANGGRAPH_RUNTIME_MODE=memory .venv/bin/python -m uvicorn tests.fixtures.fastapi_parity_app:app --host 127.0.0.1 --port 33981)
```

```sh
pnpm -C 3-langgraph-fast api:run 01-langgraph/runtime/28-memory-retention --env local --env-var memoryUrl=http://127.0.0.1:33981
```

PostgreSQL saver와 비교할 때는 격리한 테스트 DB의 연결 변수만 추가하고 같은 명령으로 검증한다. 스레드·프로토콜 SSE 요청에서 `once=true`를 빼면 새 이벤트를 계속 기다린다.
