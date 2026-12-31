# 리서치 캔버스 통합 설계

“애플의 최근 분기 매출과 주가 흐름을 한 화면에서 보고 싶어.” 이런 질문을 입력하면 공시와 가격을 조사한 결과를 작업본에서 보고, 필요한 표와 차트를 고쳐 공유할 수 있습니다. 이 문서는 그 작업이 어떻게 돌아가는지, 어디를 바꾸고 어떻게 확인하는지 설명합니다.

- 시작하기 · [서비스와 용어](#overview) · [설치와 실행](#setup)
- 개발하기 · [구조와 개발 원칙](#architecture) · [리서치 캔버스](#canvas) · [OpenUI](#openui)
- 데이터 확인하기 · [미국 공시와 모델링](#sec) · [기술적 분석과 가치평가](#analysis) · [국내 공시와 외부 데이터](#dart)
- 서비스 유지하기 · [인프라와 운영](#operations) · [검증과 장애 대응](#validation)

[문서 뷰어와 이전 기록](../INDEX.md) · [캔버스 실습 런북](../assets/research-canvas/dynamic-canvas-runbook.html) · [기존 화면 검증 자료](../assets/research-canvas/ux-review/report.html)

<a id="overview"></a>

## 1. 서비스와 용어

**리서치 캔버스**는 질문 하나에서 시작해 주가·공시·경제지표를 조사하고, 차트·표·해설이 담긴 작업본을 편집·공유하는 금융 리서치 도구입니다. 첫 주소 `/`는 `/research-canvas`로 연결됩니다. 사이드바 상단의 **리서치 캔버스**를 누르면 작업본을 유지한 채 시작 화면으로 돌아갑니다. 모바일에서는 메뉴도 닫힙니다. 로컬 개발 서버에서는 사이드바의 **개발 도구**를 통해 수집·모델링 관리, 분석 채팅, API 검사, OpenUI 라이브러리와 Remote 데모를 열 수 있습니다.

| 용어 | 의미 |
| --- | --- |
| Host | 브라우저가 접속하는 Next.js 앱. 화면·내비게이션·같은 출처의 API 프록시를 제공합니다. |
| BFF | NestJS 앱. SEC 수집·조회·모델링 관리, Open DART 중계, Remote 에셋 전달을 맡습니다. |
| FastAPI / LangGraph dev | 같은 그래프 정의를 사용하는 별도 실행 서버입니다. FastAPI는 서비스용 API, LangGraph dev는 그래프 개발 및 Studio용입니다. |
| thread · run · checkpoint | 대화 단위, 한 번의 그래프 실행, 실행 단계에서 저장한 상태를 각각 뜻합니다. `thread_id`·`checkpoint_ns`·`checkpoint_id`로 상태를 찾습니다. |
| SSE | HTTP 연결을 유지하면서 진행, 데이터, 종료 이벤트를 순서대로 보내는 방식입니다. |
| lease | worker가 일정 시간 동안 실행을 소유한다는 DB 기록입니다. heartbeat로 갱신하고 만료되면 다른 worker가 상태를 정리할 수 있습니다. |
| 게시 세대 | 한 번의 모델링이 만들어 공개한 결과 묶음(generation)입니다. 활성 세대를 가리키는 포인터를 바꾸면 해당 공시의 검색 결과가 전환됩니다. |
| CIK · accession number | SEC에서 회사를 식별하는 번호와 제출 건을 식별하는 접수번호입니다. |
| iXBRL | 사람이 읽는 공시 HTML에 수치의 뜻·기간·단위 등을 기계가 읽을 수 있도록 표시하는 형식입니다. |
| 인라인 채팅 | 답변 안에 직접 표시하는 OpenUI입니다. 소스는 `inlineChatProgram`, 입력 바인딩은 `inlineChatState`로 표현합니다. Python에서는 `inline_chat_` 접두사를 씁니다. |
| 작업본 | 스레드에 저장한 편집 문서 `canvasDocument`입니다. 최상위 OpenUI 소스와 바인딩은 `program`·`state`, 저장 버전과 편집 기준 버전은 `canvasRevision`·`expectedRevision`입니다. |

[리서치 캔버스](#canvas) · [OpenUI](#openui) · [SEC 공시](#sec) · [기술적 분석과 DCF](#analysis)

<a id="setup"></a>

## 2. 설치와 실행

### 첫 10분 · 이미 실행 중이면 여기서 시작

모든 명령은 독립 워크스페이스 `20-portfolio/1-reason-hwang`에서 실행합니다. 먼저 디스크의 커밋, 돌아가는 프로세스와 데이터 위치를 구분합니다. 실행 중인 서버가 현재 체크아웃으로 기동됐다고 가정하지 마세요.

```sh
git status --short
git log -1 --oneline
node -v && pnpm -v && uv --version && docker-compose version
lsof -nP -iTCP:2980-2985 -sTCP:LISTEN
pnpm -C infra/1-infra-graph-rag infra:config
pnpm -C infra/1-infra-graph-rag infra:ps
pnpm -C infra/1-infra-graph-rag infra:compose port postgres 5432
```

- **0~3분**. 리스너가 있으면 `lsof -a -p PID -d cwd,1,2`의 PID를 실제 숫자로 바꿔 실행 위치와 stdout·stderr를 찾습니다. reload 부모·자식은 같은 포트를 공유할 수 있습니다. 다른 작업의 포트를 종료하지 마세요. `infra:config`는 값 출력 없이 구성만 확인합니다. 전체 루트의 `pnpm infra:ps`는 OAuth 프록시에서 실제 모델 요청까지 보내므로 단순 점검에 쓰지 않습니다.
- **3~6분**. 실행 중인 앱은 그대로 둡니다. DB가 없다면 아래 준비 절차를 먼저 따르고, 빠진 앱만 [개별 명령](#local-services)으로 각각 새 터미널에서 실행합니다. 기동 터미널이 첫 로그입니다. 자신이 시작한 개발 프로세스만 그 터미널에서 Ctrl+C로 종료합니다.
- **6~10분**. 다음 읽기 전용 요청을 실행합니다. 실패하면 [증상별 분기](#triage)로 갑니다. 모델 키·쿠키·DB 접속 문자열은 출력하거나 티켓에 첨부하지 마세요.

```sh
curl -fsS --max-time 10 http://127.0.0.1:2981/health
curl -fsS --max-time 10 http://127.0.0.1:2981/health/postgres
curl -fsS --max-time 10 http://127.0.0.1:2981/health/runtime
curl -fsS --max-time 30 http://127.0.0.1:2983/api/fastapi-langgraph/health
curl -fsS --max-time 30 'http://127.0.0.1:2983/api/remote-proxy/api/sec/companies?page=1&pageSize=10&q=AAPL'
```

FastAPI와 Host 경유 응답은 모두 `status=ok`, 영속 저장 프로필에서는 `configured=true`와 `ready=true`여야 합니다. `mode=memory`는 단일 프로세스 실행을 뜻하며 PostgreSQL 체크포인트와 함께 쓸 수 있습니다. DB 미설정도 HTTP 200을 반환하므로 본문까지 봅니다. Studio를 켠 경우에만 `curl -fsS http://127.0.0.1:2982/ok`의 `ok=true`를 확인합니다.

**대표 동작**. 로컬 [SEC 수집 관리](http://127.0.0.1:2983/sec-collector) → 기업 및 공시 → 기업 검색에 `AAPL` 입력 → 검색 → 공시 펼치기. 회사가 저장된 DB라면 위 응답의 `items`와 화면에 Apple Inc.·AAPL·CIK `0000320193`이 일치하고 공시 표가 열립니다. 기업이나 공시가 없는 새 DB의 정상 빈 결과와 조회 실패를 구별하세요. 이때는 아래 [격리 검사](#maintain-sec)를 사용합니다. 동기화·수집 버튼은 데이터를 변경하므로 점검에 필요하지 않습니다.

### 새 체크아웃 또는 모두 꺼진 경우

프로젝트 루트의 `package.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, `turbo.json`을 사용합니다. 상위 저장소에서는 `pnpm -C 20-portfolio/1-reason-hwang <명령>`을 사용합니다. **WORKSPACE-BOUNDARY-001**. 리허설 기준은 Node.js 24, pnpm 10.33.4, uv와 Python 3.12(`3-langgraph-fast/.python-version`), 실행 중인 Docker 엔진 및 `docker-compose`입니다. Host는 `node:sqlite`를 사용합니다. Docker CLI 플러그인만 있는 환경은 스크립트가 호출하는 하이픈 명령도 준비합니다.

각 패키지의 `.env.example`을 참고하되 기존 파일을 덮어쓰지 마세요. 비밀값은 해당 컴퓨터의 설정에서만 관리합니다.

| 위치 | 실행 전 확인 |
| --- | --- |
| `infra/1-infra-graph-rag/.env` | `VOLUME_PREFIX`가 기존 데이터와 일치하고 쓰기 가능한지 확인합니다. `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `NEO4J_USER`, `NEO4J_PASSWORD`, `NEO4J_BOLT_PORT`를 앱과 맞춥니다. [공개 포트 차이](#operations)를 참고하세요. |
| `2-bff-apps/.env` | `PORT=2980`, 같은 컴퓨터에서는 `APP_HOST=127.0.0.1` 권장. `DATABASE_URL`이 있으면 개별 `POSTGRES_*`보다 우선합니다. 없으면 `POSTGRES_HOST`와 위 DB 설정을 사용합니다. BFF 예시 5433과 인프라 예시 55432는 서로 다릅니다. 두 앱 모두 실제 호스트 공개 포트를 사용합니다. **기동 시 TypeORM이 미적용 마이그레이션을 실행**하므로 대상 DB와 백업부터 확인하세요. 로컬에서는 작업 수신 전 `SEC_MODELING_WORKER_ENABLED`, `SEC_DAILY_INDEX_INTERVAL_MINUTES`도 점검합니다. |
| `3-langgraph-fast/.env` | dev·start에서 파일이 필요합니다. `ENV_PROFILE=local`, `POSTGRES_HOST`와 위 DB 설정, `POSTGRES_SCHEMA`를 지정합니다. 예시의 `POSTGRES_PORT` 자리에는 실제 숫자를 넣습니다. 로컬 일반 부팅은 Neo4j도 초기화하므로 예시에 빠진 `NEO4J_URI`(실제 Bolt 포트), `NEO4J_USER`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`도 확인합니다. iXBRL·모델링은 BFF와 `SEC_MODELING_KEY`를 맞춥니다. |
| `1-fe-host/.env` · `.env.local` | `REMOTE_BFF_URL`은 2980, `FASTAPI_RUNTIME_API_URL`과 `LANGGRAPH_INTERNAL_API_URL`은 2981, `LANGGRAPH_RUNTIME_API_URL`은 2982의 전체 HTTP 주소로 지정합니다. BFF 프록시와 호환 그래프의 미설정 기본 포트는 각각 2801과 2024입니다. 게스트 작업에는 [Supabase 설정](#rc-auth-001)이 추가로 필요합니다. |

```sh
pnpm install --frozen-lockfile
pnpm -C 3-langgraph-fast sync
pnpm -C infra/1-infra-graph-rag infra:config
pnpm -C infra/1-infra-graph-rag infra:up
pnpm -C infra/1-infra-graph-rag infra:ps
pnpm -C infra/1-infra-graph-rag infra:compose exec -T postgres sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

DB가 `accepting connections`이고 Neo4j가 healthy인지 확인합니다. 모델을 사용하는 경우 [모델과 프록시](#model-proxy)를 준비합니다. 세 앱이 모두 꺼져 있을 때만 `pnpm dev`로 함께 시작합니다. Turbo의 대상은 `pnpm dev --dry=json`으로 확인할 수 있습니다. 시작 뒤 위 읽기 검사를 다시 실행합니다.

<a id="local-services"></a>

### 개별 실행 · LOCAL-PORTS-002

| 앱 | 로컬 주소 · 실행 |
| --- | --- |
| Host | `http://127.0.0.1:2983` · `pnpm -C 1-fe-host dev` |
| BFF | `http://127.0.0.1:2980` · `pnpm -C 2-bff-apps dev` |
| FastAPI | `http://127.0.0.1:2981/health` · `pnpm -C 3-langgraph-fast dev` |
| LangGraph dev | `http://127.0.0.1:2982` · `pnpm -C 3-langgraph-fast dev:langgraph` |
| Template / Todo Remote | `2984` / `2985` · `pnpm -C 2-bff-apps/remotes/template dev` / `pnpm -C 2-bff-apps/remotes/todo dev` |

BFF는 `PORT` → `APP_PORT` → 2801, FastAPI와 LangGraph dev는 각각 `SERVER_PORT`·`LANGGRAPH_PORT`를 읽습니다. Host 포트 변경은 `pnpm -C 1-fe-host dev --port <포트>`로 합니다. Remote는 별도의 `PORT`를 사용합니다. LangGraph dev 스크립트는 외부 터널을 요청합니다. 로컬 전용이 필요하면 대신 `(cd 3-langgraph-fast && uv run --env-file .env langgraph dev --no-browser --port 2982)`로 실행합니다. 외부 터널 실패와 로컬 `/ok` 응답을 구분하세요. [배포와 복구](#release)

**WORKSPACE-SCRIPTS-001**. 루트 `pnpm test`는 포트 처리·문서 뷰어의 Node 테스트를 먼저 실행하고 Turbo로 Host, BFF, FastAPI, Codex OAuth 프록시의 기본 테스트를 실행합니다. 브라우저·실서비스·실모델 검증은 별도입니다. 프록시의 `lint`는 Python 컴파일 검사만 수행하며 별도 타입 검사 작업은 없습니다.

패키지에는 공통 작업과 반복해서 쓰는 실행 절차를 둡니다. 단일 파일이나 옵션은 [pytest와 Python 실행 예시](../../3-langgraph-fast/README.md#focused-checks), [Bruno 경로](../../3-langgraph-fast/bruno-api-tests/README.md), [BFF 검증](../../2-bff-apps/README.md)처럼 직접 지정합니다. 원본 런북의 `dev:fe-host`, `dev:bff-apps`, `dev:langgraph-fast-api`는 위 표의 개별 실행 명령으로, `test:e2e:calculation`은 Host의 `pnpm test:e2e --project=calculation`으로 대체합니다. `test:daily-index:e2e`는 [일별 수집 검증](#sec)의 `verify-sec-daily-index.cjs`를, `test:sec-modeling`은 위 pytest 예시의 SEC 모델링 파일 목록을 사용합니다.

<a id="dev-output-001"></a>

### DEV-OUTPUT-001 · 실행 중인 앱과 빌드 출력 분리

Host 개발 출력은 `.next`, 프로덕션 `build`·`start`는 `.next-production`입니다. 런타임이 읽고 있는 매니페스트를 다른 빌드가 바꾸면 HTTP 500이 발생할 수 있습니다. 동시 검증이나 별도 프로덕션 빌드는 고유한 `NEXT_DIST_DIR`를 `pnpm -C 1-fe-host build`와 `start` 양쪽에 전달합니다. Turbo는 기본 프로덕션 경로를 캐시합니다. Next가 생성한 `next-env.d.ts`·타입 include를 확인하고 검증이 추가한 설정만 되돌립니다. BFF도 개발 `dist-dev/`와 빌드·테스트 `dist/`를 분리합니다. `pnpm -C 1-fe-host test`로 Host 경로 선택을 재현합니다.

<a id="architecture"></a>

## 3. 구조와 개발 원칙

브라우저는 Host에 연결하고, Host는 업무에 맞는 서버로 전달합니다. 이 경계로 서비스 주소와 서버 자격 증명을 UI에서 분리합니다. [아키텍처 그림](../assets/tech-shared/overall-architecture.excalidraw.png) · 편집 원본 `docs/assets/tech-shared/overall-architecture.excalidraw`

| 진입점 | 전달 경로 |
| --- | --- |
| Remote·SEC BFF 호출 | Host `/api/remote-proxy/*` → BFF `/remotes/*` 또는 `/api/sec/*` |
| FastAPI 채팅·서비스 그래프 | Host `/api/fastapi-langgraph/*` → `FASTAPI_RUNTIME_API_URL`(2981). 호환 `/api/langgraph/*`는 로컬 설정의 `LANGGRAPH_INTERNAL_API_URL`(2981)을 사용합니다. |
| 개발 채팅 | Host `/api/langgraph-runtime/*` → `LANGGRAPH_RUNTIME_API_URL`(2982). `/chat`은 `/langgraph-dev-chat`으로 연결됩니다. |
| 데이터 | PostgreSQL의 `public`에는 SEC 수집·원문, `sec_modeling`에는 관리 실행 이력, `langgraph`에는 실행 상태·체크포인트를 저장합니다. Neo4j는 가공 공시·관계·근거·벡터를 저장합니다. |

### Host와 Remote

Host의 FastAPI·LangGraph·런타임·Remote 프록시는 응답을 스트리밍합니다. Node fetch가 본문을 해제하면 해당 압축 헤더를 제거하고, HEAD처럼 본문 없는 응답의 인코딩 정보는 유지합니다. Template과 Todo는 Vite 설정 포트를 표시합니다. 기본값은 각각 2984와 2985입니다.

**FE-FSD-001**. Next 라우트는 `1-fe-host/app/`의 얇은 진입점입니다. `src/_app`에는 레이아웃·스타일·서버 프록시, `src/_pages`에는 페이지 전용 UI·상태·API, `src/widgets`에는 독립 화면 블록, `src/shared`에는 공용 UI·라이브러리·설정을 둡니다. 상위 레이어에서 하위 레이어의 공개 API를 사용합니다. `pnpm -C 1-fe-host lint`가 ESLint와 Steiger를 함께 실행합니다.

**HOST-NAV-001/002**. 개발 메뉴와 개발 경로는 `NODE_ENV=development`에서만 활성화됩니다. 운영 빌드에서는 개발 페이지가 404를 반환합니다. Host는 사이드바와 테마를 조립하고 페이지가 헤더를 소유합니다. 테마는 `reason-hwang-theme`에 저장하며 미설정 시 OS를 따릅니다. 기본 글꼴은 다음 공통 설정을 따릅니다.

**FE-FONT-001**. [typography.css](../../1-fe-host/src/_app/styles/typography.css)의 `@font-face`와 `--font-sans`가 로컬 Pretendard Variable과 대체 글꼴을 정의합니다. Host의 `globals.css`와 Template·Todo의 독립 실행 HTML이 같은 CSS를 가져옵니다. Host에 마운트한 Remote는 Host 글꼴을 상속합니다. 독립 실행 시 Vite가 자신의 주소에서 글꼴을 제공하므로 Remote별 `server.origin`과 `REMOTE_BFF_URL` 설정은 사용하지 않습니다. Host의 BFF 프록시 설정은 유지합니다.

OpenUI·리서치 캔버스·입력 요소·SVG·지도 핀 라벨은 전역 글꼴을 따릅니다. Lightweight Charts는 생성할 때 `financialChartLayout`이 컨테이너의 계산된 글꼴을 전달합니다. 코드와 수식은 전용 글꼴을 사용합니다. 격리된 HTML·공시 미리보기, 외부 임베드와 배경지도 지명은 자체 스타일을 따릅니다.

Remote는 Vite가 만든 `remoteEntry.js`와 `./mount`를 Host Module Federation 런타임에 등록합니다. `shared: {}`로 앱마다 자체 React를 사용합니다. Host `src/shared/lib/remotes.ts`와 BFF `src/remote-delivery/remotes.config.ts`에 이름을 맞춥니다. 로컬 BFF는 Vite 에셋을 프록시하며 모듈 경로를 같은 출처의 Host URL로 다시 씁니다. 빌드 모드에서는 각 Remote의 `dist/`를 제공합니다.

<a id="bff-routes-001"></a>

### BFF 모듈과 공개 범위

**BFF-DIR-001**. `2-bff-apps/src`에서 SEC는 `us-corporate-filings/`, Open DART는 `open-dart/`, 외부 연동은 `lib/<provider>/`, 공통 설정·로거는 `shared/`가 소유합니다. ORM Entity와 DTO는 SEC의 `entity/` 안에서 파일 접미사로 구분하고, 서비스는 회사·공시·모델링처럼 업무 기준으로 나눕니다. AppModule이 TypeORM 연결을, 업무 모듈이 repository 등록을 담당합니다.

**BFF-ROUTES-001**. local 프로필이면서 `NODE_ENV`가 production이 아닌 서버에서 Swagger·Remote·DART와 SEC 관리 전용 API가 열립니다. SEC의 관리 전용 경로와 운영 API는 [공시 수집](#sec)에서 확인합니다. 직접 브라우저 요청의 CORS는 `CORS_ALLOWED_ORIGINS`에 쉼표로 나열한 정확한 origin만 허용합니다. Swagger는 `/docs/sec`, `/docs/sec/openapi.json`, `/docs/sec/openapi.yaml`에 있으며 `SWAGGER_ENABLED=false`로 끕니다. controller·DTO 메타데이터를 실제 입력 검증과 맞춥니다.

### FastAPI 실행과 상태

**FASTAPI-RUNTIME-001 · LG-OSS-001/002/003**. `3-langgraph-fast/src/server/server.py`의 `GraphRegistry`가 `langgraph.json`에 등록된 그래프를 실제 업무 노드·saver와 함께 컴파일합니다. 한 스레드는 한 그래프에 연결되며 다른 그래프 실행 요청은 409입니다. Host는 연결한 런타임별로 실행·대화 기록·상태·차트 조회를 고정합니다. FastAPI 기록은 `runtime: fastapi`로 구분합니다.

기본 memory 모드는 프로세스 하나가 Task와 스레드별 실행 순서를 관리합니다. 기본 수용량은 active 10·queued 10입니다. SSE는 모델 메시지·도구 식별자·custom 이벤트를 보존합니다. 재연결은 `Last-Event-ID` 이후 남은 이벤트를 읽습니다. 누락 시 최종 상태를 재조회합니다. 연결이 끊겨도 실행을 계속하고 명시적 취소가 들어오면 Task를 중단합니다. PostgreSQL 연결 시 실제 step checkpoint와 pending writes가 남으며, 연결을 설정하지 않으면 상태는 프로세스 수명에 한정됩니다. PostgreSQL을 사용하는 memory 모드가 재기동되면 이전 pending/running을 interrupted로 정리합니다.

memory 모드의 일회성 실행은 `on_completion=delete`일 때 결과를 전달하고 임시 스레드·실행·체크포인트를 정리합니다. `keep_latest`는 메모리와 단일 프로세스 PostgreSQL saver에서 네임스페이스별 최신 체크포인트와 필요한 데이터만 남깁니다. 스레드·프로토콜 SSE는 다음 실행도 전달하며 `once=true`로 현재 버퍼만 읽을 수 있습니다. 최근 256건과 스트림 바이트 한도 안에서 커서 이후를 재생하고, 범위를 벗어나면 `stream_buffer_gap`을 보냅니다. 취소된 실행의 종료 이벤트는 한 번만 기록합니다. 다중 worker 모드에서는 스레드 전체 구독과 최신 이력만 남기는 작업을 지원하지 않습니다.

checkpoint가 상태 원본이고 repository의 thread values는 검색용 사본입니다. memory local은 DB 스키마를 준비할 수 있으며 dev/staging/production은 준비 상태를 검사합니다. 기존 public 테이블 이동과 레거시 스냅샷 backfill은 명시적으로 실행합니다. `FASTAPI_STARTUP_GRAPH_ONLY=true`는 Neo4j·SEC 모델링 초기화와 레거시 backfill을 건너뛰면서 PostgreSQL 연결을 유지합니다. `pnpm -C 3-langgraph-fast test:wheel`은 체크아웃 밖에서 패키지 시작, 그래프 목록·OpenAPI·생성 카탈로그를 확인합니다.

### LangGraph 디렉터리와 의존성

**LG-ARCH-001**. 새 그래프는 `3-langgraph-fast/src/graph/agents/<이름>/`, 공용 하위 그래프는 `graph/subgraphs/<이름>/`에 둡니다. `workflow.py`에 실행 흐름을, `__init__.py`에 공개 API를 둡니다. [그래프 코드 안내](../../3-langgraph-fast/src/graph/README.md)에서 노드·분기·도구·미들웨어와 권한 정책의 배치를 확인합니다. 독립 워크플로가 있는 Agent 7개와 하위 그래프 7개가 있습니다. Unified Chat의 TA·TA-Lib 도구는 `tools/`, 비교 정책은 `policies/`, 출력은 `presentation/`이 맡습니다. 공용 Yahoo 도구는 `graph/shared/tools/`, 모델 공급자는 `infrastructure/llm/`에 둡니다.

`langgraph.json`의 10개 ID와 내보내는 심볼은 유지하며 `desk_agent`는 `research_canvas_agent`와 같은 워크플로를 가리킵니다. 실행 버전 해시에는 경로도 포함되므로 다중 worker 배포 전에 구버전의 진행 중인 작업을 마칩니다. 이전 Python 패키지 이름을 사용하는 외부 코드는 새 경로로 변경해야 합니다.

[계층 규칙](../../3-langgraph-fast/scripts/lint_architecture.py)은 server → graph·application, graph → application·domains, application → domains, infrastructure → application·domains 방향을 허용합니다. shared는 상위 계층을 참조하지 않습니다. bootstrap은 전체 조립을 담당할 수 있습니다. application·bootstrap·최상위 shared는 향후 코드를 둘 수 있는 경계입니다. [그래프 규칙](../../3-langgraph-fast/scripts/graph_rules.py)은 Agent 간 직접 참조, 하위 그래프의 역참조, 외부의 내부 모듈 접근과 구성 요소별 잘못된 참조를 검사합니다.

### 개발 원칙

**DESIGN-SLAP-001**. 업무 함수에서는 검증→조회→저장처럼 같은 추상화 수준의 흐름을 읽을 수 있게 합니다. SQL·HTTP·파싱이 흐름을 가릴 때 의미 있는 이름으로 분리하고, 기존 반환값·예외·실행 순서·트랜잭션 경계를 보존합니다. TypeScript는 `camelCase`와 `PascalCase`, Python은 `snake_case`를 쓰고 핵심 변환은 가능하면 순수 함수로 둡니다.

<a id="code-explore-001"></a>

**CODE-EXPLORE-001**. Codebase Memory MCP를 구성한 환경에서는 패키지별 인덱스로 심볼·호출 경로를 찾고 현재 소스를 `rg`로 대조합니다. 인덱싱 루트의 `.cbmignore`를 확인하고 `persistence=false`를 사용합니다. MCP·Storybook·Bruno 설정 방법은 [README](../../README.md#검증용-mcp-설치-및-연결)에 있습니다.

<a id="canvas"></a>

## 4. 리서치 캔버스

`/`에서 `/research-canvas`로 이동합니다. 질문을 직접 입력하거나 시작 질문을 선택해 편집한 뒤 전송합니다. 대표 질문 아래에는 **분류별 질문**과 **주제별 캔버스**를 바로 표시합니다. 질문 분류는 개별로 펼칠 수 있으며 주제별 예제는 목록에서 바로 선택합니다. 왼쪽 작업본에서 표·차트와 원문을 보고 오른쪽 대화에서 근거를 설명하거나 편집을 요청합니다. 화면이 1024px 이상이면 캔버스와 대화가 기본 70:30으로 열립니다. 분할선을 끌거나 방향키로 대화를 224px까지 좁힐 수 있고 두 번 클릭하면 기본 비율로 돌아갑니다. 편집 캔버스의 좌우 여백은 화면 폭에 따라 8~12px입니다. 화면이 1024px보다 좁으면 하단 버튼으로 두 영역을 오갑니다. 비공개 작업본 URL을 새로고침하면 완료된 작업본도 그대로 열고, 실행 중인 스레드는 진행 상황을 복원합니다. **이어서 작업하기**, 저장 목록 또는 명시적인 `?thread=<thread_id>` 링크로 다시 엽니다. 공개 `?share=<id>`는 새로고침해도 발행본을 보여줍니다. 이전 `/desk` 링크도 해당 식별자를 전달합니다. **RC-ENTRY-001**

**RC-CHAT-UI-001**. 분석 대화 패널은 별도 제목 행 없이 대화 기록부터 표시하고 접근성 이름은 ‘분석 대화’로 유지합니다. 시작 화면과 대화 패널의 입력 폼에는 외곽선을 두지 않습니다. 선택한 스킬과 질문은 입력 영역의 테두리 하나로 묶습니다. 아래쪽 왼편에는 스킬, 오른편에는 전송 또는 취소 버튼을 배치하며 참조 개수는 선택한 블록이나 인용이 있을 때만 표시합니다. 모바일에서는 사이드바 버튼을 하단 전환 메뉴 가운데 배치해 입력창을 가리지 않도록 합니다.

### 질문에서 화면까지

1. “NVDA 최근 3개월 주가와 RSI를 같이 보여줘”처럼 종목·기간·원하는 결과를 보냅니다. 명확한 단일 시세나 정형 예제는 전용 경로를 사용할 수 있습니다. 자유 질문은 모델이 조회 결과를 보고 필요한 자료를 더 찾는 과정을 거칩니다. 값이나 설명만 요청하면 대화에서 답하고, 새 블록 또는 수정이 필요하면 캔버스에 반영합니다.
2. **실행 활동**에서 자료 조회, 편집과 결과, 여러 작업의 할 일 상태를 확인합니다. 제공자가 보내는 `reasoning_summary`도 호출 ID별로 기록하며 완료한 턴의 활동은 작업본을 다시 열 때 복원합니다. 새 자료가 생기면 차트의 기준일·출처가 갱신되고, 작성한 해설의 시점은 유지됩니다.
3. 블록을 클릭해 참조를 지정합니다. Ctrl/⌘는 개별 추가·해제, Shift는 기준점부터 범위 선택입니다. 선택과 인용을 합해 8개까지 참조할 수 있습니다. 질문 입력은 Enter, 줄바꿈은 Shift+Enter이며 입력기 조합 중 Enter는 입력기가 처리합니다. 참조가 문맥을 제공하고 실제 편집 대상은 사용자의 요청과 명시 ID로 확인합니다. 인라인 답변의 **캔버스에 추가**는 선택한 블록과 의존 선언을 가져옵니다. 직접 작성한 자식 배열이 있는 `Col`·`Row`·`Grid` 하나를 선택했으면 그 안에 넣고, 그 외에는 최상위에 추가합니다.
4. 제목·본문은 직접 고칠 수 있습니다. 새 설명 블록은 주로 `RichTextEditor`로 작성합니다. 드래그 핸들로 블록을 상하좌우에 놓거나 컨테이너 안에 넣고 핀으로 위치를 고정합니다. AI에게 순서 변경·그룹 이동·삭제를 요청하거나 여러 편집을 한 번에 적용할 수 있습니다. 실행 중에는 조작이 잠기고 작업 진행·미리보기·현재 탭의 취소를 확인할 수 있습니다.

블록은 출처와 기준일 요약을 유지하며 편집·공유·고정본에서 별도의 **데이터 근거** 펼침 영역을 표시하지 않습니다. 조회 조건과 시각 등 원래의 메타데이터는 저장과 발행에 유지합니다.

**RC-COPY-001**. **캔버스 작업 → 전체 OpenUI Lang 복사**는 선택한 블록 수에 관계없이 현재 작업본의 전체 프로그램을 복사합니다. 이전 형식의 블록별 프로그램은 `materializeCanvas`가 합친 문서를 사용합니다. 실행용 그리드, 대화 이력, 별도로 저장된 상태와 조회 결과는 추가하지 않습니다. 빈 캔버스에서는 복사가 비활성화됩니다. 복사 성공 시 알림을 표시하고, 클립보드 접근이 실패하면 읽기 전용 창에서 전체 코드를 선택해 줍니다.

### 그래프, 조사 스킬과 데이터

**RC-GRAPH-001 / 002.** `3-langgraph-fast/src/graph/agents/research_canvas_agent/`의 `workflow.py`가 턴 준비와 기준 리비전을 확인합니다. 스킬 메타데이터를 준비한 후 `prepare_research → model ↔ tools → finalize_research → commit_turn`을 거칩니다. `nodes/`는 준비·실행·편집·커밋, `tools/research/`는 조회·결정적 계산, `tools/editing/`는 편집 입력, `prompts/`는 조사 지침을 맡습니다. 작업본 없는 직접 호출은 패치와 결과를 반환합니다. 이동·삭제·특정 위치 추가는 저장된 작업본에서 실행합니다. Studio는 `pnpm -C 3-langgraph-fast dev:langgraph`를 사용하고 `research_canvas_agent`를 선택합니다. 기존 `desk_agent` 및 과거 인터럽트 요청 이름은 호환합니다.

**RC-SKILL-001 / RC-PROMPT-001.** 입력창에서 `/` 또는 **스킬**을 눌러 최대 3개를 해당 요청에 적용합니다. 예를 들어 분기 재무와 근거 브리핑을 함께 선택할 수 있습니다. 서버의 `3-langgraph-fast/src/domains/research_canvas/skills/*/SKILL.md`가 원본이며 `GET /research-canvas/data/skills`가 목록을 제공합니다. 질문의 원문과 `skillIds`는 별도로 전달합니다. 명시 선택과 요청에 맞는 자동 선택을 ID로 중복 제거해 적용합니다. 조사 지침은 `prompts/research.md`, 파일명 순으로 붙는 `defaults/*.md`, 계획 단계의 `planning.md`·`profiles/*.md`, 필요한 경우 찾는 `catalog/<주제>/*.md`에 둡니다. 모델은 `canvas_prompt_catalog`의 `list`로 규칙 제목을 찾은 뒤 해당 문서만 `read`하는 방식으로 지침을 단계적으로 불러옵니다. 조회는 턴당 최대 6회이며 목록 20개, 본문 4,000자, 파일 64 KiB 한도입니다. 새 규칙이나 스킬을 배포하면 FastAPI를 재시작합니다. 시작 질문을 추가할 때는 `1-fe-host/src/_pages/research-canvas/model/starter-groups.ts`와 실모델 평가 문항의 사용자 입력을 함께 갱신합니다.

| 조사 요청 | 실제 자료와 계산 기준 |
| --- | --- |
| 시세와 기술지표 | 동일한 Yahoo 완료 봉을 가격·RSI·거래량에서 공유합니다. 약 3개월은 63일봉, 빈도를 별도로 말하지 않은 1년은 52주봉을 사용합니다. 공통 기간은 연결된 조회만 바꿉니다. 이전 기간 비교는 종목·빈도·통화·수정 방식이 같은 두 연속 구간에서 종가 등락률과 평균 거래량을 구합니다. |
| SEC 결산과 TTM PER | 원문의 회계기간과 단위, 연결 범위 및 단독 분기 여부를 확인합니다. 분기 순이익·희석 EPS는 SEC Company Facts와 제출 이력을 대조합니다. 연말 단독 분기가 비면 해당 8-K 수치의 3개월 기간을 확인합니다. TTM PER은 최근 완료 비수정 종가와 그날까지 공시된 연속 4분기의 희석 EPS를 사용합니다. 최신 10-K 사업 설명과 실제 8-K 변경을 함께 읽을 수 있습니다. |
| 기업 간 공시 근거 | 확인한 CIK·접수번호를 `list_sec_filings`, `get_sec_filing_content`, `graph_search_evidence_sec`, `graph_query_xbrl_facts_sec`에 전달합니다. 익명 거래 상대나 공통 위험은 원문 범위 그대로 설명합니다. 저장 데이터가 필요한 경우 `collect_missing_sec_filings`로 해당 기업에 한해 수집하고 같은 조건을 다시 조회합니다. 기본 최근 365일, 기간을 지정한 경우 최대 최근 730일에서 범위를 정하며 한 턴에 최대 두 회사, 각 40초까지 기다립니다. |
| 거시·원자재·포지션 | FRED의 관측 빈도·단위를 확인합니다. 카탈로그에 없는 계열은 공식 시계열 페이지에서 ID와 메타데이터를 확인할 수 있습니다. 월별 비교는 완료된 공통 관측월을 같은 집계·변환으로 다시 계산합니다. 연준 순유동성 기여는 WALCL−TGA−ON RRP의 부호를 보존합니다. WTI 현물은 EIA 일별 값, 금·은·구리는 COMEX 연속 선물의 완료 비수정 종가를 사용합니다. CFTC 포지션은 보고 기준과 계약 단위를 표시합니다. |
| 사례와 실습 | 시작 예제 5개는 가상 데이터와 실제 조회 패널을 구분합니다. 글로벌 유동성, 거래량 가중 지지·저항, 금속 CFTC, 석유 산업, Tiger Cub·Fundsmith, OECD 경기, 코스피 연간 낙폭을 주제별로 연습할 수 있습니다. 예를 들어 연간 장중 낙폭은 먼저 기록된 고가와 이후 거래일 저가로 계산하며 같은 날 고·저는 제외합니다. |

**RC-DERIVED-001 · 파생 시계열과 버핏지수**. 공용 `analyze_derived_series`가 완료된 공통 기간을 정렬하고 단위를 환산한 뒤 비율·스프레드 및 Z-score를 계산합니다. 일반 미국 버핏지수는 Fed Z.1 공개 거래 기업 주식가치(`BOGZ1LM883164115Q`)와 명목 GDP를 사용하며, Z-score 기본값은 최근 25년 전체 표본의 모집단 표준편차입니다. 이동 창과 추세 제거 방식은 실제 계산에 사용한 표준편차를 표시합니다. Valley AI 정의에 필요한 Wilshire 구성종목 시가총액 합계는 현재 연결돼 있지 않습니다. 이 정의를 지정한 요청과 이를 잇는 차트 요청에서는 대체 데이터를 자동으로 사용하지 않습니다. 요청한 Yahoo 가격지수 프록시는 포인트 기반 단위로 표시합니다. Z-score 차트는 검증된 `zScore` 필드와 σ 기준선을 사용합니다. 공식 FRED 조회는 서버의 `FRED_API_KEY`를 사용하며, 키가 없으면 공개 FRED 데이터 페이지를 조회합니다. 공식 API에서 Z.1 공개 거래 기업 주식가치와 GDP를 실조회해 100개 분기 파생 결과를 확인했으며, Bruno 4건이 통과했습니다.

**RC-EVIDENCE-002 · 실측 자료와 복구**. 새 작업본의 기준금리·글로벌 유동성·13주 순유동성·미국 물가·원가 전가 요청은 검증된 조회와 화면 생성을 함께 실행합니다. 미국 금리는 FRED DFEDTARL·DFEDTARU·DFF의 일별 차트와 표를 만들고 같은 관측일의 목표 하한·상한을 대조합니다. FEDFUNDS는 월평균입니다. 중앙은행 자산은 독립 통화 축을 사용합니다. 13주 변화에는 시작점 포함 14개 주별 수준이 필요합니다. 물가 지수는 같은 달의 전년동월비와 직전 달 대비 비연율 전월비를 구분합니다. 원가 비교는 완료된 공통 월과 누락 계열을 표시합니다. 일반 조사 중 확보한 근거가 있으면 마지막 모델 호출 또는 종료 18초 전부터 합성을 우선합니다. 편집 시도와 필수 공시 재조회가 없는 경우 시간 초과 시 확인한 부분 결과를 보존합니다.

**RC-SEC-002**. 분기 매출은 SEC Company Facts와 제출 이력의 접수번호·공시일·회계기간을 대조하고 수정공시를 반영합니다. 단독 Q4가 없으면 동일 개념·단위·회계연도의 연간 매출에서 첫 9개월을 차감해 양쪽 출처를 표시합니다. EPS는 차감하지 않고 독립 분기의 8-K Exhibit 99.1을 확인합니다. 로컬 FastAPI는 환경에 SEC_USER_AGENT가 없을 때 자체 .env의 해당 설정을 읽습니다. 어휘 파일럿 색인이 없으면 제한을 설명하며 전력·냉각, HBM·반도체 장비는 최근 365일 EDGAR 검색과 검증된 원문 발췌를 제공합니다. 언급만으로 직접 거래를 확정하지 않습니다.

일반 조사 한도는 90초, 조회 16회, 편집 시도 3회, 일반 모델 호출 12회입니다. 작업본에 연결된 포괄적 공시 조사는 150초를 사용합니다. 규칙 탐색은 호출과 관련 모델 단계를 각각 최대 6회로 따로 집계합니다. **RC-TOOL-SEARCH-001.** 일반 OAuth `gpt-6.1-terra`의 Responses 조사에서는 허용된 전문 조회·계산 도구를 검색해 필요할 때 불러옵니다. 편집·할 일·누락 공시 수집 및 필수 재조회는 즉시 사용할 수 있습니다. 공급자가 검색을 명시적으로 거절하면 남은 모델 호출 예산 안에서 허용 도구를 직접 제공합니다. 비교 실행은 `RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH=0`을 사용합니다. 기존 실모델 3문항 비교에서 로컬 도구 호출 수는 두 방식 모두 0·1·3회였습니다.

SEC 어휘 그래프의 선택적 파일럿은 `SEC_LEXICAL_PILOT_GENERATION`과 `SEC_LEXICAL_PILOT_MODE`를 설정합니다. A는 키워드와 벡터 순위를 결합하고 B는 최대 두 홉의 공시 개체 연결을 더하며 C는 원문에 연결된 구조화 근거를 추가합니다. 세대의 준비 상태에 따라 예제를 표시합니다. 각 방식의 검색과 최종 답변을 따로 평가합니다. 기존 30문항의 캔버스 비교에서 세 방식의 엄격한 답변 통과는 각각 1건이었습니다.

### 공통 모델과 개인용 외부 실행기 · CHAT-LLM-001 / RC-RUNTIME-001

`3-langgraph-fast/.env`에서 설정한 뒤 FastAPI와 LangGraph dev 및 관련 워커를 재시작합니다. Host의 `FASTAPI_RUNTIME_API_URL`은 사용할 FastAPI를 가리키고, Python의 `SEC_CHAT_UI_VALIDATOR_URL`에는 실제 Host의 `/api/sec-ui/validate`를 지정합니다. 기본 로컬 예시는 2981과 2983입니다.

```dotenv
CHAT_LLM_PROVIDER=oauth-proxy
CHAT_LLM_OAUTH_BASE_URL=http://127.0.0.1:2890/v1
CHAT_LLM_OAUTH_MODEL=gpt-6.1-terra
SEC_CHAT_UI_VALIDATOR_URL=http://127.0.0.1:2983/api/sec-ui/validate
```

- 프록시 키 변수는 `3-langgraph-fast/.env`의 `CHAT_LLM_OAUTH_API_KEY`입니다. OAuth 모드는 프록시에 로그인한 뒤 `gpt-6.1-terra`, `gpt-6.2-sol`, `gpt-6-luna`를 선택할 수 있습니다. 전용 환경 설정이 비어 있으면 이전 `OPENAI_*` 값을 확인합니다. 직접 OpenAI를 사용하려면 `CHAT_LLM_PROVIDER=openai`와 유효한 `CHAT_LLM_OPENAI_API_KEY`를 사용합니다. 기본 직접 주소·모델은 `https://api.openai.com/v1`, `gpt-4.1-mini`입니다. `OPENAI_API_KEY`도 실제 키라면 대체값이 되며 placeholder는 거부됩니다. SEC 추출·Ollama 임베딩은 각 기능 설정을 따릅니다.
- `RESEARCH_CANVAS_AGENT_RUNTIME`이 비어 있으면 LangGraph 조사 루프를 사용합니다. 서버 실행 계정에서 `codex login status`를 확인하고 `codex-cli`를 설정하면 공식 `codex exec`가 그 턴을 실행합니다. 같은 계정에서 AGY-AUTH-001에 따라 로그인하고 `agy models`를 확인한 뒤 `agy-acp`를 설정하면 공식 `agy acp`가 Gemini 4 Hydrogen의 medium으로 실행합니다. ACP는 질문 전 세션의 두 설정값을 대조합니다. CLI 경로·인증 오류는 해당 턴 오류로 표시합니다.
- 두 CLI는 한 턴에만 열리는 로컬 MCP의 같은 허용 도구와 관측값을 사용합니다. 질문과 실행 활동에서 경로를 확인하고 결과는 기존 작업본 검증과 저장을 거칩니다. 같은 가격·거래량 검증 문항에서 두 모드가 63일봉의 수정 종가와 RSI를 동일하게 표시·저장했으며, 전체 시작 질문과 편집 유형의 동등성은 별도 검증 범위입니다. 독립적인 AGY 작업 위임은 인프라의 `AGENT_TASK_PROVIDER` 설정을 따릅니다.
- **AGY-AUTH-001** · 서버 실행 계정에서 `pnpm -C 3-langgraph-fast auth:agy:status`로 로그인 상태만 확인하고 `pnpm -C 3-langgraph-fast auth:agy`로 필요할 때 로그인 후 재확인합니다. `infra/4-agy-oauth-proxy`의 `oauth:status`와 `oauth`도 [같은 검사](../../3-langgraph-fast/src/infrastructure/llm/agy_auth.py)를 사용합니다. 각 AGY ACP 실행 직전에 동일한 환경에서 `agy login --status`를 실행하고 턴 잔여 시간과 10초 중 짧은 제한을 적용합니다. 종료 코드 1이면 재로그인을 안내하고, CLI 누락·시간 초과·기타 오류도 ACP 실행을 중단합니다. 서버는 로그인 절차를 시작하지 않습니다. 자격 증명 관리는 공식 CLI에 맡깁니다.
- **MCP-DEBUG-001** · `pnpm -C 3-langgraph-fast dev:mcp`로 독립 조사 턴을 열고 터미널의 전체 URL을 Streamable HTTP 클라이언트에 입력합니다. 임의 포트와 경로는 로컬 전용이며 외부에 공유하지 않습니다. `--question`으로 도구 구성을 선택합니다. 연결한 클라이언트가 관측값과 호출 한도를 공유하며 Ctrl+C로 종료 후 재시작하면 초기화됩니다. 모델·CLI 없이 기존 도구를 실행하며 실제 데이터 제공자에 요청할 수 있습니다. 편집·템플릿 추가·누락 공시 수집은 제외합니다. 운영 턴의 MCP 연결은 그대로 유지합니다. [실행 예시](../../3-langgraph-fast/README.md#debug-the-canvas-mcp-server)

<a id="rc-auth-001"></a>

### RC-AUTH-001 · 게스트 세션과 작업 소유권

- `/research-canvas`의 **게스트로 시작**은 `POST /api/auth/guest`에서 Supabase 익명 계정을 만들고 기존 가입 트리거가 같은 UUID의 프로필을 생성합니다. 브라우저를 다시 열면 HttpOnly 세션 쿠키를 사용합니다. `POST /api/auth/logout` 또는 쿠키 삭제 후에는 게스트 작업과 발행 관리 권한을 복구할 수 없습니다. 공개 링크는 남으므로 필요하면 먼저 공유를 중지합니다. Google 연결은 제공하지 않습니다.
- Host는 [환경 예시](../../1-fe-host/.env.example)의 `NEXT_PUBLIC_SUPABASE_URL`과 `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`를 `1-fe-host/.env.local`에 준비하고 빌드 시에도 같은 프로젝트를 지정합니다. 익명 로그인을 켜고 새 프로젝트라면 `public.profiles`와 가입 트리거를 먼저 준비한 뒤 아래 SQL의 적용 여부를 확인합니다. 이미 적용된 SQL을 재실행하지 마세요. 관리용 DB 암호는 로컬에만 보관하고 앱 쿼리에 사용하지 않습니다. 미들웨어는 세션 갱신과 변경 요청 출처 검사를, Next.js 서버는 검증된 claims의 sub와 스레드 소유권 검사를 담당합니다. 인증 없는 개인 API 요청은 401, 소유권 없는 요청은 404입니다. 운영에서 BFF·그래프 포트는 반드시 외부 접근을 차단하고 Host만 공개합니다. 프록시는 세션 쿠키를 전달하지 않습니다.
- [소유권 SQL](../../supabase/migrations/20261212141045_canvas_ownership.sql)은 profiles 조회를 본인으로 제한합니다. allocate_canvas_thread()가 로그인 사용자와 새 UUID를 연결합니다. public.research_canvas_threads는 본인 행에만 접근할 수 있고 클라이언트는 ID를 직접 등록·변경할 수 없습니다. Host가 이 UUID로 FastAPI에 스레드를 생성합니다. 작업본 GET/PATCH의 최신 리비전에서 목록 정보를 갱신합니다. GET /api/research-canvas/threads는 저장된 본인 문서 요약을 반환합니다. 대화와 문서는 LangGraph에 두므로 재시작 후 보존하려면 영속 체크포인트가 필요합니다.
- 기존 브라우저 사본과 소유자 없는 스레드는 삭제하거나 자동 연결하지 않습니다. 새 문서와 관리 토큰은 localStorage에 쓰지 않습니다. 스레드 실행·스트리밍·취소·삭제·공유 설정에 같은 소유권을 요구합니다. 범용 그래프 프록시의 일괄 조작·전역 실행은 차단하며 개발용 채팅은 host-chat 메타데이터로 구분합니다.

### 작업본의 편집, 저장, 복구 · RC-DRAFT-001 / RC-CONVERSATION-001 / RC-TICKER-001

카드 편집 인덱스는 OpenUI 주석 다음의 첫 선언도 포함합니다. 주석과 문자열 안의 선언처럼 보이는 텍스트를 카드로 취급하지 않습니다.

- **대화 기록 · RC-HISTORY-001.** 리서치 캔버스 사이드바에서 개발 도구 아래에 내 작업본 제목을 표시합니다. 개발 도구의 표시 여부나 펼침 상태와 무관합니다. 제목을 선택하면 작업본과 대화가 함께 열리고 모바일 메뉴는 닫힙니다. 홈과 폴더 메뉴도 같은 목록을 사용합니다. 대화 선택과 직접 링크 진입 시 작업본을 받기 전까지 시작 화면 대신 ‘대화를 불러오는 중…’을 표시합니다. 열람이나 제목·블록 편집은 순서를 유지합니다. 새 작업본을 만들거나 같은 대화에 새 턴이 저장되면 해당 항목을 맨 앞으로 옮깁니다. 목록 끝에 가까워지거나 더 보기를 누르면 이전 기록을 추가하며 실패 시 기존 항목을 유지하고 재시도를 제공합니다.
- `GET /api/research-canvas/threads`는 로그인 사용자의 저장본을 갱신 시각과 스레드 ID 내림차순으로 20개씩 반환합니다. 수동 저장(PATCH)은 제목과 리비전만 동기화하며, 조회(GET)에서 인덱스보다 높은 리비전을 확인할 때만 정렬 시각 `updated_at`을 갱신합니다. 다음 요청에 `nextCursor`를 `cursor`로 전달하며 마지막 페이지는 null입니다. 문서 ID만 있는 기존 링크는 첫 페이지 밖의 작업본도 `?id=`로 조회합니다.
- **편집 화면 상단.** 화면에서 작업 패널과 제목 행은 고정하고 스크롤바가 보이지 않는 본문에서만 긴 문서를 스크롤합니다. 인쇄 시에는 본문 전체를 펼칩니다. 별도 브랜드 바 없이 문서 제목, 종목, 공유와 고정본 발행을 한 줄에 배치합니다. 왼쪽 폴더 메뉴에서 새 캔버스, 라이브러리, 홈과 저장본을 열고 오른쪽 더보기 메뉴에서 되돌리기, 다시 실행, 인쇄와 로그아웃을 선택합니다. 캔버스 폭이 좁으면 공유와 발행은 아이콘으로 표시하고 저장 오류와 재시도는 계속 노출합니다.
- **편집 경계.** 작업본은 하나의 `root`와 Renderer를 쓰고 최대 100개 편집 블록 및 256,000 UTF-16 코드 단위를 허용합니다. `CanvasGrid`는 Host가 한 열에 콘텐츠 높이로 배치하는 내부 어댑터입니다. 중첩된 표·차트에도 안정적인 ID와 부모를 부여하므로 개별 또는 부모 단위로 이동할 수 있습니다. 예전 열 설정은 1열로 표시합니다. 명시적으로 연 예전 작업본은 필요할 때만 ID·부모·프로그램을 함께 정규화합니다.
- **방향 드롭 · RC-DROP-001.** 블록 위·아래는 세로 배치, 왼쪽·오른쪽은 가로 배치입니다. 모서리에서는 위·아래를 우선합니다. Col·Row·Grid 중앙은 내부 삽입입니다. 가로로 놓으면 기존 Row를 사용하거나 두 블록을 Row로 묶습니다. Row 자식의 위·아래에 놓으면 두 블록을 Col로 묶습니다. Row는 편집 가능한 자식마다 별도 CanvasGrid를 렌더링하고 자동 생성한 Row는 폭이 좁아지면 줄을 바꿉니다. 고정된 대상을 새 그룹으로 감싸거나 부모를 자기 자손으로 옮길 수 없습니다.
- **자동 정리 · RC-DROP-001.** 이동·삭제한 자리부터 상위로 올라가며 자동 생성한 기본 그룹(`_canvas_auto_row_N`, `_canvas_auto_col_N`)만 정리합니다. 비었으면 제거하고 자식 하나가 남으면 자식 ID를 유지한 채 그룹 위치로 올립니다. 직접 작성한 그룹, 속성을 바꾼 그룹, 고정된 그룹이나 고정 자식이 남은 그룹은 보존합니다. 배치와 정리는 한 번의 편집으로 저장합니다.
- **블록 테두리.** 호버는 연한 파랑, 선택과 키보드 초점은 진한 파랑으로 기존 테두리 색만 바꿉니다. 컨테이너 안에 놓을 때는 미리보기 하나만 경계선을 그립니다. 캔버스의 패널·컨트롤·작은 요소·알약 모양은 `--canvas-radius-*` 토큰을 공유합니다. 블록 안쪽 표면은 바깥 반경에서 테두리 두께를 빼고 중첩 도구와 툴팁은 잘리지 않게 합니다.
- **블록 도구.** 마우스를 올린 가장 안쪽 블록에 이동·고정·삭제 도구가 겹쳐 나타납니다. 드롭 컨테이너와 일반 블록 모두 도구를 왼쪽 위에 표시합니다. 도구가 본문이나 제목의 공간을 차지하지 않으며 선택만으로는 계속 표시되지 않습니다. 키보드로 도구에 초점을 옮겨도 표시됩니다. 호버를 지원하지 않는 화면은 본문 위 별도 줄의 왼쪽에 표시하고 읽기 전용 화면에서는 숨깁니다.
- **편집 원자성.** `edit_canvas`의 `create`·`update`·`move`·`delete`는 순서 있는 작업 목록입니다. 임시 미리보기를 보내더라도 전체 목록과 합성 프로그램을 검사한 뒤 저장합니다. 복합 편집에서 뒤 작업이 실패하면 앞 작업도 적용하지 않습니다. 파서 오류는 신규 표시 선언만 한 번 수정하고 같은 전체 작업본을 다시 검증합니다. 용량·실행 예산 초과는 기존 작업본을 보존한 채 종료합니다. 한 턴의 성공한 작업은 한 번에 되돌릴 수 있습니다.
- **리비전.** `GET /research-canvas/drafts/{thread_id}`로 `{document, revision}`을 읽고, `PATCH`에는 `{expectedRevision: 7, changes: {title: "분기 실적 비교"}}`처럼 변경할 최상위 필드만 전달합니다. 최초 저장은 0에서 시작합니다. 오래된 버전과 AI 실행 중의 변경은 409입니다. 최신 상태를 읽고 내용을 비교한 뒤 다시 적용합니다. PostgreSQL 체크포인터는 재시작 후 복원하고 메모리 모드는 프로세스 종료까지 유지합니다. 브라우저에서 서버 작업본으로 접근할 때 `/api/fastapi-langgraph`를 거칩니다.
- **대화.** 질문·답변은 `MessagesState.messages`의 안정된 턴 ID, 선택한 블록·인라인 DSL과 입력·활동은 `turnMetadata`로 기록합니다. 검증된 편집과 대화는 같은 리비전에 저장합니다. `conversation[]`을 읽을 때 기존 필드도 해석하며 중복 턴은 한 번만 표시합니다. 저장형 `wait`·`values`는 API 응답에서 호환 결과를 구성하며, 작업본 없는 직접 실행은 기존 `result` 형식을 사용합니다. 커밋 전 취소나 실패 시 마지막 저장본으로 복구합니다.
- **RC-STREAM-001 · 실행 이어보기.** 탭을 닫거나 다른 캔버스로 이동해도 서버 실행은 계속되며, 취소 버튼으로만 중단을 요청합니다. 같은 세션에서 작업본을 다시 열면 Host가 소유권을 확인합니다. 실행 중이면 최근 실행 목록에서 진행 중인 실행을 우선 선택하고 입력 리비전과 턴을 확인한 뒤 `joinStream`으로 보관된 활동과 미리보기를 재생하고 새 이벤트를 받습니다. 실행 정보를 얻지 못하면 화면이 보이는 동안 2초 간격으로 상태를 확인하고 종료 후 작업본을 읽습니다.
- **연결 복구.** 질문은 한 번만 전송합니다. 같은 화면에서 스트림이 끊기면 마지막 이벤트 번호를 `Last-Event-ID`로 보내 최대 3회 재연결하며 중복 번호를 건너뜁니다. 기록이 누락되거나 재연결에 실패하면 최대 120초 동안 서버에서 같은 턴의 저장 결과를 확인합니다. 완료 후에는 서버 작업본을 표시합니다. 메모리 모드에서 서버 프로세스를 재시작하면 진행 중인 실행은 이어지지 않습니다.
- **공통 종목.** `canvasDocument.state["$ticker"]`가 헤더·같은 바인딩의 Query·AI 입력에 전달됩니다. 고정 `ticker: "AAPL"`이나 독립 `$peer`를 쓰는 블록은 각자의 값을 사용합니다. 예전 작업본은 유효한 최상위 종목 → 상태 바인딩 → DSL 기본값으로 읽고 다음 쓰기부터 상태만 저장합니다. 기존 발행본은 저장 바인딩 → DSL 기본값 → 최상위 값 순으로 읽으며 과거 블록별 조회값도 보존합니다. 공통 기간과 비교 상태도 바인딩으로 저장합니다.

### 대시보드 공유와 고정본 발행

**RC-LIVE-SHARE-001 · 공유**. 저장된 캔버스에서 공개될 제목을 먼저 확인합니다. 첫 질문이 제목으로 쓰일 수 있으므로 민감한 내용이 있으면 제목을 수정하세요. **공유 → 공유 링크 만들기 → 링크 복사**를 선택하면 같은 스레드에서 저장한 후속 변경도 공개됩니다. 기본은 링크 전용입니다. **라이브러리에 표시**를 켜면 다른 사람이 목록에서 찾을 수 있습니다. 표시를 꺼도 링크는 유지되고, **공유 중지** 후 다시 만들면 주소가 바뀝니다.

방문자가 `/research-canvas/share/{shareId}`를 열거나 새로고침하면 최신 저장 버전을 읽습니다. 이미 열린 화면은 자동으로 전환되지 않습니다. 고정 문구는 작성 시점의 내용이고 OpenUI Query는 저장된 조건으로 데이터를 다시 조회합니다. 차트 탐색, 조회 재시도와 인쇄가 가능하며 대화, 편집 도구, 앱 메뉴와 가져오기는 표시하지 않습니다.

Host는 `/api/research-canvas/dashboards/{threadId}/share`에서 GET으로 설정을 읽고 PUT으로 주제와 목록 표시 여부를 저장하며 DELETE로 중지합니다. SQLite에 스레드별 공개 UUID 하나를 연결합니다. 원본 스레드 소유자만 공유 설정을 읽거나 변경·중지할 수 있습니다. 기존 공유 테이블에서 누락된 제목·종류·리비전 열은 시작 시 보완합니다. 링크 전용 설정은 목록 노출만 제어합니다.

`GET /api/research-canvas/shared/{shareId}`는 FastAPI 작업본을 매번 읽고 표시할 프로그램과 상태만 추립니다. 대화, 원본 ID, 저장된 조회 결과는 제외합니다. 공개된 목록의 제목과 종류는 공유 설정 저장 또는 링크 조회 때 갱신합니다. 배포에서는 작업본 체크포인트와 Host 공유 DB가 모두 유지되어야 합니다.

**고정본 발행**. AI 실행 중에는 발행·PDF 잠금을 유지하고 별도의 발행·PDF 대기 문구를 숨깁니다. 캔버스 실행 안내는 1024px 이상에서 본문 공간을 차지하며 상단에 붙고, 1023px 이하에서는 화면 위에 고정됩니다. 준비된 패널의 프로그램·배치·조회 결과를 복사해 공개 링크를 발급합니다. 대기하거나 실패한 패널이 있으면 고정본 발행·PDF 화면에서 항목과 재조회 위치를 확인합니다. 고정본은 원본 스레드에 접근하지 않고 발행 시점의 값을 표시합니다. 루트에서 참조하는 선언·상태·조회만 스냅샷에 남깁니다. 라이브러리에서 검색·필터로 찾고 **가져오기**로 독립 사본을 만들 수 있습니다. 목록 공개를 끄면 기존 링크는 유지되고 발행을 삭제하면 해당 링크가 닫힙니다. 앞서 가져간 사본은 각 사용자의 작업본으로 남습니다.

고정본은 `/research-canvas?share=…`로 로그인 없이 열람합니다. `/api/research-canvas/shares`의 GET은 공개 목록·상세를 제공합니다. POST 발행과 가져오기는 로그인 후 가능하며 가져오면 새 스레드를 만듭니다. `GET /api/research-canvas/owners`와 PATCH/DELETE는 SQLite에 등록한 발행자의 사용자 ID로 제한합니다. 기존 토큰으로 발행된 자료는 계속 열람할 수 있지만 게스트에게 관리 권한을 이전하지 않습니다. Host SQLite 파일 기본은 `.data/research-canvas-shares.sqlite`이고 배포에서는 `RESEARCH_CANVAS_SHARES_DB`를 영구 쓰기 볼륨으로 지정합니다. SQLite 발행본은 그래프 체크포인트와 별도 저장소입니다.

```sh
(cd 3-langgraph-fast && pnpm test -q tests/test_research_canvas*.py tests/server/test_research_canvas*.py)
pnpm -C 1-fe-host test:e2e --project=chromium research-canvas
LLM_E2E_BASE_URL=http://127.0.0.1:32996 LLM_E2E_RUN_ID=canvas-live \
  pnpm -C 1-fe-host test:e2e --project=llm-e2e --workers=1
```

공유 회귀 검증은 Bruno 35건, Chromium 17건, Storybook 9건을 통과했습니다. 격리 Host와 FastAPI에서 `SEC_LIVE_BASE_URL=http://127.0.0.1:33160 pnpm -C 1-fe-host test:e2e --project=chromium research-canvas-live-share.spec.ts`로 별도 브라우저의 변경 반영과 중지를 확인했습니다. 실제 OAuth 모델 gpt-6.1-terra의 NVDA 일봉 63개와 후속 분석 메모가 같은 링크의 저장 버전 2와 4에 표시됐습니다. Playwright MCP에서 가격 재조회, 390px 화면, 인쇄 레이아웃과 대화 제외를 확인했습니다.

이전 작업본 API 검증에서는 리비전 충돌·예전 대화·공통 종목과 공유를 격리 FastAPI/Host의 Bruno와 Chromium·Playwright MCP로 확인했습니다. 실제 모델 검증은 `1-fe-host/llm-e2e/README.md`에 따라 먼저 문항별 기준을 동결하고 캔버스 캡처·대화·저장 DSL·원문 관측을 같은 실행에서 수집합니다. 차트 값·기간·단위와 실제 조작까지 대조해 판정하고 실행 성공과 데이터·답변 품질을 따로 기록합니다. 증분 편집 여섯 사례에서 실제 자료·모델로 편집과 안전한 거절을 확인했으며 마지막 수정 이후 33문항 전체 재실행은 별도 범위입니다. 검증을 마치면 작업이 연 브라우저·서버·스레드를 정리하고 포트 해제를 확인합니다. 이전 실행 기록은 `docs/assets/research-canvas/deep-agent-validation/runs.json`에 있습니다.

<a id="openui"></a>

## 5. OpenUI와 차트

### 화면 프로그램과 렌더링 · OPENUI-MIG-001 / OPENUI-CATALOG-SYNC-001

**OPENUI-DOM-001**. `defineComponent`로 등록한 컴포넌트는 자신이 렌더링하는 최상위 HTML·SVG 요소에 등록 이름을 표시합니다. 예를 들어 `[data-openui-component="Chart"]`로 차트를 찾습니다. 같은 뷰를 여러 이름으로 등록하면 호출한 이름을 사용합니다. 지도 핀과 팝오버의 포털도 실제 요소에 표시합니다. DOM을 만들지 않는 상태나 Fragment에는 식별용 래퍼를 추가하지 않습니다.

OpenUI Lang은 모델이나 서버가 작성한 선언을 Host의 등록 컴포넌트로 렌더링합니다. LangGraph는 업무 도구와 근거를 확보하고 `3-langgraph-fast/src/graph/subgraphs/openui_output/`의 공통 composer가 답변·근거·표시 조건을 `program`으로 만듭니다. 모델 응답은 `GeneratedUI`의 `program` 문자열이며 `root`를 첫 선언으로 둡니다. Host의 실제 카탈로그 파서가 구조·참조·인자를 검사합니다. 구조화 응답이나 DSL 오류는 전체 두 번의 호출 내에서 한 번 수정하고, 통신·취소 오류는 별도로 처리합니다. 차트 필드는 원본 행의 키에 맞추고 한글·공백이 있는 객체 키는 큰따옴표로 표현합니다. 숫자와 맥락의 일치는 실제 근거와 대조해 확인합니다. TA와 TA-Lib의 UI가 실패하면 기존 계산 상태와 설명을 보존합니다.

`1-fe-host/src/shared/ui/intelligent-ui/library.ts`가 생성·표시 카탈로그의 원본입니다. `OutputView.tsx`는 Renderer와 허용되는 Query, `ToAssistant`, `OpenURL` 등 액션을 연결합니다. 단순 UI 조작과 반응형 상태는 Host에서 처리하고, 업무 액션은 서버가 현재 revision과 허용 인자를 검증합니다. `/api/generative-ui/{dynamic|fixed}`는 개발 예제의 세션에서 `RUN_STARTED → ui.output → RUN_FINISHED` 또는 `RUN_ERROR`를 전송합니다. 공통 채팅의 인라인 결과와 캔버스의 저장·발행은 각 화면의 실행 경계를 사용합니다.

- `/open-ui`는 별도 홈 없이 `/open-ui/catalog`로 연결됩니다. 카탈로그는 Host 공통 테마 버튼을 사용하며 갤러리의 OpenUI 링크도 카탈로그로 연결됩니다. **Library Explorer**에서 컴포넌트·함수·액션을 검색하고 OpenUI 코드를 수정·실행합니다. 모든 예제는 OpenUI 실행 결과를 먼저 보여 줍니다. 예제 제목과 결과 라벨은 접근성 이름으로만 유지합니다. 항목명 아래에 설명·시그니처·참고 사항을 항상 표시합니다. 예제별 OpenUI Lang 코드를 펼쳐 편집·적용·초기화할 수 있습니다. 레이아웃에는 드롭 컨테이너인 Col, Row, Grid만 표시합니다. Box·Card는 박스·카드, Carousel·Popover는 캐러셀·팝오버, Divider·Spacer는 구분선·여백으로 분류합니다. 목록의 독립 드래그와 드롭 컨테이너 아이콘은 상세 배지와 같은 테마 색을 사용합니다. Canvas 탭에서 편집 경계와 드롭 대상, 금융 예제 및 예전 저장본 호환 항목을 확인합니다. `/open-ui/gallery`에서는 다섯 그룹 중 하나를 선택한 뒤 해당 그룹의 예제만 탐색합니다. 그룹을 전환하면 첫 예제가 열리고, URL 해시가 있으면 해당 예제와 그룹을 복원합니다. 긴 목록은 내부에서 스크롤합니다. 시각화와 쇼케이스는 예제 데이터를 사용합니다. **OPENUI-GALLERY-001** 새 컴포넌트에는 Library Explorer 예제를 추가하고 Storybook에서 조작·테마·접근성을 확인합니다.
- Button, Input, Select, ToggleGroup, Table, Popover 등은 Host의 Base UI shadcn 프리미티브에 연결합니다. 공개 DSL의 이름·위치 인자·반응형 바인딩과 Form 계약을 유지합니다. `RichTextEditor($body, "분석 메모")`는 Tiptap JSON을 상태에 저장하고 이전 Markdown 제목·표를 변환합니다. 이전 프로그램의 `CanvasItem`, `FinancialChart`, `FinancialChartSummary`, `DeskData`는 호환 경로로 읽습니다. `CanvasGrid`는 앱 내부에 두며 `Disclosure`·`QueryPanel`은 공개 및 저장 스키마에서 제거했습니다.
- `pnpm -C 1-fe-host sec-ui:generate`가 FE 프롬프트·명세와 Python `openui_output/generated/system-prompt.txt`를 생성합니다. Python은 생성 호출마다 현재 아티팩트를 읽습니다. `pnpm -C 1-fe-host openui:check`는 소스 파일을 수정하지 않고 임시 생성 결과를 비교하며 Host 빌드에서도 실행됩니다. `pnpm -C 1-fe-host test`, `pnpm -C 1-fe-host exec vitest run --project generative-ui`, `pnpm -C 1-fe-host storybook`으로 생성물과 컴포넌트 동작을 검사합니다. Query의 실행 핸들러는 별도 등록이 필요합니다.

### 차트와 데이터 조회 · OPENUI-CHART-001 / OPENUI-FIN-SERIES-001

짧은 OHLC 시계열을 선으로 표시할 때도 명시된 결측일은 시간축에 남기고 선을 끊습니다. 기준선은 제목이 같아도 각 가격과 레이블을 유지합니다.

| 화면 요구 | 컴포넌트 선택 |
| --- | --- |
| 단순 시계열, 짧은 비교, 이중 축 선·막대 | SVG `Chart`. 10개 미만의 실관측 날짜와 빈 구간을 있는 그대로 표현합니다. 단일 막대도 포인터·키보드 툴팁을 제공합니다. |
| 10개 이상 관측 날짜의 복합 시계열 | `FinancialSeriesChart`의 TradingView candle·line·area·baseline·histogram. 좌우 축·기준선·가격선·마커를 조합합니다. 날짜는 정렬된 고유 `YYYY-MM-DD`이며 값 없는 날짜는 차트 선택 개수에서 제외합니다. OHLC, 유한 수치, 마커의 날짜 참조를 검증합니다. |
| 서버가 계산한 기술적 분석 | `FinancialChartPlot`에 공유 bars와 지표 인스턴스가 있는 스냅샷을 전달합니다. 10개 미만 완료 봉은 SVG를 사용합니다. `IndicatorControls`는 같은 상태 변수와 `technical_analysis_catalog`의 지표 범위를 사용합니다. |
| 리서치 표와 특수 시각화 | `ResearchCanvasData`가 SEC·FRED Query의 관측값·출처를 표시합니다. 폭포 차트는 부호 있는 기여도를 누적하고, Sankey는 비순환 흐름을 배치하며 순환 입력은 표로 확인합니다. Heatmap은 공통 색 범위와 결측을, Treemap은 양수 값의 비율을 표시합니다. |

`Query`는 허용된 조회만 실행하고 원본 수치 배열을 생성 DSL에 복제할 필요가 없습니다. 예를 들어 `Button("데이터 새로고침", Action([@Run(priceQuery)]))`는 해당 선언을 다시 조회합니다. 조건 편집이나 재조회는 모델을 호출하지 않으며, 새 해석은 대화의 재분석으로 생성합니다. 작업본의 공통 Query를 여러 블록이 공유할 수 있습니다. 기술 분석 차트는 같은 출처의 HTTP API를 사용하고 요청 인자와 응답 스키마를 검사합니다. 고정본은 발행 당시 Query 결과를 표시하고 공유 대시보드는 Query를 다시 실행합니다.

SVG와 Lightweight Charts는 계열에 `chart1`~`chart8`을 쓰며 `openui-palette.ts`가 이를 `chart-1`~`chart-8`로 해석합니다. 상승·하락·보합에는 `chart-up`·`chart-down`·`chart-neutral`, 성공·경고·오류에는 상태 토큰을 사용합니다. OpenUI 기준색 5개와 테마별 계열·방향·상태색은 [palette.css](../../1-fe-host/src/shared/ui/intelligent-ui/components/palette.css)의 `--iui-*` 변수로 조정합니다. 리서치 캔버스와 Host의 배경·사이드바·버튼 및 공용 차트 색은 기존 `globals.css`를 유지합니다. 차트 바탕과 축은 Host 테마를 따릅니다. Storybook의 ChartPalette에서 계열·축·레이블과 배경의 대비를 4.5:1 이상으로 확인합니다.

`/open-ui/catalog#colors`의 **Colors** 탭에서 현재 테마의 기준색·차트·상태·텍스트·배경을 검색하고 이름 또는 HEX 값을 눌러 복사합니다. **Chart Color Palette** 한 섹션에서 차트 계열 8개, 상승·하락·보합 3개, 배경·텍스트·축·그리드·호버 5개를 함께 확인합니다. 왼쪽 목록은 검색에 일치하는 색상 수를 표시합니다. `--`로 시작하는 이름은 CSS 변수이며, 나머지는 OpenUI Lang의 색상 인자입니다. 투명도는 HEX 끝 두 자리로 표시합니다. 상태색은 **상태 배경** 한 그룹에 모아 배경에 적용되는 파스텔 색과 복사용 OpenUI 이름을 표시합니다. 같은 이름을 글자에 사용하면 테마에 맞는 전경색을 적용합니다.

**OPENUI-COLOR-002**. [Robinhood 종목 화면](https://robinhood.com/us/en/stocks/AAPL/)의 상승·하락색을 어두운 테마에서 그대로 사용하고 밝은 테마에서는 흰 배경 대비를 위해 진하게 조정합니다. 8개 계열은 블루와 라임을 기준으로 확장한 프로젝트 팔레트입니다. 기존 순서를 유지하며 계열과 방향색 모두 차트 바탕과 4.5:1 이상 대비되도록 합니다.

**OPENUI-COLOR-001**. `Box`·`Pressable`의 배경과 `Title`·`Text`·`Caption`·`Icon`의 전경에는 [Color 열거형](../../1-fe-host/src/shared/ui/intelligent-ui/components/style.ts)의 이름만 사용합니다. 중립색 7개(`ink`, `muted`, `faint`, `canvas`, `surface`, `surface-strong`, `border`), 상태·장식색 6개(`info`, `success`, `warning`, `danger`, `purple`, `pink`), 차트 계열 8개와 방향 3개입니다. 상태·장식색은 배경에서 연하게 표시합니다. 파서는 목록 밖의 리터럴을 오류로 기록하며 렌더러는 저장본이나 동적 식에서 들어온 미등록 색상을 적용하지 않습니다. SVG의 채우기와 선에는 기존처럼 안전한 CSS 색과 `@MixColor` 결과도 쓸 수 있습니다.

**OPENUI-SVG-001**. Library Explorer의 [도형](http://localhost:2983/open-ui/catalog#components-svg)은 SVG 10종을 보여 줍니다. `HtmlView`는 탐색 목록에서 제외하고 런타임과 갤러리에서는 유지합니다. SVG 예제는 범주에 `chart1`~`chart8`, 방향에 `chart-up`·`chart-down`·`chart-neutral`, 일반 글자에 `ink`를 우선합니다. [범례와 방향선 예제](../../1-fe-host/src/shared/ui/intelligent-ui/svg-examples.ts)는 생성 프롬프트와 갤러리의 Working tools에서 공유합니다.

### 통합 대화와 호환 경로 · UNIFIED-CHAT-001~003

`/deep-agent-chat`은 FastAPI의 `unified_chat_agent`에서 `prepare → analyze → present → finalize`로 실행합니다. 같은 턴에서 가격·TA20·TA-Lib·SEC 조사·모델링을 연결할 수 있습니다. 과거 기술적 분석·TA-Lib·SEC 채팅 URL은 통합 경로로 이동합니다. 이전 FastAPI 채팅 그래프의 `source=host-chat` 기록은 원래 ID로 복원합니다. 이전 SEC 브라우저 localStorage와 페이지 메모리 기록은 각자의 저장 범위에 있습니다. `/fastapi-chat`과 `/langgraph-dev-chat`은 각각의 런타임과 그래프를 탐색하고 JSON 실행도 확인하는 개발 도구입니다. 작업본의 편집·저장·발행은 리서치 캔버스에서 엽니다.

기존 `/api/sec-chat/*`와 `/api/sec-deep-agent/research`·`/chat`은 API 호환 경로입니다. SEC 보고서의 인용·회사·기간과 공시 링크는 업무 도구가 검증해 표시합니다. 별도 SEC 전용 OpenUI 데모 경로는 제거됐습니다. 통합 채팅 브라우저에서는 과거 기록 열기, 인라인 차트 조건 편집, 모바일 패널을 검증했습니다. Storybook은 SVG/TradingView 경계·축·마커·포커스·테마를, 실제 CPNG 공시 사례는 두 기간의 매출과 영업이익률을 함께 표시하는 이중 축을 확인했습니다.

<a id="sec"></a>

## 6. 미국 공시와 재무 모델링

SEC EDGAR 공시는 회사의 CIK와 제출 건의 accession number로 식별합니다. `10-K`는 연차, `10-Q`는 분기, `8-K`는 주요 사건 공시이고, `/A`는 각 양식의 수정본입니다. 수집·조회·모델링은 이 여섯 양식을 다룹니다. Host에서 원문을 준비하려면 `/sec-collector`, 태그를 확인하려면 `/sec-viewer`, 구조화 결과와 작업 상태를 확인하려면 `/sec-modeling`, 공시를 질문하려면 `/deep-agent-chat`을 엽니다. 기존 `/sec-chat`은 통합 채팅으로 이동합니다.

### 공시 수집과 보관 · SEC-COLLECTOR-001 / SEC-DAILY-INDEX-001

동시 수집에서 실패 상태가 먼저 기록돼도 뒤이어 도착한 정상 본문을 저장합니다. 기존 본문과 회사의 주식 클래스별 티커는 유지합니다. 과거 상태가 pending·failed여도 저장 본문이 있으면 원문과 iXBRL을 조회할 수 있습니다. 해시가 없으면 저장 본문에서 계산하고 기존 해시가 다르면 iXBRL 조회에 409를 반환합니다. 목록의 `offset`은 0부터 JavaScript 안전 정수 최댓값까지 허용합니다.

1. `/sec-collector`에서 기업 목록을 동기화하고 CIK를 찾습니다. 기업을 펼쳐 양식, 제출일, 원문 보유 여부를 선택합니다. 목록의 기본 범위는 DB에 비공백 티커가 있는 기업입니다. 티커가 없어진 이전 법인은 `GET /api/sec/filings?cik=…&includeFormerRegistrants=true`로 명시적으로 조회할 수 있습니다.
2. 공시 한 건은 행의 **원문 수집**으로 처리합니다. 선택 기업·전체 기업 일괄 수집은 메타데이터를 먼저 적재하고 원문을 받습니다. 기간 기본 20년, 최대 30년이며 `downloadDocuments=false`로 메타데이터만 준비할 수 있습니다. 전체 기업 범위는 시작 시점의 티커 보유 CIK로 고정합니다.
3. POST SSE의 `started → progress → completed/error`와 실패 건수를 확인합니다. HTTP 200 뒤 `completed`에서 실패가 1건 이상이면 부분 실패이며 종결 이벤트 없는 EOF는 연결 중단입니다. 재호출 시 저장 원문을 보존하고 실패분을 다시 시도합니다. 화면의 중단은 브라우저 연결을 종료합니다. 이미 저장된 데이터는 유지합니다.
4. 현황 카드는 티커 보유 기업의 저장된 6종 메타데이터와 실제 원문 보유 수를 집계합니다. 기업 행에서도 같은 기준의 보유율과 모든 양식의 공시 수를 따로 확인할 수 있습니다. 검색·날짜·페이지 변경은 이 집계 범위를 바꾸지 않습니다. API Testing의 고정 6개 요청은 사용자가 전송한 시점의 조건, HTTP·SSE 결과와 원문 텍스트를 표시합니다. 운영 탭과 실행 잠금을 공유하고 페이지 세션에서만 실행 기록을 유지합니다.

`2-bff-apps/src/us-corporate-filings/`가 `/api/sec`를 소유하고 SEC HTTP·ZIP 처리는 `2-bff-apps/src/lib/sec/`에 둡니다. Host는 `/api/remote-proxy/api/sec/*`를 사용합니다. `GET /overview`, `GET|POST /daily-index-sync`, `POST /filings/:cik/:accessionNo/download-jobs`, `GET /modeling/overview`는 `/api/sec` 아래의 로컬 개발 전용 경로입니다. 설정에 따른 일별 수집 자동 실행과 기업 동기화·백필, 모델링 목록·작업 제어·조회 API는 배포 환경의 내부 소비자에게도 제공됩니다.

| 메서드와 경로 · `/api/sec` 기준 | 동작 |
| --- | --- |
| `POST /companies/:ticker/ensure` | 해당 종목만 등록. 기존 CIK에 다른 티커가 연결돼 있으면 409 |
| `GET /companies`, `POST /company-sync-jobs` | 기업 페이지 조회 및 회사 목록 동기화. 조회 기본 50, 최대 100,000행 |
| `GET /filings`, `GET /filings/:cik/:accessionNo/content` | 공시 페이지 최대 500행. 원문은 저장본 UTF-8 본문으로 직접 응답. 미등록 404, 다운로드 미완료 409 |
| `POST /filings/:cik/:accessionNo/download-jobs`, `POST /company-filing-sync-jobs`, `POST /all-company-filing-sync-jobs` | 단건(로컬 개발 전용)·지정 기업·전체 티커 보유 기업 원문 수집, SSE 반환 |

**SEC-CONTENT-001 / SEC-AMEND-001.** 대표 문서는 `sec_collector.public.filings.document_content`에 저장하고 SHA-256·바이트 수·저장 시각을 기록합니다. `SEC_DOCUMENT_MAX_BYTES` 기본은 32 MiB이고, `includeContent=true`의 응답 예산은 메타데이터·중복 연결 문서·이스케이프를 포함한 UTF-8 JSON 전체 64 MiB입니다. 초과 시 413을 반환합니다. 이전 로컬 파일은 `pnpm -C 2-bff-apps sec:import-files`로 해시를 대조해 이관할 수 있습니다. 현행 조회는 PostgreSQL 저장본을 사용하므로 백업에도 본문을 포함합니다. 원본과 수정본은 각 접수번호로 보존하고, 동일 CIK·기본 양식·보고일에 시간 조건을 만족하는 원본이 유일할 때 연결합니다. 원본이 없거나 여럿이면 상태로 표시하고, 목록의 `includeAmendments=false`는 평면 응답을 반환합니다.

**일별 증분 수집.** `SEC_DAILY_INDEX_START_DATE`부터 SEC 동부시간의 공개 일별 인덱스를 확인합니다. 티커 보유 기업의 `10-K`·`10-Q`와 해당 수정본을 오래된 날짜부터 처리하고, 원문이 없는 항목은 저장 URL 또는 submissions 메타데이터로 채웁니다. 원문 보유 건은 건너뜁니다. `sec_daily_index_runs`에 날짜별 결과를 저장하고 PostgreSQL 잠금으로 중복 실행을 막습니다. 미공개 날짜는 다음에 다시 발견할 수 있고, 실패한 날짜부터 재시도합니다. `SEC_DAILY_INDEX_INTERVAL_MINUTES` 기본값 0은 예약 실행 꺼짐입니다. 로컬 API 세부 경로는 `2-bff-apps/src/us-corporate-filings/.docs/api-spec.md`에서 확인합니다.

```sh
pnpm -C 2-bff-apps sec:sync --help
pnpm -C 2-bff-apps sec:sync
node 2-bff-apps/scripts/collect-sec-coverage.cjs --percent 30
(cd 2-bff-apps && pnpm build && node scripts/verify-company-pagination.cjs --filing-routes)
(cd 2-bff-apps && pnpm build && node scripts/verify-sec-daily-index.cjs)
```

`sec:sync`는 DB 설정과 연락처를 포함한 `SEC_USER_AGENT`를 사용해 회사 동기화와 20년 원문 백필을 실행합니다. 기록은 `STATIC_CACHE_DIR/runs/`에 남습니다. 보유율 명령은 실행 중인 BFF에서 부족분을 조회하고, `--execute`를 추가하면 미보유 공시를 양식별 최신순으로 수집합니다. 운영 수집에서는 SEC 403·429와 작업 디스크 여유 15 GiB 미만을 중단 조건으로 사용합니다. 검증은 격리 PostgreSQL·Nest와 고정 SEC 응답을 사용한 Bruno, Playwright MCP에서의 본문·통계·일별 실행 확인을 포함합니다. 실제 SEC 일별 인덱스 읽기까지 검증했고 전체 기업의 장기 수집 성능은 별도 확인이 필요합니다.

### iXBRL 원문 뷰어 · SEC-IXBRL-001

Collector에서 원문을 수집한 뒤 **XBRL 보기**를 열면 수치의 태그·기간·단위·차원과 원문 위치를 함께 확인할 수 있습니다. BFF `GET /api/sec/filings/:cik/:accessionNo/ixbrl`은 추출 상태와 `sourceHash`·`extractorVersion`을 반환합니다. 하위 `/facts`와 `/document`는 같은 해시를 요구합니다. fact는 페이지당 100개이며 검색 `q`는 최대 200자, `factId`와 동시 사용은 거부됩니다. 원문 없음 404, 미수집·해시 변경 409, 32 MiB 초과 413, 추출 실패 422를 구분합니다.

FastAPI의 `POST /internal/sec-ixbrl/extract`는 저장 원문의 fact·context·unit을 읽습니다. 외부 taxonomy를 내려받지 않는 추출이며 수치 정규화가 불가능하면 원시 값과 경고를 표시합니다. XML 추출이 불가능한 문서는 원문만 표시하는 `degraded` 상태가 될 수 있습니다. Host는 문서를 허용 목록으로 다시 정제하고 격리된 iframe에서 fact 위치를 연결합니다. 원문 버전이 바뀌면 metadata부터 다시 불러옵니다. 계산 의미를 확인하려면 공시의 단위, 기간, 차원과 원문 표를 함께 봅니다.

### 공시 지식 모델 · SEC-MODELING-001 / SEC-MODELING-LIGHT-001

공시 본문은 PostgreSQL에, Item·Chunk·정형 사실과 검색 벡터는 Neo4j에 저장합니다. 파싱·색인·게시의 구현은 `3-langgraph-fast/src/domains/sec_modeling/`에 있습니다. 비어 있지 않은 원문의 해시, SEC 아카이브의 CIK·접수번호, 양식과 보고 기간을 대조합니다. 다중 제출자나 보고일과 사건일이 다른 문서는 검증한 XBRL 문맥·SEC 파일 번호·접수 시각을 사용합니다. 알려진 예외는 검증된 원문의 고정 SHA-256과 제출 정보에 묶습니다.

| 단계 | 현재 결과와 근거 |
| --- | --- |
| 모델링 1 · SEC-MODELING-101-RAG | `Company → Filing → Item` 구조를 만들고 표·문단·제목을 보존한 HTML과 텍스트를 저장합니다. 목차와 본문의 Item을 구분하고 분기 Part와 8-K 소수점 Item을 보존합니다. Chunk를 로컬 Ollama의 EmbeddingGemma로 768차원 벡터화해 Item과 같은 generation에 게시합니다. 일반 텍스트는 `BODY` Item으로, 이미지 공시는 Tesseract 영어 OCR을 거쳐 페이지별 Item으로 보존할 수 있습니다. OCR 근거는 이미지 URL과 SHA-256을 포함합니다. |
| 모델링 2 · `light-v1` | 모델링 1의 활성 Chunk에서 관계·속성을 추출합니다. OAuth 호출당 최대 24개 Chunk·42,000자에서 최대 6개 Fact를 요청하고, 8개 주제와 원문 인용을 기록합니다. 같은 공시의 동일한 관계는 근거를 모읍니다. 게시 전에 Chunk 소속과 인용의 유니코드 문자 범위를 검증합니다. 문서 벡터는 모델링 1 것을 재사용합니다. |
| 모델링 3 · `light-v1` | 원문을 Arelle로 검사해 지정 US-GAAP 개념의 자산·부채·순이익·매출·영업이익·현금및현금성자산·희석 EPS·영업활동현금흐름을 선별합니다. 값·단위·문맥·차원·원문 XPath를 보존하며 지정 지표가 없으면 0건 게시도 유효합니다. |
| 이전 모델링 2·3 | GraphRAG Toolkit 기반 Chunk·Statement와 모델 선별 XBRL 사실입니다. 기존 공시 채팅 도구·관리 화면·호환 API와 게시 이력에서 확인합니다. |

BFF 실행기는 모델링 1과 이전 모델링 2·3의 `sec_modeling.jobs/runs/work_units/events`를 PostgreSQL에 보존합니다. 실행 생성 202는 접수 상태입니다. 중복 또는 입력 미준비는 409이며, lease와 execution token으로 오래된 실행기의 상태 갱신을 막습니다. FastAPI는 staging에서 결과를 검증한 뒤 활성 포인터를 바꿉니다. 재실행 실패·취소 시 기존 성공본을 보존하고, 게시 뒤 응답이 사라져도 실제 generation을 대조해 복구합니다. 과거 게시본을 인용한 근거는 `isActive`와 함께 재현할 수 있습니다. 운영 `light-v1`의 두 단계는 현재 모델링 1 원문 해시와 입력 generation에 연결하며, 해당 입력이 교체되면 새 입력을 기준으로 다시 처리합니다.

실행이 중단되면 상세와 목록에 원래 오류를 보존합니다. 배치는 이 오류에서 429 할당량 소진 여부를 판별합니다.

**검색과 관리.** `POST /api/sec-analysis/search`는 지정 공시에서 현재 입력에 연결된 이전 모델링 2의 Chunk·Statement 또는 모델링 1의 검색 Chunk를 선택합니다. topK 기본 10, 최대 50입니다. 모델링 1 Chunk만 512개 이하면 범위 내 정확 코사인 순위를 계산하고 그 외에는 ANN 후보를 사용한 뒤 부족하면 보완합니다. 임베딩 장애 시 `retrievalMode=keyword`로 표시합니다. 근거 상세는 `GET /api/sec-analysis/evidence/{evidenceId}`, 기존 선별 사실은 `POST /api/sec-analysis/facts/query`에서 조회합니다. 운영 모델링 2의 Fact와 인용은 인증된 `POST /api/sec-analysis/light-v1/search`, 운영 모델링 3의 지표는 `GET /api/sec-analysis/light-v1/filings/{cik}/{accession}/metrics`에서 읽습니다. 지표 페이지는 최대 200건입니다.

**SEC-MODELING-ADMIN-002 / 003.** `/sec-modeling`에서 공시를 검색하고 행을 펼쳐 원문 상태·최신 실행·활성 게시·근거를 각각 확인합니다. `/api/sec/modeling/filings`와 로컬 개발용 `/api/sec/modeling/overview`는 회사, 양식, 원문, 완료 단계 필터를 공유합니다. `completedStages=1,3`은 현재 원문·입력에 유효한 두 활성 게시본을 모두 요구합니다. 최신 재실행이 실패해도 유효한 게시본이 있으면 포함합니다. 완료 필터에서 게시 조회 장애는 503, 일반 페이지의 게시 조회 장애는 `unavailable`로 표시하며 PostgreSQL 실행 통계는 유지합니다. 페이지 최대는 100행이며 내부 상태를 한 번에 읽습니다. 15개 API Testing 요청은 경로·본문을 편집해 명시 전송할 수 있습니다. 이벤트 API는 cursor 기반 JSON이고 실제 작업 취소는 cancel API를 사용합니다. 화면의 단계 2·3과 운영 `light-v1` 완료 수는 각자의 게시 포인터로 집계합니다.

### 대량 게시와 검증 · SEC-MODELING-106

2026-12-08 기준 고정 계획은 6종 메타데이터 1,057,408건 중 수집 원문 **159,503건**을 모델링 1 대상으로 삼았습니다. 같은 계획에서 503개 종목을 500개 CIK로 합치고, 구성 기업의 기준일 직전 1년(기준일 포함, 전년 동일 날짜 제외) 제출 원문 **6,853건**을 모델링 2·3 대상으로 삼았습니다. 다음 명령은 프로젝트 루트에서 실행합니다. `--manifest` 상대 경로는 해당 패키지 기준입니다.

```sh
pnpm -C 2-bff-apps sec:modeling:batch plan --as-of YYYY-MM-DD --constituents <snapshot.json> --manifest <plan.json>
pnpm -C 2-bff-apps sec:modeling:batch audit --source-only --manifest <plan.json> --cohort all
pnpm -C 3-langgraph-fast modeling:light:resume

# 실제 작업을 등록하는 쓰기 명령
SEC_MODELING_WORKER_BATCH_TAG='<전용 BFF와 동일한 배치 태그>' \
  pnpm -C 2-bff-apps sec:modeling:batch run --apply --source-only --cohort remaining --manifest <plan.json> --bff <modeling-api> --fastapi <worker-url>
pnpm -C 3-langgraph-fast modeling:light:resume --execute
```

- 같은 계획·저널에서 모델링 1을 재개합니다. 고정 원문 해시와 양수 `searchableChunks`가 있는 유효 게시본을 건너뜁니다. 실패 복구는 저널 잠금·프로세스·대기 및 실행 작업을 대조한 뒤 같은 계획의 실패 행만 `--retry-from`으로 넘깁니다. 운영 기본 자료는 `.tmp/sec-modeling-bulk-20261208/`에 있으며 Git에는 포함하지 않습니다. 전용 BFF와 FastAPI의 배치 태그를 맞추고 `source` 레인에서 최대 4슬롯을 사용합니다. 운영 문서 임베딩 요청 상한은 128청크이며, 남은 공간 10 GiB가 추가 작업 제출 중단 기준입니다.
- 최종 모델링 1 감사는 고정 원문 해시, 활성 세대, 실제 Item과 양수 청크 수, Gemma 모델·입력 버전·768차원 및 원문 링크를 전량 확인한 뒤 여섯 양식의 검색·근거 조회와 작업 범위를 확인합니다. 로컬 운영 자료의 `audit-model1-full-physical-search-final.py`는 완료 0, 불일치·검사 중 세대 변경 1, 게시 미완료 2를 반환합니다. 2026-12-09 19:52 KST 운영 기록에서는 97,324건 게시, 미복구 오류 0건이었습니다. 전량 모델링 1의 현 상태는 현재 감사로 확인합니다.
- 인수 없는 `modeling:light:resume`은 읽기 전용입니다. 실행은 `3-langgraph-fast/.env`의 Neo4j, 수집 BFF(기본 2980)와 OAuth 프록시(기본 2890/v1)를 사용합니다. `light-full`의 잠금·체크포인트와 현재 원문·입력 세대·프로필·모델을 대조합니다. 응답 형식이 반복해서 깨지면 오류 묶음만 제한적으로 재시도하고 공시를 보류해 나머지를 처리합니다. 2026-12-10 18:33 KST의 운영 감사에서 고정 6,853건 모두 두 단계와 검증 보고서가 일치했습니다. 이전 2·3의 Decisions 할당량과 추출 준비 기록은 별도 이력입니다.
- [SEC 모델링 회귀 묶음](../../3-langgraph-fast/README.md#focused-checks), `pnpm -C 3-langgraph-fast test -k sec_light`, `(cd 2-bff-apps && pnpm build && node scripts/verify-sec-modeling.cjs)`로 단계 계약, 스트림·lease 복구, 게시 전환을 확인할 수 있습니다. 운영 검증은 양식별 실제 공시, 근거 인용과 XBRL 원문 위치를 대조했습니다. Gemma 기업 간 비교는 사전 고정 여섯 질문에서 벡터·그래프 모두 완전 정답 1개였으며, 별도 캔버스 평가에서는 양쪽 모두 완전 정답 0개였습니다. 단건 검색 성공과 기업 간 답변 정확도를 각각 평가합니다.

### 공시 질문과 출처 · SEC-IUI-001 / SEC-PREPARE-001

`/deep-agent-chat`에서 “AAPL의 최신 10-K Item 1A 공급망 위험을 원문과 함께 알려줘”처럼 질문합니다. 회사가 여러 후보면 대화에서 확정하고, 기존 저장본에서 최신 공시·다운로드 상태·본문을 차례로 확인합니다. 공시가 준비되지 않았으면 해당 상태를 표시합니다. 명시적으로 최신 동기화나 수집을 요청할 때는 선택 기업만 처리합니다. 별도 `/api/sec-chat/collect`의 기본 기간은 2년이며 직접 지정하면 1~30년 또는 `since`를 사용합니다. BFF는 6종을 함께 동기화하므로 양식별로 수집했다는 표현은 피합니다. 동기화 건수와 새 원문 수는 별개입니다.

답변에는 회사·접수번호·제출일·원문 URL·분석 범위와 확인 가능한 근거를 남깁니다. 이전 법인의 공시는 SEC로 확인한 법인 관계와 실제 발행사를 표시합니다. 전용 `/api/sec-chat/*`의 SEC Intelligent UI는 Item 1·1A·3·7·8을 지원하며 인용 ID를 서버가 실제 문구로 복원합니다. `sec.evidence`는 생성 UI와 독립적으로 전달합니다. 추천 질문 생성 실패는 기존 답변을 보존하고, 공시 준비 실패는 별도 설명으로 남깁니다. API의 Python 메모리 세션이 만료됐다면 다시 공시를 준비합니다. DEV의 `sec_modeling_agent`에서는 게시 상태와 실행 이력을 조회하고, 실행은 명시 요청으로 관리합니다. 수집 수치·게시 건수·인용의 의미는 각각 실제 출처로 확인합니다.

<a id="analysis"></a>

## 7. 기술적 분석과 가치평가

### 완료 봉으로 기술적 분석하기 · TA-001 / TA-QUERY-001

`/deep-agent-chat`에서 “AAPL 일봉 120개에 RSI 14와 MACD를 함께 그려줘”처럼 티커·주기·설정을 요청합니다. 기본은 Yahoo 수정 OHLCV의 완료 일봉 120개입니다. `1d`와 `1wk`를 지원하고, `.KS`·`.KQ`도 공급자가 인식하면 조회합니다. 주봉은 시작일을 표시합니다. 뉴욕·서울 주식은 현지 금요일 정규장 마감 또는 주말부터 완료로 판단하며, 단축 주는 다음 주 거래 일정과 직전 거래 시각을 확인합니다. 다른 시장은 다음 현지 월요일까지 기다립니다. 리서치 캔버스의 RSI는 표시 구간 이전 종가를 포함하고 초기 슬라이더에 요청 기간을 적용합니다. 볼린저 밴드·ATR의 최근 값은 차트의 마지막 완료 봉을 사용합니다. 같은 스레드의 후속 분석에는 이전 분석 조건을 사용할 수 있습니다. 차트에서 조건을 변경하거나 **데이터 새로고침**을 눌러도 대화의 이전 해석은 해당 답변 시점의 기록으로 남습니다. 최신 차트의 30초 자동 갱신은 선택 사항이며 서버 완료 봉·캐시 정책을 따릅니다.

**TA-IND-020.** 기본 RSI14·SMA20·MACD12/26/9에 EMA, PSAR, CCI, STOCH, STOCHRSI, WILLIAMS_R, AO, TSI, UO, TRIX, BBANDS, KELTNER, DONCHIAN, OBV, PVT, AD, CMF를 더한 20종을 선택할 수 있습니다. FastAPI `GET /technical-analysis/catalog`가 기본값·매개변수·표시 형태를 제공하고, `GET /technical-analysis/chart`가 모델 호출 없이 숫자를 계산합니다. 기존 schema v1은 3개 기본 지표를 사용합니다. v2의 `instances`는 개별 ID와 설정을 담고 최대 40개, 표시 2~200봉을 받습니다. 명시한 빈 배열은 가격만 조회합니다. 중복 ID나 잘못된 기간은 422입니다. 차트에서 동시에 볼 수 있는 oscillator pane은 최대 4개이며 전체 선택 데이터는 응답에 유지합니다. Query는 응답 본문을 포함해 30초 후 중단합니다.

RSI는 70 이상·30 이하를 경계로 표시하고, SMA는 종가와 평균 차이, MACD는 signal과의 차이를 비교합니다. 교차는 직전 차이가 0 이하에서 현재 양수 또는 직전 0 이상에서 현재 음수가 되는 경우이며 유효 봉 두 개가 필요합니다. Donchian 돌파는 직전 완성 채널과 비교합니다. OBV·PVT·AD는 Yahoo에서 2000-01-01 이후 확보한 첫 완료 봉을 계산 시작점으로 삼으며 표시 구간만 자릅니다. 준비 구간·실제 시작일·결측과 0 분모를 응답에 보존합니다. 시그널은 계산 시점의 위치와 변화로 설명합니다.

### 네이티브 함수와 재현 · TALIB-AGENT-001

`list_talib_functions`, `describe_talib_function`, `get_talib_price_ohlcv`, `run_talib_functions`는 설치된 TA-Lib 0.8.3의 237개 함수를 탐색하고 결정적으로 계산합니다. 한 호출당 최대 40개, 표시 최대 200봉을 사용하고 lookback에 따라 내부 이력을 최대 5,000봉까지 조회합니다. 가격 필드·명시한 상수·날짜 배열·앞선 계산 결과를 조합할 수 있습니다. 여러 입력의 날짜는 교집합으로 정렬하고 결측을 보간하지 않습니다. 일봉·주봉 데이터는 `ticker:interval`로 보존하며, 같은 주기의 원본을 갱신하면 의존하는 결과와 연쇄 계산만 무효화됩니다. 이전 계산 결과가 여러 개면 ID로 참조합니다. 패턴 정수는 함수 코드의 뜻을 표시합니다. 마지막 봉이 null이면 이전 유효 날짜를 따로 보고합니다.

`3-langgraph-fast/src/domains/technical_analysis/`에서 시그널·보고서·표시 데이터, `src/domains/talib_agent/`에서 네이티브 함수 계약을 관리합니다. `pnpm -C 3-langgraph-fast test -q tests/test_ta20.py`와 `pnpm -C 3-langgraph-fast test -q tests/domains/talib_agent`로 고정값과 계산 입력을 확인할 수 있습니다. Bruno와 실제 Yahoo 검증은 v1/v2, 20종과 누적 지표, 브라우저는 대화의 SMA를 EMA에 재사용하는 경로를 확인했습니다.

### 현금흐름 검증 · RC-CASH-001

- 2026-12-13 23:15 KST · 가상 비교는 주체·금액·기간별로 보고 FCF와 운전자본 현금효과를 뺀 FCF의 금액·마진, 전년 투자 고정, 독립 회복선과 상대 순위 경계를 계산한다. 유출이 성장에 반복적으로 필요하면 제거 마진을 지속 가능하다고 간주하지 않는다. ROE와 ROA·레버리지, 주당순익과 주식 수 효과를 분리한다. 조정 FCF는 투자 고정과 영업현금 고정의 각각의 필요액, SBC 가산·차감 잔차를 제시한다.
- 가상 영구가치 정정은 동일 문서 최근 최대 12개 턴의 사용자 가정에서 명시적 입력을 복원한다. 기존 현금 표와 전용 리치 텍스트를 갱신하고 이전 계산기를 구분한다. 주제와 연결되지 않는 블록은 편집 대상에서 제외한다. 수치·단위가 불완전하면 추정하지 않는다.
- 동종사 P/S는 동일 완료일 USD 미조정 종가, 공통 연속 네 분기 매출과 기준일까지 제출된 시점 발행유통주식 수로 계산한다. 각 주식 수 기준일과 종가일의 차이를 밝힌다. 비교 공시에서 영업현금 변동 사유를 추출할 때 정기공시 한 건씩만 확인하고, 회사 설명의 원래 기간과 원문 링크를 함께 표시한다. 근거 부족 또는 조회 지연 시 기존 현금 계산을 유지한다.
- 검증은 Python 749건 통과, Pyright 기존 645건과 동일, 구조 위반 0건. 저장 47문항 527개 검사와 별도 변형 8문항 145개 검사가 통과했다. 정성·예제 11문항의 수치 종합 판정과 변형 8문항 전체 판정은 보류한다. 실제 그래프에서 동종사 가치평가와 두 회사 비교 두 사례를 재실행했다. 단일 페이지 격리 Host에서 저장 응답 8건의 표·재접속을 확인했다. 인증·저장은 테스트 대역이며 실제 제공된 문서의 후속 수정은 메모리 복제본으로 검증했다.

- 2026-12-13 22:44 KST · 복합 투자 질문은 직전·현재 동일 기간 TTM의 매출, 영업현금, 현금 설비투자, FCF와 마진 변화를 대조한다. 비교 가능한 경우 고정 조건의 순위 역전점을 계산한다. 실적 부속서와 MD&A의 사건·비용·부문 근거는 회사 표시 범위를 지키고 재가산하지 않는다. 독립 분기 직접값과 연간 차감 경로를 대조한다.
- 가치평가 분모는 공시 시점 발행유통 보통주 수를 우선하고 복수 클래스는 동일 일자와 범위에서만 합산한다. 미확인 시 희석 가중평균 대용을 표시한다. 장기부채 범위가 불명확하면 원문 유동부채 소계 전후 배치를 확인하며 중복 합산하지 않는다. 가상 입력은 실제 기업과 분리한다. 기준가격·투영표·마진 경로·점검 조건은 동일한 계산 응답을 사용하고 변경된 입력에서 이전 결과를 숨긴다.
- 격리 Python 688건, dev Bruno 2건 통과. 단일 페이지 격리 Host와 실제 dev 계산 API로 #48·55 성장률·마진 수정, 무효 할인율과 복구·재접속, #49 분기 직접값 및 차감 경로 표시를 확인했다. 게스트 인증·저장은 테스트 대역이다. 변형 8건의 저장 결과에서 145개 개별 검사를 통과했으며 종합 품질 판정은 별도다.


새 캔버스에서 기업 저평가와 복수 발행사 FCF 비교를 요청하면 가정 점검 스킬과 현금흐름 도구를 사용한다. SEC Companyfacts의 연결 USD 영업현금과 현금 설비투자를 같은 시작일의 누적값으로 독립 분기화한다. 최신 두 항목은 제출 원문의 기간·통화·배율과 대조한다. 생산자산 지출 대용치, SIC와 사업부 차이, 미확인·충돌을 공개한다. 공통 4분기의 합산 FCF를 합산 매출로 나눈다. 최신 실적 누락이나 원문 충돌 시 가치평가를 보류한다.

완료 미조정 종가일과 당일까지의 공시를 사용한다. 세후 순이자 조정 0, 희석 가중평균 주식 수, 가상 성장률·할인율을 초기 가정으로 명시한다. 비양수 FCF에는 정상화 시나리오와 요구 마진을 제시한다. 미 재무부 일별 10년물은 비교용이다. 초기 근거 표와 세 계산기는 OpenUI 작업본에 함께 저장되며 입력별로 재계산한다. 독립 희석 EPS와 연간 EPS의 대조는 8-K 원문을 보완하며 4분기 미확보 시 합산을 보류한다.

동일 SIC 후보 중 사업 범위와 미국 분기 보고 가능성을 고려해 제한된 수의 후보를 순차 확인한다. 동기 대비 영업현금·마진을 비교하고 공시 기간의 직접 매출값과 누적 차이를 대조한다. 공시된 처분대금 등으로 회사 발표 FCF와의 차이가 설명되는지 확인하며 미확인 차이는 남긴다. 직전 양수 TTM 기준 정상화 역산과 실제 관측값을 분리한다. 요청 시 동일 종가로 연간 EPS와 독립 분기합 기준 PER 차이를 제시한다. 합성 실패 시 검증을 통과한 편집 결과만 보존한다.

채팅은 계산 단계에서 만든 결론·주당가치·역산 전제·발표값 조정·비교 한계·반증과 관찰 항목을 사용한다. 상세 공시와 계산은 패널에 남긴다. 영업현금과 현금 설비투자의 전년 동기 대비 변화는 Δ와 USD 백만, 마진 변화는 %p로 구분한다. 반올림된 음수 0은 0으로 표시한다.

### 공시 대체 조회와 근거 검산 · RC-QA-004

- 2026-12-13 22:51 KST · 기본 원격 파일럿을 우선한다. 대체 색인에는 공개 공시만 저장하며 사용자 질의·계정은 저장하지 않는다. 최근 365일, 최대 3개 주제별 3개 문장으로 제한한다. 날짜·양식 지정과 임의 용어는 요청별 원문 조회로 분리한다. 다음 날짜 첫 조회에 갱신하고 실패 시 기존 결과의 기준일과 실패를 표시한다. 경로는 3-langgraph-fast/cache/research-canvas/edgar-v1.sqlite이며 공유 DB와 무관하다. 패키지에서 `PYTHONPATH=src uv run python scripts/refresh_canvas_vocabulary.py --offline "AI 데이터센터 전력 냉각" "HBM 반도체 제조 장비 공급망"`으로 조회한다. 갱신 시 기존 SEC 설정에서 --offline을 생략한다.
- 새 프로세스에서 SEC 수집 함수를 차단하고 각 6행·관계 17/20개 재조회, 공식 원문 11개 대조 및 색인 실패·트랜잭션 복구 검사. 고정 47건은 저장 재평가에 해당 재실행을 합쳐 527개 개별 검사 통과. 업계 전체 관계나 모델 동등성은 판정하지 않았다.
- RC-CASH-001 후속 편집은 검증한 변경이 있으면 남은 예산 내에서 최대 8초로 요약을 제한한다. 마감 시 저장된 계산 입력을 재검산하고 미완료 항목을 구별한다. 필수 재조회가 남거나 검증 전이면 성공으로 처리하지 않는다.


- AI 인프라는 EDGAR 주제별 기본 6건과 보강 6건 안에서 해당 문장·같은 단락·일반 언급을 구분한다. 공급망 질문의 추가 8-K는 주제별 최대 5건에서 HTML EX-99를 찾는다. 실명 개발 협업은 공급 계약과 다르며 거래 상대가 익명이면 이름을 추정하지 않는다.
- Yahoo가 분리된 마지막 거래를 주봉에 더한 징후가 있을 때만 원본 주봉과 일봉 합계를 확인한다. 완료 주의 OHLC와 거래량 및 중복 합산량이 모두 일치해야 보정한다. 편집 시 부동소수점 단정도에서 다시 같은 수로 변환되는 짧은 표기를 쓰며 조회 원값은 보존한다. SEC 실습 표에는 표준 손익 개념명을 한국어로 표시한다.

- SEC 어휘 파일럿이 비활성이거나 색인이 없으면 기본 어휘·기본 양식·현재 기준일에 한해 EDGAR 발행사·공시·문장·제품·관계 그래프를 로컬 SQLite에 색인하고 표본 범위와 원문을 표시한다. 공급·수요 위험·제품 언급·익명 거래와 AI 문맥을 구별한다. 13F는 보유액 합계와 상위 비중으로 요약한다. 저장본 조회 오류는 해당 요청에서만 표시하고 재시도 성공 시 해제한다.
- OECD 미국 CLI는 SDMX 원계열과 FRED 재배포의 관측월 및 공통월 개정 차이를 표시한다. 최초 발표일은 확인되지 않으면 유보한다. STLPPM은 향후 12개월 전체 PCE 모형으로 설문과 구분한다. ATR은 수정 완료봉·선행 구간·Wilder 시드와 표시 구간을 구분한다. 연간 낙폭은 선행 고가와 이후 거래일 저가를 사용한다.
- RC-CASH-001의 음수 FCF는 과거 양수 수준 즉시 회복과 매출 성장·마진 선형 회복을 별도 가정으로 비교한다. 명시된 가상 입력은 목표 분모·통화·주식 배율·연말 할인·기간·WACC를 검증한 뒤 연도별 흐름과 요구 마진, 편집 가능한 두 계산기를 만든다. 불충분하거나 모순된 조건을 추측하지 않는다.

### 분기 공시 근거 · RC-FILING-004

제출일은 보고기간과 분리하고 양식·접수번호·원문에 귀속한다. 같은 기간의 8-K 실적 발표와 10-K·10-Q는 서로 다른 제출이다. 정정 제출도 원 제출과 구별한다. 기업 소개는 연차보고서와 최근 10-Q를 우선하고 비실적 8-K로 분기 실적을 대체하지 않는다. 기본 티커 소개의 분기 표는 기존 도구 결과에서 발행사·통화·원문·독립 3개월을 대조하고 연간 종료일보다 최신인 확인 분기만 사용한다.

빈 캔버스의 자동 모드에서 단일 티커 기본 소개만 요청하면 10-K·10-Q·3개년 실적을 각 한 번 조회한다. 검증과 표·차트에는 원본을 유지하고 모델에는 중복을 제거한 주제별 공시 발췌만 보내 사업·위험·분기 변화를 한 번에 작성한다. 합성 실패 시 확인 가능한 발췌와 표를 남긴다. 명시적 기간·지표, 복합 분석, 그래프와 후속 편집은 일반 조사 경로를 유지한다.

Host는 기존 저장본을 포함해 차트 범례·툴팁과 표에서 매출·영업이익의 십억 단위와 영업이익률(%)을 표시한다. 원시 영업이익에는 공시 단위를 사용하며 명시한 라벨과 데이터 키는 보존한다.

### 관측값 보존 · RC-SERIES-003

월별 물가 모니터는 계열별 최신 관측월 중 가장 늦은 달까지 요청한 달력월 수를 유지한다. 원지수의 해당 월과 정확히 1개월·12개월 전 값이 있어야 전월비·전년동월비를 각각 산출한다. 공표 시차와 결측은 해당 칸만 비우고 선을 끊는다. 계열별 카드·출처와 선택 지표의 공통 비교 가능 구간, 같은 계산을 사용한 펼침 표를 제공한다. 이전 저장본은 소급 변경하지 않는다.

새 작업본에서 FRED 단일 계열 기본 추이와 시장 기대·PCE 초과 확률 비교는 도구의 전체 유효 관측값을 정렬해 같은 날짜·수치로 설명, 선, 표를 저장한다. 기본 조회는 5년 이내 최대 240건이다. T10YIE는 일별 10년 손익분기 인플레이션율, STLPPM은 월별 모형 확률이며 원자료 0~1을 백분율로 변환한다. 둘은 관측 주기가 다르다. 월별 모형 확률은 최소 소수 세 자리로 표시하고 표시값끼리의 차이로 %p를 계산한다. 구리 월별 계열의 제목에는 USD/톤을 표시한다. 관측점이 두 개 미만이면 선을 그리지 않는다. 코스피 기본 연도별 최대낙폭 비교는 동일 일봉 결과의 전체 연도 표와 하락률 상위 10개 표를 각각 한 번만 만든다. 저장된 과거 작업본을 소급 변환하지 않는다. 사용자 지정 기간·변환·복합 편집은 별도 조사 경로를 사용한다.

### 캔버스 가치평가 · RC-VALUATION-001

DDM에서 자기자본비용이 영구성장률 이하이면 추정가와 민감도는 비워 두고 발산 사유와 편집 가능한 원래 입력을 표시한다. 유효한 값으로 수정하면 같은 조회에서 다시 계산한다.

`calculate_valuation`은 Index DCF, FCFF DCF, Reverse DCF, RIM, DDM을 계산합니다. 성공한 가정은 채팅 전용 요청을 제외하고 동일 입력 계산기의 유무를 확인해 편집 가능한 패널을 보충합니다. OpenUI 입력과 재계산은 읽기 전용 `GET /research-canvas/data/valuation`을 통해 같은 함수와 민감도 표를 사용합니다. 출처가 있는 기초값·사용자 입력·가상 가정과 변경 후 시나리오를 구분합니다. 금액과 주식 수는 기본 단위, 금리는 퍼센트입니다. FCFF는 기업가치에서 순부채를 뺀 주주가치를 주식 수로 나눕니다. 역산은 −99%~1,000% 범위의 해와 주당가치를 검산합니다. 영구성장 모형은 할인율이 영구성장률보다 커야 합니다. 지수는 고정 환원율, RIM은 잔여이익 소멸도 지원합니다. EPS·PER 계산기와 민감도는 같은 가정을 공유합니다.

### Index DCF

Index DCF는 지수 구성 기업이 앞으로 시현할 지급액을 현재 가치로 할인하는 Host 모델입니다. 기본 예제로 계산을 확인한 뒤 현재 지수와 주당순이익(EPS), 성장률, 배당·순자사주 매입 지급률을 바꿉니다. 무위험률·주식 위험 프리미엄(ERP)으로 할인율을 조정하고, 장기 성장률과 정상 자기자본이익률(ROE)을 입력해 적정가와 현재 지수의 차이를 읽습니다. 기존 공개 URL `/index-dcf-visualizer`는 404이므로 예제와 계산은 `1-fe-host/src/_pages/index-dcf-visualizer/`의 코드와 아래 회귀 명령에서 확인합니다.

1. 1~5년 EPS는 전년 EPS에 `(1 + 성장률)`을 곱합니다. 각 해 지급액은 EPS에 배당과 순자사주 매입 지급률의 합을 곱하고, 무위험률과 내재 ERP를 합한 할인율로 현재가치를 구합니다.
2. 6년 차 EPS에는 영구성장률 `g`를 적용하고 장기 지급률은 `1 − g / 정상 ROE`입니다. 6년 차 지급액을 `장기 할인율 − g`로 나눈 잔존가치를 5년 할인해 연간 지급액의 현재가치에 더합니다.
3. 현재 지수와 점수 차이, 상승·하락 여력 `(적정/현재 − 1) × 100`, 할증·할인 `(현재/적정 − 1) × 100`을 구분합니다. 여력의 절댓값이 0.005%p 미만이면 적정입니다. 기본 예제는 EPS 350, 현재 5,000, 할인율 8.50%에서 적정가 약 5,577.33과 여력 11.55%를 계산합니다.

장기 할인율은 연동하거나 독립 입력할 수 있습니다. 합산 시 부동소수점 오차로 생긴 미세한 차이는 동률로 처리합니다. `g`가 정상 ROE나 장기 할인율 이상이면 해당 결과를 막습니다. 지급률 합이 0~100% 밖, 할인율과 성장률 차이가 1%p 미만, 잔존가치 비중이 80% 초과일 때는 경고를 표시합니다. 정확한 입력 범위와 예제는 `config/defaults.ts`에서 확인합니다. 계산 검증은 `pnpm -C 1-fe-host test:e2e --project=calculation`, URL과 사이드바 회귀는 `pnpm -C 1-fe-host test:e2e tests/e2e/index-dcf-visualizer.spec.ts`를 사용합니다.

<a id="dart"></a>

## 8. 국내 공시와 외부 데이터

### Open DART 수동 검사 · DART-TESTING-001

로컬 개발 프로필의 `/dart-collector`에서 금융감독원 API 5개를 직접 호출합니다. 브라우저는 `/api/remote-proxy/api/dart/*`로 보내고, BFF의 `2-bff-apps/src/open-dart/`와 `src/lib/dart/`가 입력을 검증하고 서버 환경변수 `API_K_DART`로 통신합니다. API 키는 응답, 복사한 요청, 브라우저에 포함하지 않습니다. SEC의 CIK·accession number와 DART의 고유번호·접수번호는 서로 다른 식별자입니다.

| GET 경로 · `/api/dart` 기준 | 입력과 결과 |
| --- | --- |
| `/corpCode.xml` | 8자리 회사 고유번호를 찾는 ZIP |
| `/list.json` | 회사·기간 등을 조건으로 공시 검색, JSON |
| `/document.xml` | 14자리 `rcept_no`의 공시 원문 ZIP |
| `/company.json` | `corp_code`의 기업 개황 JSON |
| `/fnlttSinglAcntAll.json` | `corp_code`, `bsns_year`, `reprt_code`, `fs_div=CFS/OFS`의 전체 재무제표 JSON |

1. 고유번호 ZIP에서 회사 코드를 찾고 기업 개황과 공시 검색을 실행합니다. 검색 결과의 접수번호로 원문을 열고, 사업연도·보고서 코드·연결 또는 별도를 선택해 전체 재무제표를 불러옵니다.
2. HTTP 상태와 DART 본문 `status`·`message`를 함께 확인합니다. 예를 들어 `000`은 업무 성공, `013`은 결과 없음입니다. 키 누락은 BFF 503, 입력 오류는 400, 외부 통신·응답 형식 오류는 502입니다. ZIP 응답은 signature를 검사하고 HTTP 200의 오류 XML은 DART 상태를 담은 502로 전달합니다.
3. 화면의 요청 탭이나 preset을 선택한 뒤 명시적으로 전송합니다. 실행 중 중복 전송을 막고 HTTP·DART 상태·응답 및 전송 당시 조건과 중단 동작을 확인합니다. BFF 외부 통신은 요청 시작 간격 250ms, 제한시간 30초, JSON 8 MiB·ZIP 64 MiB 상한을 적용합니다. 화면 텍스트는 1 MiB까지 표시하고 ZIP은 내려받기를 선택할 때 저장합니다. 중단 버튼은 브라우저 연결을 끊습니다.

`(cd 2-bff-apps && pnpm build && node scripts/verify-company-pagination.cjs --filing-routes)`와 Playwright MCP에서 고정 응답으로 기업 개황 정상 200 및 잘못된 응답 502를 확인했습니다. 실제 DART 호출과 ZIP 다운로드는 별도 검증 범위입니다.

리서치 캔버스의 미국 기업 실적은 저장된 SEC iXBRL을 우선 사용하고, 기관 연락처를 포함한 `SEC_USER_AGENT`가 설정되어 있으면 공개 SEC Company Facts를 조회할 수 있습니다. 삼성전자 보통주·우선주는 BFF의 Open DART 연결 재무제표를 사용하며 다른 국내 종목의 공시 연결 부재는 화면에 표시합니다. Yahoo 시세·FRED 거시 시계열을 함께 볼 때 각 데이터의 단위, 관측 빈도, 기준일과 출처를 확인합니다. [리서치 캔버스](#canvas)

<a id="operations"></a>

## 9. 인프라와 운영

**INFRA-COMPOSE-003**. `infra/1-infra-graph-rag`는 PostgreSQL 16, Neo4j 5.26과 APOC, 모니터링을 세 Compose 파일로 선언해 한 프로젝트·`graph-rag` 네트워크에서 실행합니다. Docker 로그는 Alloy → Loki, 지표는 DB exporter·cAdvisor → Prometheus → Grafana로 흐릅니다. `pnpm -C infra/1-infra-graph-rag infra:config`·`infra:up`·`infra:ps`·`infra:logs`를 사용합니다. 개별 DB에는 `pnpm infra:up postgres`, `pnpm infra:compose stop neo4j`, `pnpm infra:ps postgres`처럼 서비스명을 넘깁니다. 모니터링 묶음은 `infra:monitoring:up`·`stop`·`ps`로 관리합니다. 일반 종료 `infra:down` 뒤에도 `VOLUME_PREFIX` 아래 bind mount 데이터는 남습니다. 루트 `pnpm infra:up`은 Graph RAG와 OAuth 프록시의 선언된 작업을 실행합니다.

| 지역 설정 예시 | 포트 |
| --- | --- |
| Graph RAG `.env.example` | PostgreSQL 55432 · Neo4j Browser 7474 / Bolt 7687 · Loki 3100 · Prometheus 9090 · cAdvisor 8080 · Grafana 3001 |
| Mac Studio 로컬 프로필 | Neo4j Browser 2970 / Bolt 2971 · PostgreSQL 2972 · Loki 2973 · Grafana 2974 |
| 선택 서비스 | Codex OAuth 2890(Compose 내부 18741) · Antigravity 작업 2891 · Ollama 11434 |

호스트에서 실행한 앱은 `127.0.0.1`과 공개 포트로 DB에 연결합니다. DB 사용자·비밀번호·DB 이름은 인프라 설정과 일치시킵니다. 실제 설정값을 우선 확인하고 운영 모니터링은 권한을 제한합니다. `.env`, OAuth 토큰, 런타임 데이터·볼륨, 캐시와 빌드 출력은 커밋에서 제외합니다.

<a id="lg-oss-multi-001"></a>

### LG-OSS-MULTI-001 · PostgreSQL 여러 worker

기존 memory worker를 drain하고 대상 DB에 스키마를 준비한 뒤, 동일한 실행 버전과 용량을 사용하는 worker를 시작합니다. `postgres` 모드는 모든 프로필에서 기존 스키마를 확인하며 DB 또는 마이그레이션이 준비되지 않으면 기동을 거부합니다. 아래 명령은 `3-langgraph-fast`에서 실행하며, baseline/saver가 없는 새 DB에만 `--bootstrap-base`를 붙입니다.

```sh
uv run --env-file .env python -m infrastructure.postgres.runtime_migration
LANGGRAPH_RUNTIME_MODE=postgres pnpm start --workers 2
```

- DB가 전역 active·queued 용량과 같은 스레드의 FIFO를 관리합니다. `request_id` 또는 `Idempotency-Key`를 지원하는 stateful 요청은 같은 키와 본문에서 기존 run을 반환하고 다른 본문에는 409를 반환합니다.
- 실행은 접수 시의 설정과 버전으로 고정됩니다. worker는 heartbeat와 lease로 owner를 갱신하며, checkpoint·pending writes·event·terminal 저장 시 DB에서 owner와 epoch를 검사합니다. 만료된 실행은 interrupted로 회수하고 안전한 queued 작업만 이어갑니다. 외부 효과가 불명확한 스레드는 `POST /threads/{id}/runtime/review` 확인이 필요합니다.
- 연결 종료는 `on_disconnect=continue`를 지원합니다. 명시적 취소는 DB에 기록하며 다른 worker에서도 요청할 수 있습니다. SSE는 DB cursor로 재생하고 보존 범위를 벗어나면 `stream_buffer_gap` 후 저장 상태를 읽습니다. 기본 보존량은 8 MiB/256 events, 종료 후 60초입니다. 단일 event 상한은 16 MiB, 최종 결과 상한은 64 MiB입니다.
- `GET /health/runtime`에서 용량, lease, heartbeat, 차단된 실행 버전, listener 상태를 확인합니다. worker당 기본 pool 최대 8개와 LISTEN 1개에 운영·배포 여유를 더합니다. 여러 worker 보장은 graph assistants/threads/runs와 run SSE 범위에 한정됩니다. 별도 process-local 세션 API·thread 전체 event bus·checkpoint copy 등 미지원 경로는 501을 반환합니다. 현재 사용 범위는 신뢰하는 내부 사용자의 공유 대화입니다.

<a id="model-proxy"></a>

### 모델과 로컬 프록시

**CHAT-LLM-001**. FastAPI와 LangGraph dev의 공통 모델을 바꿀 때는 [캔버스의 모델 설정](#canvas)을 따릅니다. 프록시 자체의 기본 모델과 앱에서 명시한 모델은 각각 선택할 수 있습니다.

**OAUTH-MODEL-001 · OAUTH-RELOAD-001**. `infra/2-codex-oauth-proxy`에서 `pnpm run install`, `pnpm oauth`, `pnpm infra:up` 순으로 시작합니다. 그 디렉터리에서 `docker-compose ps`와 `docker-compose port codex-oauth-proxy 18741`로 공개 포트를 확인하고 그 포트의 `/health`를 봅니다. Compose 기본값은 2890이지만 `.env.example`의 `CODEX_OAUTH_PROXY_PORT`는 18741입니다. `CHAT_LLM_OAUTH_BASE_URL`도 실제 공개 포트에 맞춥니다. 이 패키지의 `infra:ps`는 모델 호출을 포함합니다. 수동 callback 로그인으로 만든 `.config/chatgpt_auth.json`을 Compose에 마운트합니다. aiohttp가 `/v1/responses`, `/v1/chat/completions`, `/v1/models`, `/health`를 제공합니다. 응답 모델 기본값은 `gpt-6.1-terra`입니다. SSE는 upstream 응답을 전달합니다. 401이 발생하면 같은 로컬 계정에서 `pnpm oauth --force`로 인증을 갱신하고 다음 인증 조회를 확인합니다. 파일 누락·손상은 인증 실패로 처리합니다. Compose 호스트 포트는 `CODEX_OAUTH_PROXY_PORT`로 변경할 수 있습니다. 패키지의 `pnpm start`로 직접 실행하면 기본 18741이므로 클라이언트 주소도 이 포트로 맞춥니다.

**OLLAMA-RUNTIME-001**. Apple Silicon의 `embeddinggemma-2:270m-nvfp4-text`는 네이티브 MLX로 실행합니다. 독립 Linux Compose는 CPU에서 `qwen3-embedding:0.6b`를 사용할 수 있습니다. 루트 인프라 시작과 별도이며, 클라이언트는 Ollama 기본 주소 또는 OpenAI 호환 `/v1`을 사용합니다. 기존 격리 검증에서 네이티브 768차원 배치와 Compose 1,024차원 응답·모델 영속성을 확인했습니다. [Ollama 실행 명령](../../infra/3-ollama/README.md)

**AGY-TASK-001**. 로그인한 동일 OS 계정에서 `pnpm -C infra/4-agy-oauth-proxy start`를 실행합니다. loopback `2891`의 `POST /v1/tasks`에 `task` 문자열을 보내면, 격리 작업 디렉터리에서 공식 CLI가 한 작업을 실행하고 완료된 `result`를 반환합니다. 입력 상한은 32 KiB이며 실행 중에는 429입니다. LangGraph에서 `AGENT_TASK_PROVIDER=agy-oauth-proxy`, `AGY_TASK_BASE_URL`을 설정하고 `agy_task` 그래프 또는 `simple_llm`의 위임 도구를 사용합니다. 기본값은 비활성입니다. `/health`는 CLI 탐색 결과이며 로그인된 실제 작업은 별도로 확인합니다. [작업 호출 예시](../../infra/4-agy-oauth-proxy/README.md#작업-호출)

<a id="service-logs"></a>

### 로그

리허설 당시 로그는 `~/Library/Logs/reason-hwang/642373a2-refactor/`의 `host`, `bff`, `api`, `dev`였습니다. 이후 실행은 아래 기준으로 위치를 다시 확인합니다. Host는 Next 기동 터미널에서 경로와 HTTP 상태, BFF는 Nest의 DB·요청 오류, FastAPI는 Uvicorn의 첫 traceback을 먼저 봅니다. LangGraph dev는 별도 터미널입니다. 백그라운드 기동 시 [파일 기술자 확인](#setup)으로 실제 경로를 찾습니다. Docker 로그에는 호스트의 pnpm 프로세스 출력이 포함되지 않습니다.

**BFF-LOG-001**. `2-bff-apps/src/shared/logger.ts`가 Nest Logger를 Winston에 연결합니다. 환경 선택은 `APP_ENV` → `NODE_ENV` → local입니다. local은 콘솔/debug, stage·prod는 JSON 파일/info를 기본으로 씁니다. `LOG_DIR`의 기본값은 `./data/logs`이며 `application.log`와 `error.log` 각각 10 MiB·5개로 순환합니다. API와 별도 수집 프로세스에는 서로 다른 로그 경로를 지정합니다. 파일의 Loki 전송과 HTTP 접근 로그는 현재 범위 밖입니다.

<a id="triage"></a>

### 장애 세 가지를 구분하는 순서

발생 시각, URL의 경로, HTTP 상태, 영향 범위와 최근 배포 버전을 적습니다. 브라우저의 Network와 [기동 터미널 또는 로그](#service-logs)를 대조하세요. 응답 원문이나 인증 헤더를 그대로 공유하지 마세요.

#### 1. SEC 검색이 실패하고 이전 기업 행이 사라짐

첫 확인은 같은 검색을 Host와 BFF에 각각 보내는 것입니다.

```sh
for base in http://127.0.0.1:2983/api/remote-proxy http://127.0.0.1:2980; do
  curl -sS --max-time 15 -o /dev/null -w "$base %{http_code}\n" "$base/api/sec/companies?page=1&pageSize=10&q=AAPL"
done
```

- BFF만 200이면 Host 터미널에서 요청 시각의 연결 오류를 먼저 보고 `REMOTE_BFF_URL`과 실제 리스너를 맞춥니다. Host 자체 연결 실패라면 [개별 실행](#local-services)을 확인합니다. 운영에서 `/sec-collector` 화면 404는 개발 전용 제한입니다.
- BFF도 연결 실패 또는 5xx라면 Nest 터미널의 최초 DB 연결·마이그레이션 오류와 `pnpm -C infra/1-infra-graph-rag infra:logs --tail=50 postgres`를 확인합니다. [기동 전 설정](#setup)의 DB 주소·포트·우선순위를 확인하고 잘못된 설정을 고친 앱만 다시 시작합니다. 브라우저만 실패하면 요청 차단·프록시 설정과 실제 쿼리를 비교합니다.
- **복구 판정**. 실패 화면에서 **기업 조회 재시도**를 누릅니다. 두 경로 200, 동일한 검색어로 갱신된 행 또는 정상 빈 결과, 검색 초기화 후 전체 목록 복귀를 확인합니다. [재현 테스트](#maintain-sec)는 첫 요청만 503으로 응답합니다.

#### 2. API는 살아 있지만 저장한 작업본이 보이지 않음

먼저 `curl -fsS http://127.0.0.1:2981/health/postgres`를 실행합니다. 단순 `/health`는 DB를 점검하지 않습니다.

- `configured=false`이면 [설정 로더](../../3-langgraph-fast/src/settings.py)의 프로필과 PostgreSQL 필수 변수 누락을 확인합니다. 실패·연결 거부는 FastAPI 시작 로그에서 PostgreSQL 접속, 스키마 버전, Neo4j 초기화 중 첫 오류를 찾습니다. `pnpm -C infra/1-infra-graph-rag infra:ps`와 DB 준비 검사를 대조합니다. 휘발성 상태가 있으면 재시작 전에 작업을 보존하고, 원래 데이터 경로와 스키마를 확인합니다. 빈 DB로 교체하지 마세요.
- 일시적인 500이면 FastAPI의 `psycopg.OperationalError` 시각과 `pnpm -C infra/1-infra-graph-rag infra:logs --since=15m postgres`를 대조합니다. DB 준비 검사 후 읽기 전용 상태 요청만 다시 보내세요. 반복되면 DB 재기동 이력·연결 제한·네트워크 유휴 시간과 [커넥션 풀](../../3-langgraph-fast/src/infrastructure/postgres/checkpointer.py)을 점검합니다. 실패한 쓰기를 무조건 재전송하지 마세요.
- DB가 준비됐다면 로그인한 원래 브라우저의 Network에서 `GET /api/research-canvas/threads`를 확인합니다. 401은 세션 문제로 [3번](#guest-failure)을 봅니다. 200이면 목록과 개별 작업본 조회를 비교합니다. 소유권이 다른 요청도 404가 될 수 있습니다. Supabase의 소유자와 실제 접속한 PostgreSQL DB·스키마가 이전과 같은지 확인합니다. `/health/runtime`의 실행 모드와 대기 작업 버전도 대조하세요.
- **복구 판정**. 기존 소유자의 브라우저에서 해당 문서와 최신 저장 내용이 새로고침 후에도 일치해야 합니다. 상태가 사라졌다면 추가 쓰기를 멈추고 [복구 절차](#release)에 따릅니다. DB 연결 성공만으로 유실된 메모리 상태가 돌아오지는 않습니다.

<a id="guest-failure"></a>

#### 3. 게스트 시작 후 로그인 화면으로 돌아오거나 저장이 거절됨

첫 확인은 쿠키를 보내지 않는 대조 요청입니다. `curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:2983/api/research-canvas/threads`의 정상값은 **401**입니다. 5xx면 Host 터미널부터 확인합니다. 개인 데이터가 인증 없이 반환되면 공개를 중단합니다.

- 기존 브라우저를 보존하고 Network에서 `POST /api/auth/guest`의 303 다음 위치를 확인합니다. [세션 처리](../../1-fe-host/src/_app/api/canvas-session.ts)의 `authError=config`는 Host의 Supabase 설정 누락, `authError=login`은 익명 로그인 실패입니다. 설정 위치와 대상 프로젝트의 익명 가입 허용, 가입 트리거, 인증 로그 순으로 확인합니다.
- 로그인 뒤에도 401이면 접속 도메인과 세션 쿠키 유지 여부, 쓰기만 403이면 [미들웨어](../../1-fe-host/middleware.ts)의 Origin과 프록시가 전달한 프로토콜·Host를 비교합니다. 로컬은 같은 주소를 사용하고 운영은 TLS 전달 설정을 복원합니다. 프런트 공개 설정 변경 시 다시 빌드합니다. 기존 게스트의 쿠키 삭제·로그아웃은 복구 수단으로 쓰지 마세요.
- **복구 판정**. 같은 브라우저에서 목록 200과 본인 작업본 재열기, 별도 비로그인 창에서 개인 목록 401을 함께 확인합니다. 권한을 우회해 소유자를 임의 변경하지 마세요.

<a id="maintain-sec"></a>

### 작은 수정 예시 · 기업 검색 재시도 문구 바꾸기

예를 들어 실패 버튼에 마지막 검색어도 표시하려면 `1-fe-host`부터 엽니다. 아래는 변경 예시이며 현재 버튼은 **기업 조회 재시도**입니다.

1. [화면 진입점](../../1-fe-host/app/sec-collector/page.tsx) → [페이지](../../1-fe-host/src/_pages/sec-collector/ui/page.tsx) → [CompanyList](../../1-fe-host/src/_pages/sec-collector/ui/CollectorLists.tsx). 편집 중인 입력창 값과 마지막 제출 조건인 `companyFilters.q`를 구분합니다. 빈 검색어는 기존 문구를 유지합니다.
2. [useSecCollector](../../1-fe-host/src/_pages/sec-collector/ui/useSecCollector.ts)의 `refresh`가 같은 필터로 다시 읽습니다. [secCollectorApi.ts](../../1-fe-host/src/_pages/sec-collector/api/secCollectorApi.ts) → [Host 프록시](../../1-fe-host/src/_app/api/remote-proxy/[...path]/route.ts) → [Nest controller](../../2-bff-apps/src/us-corporate-filings/us-corporate-filings.controller.ts) → [CompanyService](../../2-bff-apps/src/us-corporate-filings/service/company.service.ts)에서 기업명·티커를 조회합니다. 문구만 수정하면 BFF 변경은 필요 없습니다.
3. [Storybook](../../1-fe-host/src/_pages/sec-collector/ui/page.stories.tsx)과 [Playwright](../../1-fe-host/tests/e2e/sec-collector.spec.ts)의 버튼 접근성 이름과 기대 문구를 함께 확인합니다. `company search hides stale rows`에서 공백이 있는 소문자 검색, 첫 페이지 503, 이전 결과 숨김, 동일 쿼리 재시도 200, 검색 초기화를 확인합니다. 검색 계약까지 바꾸면 [BFF 요청](../../2-bff-apps/bruno-api-tests/sec/companies/02-list-companies.bru)과 [검증 원칙](#validation)을 추가로 적용합니다.

```sh
pnpm -C 1-fe-host lint && pnpm -C 1-fe-host typecheck && pnpm -C 1-fe-host test
pnpm -C 1-fe-host exec vitest run --project=storybook src/_pages/sec-collector/ui/page.stories.tsx
env -u SEC_LIVE_BASE_URL -u LLM_E2E_BASE_URL pnpm -C 1-fe-host test:e2e --project=chromium --workers=1 sec-collector.spec.ts
git diff --check
git status --short
```

Chromium이 없다면 `pnpm -C 1-fe-host exec playwright install chromium`으로 설치합니다. 먼저 [전용 포트](#validation)가 비어 있는지 확인하세요. 테스트는 실제 수집 서버와 분리합니다. 화면 변경 후에는 [대표 동작](#setup)도 다시 확인하고 [정리 규칙](#val-cleanup-001)을 따릅니다.

<a id="release"></a>

### 배포 전 확인과 복구

**저장소에서 확인한 범위**. 루트 [스크립트](../../package.json)와 [Turbo 설정](../../turbo.json)은 세 앱의 빌드·실행을 제공합니다. 운영 대상, 배포 승인·트래픽 전환, 백업 위치·복원 명령과 자동 롤백 작업은 이 프로젝트에서 확인되지 않았습니다. 배포 기록에 이전 SHA, 산출물 ID, 설정 버전, 백업 ID, 복원 담당자와 확인 시각을 남기세요. 다음은 별도 릴리스 디렉터리의 준비 순서입니다. 기존 서비스 디렉터리에서 덮어쓰지 마세요.

```sh
git rev-parse HEAD
pnpm install --frozen-lockfile
(cd 3-langgraph-fast && uv sync --frozen)
pnpm -C 2-bff-apps build
pnpm -C 1-fe-host build
pnpm start --dry=json
```

실제 실행 명령은 `pnpm start`입니다. Nest는 `dist/main.js`, Next는 [별도 빌드 출력](#dev-output-001), FastAPI는 `server.server:app`을 사용합니다. BFF는 `NODE_ENV=production`으로 시작하며 운영 설정은 `APP_ENV=prod`를 확인합니다. FastAPI는 `ENV_PROFILE=production`과 외부 서비스 설정을 별도로 지정합니다. Studio와 개발용 Remote는 포함하지 않습니다.

**운영자가 직접 확인할 순서**

1. **전환 전**. 직전 정상 SHA, 배포 산출물과 실행 설정 버전, 배포 도구의 이전 릴리스 선택 방법, 트래픽 전환 권한을 기록합니다. [게스트 설정](#rc-auth-001)과 도메인을 유지합니다. PostgreSQL·Neo4j·Supabase와 [공유 SQLite](../../1-fe-host/src/_app/api/research-canvas-shares/store.ts)의 백업 시각과 복원 가능 여부를 확인합니다. `RESEARCH_CANVAS_SHARES_DB`는 릴리스 밖의 지속 가능한 쓰기 경로를 지정하고 SQLite는 WAL을 고려한 일관된 백업을 사용합니다.
2. **정지 조건**. [Nest 자동 마이그레이션](../../2-bff-apps/src/app.module.ts), FastAPI 스키마와 이전 앱의 호환성이 불명확하면 새 프로세스 기동 전에 멈춥니다. [다중 worker](#lg-oss-multi-001) 전환 전에는 새 작업 접수를 멈추고 기존 실행을 비웁니다. 이관 옵션 `FASTAPI_ENABLE_LEGACY_MIGRATION`은 기존 스냅샷을 제거할 수 있어 일반 기동·복구에 사용하지 않습니다.
3. **소량 트래픽에서 검증**. 외부에는 Host의 허용 경로만 공개합니다. [프록시 접근 검사](../../1-fe-host/src/_app/api/graph-access.ts)는 모든 상위 API에 동일한 인증을 적용하지 않습니다. 외부 라우팅과 접근 정책을 별도로 확인합니다. 내부에서 상태·DB·실행 버전을 확인하고 실제 도메인에서는 캔버스 진입, 비로그인 개인 목록 401, 검증 계정의 기존 문서와 공개 링크 읽기를 확인합니다. 개발 전용 화면의 404는 예상 동작입니다.
4. **실패 시**. 5xx 증가, 권한 이상, 저장 내용 불일치 또는 대기 작업 정체가 나타나면 전환을 멈추고 시간·버전·로그를 보존합니다. DB가 양쪽 버전과 호환되면 배포 도구에서 이전 산출물과 설정을 함께 선택하고 트래픽을 되돌립니다. 비호환이면 쓰기를 중지하고 현재 데이터도 보존합니다. 격리 DB에 백업을 복원해 이전 앱으로 검증하고, 백업 이후 쓰기 손실과 재처리 대상을 확인한 뒤 전환합니다. 코드 복귀가 DB 변경까지 취소하지는 않습니다.
5. **복구 종료**. 3단계를 반복하고 기존 문서·공유·실행 대기열과 오류율을 이전 정상 상태와 대조합니다. 불명확한 작업은 중복 실행하지 마세요. 복구 도구나 권한이 없으면 전환을 보류하고 담당자와 복원 경로를 먼저 확보합니다.

<a id="validation"></a>

## 10. 검증과 장애 대응

**RC-HISTORY-001 · 2026-12-14 열람 순서와 로딩**. §4의 작업본을 읽을 때마다 목록 맨 위로 옮기던 처리와 불러오는 동안 시작 화면이 나타나던 문제를 수정했습니다. Playwright MCP에서 지연 응답 중 홈과 상단 메뉴 0개, 열람 전후 동일 순서를 확인했습니다. Chromium 4건(추가 대화 후 이동, 모바일, 직접 링크, 신규 생성 실패), Storybook 6건, 목록 단위 3건, Host 단위 16건, 모의 서버 Bruno 7건과 Host lint, 생성물·기존 보고서를 제외한 타입 검사가 통과했습니다. 전용 브라우저와 검증 서버를 종료했습니다. 수동 저장 후 인덱스 기록만 실패하면 다음 조회에서 그 리비전을 새 턴으로 판단할 수 있습니다.

**RC-HISTORY-001 · 2026-12-14**. §4의 이전 대화를 바로 열 수 있도록 사이드바와 저장 목록을 연결하고 전체 목록 조회를 페이지 단위로 바꿨습니다. Chromium `research-canvas-sidebar-history.spec.ts` 2건에서 데스크톱 스크롤과 대화 복원, 모바일 재시도와 메뉴 닫기를 확인했습니다. Storybook 5건과 Playwright MCP의 21번째 기록 선택, [Bruno 검사](../../1-fe-host/tests/bruno-research-canvas-history/README.md) 4건이 통과했습니다. API 검사는 격리된 인증·DB 모의 서버를 사용했습니다. Host lint와 생성물 제외 타입 검사는 통과했고 전체 타입 검사에는 기존 `llm-e2e/reports/runs/graph-dec13-followup`의 오류 19건이 남습니다. 전용 브라우저와 서버를 종료하고 포트 해제를 확인했습니다.

**RC-ENTRY-001 · 2026-12-14**. §4 시작 화면에서 분류와 주제 목록을 감싸던 두 펼침 단계를 제거했습니다. Storybook 5건과 Chromium E2E 1건에서 모바일 표시, 분류별 펼침, 주제 선택 후 전송 전 편집을 확인했습니다. lint와 보고서 제외 타입 검사가 통과했습니다. 전체 타입 검사에는 graph-dec13-followup 임시 테스트 3개의 fixture 오류가 남았습니다.

**HOST-NAV-001 · 2026-12-14**. §1에서 같은 경로의 작업본이 화면에 남는 문제를 해결하도록 사이드바 링크를 편집기의 홈 이동 처리와 연결했습니다. 저장 중 이동 제한을 유지합니다. Playwright MCP로 작업본 주소와 편집 화면 초기화를 확인했습니다. Chromium 1440·390px에서 홈 이동과 저장본 다시 열기 2건, 사이드바 Storybook 4건과 변경 파일 ESLint가 통과했습니다. 전용 탭과 서버를 닫고 46225·46226 포트 해제를 확인했습니다.

**RC-DRAFT-001 · 2026-12-13 실행 안내**. §4에서 실행 중 중복 안내를 제거했습니다. Chromium에서 실행 안내 표시 시 본문 시작점이 1440px 화면에서 약 38.4px 내려가고 390px에서는 움직이지 않았습니다. Storybook 6건과 Playwright 3건으로 작업 메뉴·실행 잠금과 해제·조회 오류 복구를 확인했습니다. 잠금 해제 후 블록 도구는 호버 후 선택하도록 테스트를 갱신했습니다. Host lint는 기존 이미지 경고 1건과 함께 통과했습니다.

**RC-DRAFT-001 · 2026-12-13**. §4에서 긴 문서를 읽을 때 제목과 작업 메뉴가 사라지지 않도록 작업 패널의 스크롤을 본문으로 옮겼습니다. Playwright MCP에서 1440·390px 모두 패널 스크롤 위치와 제목의 상단 좌표가 0으로 유지되고 본문만 이동했습니다. Chromium에서 헤더·너비·모바일 초점·읽기 위치 복원 4건과 변경 파일 ESLint가 통과했습니다. 전용 탭과 서버를 닫고 46215·46216 포트 해제를 확인했습니다.

**RC-DRAFT-001 · 2026-12-13 블록 도구 위치**. §4의 이동·고정·삭제 도구를 왼쪽 위로 통일했습니다. Storybook 11건으로 Col·Row·Grid·Card·Chart·Table의 위치와 첫 버튼 조작을 확인했습니다. Playwright 그리드·중첩 드래그 14건과 Host lint 통과(기존 이미지 경고 1건).

**FE-FONT-001 · 2026-12-13**. §3의 공통 글꼴이 독립 앱과 Canvas 차트에도 적용되도록 글꼴 정의와 로딩 경로를 통합했습니다. Chromium Storybook 12건, `pnpm -C 1-fe-host test:e2e --project=chromium typography.spec.ts remotes.spec.ts --timeout=60000 --workers=1` 4건이 통과했습니다. 리서치 캔버스 제목·입력창, SVG, 두 금융 차트의 실제 그리기 글꼴, Host 내 Remote를 검사했습니다. 독립 실행 두 앱에서 WOFF2 로딩과 각각의 `pnpm build`도 확인했습니다. 변경 파일 ESLint 통과. Host 전체 타입 검사에는 기존 graph-dec13-followup 검증 스크립트 오류 19건이 남고 해당 폴더 제외 시 통과했습니다.

**OPENUI-SVG-001 · 2026-12-13**. §5의 도형 예제를 현재 테마에 맞추고 모델용 팔레트 사용 예제 2개를 추가했습니다. Storybook에서 Explorer와 다크 갤러리 2건을 통과하고 Chromium에서 도형 10종의 20개 예제 모두에 실제 계열·방향색 변수가 적용되는지 확인했습니다. 드래그 배지 검사, Host 16건, 예제·카탈로그 단위 검사 80건, 68개 컴포넌트의 FE·Python 생성물 동기화와 lint 통과(기존 이미지 경고 1건). 실모델의 색상 선택 빈도는 평가하지 않았습니다.

**RC-DROP-001 · 2026-12-13**. §4에서 직접 그룹을 만들지 않고도 블록을 나란히 놓고 다시 쌓을 수 있게 했습니다. 반복 편집으로 빈 그룹이 남지 않도록 이동·삭제와 자동 그룹 정리를 한 번에 처리합니다. Host 캔버스 모델 Vitest 114건, Block Controls Storybook 11건, Chromium 그리드·중첩 이동 14건이 통과했습니다. Playwright MCP에서 좌우 배치, 세로 전환과 삭제 후 너비 복구를 확인했고, [드롭 E2E](../../1-fe-host/tests/e2e/research-canvas-nested-drag.spec.ts)는 테스트용 작업본 저장소에서 한 번의 저장과 새로고침 복원을 검증합니다. Host lint는 기존 이미지 경고 1건으로 통과했습니다. 전체 타입 검사는 기존 `llm-e2e/reports/runs/graph-dec13-followup`의 임시 테스트 3개에서 실패했고, 보고서 제외 검사는 통과했습니다. 전용 탭과 검증 서버를 닫고 포트 46174–46176 해제를 확인했습니다.

**RC-CHAT-UI-001 · 2026-12-13**. §4에서 제목 행과 입력 폼의 중복 테두리를 제거했습니다. 시작·입력 Storybook 5건과 Chromium E2E 6건이 통과했습니다. 224px 대화 폭, 모바일 전환과 사이드바 위치, 참조 선택·해제, 저장 후 복원을 확인했습니다. lint 및 보고서 제외 타입 검사는 통과했고 전체 타입 검사에는 graph-dec13-followup 임시 테스트 파일의 fixture 오류가 남았습니다.

**OPENUI-DOM-001 · 2026-12-13**. §5의 컴포넌트를 개발자 도구에서 식별하도록 등록 이름을 추가했습니다. Host Storybook(46129)에서 Chromium 40건이 통과했습니다. 종목 검색 검사의 차트 이름을 현재 번역에 맞추고 루트 속성도 확인했습니다. Playwright MCP에서 중첩된 HTML·SVG 요소 12개의 태그와 등록 이름을 대조했습니다. 변경 파일 ESLint 오류는 없으며 기존 media.tsx의 img 경고 1건과 Host typecheck의 graph-dec13-followup 보고서 오류 19건이 남았습니다. 해당 보고서 폴더를 제외한 타입 검사는 통과했습니다.

**OPENUI-COLOR-002 · 2026-12-13 차트 팔레트**. §5 Colors의 차트 관련 세 그룹을 한 항목으로 통합했습니다. 320·390·1024·1280·1500px에서 16개 이름과 HEX 값의 줄바꿈 및 가로 넘침이 없음을 확인했습니다. Catalog Storybook 9건이 통과했고 일괄 실행 중 브라우저 연결이 끊긴 Drop Containers와 Draggable Blocks는 별도 Storybook에서 Card와 FinancialChartSummary까지 확인했습니다. Playwright 테마 전환 1건 및 Host lint 통과(기존 이미지 경고 1건).

**RC-COPY-001 · 2026-12-13**. §4 캔버스 작업에 전체 코드 복사를 추가했습니다. Storybook 2건, Chromium E2E 3건과 Playwright MCP에서 메뉴 활성화, 단일 블록 선택 후 전체 문서 일치, 권한 거부 시 수동 복사와 헤더 배치를 확인했습니다. 브라우저 클립보드는 테스트 대역으로 검증했습니다. lint와 보고서 제외 타입 검사가 통과했고 전체 타입 검사에는 graph-dec13-followup 임시 테스트 3개의 fixture 오류가 남았습니다.

**RC-DRAFT-001 · 2026-12-13**. §4 블록의 중복 근거 상세를 제거했습니다. Grid Storybook 10건과 Chromium E2E 2건에서 출처 링크, 기준일, 발행 데이터 보존을 확인했습니다. 기간 테스트는 폐기된 선택 상자 대신 새로고침으로 복원된 화면을 검사합니다. lint와 보고서 제외 타입 검사는 통과했고 전체 타입 검사에는 graph-dec13-followup 임시 테스트 오류가 남았습니다.

**RC-DRAFT-001 · 2026-12-13 블록 경계와 핸들**. §4의 선택선 중복과 카드 모서리 차이를 정리하고 드롭 컨테이너 도구를 왼쪽에 배치했습니다. 좁은 여백에서 사이드바가 드롭을 가로채던 문제는 블록 이동 중에만 사이드바 조절 영역을 비활성화해 해결했습니다. Storybook 22건에서 컨테이너 3종과 카드 위치, 안쪽 반경, 중첩 초점을 확인했습니다. Playwright 그리드·중첩 드래그 11건에서 호버와 선택, 단일 드롭 경계, 여백 드롭과 저장·복원을 확인했습니다. Host lint는 기존 이미지 경고 1건과 함께 통과했습니다.

**OPENUI-CATALOG-SYNC-001 · 2026-12-13**. §5의 중간 홈과 중복 테마 메뉴를 제거했습니다. Host Storybook(46129)에서 Catalog 11건과 Gallery 1건이 통과했습니다. Playwright MCP로 상단 여백과 탭 이동을 확인했습니다. `pnpm -C 1-fe-host test:e2e --project=chromium generative-ui.spec.ts --timeout=60000` 3건에서 기존 주소 이동, 갤러리 링크, 검색·편집 및 Colors 탭의 Host 테마 전환을 검증했습니다. 변경 파일 ESLint도 통과했습니다.

**OPENUI-COLOR-002 · 2026-12-13**. §5 Colors에서 중복된 상태·장식 그룹을 제거하고 차트 계열과 방향색을 교체했습니다. Storybook Chromium에서 Catalog Colors 및 DarkColors 2건과 ChartPalette 3건을 통과했습니다. 밝은 테마의 파스텔 6색, 검색, 8개 계열과 방향색의 대비를 확인하고 서버와 브라우저를 종료했습니다. lint와 보고서 제외 타입 검사는 통과했습니다. 전체 타입 검사는 기존 graph-dec13-followup 보고서의 테스트 3개에서 fixture 경로 오류가 남았습니다.

**OPENUI-COLOR-001 · 2026-12-13**. §5의 여섯 컴포넌트가 테마 밖 색을 받지 않도록 스키마와 렌더러를 함께 제한하고 갤러리와 생성 명세를 동기화했습니다. Host 테스트 16건, generative-ui 217건, Storybook Vitest Color·Gallery 2건, lint(기존 이미지 경고 1건), openui:check가 통과했습니다. Catalog의 Vitest 브라우저 연결이 끊겨 별도 Storybook(46397)에서 Playwright Chromium으로 Catalog 11건과 Color 1건의 성공을 확인하고 브라우저와 서버를 종료했습니다. 전체 타입 검사는 `llm-e2e/reports/runs/graph-dec13-followup`의 임시 테스트 3개에서 fixture 경로 오류가 남았고 `llm-e2e/reports`를 제외한 검사는 통과했습니다.

**OPENUI-CATALOG-SYNC-001 · 2026-12-13**. §5의 색상 변경이 리서치 캔버스 전체 배경에 영향을 준 문제를 해결하기 위해 Host 테마를 복원하고 OpenUI 전용 색상을 분리했습니다. Playwright Chromium에서 Storybook(46129) Catalog 11건과 ChartPalette 3건을 통과했습니다. 1440px 밝은 화면과 390px 어두운 화면, Playwright MCP의 HEX 복사와 탭 이동을 확인했습니다. Host `pnpm test:e2e --project=chromium generative-ui.spec.ts -g 'Colors keeps|Catalog search' --timeout=60000` 2건과 변경 파일 ESLint가 통과했습니다. 전체 typecheck는 기존 `llm-e2e/reports/runs/graph-dec13-followup`의 오류 19건이 남았고 해당 폴더를 제외한 검사는 통과했습니다.

**RC-DRAFT-001 · 2026-12-13 작업 영역**. §4의 캔버스 여백과 대화 최소 폭을 줄여 넓은 화면에서 작업본에 더 많은 공간을 배정할 수 있습니다. Playwright 3건에서 1440px 화면의 좌우 여백 12px, 224px까지 분할선 이동, 입력과 보내기 버튼 노출, 가로 넘침 방지와 더블클릭 초기화, 320·390px 헤더 및 모바일 전환을 확인했습니다. Storybook 입력창·블록 12건과 Host lint가 통과했습니다. 기존 이미지 경고 1건은 남았습니다.

**RC-DRAFT-001 · 2026-12-13 블록 도구**. §4 편집 경계에서 호버 도구에 남던 상단 28px와 제목 왼쪽 여백을 제거했습니다. Storybook 9건과 Playwright 그리드 8건이 통과했습니다. 새로고침 검사는 복원된 문서를 직접 확인합니다. 1280px 화면의 예제 본문 너비는 호버 전후 1182px로 같고 카드 높이는 117px에서 89px로 줄었습니다. 390px 터치 환경에서는 도구가 별도 줄에 표시됐습니다. Host lint는 기존 이미지 경고 1건과 함께 통과했습니다.

**OPENUI-CATALOG-SYNC-001 · 2026-12-13**. §5에서 항목 정보를 클릭 없이 읽도록 사용법 토글을 제거했습니다. Host Storybook(46129)에서 Playwright Chromium으로 TradingViewChart, ResearchCanvas, DropContainers가 통과했습니다. 설명·시그니처·참고 사항의 상시 표시와 코드 편집기 접힘을 확인했고 360px에서 가로 넘침이 없었습니다. 변경 파일 ESLint도 통과했습니다.

**OPENUI-CATALOG-SYNC-001 · 2026-12-13**. §5 Library Explorer에서 반복되는 안내를 줄이고 실행 결과를 먼저 표시했습니다. Playwright Chromium에서 Host Storybook Catalog 9건(46129), 360px 차트 화면 가로 넘침 검사와 `pnpm -C 1-fe-host test:e2e --project=chromium generative-ui.spec.ts -g 'Catalog search'` 1건이 통과했습니다. 변경 파일 ESLint 통과. Host 전체 typecheck는 `llm-e2e/reports/runs/graph-dec13-followup` 안의 검증 스크립트 3개에서 fixture 경로와 암시적 any 오류 19건이 남습니다. 해당 폴더만 제외한 TypeScript 검사에서는 오류가 없었습니다.

**OPENUI-CATALOG-SYNC-001 · 2026-12-13**. 드롭 가능한 항목을 분류명으로 식별하도록 §5의 탐색 목록만 나눴습니다. Host Storybook(46129)에서 Playwright Chromium으로 Catalog의 DropContainers, DraggableBlocks, EmptySearchRecovery를 실행해 네 그룹의 구성, 드래그·드롭 표시와 검색 복구를 확인했습니다. 변경 파일 ESLint도 통과했습니다.

**RC-DRAFT-001 / OPENUI-CATALOG-SYNC-001 · 2026-12-13**. 캔버스 상단의 중복을 줄이고 목록에서 블록 기능을 구별하도록 §4 편집 화면과 §5 Library Explorer를 갱신했습니다. Playwright 17건에서 320·390·1440px의 긴 제목과 헤더 높이(52px 이하), 메뉴 이동·저장 충돌·공유·인쇄·재접속 등을 확인했습니다. 홈 Storybook 2건과 변경 파일 ESLint가 통과했습니다. 카탈로그의 드래그 12개와 드롭 3개는 두 테마에서 배지 색과 일치했습니다. 카탈로그 Vitest 7건이 통과했고 브라우저 연결이 끊긴 Drop Containers와 Draggable Blocks는 Storybook에서 직접 실행해 확인했습니다. Host 타입 검사는 기존 llm-e2e/reports의 fixture 참조 오류 등으로 실패했고 해당 출력 폴더를 제외하면 통과했습니다.

**OPENUI-GALLERY-001 · 2026-12-13**. Storybook에서 금융 예제 8개와 그룹 전환을 확인했습니다. Playwright로 375px·1280px에서 다섯 그룹과 마지막 예제 선택, 모바일 다크 테마에서 선택 항목 복원을 확인했습니다. Host lint 통과. 전체 타입 검사는 기존 llm-e2e/reports 내 테스트의 모듈·타입 오류로 실패했고 해당 폴더만 제외하면 통과합니다.

**RC-SERIES-003 · 2026-12-13 22:13 KST**. #19의 종전 공통 33개월 표시를 수정했다. 격리 그래프 실제 조회와 별도로 받은 FRED CSV 4종으로 2023-12~2026-11 양쪽 36개 월의 변화율 276개와 결측 12개를 대조했다. 단일 페이지 Playwright에서 격리 저장 초안의 표 36행, 전환, 선 분리, 출처, 재접속 복원과 접기를 확인했다. Python 643건, 고정 47문항 527개 검사(기존 512개 포함), 변형 142개 통과. Pyright 기존 645건 유지, 변경 파일 진단과 아키텍처 신규 위반 없음. 종합 점수는 미판정이다. 증거는 로컬 graph-dec13-calendar에 보관하며 QA19에 해당 selected/cases/19/draft.json 절대경로를 설정하여 research-canvas-monthly.spec.ts를 재생한다.


**RC-QA-004 · 2026-12-13 22:02 KST**. 주제별 상위 근거를 일반 문장으로 강제 교체하지 않는다. 공시의 데이터센터·제품 열거와 AI 용도를 같은 절에서 대조하고 약어 Pte. Ltd. 등은 분리하지 않는다. 단순 병렬·부정·다른 문장과 명시적 용도를 구별하며 제품 용도를 거래로 추론하지 않는다. 격리 재실행 #8에서 AI 문맥 전력·냉각 각 3행, #9에서 8-K 부속서 개발 협업과 익명 고객을 확인했다. 12행 11개 원문에 대해 관련 검사 35개 통과. Python 대상 636건, Pyright 기존 645건, 아키텍처 신규 위반 0건. 저장본은 소급 변경하지 않는다.


**RC-QA-004 · 2026-12-13 21:58 KST 후속 검증**. 두 번째 격리 검증 Python 626건 통과(기존 경고 2건), Pyright 기존 645건, 아키텍처 신규 위반 0건. Host 타입 검사·대상 ESLint·라벨 4건·진입/시세 4건 통과. 저장 초안 단일 페이지 검증에서 #12 일봉→주봉(개발 API에서도 마지막 주 81,076,579주), #26·29·34~38 계산·차트·종목·주기·금리·지도·메모 및 #48 재계산을 확인했다. 초기 컴파일 시간 초과와 마커 선택자, 표시 소수 자리 예상치를 수정해 재검증했다.

- 고정 47건 512개 검사 일치(기존 195개 포함). 네 축 미판정은 29→12→11건이다. 수치 중심 36건은 보관된 근거 검토와 계산을 포함해 축별 판정이 있다. 나머지 11건은 네 축을 임의 통과 처리하지 않고 scopes로 분리한다. #5·23 정성 근거와 #26·29·34·35·38 가정 및 #36·37 조회 동작을 해당 범위에서 확인했다. #8·9는 대체 공시만 검증하여 부분 충족으로 남긴다. 최신 두 그래프 실제 재실행의 각 6행에서 원문·기업·시점 등을 35개 항목으로 대조했다. 저장 색인, 모든 공급 관계, 정성 논증 전체 및 Pro 동등성은 미검증이다. #48~55 속성 검사 142개는 고정 문항 집계와 분리한다.


**RC-QA-004 · 2026-12-13**. 격리 Python 572건 통과, Pyright 기존 645건 유지. Host 타입 검사 및 단일 페이지 진입·재시도 3건, 실캡처 초안 8건의 격리 렌더·재계산, Bruno 계산 2건 통과. 사용자 웹 검수에서 11개 SEC 발췌와 지연안 재계산·복원 확인. 원래 색인은 구성하지 않았다.

- 3-langgraph-fast/tests/canvas_quality 기준 collect_sources.py <refs> 및 graph_checks.py <captures> <refs>로 별도 원자료를 확보한다. 같은 시점의 자료를 보관하고 quality.py --capture <원본> --rerun <선택재실행> --sources <refs> --review <검토JSON>으로 재생한다. 검토는 응답 해시와 추가 검산 결과 해시에 연결한다. 이후 시점 재조회는 독립 회차로 관리한다.
- 로컬 graph-dec13-followup에서 고정 47건 중 기존 검사 195개 포함 438개 일치. 과거 미통과 18·21·22·24·25·30·31·44와 강화 기준에서 추가로 걸린 과거본 7건을 보존했다. 수치·단위·기간·출처 미판정 29→12건(5·8·9·12·23·26·29·34~38). 정성·예제·동적 패널은 발췌·바인딩·산술 등 관찰 범위만 판정한다. #19는 공통 33개 월 검산이며 36개월 충족 판정은 별개다. --suite variants 48~55는 142개 속성 검사, 일부 재구성 입력 포함. 모든 평가 차원에 대한 판정이 없어 총점과 목표 달성은 유보하고 재생 명령은 비영 종료한다.


**RC-FILING-004 · 2026-12-13 표시 검증**. Host 차트 범례·관측값 표·SEC 표의 정적 렌더링 3건과 타입 검사 통과. 새 탭 금지에 따라 브라우저·Storybook 실화면 검수는 제외했다.

**RC-FILING-004 / RC-QA-003 · 2026-12-13 기본 소개 실측**. 격리 그래프에서 같은 gpt-6.1-terra로 전후 각 1회씩 순차 실행했다. 입력은 캐시 적중분을 포함하고 총량은 입력과 출력의 합이다. 캐시 상태는 통제하지 않았다.

| 문항 | 입력 | 캐시 적중 | 출력 | 합계 | 도구 활동 | 모델 응답 | 초 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 기본 소개 #1 | 143541→1759 | 116736→0 | 2147→281 | 145688→2040 | 8→4 | 11→1 | 57.394→9.193 |
| 명시적 3개년 #3 | 153883→154066 | 90880→115712 | 2472→2859 | 156355→156925 | 8→8 | 12→12 | 69.431→75.033 |

두 문항 모두 전후 3개년 매출·영업이익·영업이익률과 최근 분기 수치가 일치했다. 실제 생성 문서를 단일 headless Playwright MCP에서 인증·저장 대역으로 열고 새로고침 후 표·차트·SEC 링크 유지를 확인했다. 임시 서버와 브라우저는 종료했다. Python 501건, 오프라인 47+3건 통과. 아키텍처 신규 위반 0건, Pyright 기존 오류 645건 유지. 두 문항만 교체한 47건 재판정에서 자동 검사 195건 통과. 수치·단위·기간·출처 네 항목의 종합 판정 미완료 29건과 전체 품질 평균은 미확정이다. 격리 측정 자료는 로컬 llm-e2e/reports/runs/graph-dec13-perf에 보관한다.

**RC-FILING-004 / RC-CASH-001 / RC-SERIES-003 / RC-VALUATION-001 · 2026-12-13 후속 검증**. Python 492건, 오프라인 고정 47건과 일반화 3건 통과. Pyright 오류 645건으로 기존 수와 같다. 격리 그래프에서 기업 소개, 순이익, 시장 기대와 물가 확률, 구리, 무효 DDM, 현금흐름 세 사례를 검사했다. 단일 headless Playwright MCP와 실제 계산 API에서 DDM 할인율 9%의 발산 차단, 12% 변경 후 165 USD/주, 재접속 유지까지 확인했다. 인증과 저장은 테스트 대역이다. 검증용 서버와 브라우저를 닫고 포트 해제를 확인했다. 고정 47건의 최신 캡처 재판정은 자동 검사 195건 통과, 수치 종합 미판정 29건이다. 화면 전수 평가는 별도이며 자동 검사만으로 전체 평균을 내지 않는다.

**RC-CASH-001 / RC-ENTRY-001 / RC-SERIES-003 / RC-QA-003 · 2026-12-13**. Python 대상 485건, Host 캔버스 111건, 진입·복귀 Playwright 7건 통과. Host 타입·lint 통과, 기존 이미지 경고 1건. Python 아키텍처 신규 위반 0건, Pyright 기존 645건과 동일하다. 한 페이지의 headless Playwright MCP로 격리한 실제 생성 문서의 계산기 변경·복원과 시계열·낙폭 6건의 재열기를 확인했다. 인증·저장은 대역, 가치평가 조회는 실제 FastAPI다. 임시 포트 32973~32975를 해제했다.

[평가 실행 절차](../../1-fe-host/llm-e2e/README.md)로 고정 47건과 별도 3건을 오프라인 검산했다. 메모리 그래프 47건 중 최초 CFTC 합성 시간 초과 1건, 수정한 7건 재실행 후 자동 검사 187건 통과. 첫 시도는 신규 형식·행 수 조건을 포함해 7건이 검사에 걸렸다. 화면 전체와 29건의 수치 검증이 남아 평균 90점과 치명 오류 0건은 미확정이다. 한 차례의 동일 기업 질문에서 68.27초·12회에서 20.22초·묶음 1회로 단축됐다. 네트워크·캐시 상태는 통제하지 않았고 이 비교의 토큰은 미측정이다.

**RC-EVIDENCE-002 / RC-SEC-002 / RC-VALUATION-001 검증 · 2026-12-13**. Python 대상 467건, Host Node 16건·캔버스 111건, Storybook 표 5건·RSI 2건, Bruno FCFF·주봉과 SEC 픽스처가 통과했습니다. 실제 모델·시세·공시와 격리한 게스트 환경에서 생성 결과 및 화면을 대조했습니다. 13주 사례의 첫 수집은 빈 작업본이어서 답변 대기 조건을 보강하고 재검증했습니다. 금리 차트 3개, 글로벌 자산 3개, 물가 전환·원가 비교, 주봉·RSI·볼린저·ATR, 다섯 계산기와 EPS 변경을 확인했습니다. 개발 화면 초기 렌더링 경고가 간헐적으로 있었습니다. Host 타입·린트 및 그래프 경계 검사는 통과했습니다. 전체 Python Ruff 125건·Pyright 645건이 남아 있으며 변경 전 126건·661건과 대조한 신규 진단은 없습니다. 전체 실모델 문항을 재실행한 결과는 아닙니다.

**인수인계 리허설 · 2026-12-13**. 기존 2980~2983 리스너를 보존하고 Compose 구성·상태, PostgreSQL 준비와 호스트 포트 2972, OAuth 2890의 상태, FastAPI 단일 worker와 DB 준비, Host 경유 응답, 무인증 개인 목록 401을 확인했습니다. 실제 로컬 SEC 데이터로 Playwright 브라우저에서 AAPL 검색 응답을 한 번만 503으로 대체해 이전 행이 사라지는 것을 보았습니다. 차단 해제 후 재시도 200과 공시 표를 확인했습니다. [격리 검사](#maintain-sec)에서 Host 단위 16건, SEC Storybook 16건, Chromium 9건, 린트·타입 검사가 통과했습니다.

**관찰된 장애**. 리허설 종료 점검에서 `/health/postgres`가 한 번 500을 반환했습니다. FastAPI 로그에서 연결이 예상치 않게 종료된 것을 확인했습니다. 컨테이너는 계속 실행 중이었고 재시작 없이 후속 6회가 모두 200·ready였습니다. 최초 연결 종료 원인과 장시간 유휴 후 재발 여부는 미확인입니다.

**확인 범위**. 루트 `node --test scripts/*.test.mjs` 12건과 문서 뷰어의 운영 절 이동을 확인했습니다. 전용 브라우저와 서버를 닫고 기존 리스너를 유지했습니다. `pnpm dev --dry=json`과 `pnpm start --dry=json`으로 대상 세 앱을, `uv sync --frozen --dry-run`으로 기존 환경을 확인했습니다. 새 DB 생성·전체 콜드 부팅, 외부 모델 호출·게스트 신규 가입, 운영 접근 권한·배포·백업 복원은 이번 리허설에서 확인하지 않았습니다. 아래의 다른 검증 결과는 각 기능의 별도 기록입니다.

**OpenUI 모델 비교 실험**. 원본 런북의 ‘실험 실행기’와 ‘액션 워크벤치 문항’ 링크는 과거 파일을 가리킵니다. 프로젝트 루트에서 다음 명령으로 당시 실행기와 입력을 현재 작업본 밖에 복원할 수 있습니다. 정기 회귀 검증은 [리서치 캔버스 LLM 가이드](../../1-fe-host/llm-e2e/README.md)를 따릅니다.

```sh
experiment_dir="$(mktemp -d)"
git archive 56e1066f -- 3-langgraph-fast/scripts/openui-model-benchmark | tar -x -C "$experiment_dir"
echo "$experiment_dir"
```

| 변경 | 실행할 검증 |
| --- | --- |
| **VAL-API-001** · 경로·인증·오류·데이터 계약 | 커밋된 Bruno collection으로 소유한 서버에 실제 HTTP 요청을 보내고 정상·경계 응답 및 저장 뒤 조회를 확인합니다. FastAPI는 `pnpm -C 3-langgraph-fast test:api:smoke` 또는 관련 collection, BFF는 `2-bff-apps/bruno-api-tests/`의 시나리오를 사용합니다. [Bruno 스킬](../../../../.agentic-playbook-rc/apb-bruno-api-tests/SKILL.md) |
| **VAL-VIEW-001** · 순수 View | `pnpm -C 1-fe-host storybook`(6006)에서 실제 story를 열어 로딩·오류·빈 상태와 해당 키보드·클릭 동작을 확인합니다. `pnpm -C 1-fe-host exec vitest run --project storybook <story>`로 회귀를 실행합니다. |
| **VAL-BROWSER-001** · 업무 동작 | Playwright MCP 또는 Chrome DevTools MCP에서 실제 클릭·입력·이동과 새로고침 뒤 상태를 확인합니다. 실패·경계 흐름, 콘솔, 네트워크도 확인합니다. `pnpm -C 1-fe-host test:e2e <spec>`은 반복 검증에 사용합니다. |
| 문서 · 정적 자료 | 링크·앵커, 이동한 HTML의 리소스 경로, 구조, diff를 확인합니다. |

**WORKSPACE-SCRIPTS-001 검증**. `pnpm test --force --continue`로 루트 12건, Host 11건, BFF 58건, FastAPI 1,576건, 프록시 21건이 통과했습니다. 기본 실행에서 FastAPI 25건을 건너뛰었고 경고 288건이 남았습니다. 실제 운영 서비스와 외부 API 실행은 포함하지 않습니다.

**RC-STREAM-001 검증** · Host 빌드·타입·lint(기존 이미지 경고 1건), Node 16건, 캔버스 단위 108건, FastAPI 29건이 통과했습니다. Chromium 최초 실행에서 모바일 입력 잠금 검사 1건이 시간 초과됐고 전체 재실행은 19건 모두 통과했습니다. 격리한 Next.js와 메모리 FastAPI에서 이벤트 2번 이후 연결을 끊고 3번부터 수신했습니다. 탭을 닫고 같은 세션에서 작업본을 연 뒤 새로고침했을 때 질문 전송 1회, 동일 실행 재구독 2회와 최종 답변을 확인했습니다. Playwright MCP로 재진입 후 취소 버튼과 답변도 확인했습니다. Auth·PostgREST 및 지연된 AGY 응답은 테스트 대역을 사용했습니다. 실제 모델·운영 DB와 서버 재시작은 검증 범위에서 제외했습니다.

**RC-AUTH-001 검증** · 프로젝트 DB에 소유권 SQL을 적용했습니다. 트랜잭션에서 두 사용자 생성과 프로필 자동 등록, 본인 조회, 타인 스레드 조회·삭제 차단, 직접 등록 금지를 검증하고 테스트 데이터는 롤백했습니다. Host 빌드·타입·lint(기존 이미지 경고 1건), Node 16건, 캔버스 단위 102건, Storybook 홈 2건, Bruno 35건, Playwright 15건이 통과했습니다. 격리된 Playwright MCP에서 게스트 진입도 확인했습니다. 브라우저 및 HTTP 검증은 테스트용 Auth·PostgREST와 격리한 FastAPI를 사용했습니다.

**RC-AUTH-001 실서비스 검증** · 실제 Supabase Auth·PostgREST 및 격리한 로컬 Host·메모리 FastAPI에서 Playwright의 서로 다른 두 브라우저 컨텍스트로 게스트 가입, 프로필 자동 생성, 새로고침 후 세션 유지를 확인했습니다. 소유자는 스레드 생성과 초안 저장(각 200) 후 새로고침해 저장 목록에서 문서를 다시 열었습니다. 상대 계정의 목록은 비어 있었으며 해당 초안 조회·수정, 스레드 상태 조회, 실행 스트림 시작, 공유 설정 조회는 모두 404였습니다. 작업본 삭제와 두 계정 로그아웃은 204, 로그아웃 후 개인 목록은 401이었습니다. 테스트 계정과 프로필을 정리하고 해당 소유권 행이 남지 않았음을 확인했습니다. FastAPI 재시작 후 복원과 실제 모델 호출은 이 검사에 포함하지 않았습니다.

회귀 시 `pnpm -C 1-fe-host test:e2e --project chromium research-canvas-auth.spec.ts`로 로그인·로그아웃 및 무효 쿠키를 검사합니다. 두 계정 교차 검사는 별도 Host·FastAPI와 인증 설정을 준비하고 `SEC_LIVE_BASE_URL`에 테스트 Host 주소, `CANVAS_AUTH_INTEGRATION=1`을 지정합니다. [Bruno 컬렉션](../../1-fe-host/tests/bruno-research-canvas/collection.bru)은 baseUrl과 별개 임시 세션의 CANVAS_COOKIE·CANVAS_OTHER_COOKIE 환경변수를 사용합니다. 실제 사용자 쿠키를 저장하거나 커밋하지 않습니다.

**AGY-AUTH-001 검증** · 실제 로그인 계정에서 두 패키지의 상태 조회와 로그인 유지 경로를 확인했습니다. [인증 테스트](../../3-langgraph-fast/tests/test_agy_auth.py)와 ACP·런타임·MCP 테스트 22건, 프록시 Bruno 3건이 통과했습니다. 미로그인·재검사·로그인 실패·시간 초과·CLI 누락·ACP 차단은 테스트용 CLI 또는 격리 PATH로 검증했습니다. 실제 계정 로그아웃, 브라우저 재인증, 모델 사용 권한과 한도는 검증하지 않았습니다.

**MCP-DEBUG-001 검증** · [독립 실행 테스트](../../3-langgraph-fast/tests/test_debug_canvas_mcp.py)와 기존 ACP·런타임·MCP 테스트 14건을 통과했습니다. 기본 질문의 독립 서버에서 MCP 클라이언트로 도구 23개, `canvas_prompt_catalog` 목록 조회, `read_market_closes` 필수 인자 누락 오류 및 종료 후 포트 해제를 확인했습니다. 외부 데이터와 실제 모델 호출은 검증 범위에서 제외했습니다.

**로컬 문서 뷰어**. `node --test scripts/docs-viewer.test.mjs`의 렌더링·검색·파일 제공 3개 테스트 그룹이 통과했습니다. 격리 서버의 Bruno 3건에서 정확한 절 제목 검색, stock 원문 제시, 제공 범위 밖 경로의 404를 확인했습니다. Playwright MCP에서 원본 노트 25개와 통합 문서가 표시됐고, 데스크톱·390px 화면에서 탐색과 PNG 열기를 확인했습니다. [뷰어 실행과 제공 범위](../INDEX.md)

변경에 해당하는 검증을 모두 적용합니다. 실행 전에 요구사항과 예상 결과를 정하고 현재 문서에 재현 명령·실행 범위·남은 제한을 기록합니다. 검증 증거에는 환경, 명령·MCP 도구, 시나리오별 결과와 관련 로그·스크린샷 위치를 남깁니다. 문서에 기록된 이전 검증 결과와 운영 환경의 현재 상태는 구분합니다. fixture·실서비스·실모델 결과를 구분하고 필수 검증이 누락되거나 실패하면 미완료로 보고합니다. 리서치 캔버스의 모델·도구·생성 품질은 실제 입력과 모델 응답을 수집해 미리 확정한 기준으로 판정합니다. [캔버스 LLM 실행 가이드](../../1-fe-host/llm-e2e/README.md)

기본 Host Playwright는 Host 32983과 `.next-e2e`, SEC 응답 및 BFF 미들웨어 32980, 그래프 32982, Remote 32984·32985, 인증 모의 서버 32987를 사용하며 기존 리스너가 있으면 중단합니다. live 검증은 `SEC_LIVE_BASE_URL`·`LLM_E2E_BASE_URL`로 소유한 서버를 지정합니다. `RUN_POSTGRES_TESTS=1 pnpm -C 3-langgraph-fast test`의 DB 통합 검증은 opt-in입니다. `pnpm -C 3-langgraph-fast test:multiworker:api`는 격리 PostgreSQL 16과 독립 OS 프로세스 두 개로 접수·FIFO·중복·취소·lease·fencing·이벤트 복구를 확인합니다. fixture 모델을 사용하며 운영 전환과 기본 10/10 부하 시험은 별도 검증입니다. `(cd 2-bff-apps && pnpm build && node scripts/verify-route-modes.cjs)`는 격리 DB와 실제 Nest에서 로컬·배포의 라우트 노출, Swagger와 CORS를 확인합니다.

**LG-ARCH-001 검증**. `pnpm -C 3-langgraph-fast lint:architecture --graph-layout`는 이전 경로, 디렉터리와 필수 파일, 그래프 간 공개 API 경계, 등록 경로와 심볼을 예외 없이 검사합니다. 위반은 0건입니다. 일반 lint의 첫 단계인 `lint:architecture`는 이 규칙과 계층·구성 요소 의존성을 함께 검사합니다. [기준 목록](../../3-langgraph-fast/scripts/architecture-baseline.txt)에 없는 위반이나 해결 후 남은 예외가 있으면 실패합니다. `--strict`로 확인할 수 있는 138건에는 모델 공급자 이동으로 드러난 직접 인프라 참조, 그래프 내부 의존성과 순환 참조가 포함됩니다. SLAP과 동적 호출은 별도 리뷰 대상입니다.

**회귀 검증 범위**. Host의 OpenUI 카탈로그 68개 동기화와 Storybook의 결측일·중복 제목 기준선, 캔버스 주석 뒤 카드 편집, DCF 동률 차단 및 네 프록시의 압축 응답을 확인했습니다. BFF는 격리 PostgreSQL·Nest에서 공시·기업·모델링·라우트 모드 Bruno 요청 188건을 통과했습니다. 동시 수집, 티커·원문 보존, 할당량 오류 전달, 100만 건 이후 페이지와 64 MiB 응답 경계를 포함합니다.

FastAPI의 선택 PostgreSQL 검사 23건을 격리 DB에서 실행했고 Neo4j 2건은 실행하지 않았습니다. `test:wheel`, Bruno 스모크 3건, [이력 정리와 SSE 검사](../../3-langgraph-fast/bruno-api-tests/README.md)의 메모리·PostgreSQL 각 10건, `test:multiworker:api` 14항목이 통과했습니다. 패키지 전체 Ruff 126건과 Pyright 661건은 미해결입니다. 변경 직전의 130건·662건과 비교해 신규 진단은 없습니다. 실제 모델 품질과 운영 DB는 검증 범위에서 제외했습니다.

Host 브라우저 검사는 변경 파일을 분리한 검증본에서 `CANVAS_DRAG_BENCHMARK=1 pnpm -C 1-fe-host test:e2e --workers=3 --timeout=60000`으로 119건을 통과했습니다. 첫 채팅 경로 이동이 10초를 초과한 1건은 `--last-failed --workers=1`로 재실행해 4.8초에 통과했습니다. 실제 SEC·모델 2건과 외부 데이터 워크북 7건은 선택 검사로 제외했습니다. 첫 화면 로딩 시간에 따른 간헐적 실패 가능성이 남습니다.

**장애 확인**. Host에서 chunk/manifest 오류가 나면 소유한 개발 프로세스를 종료하고 그 서버의 `.next` 생성 캐시만 격리한 후 다시 시작합니다. 주요 경로의 HTTP 응답과 오류 재발 여부를 봅니다. 인프라에서는 Compose 상태에 이어 DB 연결, Loki `/ready`, Prometheus targets, Grafana datasource를 확인합니다. OAuth는 `pnpm -C infra/2-codex-oauth-proxy test`과 격리 인증 재로드 검사로 파일 변경을, `test:api`·`health-check:sdk`로 실제 upstream 응답을 확인합니다.

<a id="val-cleanup-001"></a>

### VAL-CLEANUP-001 · 검증 자원 정리

성공·실패·중단 모두 정리합니다. 시작 전에 작업이 만든 서버·Chrome·MCP/CDP 연결·컨테이너·프로필과 데이터의 소유권을 기록합니다. 증거를 저장한 뒤 만든 탭·컨텍스트를 닫고 연결을 해제합니다. 전용 Chrome과 서버는 정상 종료를 우선하며, 남은 프로세스는 PID·부모·실행 명령을 대조한 다음 소유한 것만 처리합니다. 공유 MCP와 사용자 브라우저·DB·볼륨은 보존합니다. 작업이 생성한 임시 컨테이너·프로필·데이터는 증거를 보존한 뒤 정리합니다. `ps -p <PID> -o pid,ppid,command`와 `lsof -nP -iTCP:<PORT> -sTCP:LISTEN` 등으로 자식 프로세스와 포트의 잔존을 확인하고, 정리가 확인되지 않으면 항목과 사유를 함께 보고합니다.

<a id="trackers"></a>

## 10. Macro Trackers (금·구리·BTC)

- **진입점**: Host `/trackers` → `/trackers/gold`, `/trackers/copper`, `/trackers/btc`, 브라우저 API `/api/trackers/v1/*`, FastAPI `/trackers/v1/*`(기존 포트 `2981`, `FASTAPI_RUNTIME_API_URL` 재사용).
- **접근 정책**: Host 서버 설정 `TRACKERS_ENABLED=true`일 때만 노출·활성화되며 미설정 시 `404`입니다. `requireTrackerUser()`는 기존 `canvasUser()`(`claims.role === "authenticated"`, 게스트 세션 포함)로 세션을 검증하고 비인증 API 요청은 `401`을 반환합니다. 범용 그래프 프록시(`langgraph`, `fastapi-langgraph`, `langgraph-runtime`)는 `graph-access.ts`에서 `trackers` 경로를 일괄 차단합니다.
- **계층 경계(`ARCH-006`)**: `server/trackers/router.py` → `application/trackers/queries.py` → `domains/trackers/snapshot.py` 순으로만 참조하며 HTTP 요청은 외부 공급자 호출·계산·파일 쓰기를 수행하지 않습니다. `src/application`은 `3-langgraph-fast/pyproject.toml` wheel `only-include`에 포함됩니다.
- **스냅샷 계약·복구**: `TRACKERS_DATA_DIR` 아래에 `current.json`과 불변 `snapshots/{snapshotId}/`(`manifest.json` + SHA-256 해시)를 둡니다. 후속 조회는 `?snapshotId=...` 필수이며 버전 혼합을 허용하지 않습니다. 회귀 API는 `gold`+`four-axis`에서 `lag=0`만 허용(`lag=1`은 `422`), `gold`+`legacy`에서 `years`/`lag` 전달 시 `422`, `copper`/`btc`는 `model=project`·`years=1|3|5|10`·`lag=0|1`을 지원합니다. 표본 부족은 `200`과 `status: "unavailable"`로 반환합니다. `scripts/trackers.py rollback --snapshot-id <id>`로 `current.json`을 원자적으로 되돌립니다.
- **공개 저장소 경계**: 실제 리서치 시나리오·출처·관측값·원본 엑셀·키는 Git 밖 관리 경로(`TRACKERS_DATA_DIR`)에만 보관하고, 저장소에는 코드·템플릿·합성 테스트 fixture만 둡니다.
- **검증 현황**: `lint:architecture` 신규 위반 0건, `ruff`·`pyright`(`server/trackers`, `application/trackers`) 0건, `pytest` 5/5, `test:wheel` 통과, Bruno(`01-langgraph/trackers`) 5/5(10/10 assertion), Host `steiger`·범위 ESLint·`node --test` 22/22(원본 5종 + 프록시 차단), Storybook 빌드 및 헤드리스 Chromium 5개 스토리 무오류 확인, 격리 Next.js 프로덕션 빌드(`NEXT_DIST_DIR=.next-trackers-check`, 타입 체크·라우트·정리) 통과, 원본 데이터 `import-legacy → publish v1 → validate(3 projects, 35 files) → publish v2 → rollback v1` 리허설 통과, **실구동 풀스택(`canvas-auth` 33987 → Host 33983 → FastAPI 33981 → `snap-legacy-v1`) Playwright 회귀 `T01–T22` 22/22 통과**(기준선 `reports.zip` `20/22`의 `T19`·`T20` 실패 포함 해결, [verification-report.html](../../tasks/3.tracker-migration/verification-report.html)). Host 전체 `eslint .`·`tsc --noEmit`에는 기존/무관 파일(`llm-e2e/test-assets/register-canvas-cases.ts`, `llm-e2e/reports/runs/graph-dec13-followup/*.spec.ts`) 오류가 남아 있습니다. 실제 Supabase 로그인 세션 기반 브라우저 E2E 및 운영 네트워크 차단 검증은 운영 활성화 전 별도 확인 범위입니다.
