# 3-langgraph-fast 기술 문서 지도

이 디렉터리는 `3-langgraph-fast` 패키지가 소유하는 런타임·저장소 구현과 운영 계약을
설명한다. 공통 시스템 경계는 상위 [System design](../system-design.md), 10-K/10-Q 비즈니스
동작은 [US Corporate Filings](../../us-corporate-filings/INDEX.md)를 먼저 확인한다.

| 문서 | 책임 |
| --- | --- |
| [Deep Agent Chat](../unified-chat.md) | TA20·TA-Lib·SEC를 한 스레드에서 실행하는 통합 그래프 |
| [공통 채팅 LLM provider](chat-llm-provider.md) | 단일 환경 flag로 OAuth proxy/OpenAI 전환 |
| [모델링 상태 배치](sec-modeling-status.md) | 인증된 활성 publication 읽기 batch와 BFF 페이지 상태 |
| [TA20 계산·조회](ta20.md) | 20개 지표 공식, 복수 인스턴스, Query v2·구버전 호환과 통합 채팅 |
| [자체 FastAPI runtime](fastapi-runtime.md) | 같은 graph 실행, memory 단일 worker / PostgreSQL 여러 worker, SDK stream·lease·fencing·queue와 실제 checkpoint |
| [Multiworker 검증](multiworker-validation.md) | 두 OS 프로세스·전용 PostgreSQL·SDK/HTTP 인수 기준과 재현 |
| [LangGraph DB Saver](3-langgraph-db-saver.md) | PostgreSQL application metadata, checkpoint saver, 전용 schema와 복구 정책 |
| [Graph DB](4-graph-db.md) | Neo4j 연결, schema 초기화, 10-K graph model, 쓰기·검색·운영 계약 |
| [모델링 1 PoC](4-graph-db.md#sec-model1-001-세-보고서-문서-구조-poc) | AAPL·CPNG·NVDA Item 분할, 정제 HTML·텍스트, CLI·preview·Neo4j 적재 |
| [OpenUI](open-ui.md) | 생성 UI, 사용자 action, 모델 설정과 검증 |
| [Bruno API 테스트](../../../../3-langgraph-fast/bruno-api-tests/README.md) | LangGraph·SEC Modeling 컬렉션 구조와 스모크 실행 |

두 저장소는 목적과 생명주기가 다르다.

- PostgreSQL `langgraph` schema: Assistant, thread, run과 실행 checkpoint.
- Neo4j `neo4j` database: 공시 문서에서 추출한 연결형 지식과 근거 검색 데이터.

- [SEC Intelligent UI](sec-intelligent-ui.md): OpenUI 의존 없는 SEC 질의/근거/AG-UI 구현.

- [기술적 분석 Deep Agent](../../technical-analysis/system-design.md): Yahoo 일봉·주봉 도구, TA-Lib 시그널, 공통 OpenUI 출력 및 LangGraph runtime 등록.

## LG-ENV-PORT-001: 서버 포트 환경 변수

`3-langgraph-fast/.env`와 `.env.example`은 `SERVER_PORT=2981`, `LANGGRAPH_PORT=2982`를 선언한다.
`dev`/`start`는 uv가 로드한 `SERVER_PORT`를 Uvicorn CLI `--port`에 전달한다.
`dev:langgraph`는 동일한 방식으로 `LANGGRAPH_PORT`를 LangGraph CLI `--port`에 전달한다.
미설정 기본값도 각각 2981/2982다. 셸 환경 변수가 `.env`보다 우선하고,
추가 CLI `--port`가 최종 우선한다.
SEC BFF 주소의 코드 기본값은 2980, UI validator의 코드 기본값은 Host의 2983이다.
환경 변수 또는 SEC 클라이언트에 전달한 주소로 덮어쓸 수 있다.
공용 포트 계약은 [LOCAL-PORTS-002](../workspace.md#local-ports-002-애플리케이션-포트-프로필)를 따른다.

## Wheel 실행과 검증

wheel은 FastAPI 설정 모듈, 개발 서버와 공유하는 그래프 목록, 의존성 lockfile,
표준 OpenAPI 명세와 생성된 OpenUI 카탈로그를 포함한다. 설치한 Python 환경에서
`python -m uvicorn server.server:app --port 2981`로 실행한다. 작업 디렉터리는
체크아웃 밖에 둘 수 있다. 기본 실행 버전은 코드와 런타임 리소스, lockfile,
모델 설정을 해시한다. 기존 배포에서 같은 버전의 worker가 필요한 대기 요청은
[멀티워커 버전 정책](fastapi-runtime.md#버전과-lease)을 따른다.

`pnpm -C 3-langgraph-fast test:wheel`은 소스 배포물에서 빌드한 wheel을 격리된
환경에 설치해 메모리 서버의 HTTP 시작과 기본 Assistant 목록, OpenAPI,
OpenUI 카탈로그, 버전 계산을 확인한다. 소스 배포물은 소스·테스트·검증 스크립트와
Bruno 컬렉션을 포함하며 로컬 환경 파일과 런타임 캐시는 제외한다.
PostgreSQL 작업자는 별도 [멀티워커 검증](multiworker-validation.md)을 사용한다.

격리된 FastAPI에서 Bruno 스모크 3건을 확인했다. 별도 Neo4j 5.26 컨테이너에
합성 AAPL Item 23개와 CPNG XBRL Fact를 게시 상태로 시드한 뒤
`pnpm -C 3-langgraph-fast test:sec-modeling:api`의 7건 전체를 확인했다.
검증 범위는 인증, 범위 검사, 게시 상태·Item·Fact 조회 및 iXBRL 경계다.
격리 서버와 컨테이너를 종료하고 리스너 및 임시 볼륨 해제를 확인했다.

## CHAT-HISTORY-001: Host 대화 기록 소비

Host `/langgraph-dev-chat`은 기존 `/threads/search`와 `/threads/{id}/state`를 사용해
`source=host-chat`·`graph_id` metadata를 가진 thread의 목록과 메시지를 복원한다.
새 서버 endpoint나 DB schema는 추가하지 않는다. 서버 저장/복구 정책은 [DB Saver](3-langgraph-db-saver.md),
화면 범위와 이전 thread 제한은 [Host](../1-fe-host/open-ui.md#chat-history-001-chat-대화-기록)를 따른다.

## SEC-IXBRL-001: taxonomy-free 자체 뷰어 추출

`domains/sec_ixbrl/extractor.py`는 저장된 UTF-8 원문을 lxml로 한 번 파싱하여 fact/context/unit/차원·continuation·exclude·nil과 정제 HTML 앵커를 함께 만든다. Arelle 전체 모델·taxonomy 조회·기존 모델링 3 generation은 사용하지 않고, 설치된 Arelle/SEC 변환 레지스트리만 사용한다. 지원하지 않는 format/fraction은 raw 값을 보존하고 normalizedValue=null 및 unsupported/invalid 경고로 표현한다. 금액은 Decimal 문자열이며 nil을 0으로 바꾸지 않는다. XML 복구 fallback은 표시 전용 degraded 결과다.

`POST /internal/sec-ixbrl/extract`는 기존 `X-SEC-Modeling-Key` 서비스 인증을 사용한다. BFF가 DB 원문·SHA-256·CIK·접수번호를 전달하며 Python이 해시를 다시 확인한다. 원문 32MiB, HTTP JSON 64MiB, 250000 element/50000 fact, continuation 128단계, 30초 대기 한도다. 해시+추출기버전 단위 process-local singleflight/LRU(최대 4개·128MiB·5분), worker 동시 2개·inflight 최대 8개를 사용한다. 요청 시간 초과 뒤 이미 시작한 read-only 추출은 제한된 worker 안에서 끝나 캐시에 남을 수 있다.

공개 BFF는 metadata/facts/document 세 GET을 제공한다. Python 정제 HTML에는 원문 script·외부 리소스·meta/base·위험 CSS가 없고, fact 앵커 `data-fact-id` 및 `ix-segment-*`만 생성한다. 신뢰 bridge는 FE가 별도 nonce wrapper로 삽입한다. DB 변경·LLM·외부 SEC/taxonomy 요청은 없다. 추출기 버전과 Bruno·브라우저 검증 범위는 [자체 iXBRL 뷰어](../../us-corporate-filings/ixbrl-viewer.md#현재-상태)를 따른다.
