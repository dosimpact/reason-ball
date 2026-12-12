# 리서치 캔버스

질문을 입력하면 차트·공시·경제지표를 한 작업본에서 조사하고 편집·공유할 수 있습니다. 서비스 첫 주소 `/`는 `/research-canvas`로 연결합니다. 기존 운영·채팅·OpenUI·Remote 화면은 로컬 개발 서버의 **개발 도구**에서 엽니다. 프론트엔드 호스트, BFF, LangGraph/FastAPI 서비스, 로컬 인프라를 독립 pnpm workspace와 Turborepo로 관리합니다.

[통합 설계 문서](docs/stock/INDEX.md) · [문서와 뷰어 안내](docs/INDEX.md)

## 캔버스 로그인 준비

Supabase에서 익명 로그인을 켜고 [Host 환경 예시](1-fe-host/.env.example)를 참고해 `1-fe-host/.env.local`에 `NEXT_PUBLIC_SUPABASE_URL`과 `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`를 설정합니다. 새 프로젝트에는 가입 트리거가 있는 `public.profiles`와 [소유권 마이그레이션](supabase/migrations/20261212141045_canvas_ownership.sql)이 필요합니다. 이미 적용한 프로젝트에서는 다시 실행하지 않습니다. 개발 서버를 재시작하고 **게스트로 시작**을 누릅니다. 쿠키를 지우거나 로그아웃하면 해당 게스트의 작업을 다시 열 수 없습니다. [접근 정책 및 배포 조건](docs/stock/INDEX.md#rc-auth-001)

## 구성

| 경로 | 역할 | 주요 포트 |
| --- | --- | --- |
| `1-fe-host` | Next.js 프론트엔드 호스트 | `2983` |
| `2-bff-apps` | NestJS BFF 및 remote 앱 프록시 | `2980` |
| `3-langgraph-fast` | FastAPI + LangGraph 서비스 | `2981` (FastAPI), `2982` (LangGraph dev) |
| `infra/1-infra-graph-rag` | Neo4j, PostgreSQL, Loki, Alloy, Prometheus, exporters, cAdvisor, Grafana | `7474`, `55432`, `3100`, `9090`, `8080`, `3001` |
| `infra/2-codex-oauth-proxy` | 로컬 OpenAI 호환 OAuth 프록시 | `18741 -> 2890` |

## 사전 준비

이 디렉터리에서 의존성을 설치합니다.

```bash
pnpm install --frozen-lockfile
```

Python 기반 프로젝트는 `uv`를 사용합니다.

```bash
pnpm -C 3-langgraph-fast sync
```

OAuth 프록시를 사용할 경우 토큰 파일이 로컬에 생성됩니다. `infra/2-codex-oauth-proxy/.config/chatgpt_auth.json`은 커밋하거나 공유하지 마세요.

## 빠른 실행

Reason Hwang workspace root에서 개발 서버를 실행합니다.

```bash
pnpm dev
```

인프라가 필요한 기능을 확인할 때는 먼저 Docker Compose 스택을 올립니다.

```bash
pnpm infra:up
pnpm infra:ps
```

종료:

```bash
pnpm infra:down
```

## 개별 실행

프론트엔드:

```bash
pnpm --filter @reason-hwang/fe-host dev
```

BFF:

```bash
pnpm --filter @reason-hwang/bff-apps dev
```

LangGraph/FastAPI:

```bash
pnpm --filter @reason-hwang/langgraph-fast-api dev
```

OAuth 프록시:

```bash
pnpm -C infra/2-codex-oauth-proxy oauth
pnpm -C infra/2-codex-oauth-proxy infra:up
```

## 주요 URL

- Frontend: `http://127.0.0.1:2983`
- BFF Swagger: `http://127.0.0.1:2980/docs/sec`
- LangGraph health: `http://127.0.0.1:2981/health`
- LangGraph run: `POST http://127.0.0.1:2981/graph/run`
- OAuth proxy health: Compose `http://127.0.0.1:2890/health`, 직접 실행 `http://127.0.0.1:18741/health`
- Neo4j Browser: `http://localhost:7474`
- PostgreSQL: `localhost:55432`
- Grafana: `http://localhost:3001`
- Loki ready: `http://localhost:3100/ready`
- Prometheus: `http://localhost:9090`
- cAdvisor: `http://localhost:8080`

## 검증

[워크스페이스 명령과 테스트 범위](docs/stock/INDEX.md#setup)

```bash
pnpm build
pnpm test
```

개별 테스트:

```bash
pnpm --filter @reason-hwang/fe-host test:e2e
pnpm --filter @reason-hwang/bff-apps test
pnpm --filter @reason-hwang/langgraph-fast-api test
```

정적 검사:

```bash
pnpm --filter @reason-hwang/fe-host lint
pnpm --filter @reason-hwang/bff-apps lint
pnpm --filter @reason-hwang/langgraph-fast-api lint
pnpm --filter @reason-hwang/langgraph-fast-api typecheck
```

## 검증용 MCP 설치 및 연결

[필수 검증 원칙](docs/stock/INDEX.md#validation)에 따라 API는 Bruno CLI, 순수 View는 Storybook, 비즈니스 동작은 Playwright MCP 또는 Chrome DevTools MCP로 검증합니다.

코드 탐색에는 Codebase Memory MCP를 함께 사용합니다. 아래 목록은 검증 도구와 코드 탐색 도구를 구분하며, 코드 그래프 조회는 테스트 실행을 대신하지 않습니다.

| 도구 | 역할 | 등록 이름 |
| --- | --- | --- |
| Playwright MCP `0.0.82` | 사용자 입력·이동·화면 결과 확인 | `playwright` |
| Chrome DevTools MCP `1.9.0` | 브라우저 동작·콘솔·네트워크 확인 | `chrome-devtools` |
| Storybook MCP addon `10.6.0` | story 탐색·프리뷰·테스트 도구 | `reason-hwang-storybook` |
| Codebase Memory MCP `0.11.0` | 로컬 코드 인덱싱·심볼·호출 관계·변경 영향 탐색 | `reason-hwang-codebase-memory` |
| Bruno CLI `4.1.0` | `.bru` API E2E 실행 (별도 MCP 불필요) | 해당 없음 |

### 1. 사전 준비

Node.js 22.12 이상(지원되는 LTS 권장), npm/npx, pnpm, Codex CLI, Google Chrome이 필요합니다. 이 프로젝트 루트에서 확인합니다.

```bash
node --version
npx --version
pnpm --version
codex --version
pnpm install --frozen-lockfile
```

Chrome은 운영체제의 기본 설치 위치에 설치합니다. Playwright MCP는 아래 설정에서 설치된 Chrome을 사용하므로 별도의 Playwright Chromium 다운로드가 필요하지 않습니다.

### 2. Codex에 MCP 등록

먼저 `codex mcp list`로 동일 이름의 기존 설정을 확인합니다. 아래 명령은 **사용자 범위 `~/.codex/config.toml`**에 등록하므로 다른 프로젝트에서도 표시됩니다. 기존 설정을 유지하려면 이름과 인자를 확인한 후 필요한 항목만 추가하세요. 버전은 설치 검증한 버전으로 고정했습니다.

```bash
codex mcp add playwright -- npx -y @playwright/mcp@0.0.82 --browser chrome --isolated --headless
codex mcp add chrome-devtools -- npx -y chrome-devtools-mcp@1.9.0 --isolated --headless --no-usage-statistics --no-performance-crux
codex mcp add reason-hwang-storybook --url http://127.0.0.1:6006/mcp
```

`npx -y`는 지정한 패키지를 다운로드·캐시한 뒤 실행합니다. 두 브라우저 MCP는 별도의 임시 프로필과 headless 브라우저를 사용합니다. 창을 보면서 검증하려면 해당 설정에서 `--headless`를 제거합니다. Chrome DevTools의 사용 통계와 CrUX 외부 조회는 비활성화했습니다.

프로젝트 범위만 원하면 동일한 command/args 또는 URL을 신뢰된 프로젝트의 `.codex/config.toml` 안 `[mcp_servers.<이름>]` 테이블에 설정할 수 있습니다. 사용자 설정과 프로젝트 설정에 같은 이름을 중복 관리하지 마세요. 자세한 설정은 [공식 Codex MCP 문서](https://developers.openai.com/codex/mcp)를 따릅니다.

### 3. Storybook MCP 서버 실행

프로젝트에는 `@storybook/addon-mcp` 의존성과 `1-fe-host/.storybook/main.ts`의 addon 등록이 이미 있습니다. 설치된 addon은 개발 서버의 `/mcp`를 제공합니다.

```bash
pnpm --filter @reason-hwang/fe-host storybook
```

기본 UI는 `http://127.0.0.1:6006`, MCP는 `http://127.0.0.1:6006/mcp`입니다. Storybook 서버를 실행한 상태에서 MCP를 연결합니다. 다른 프로세스가 포트를 쓰면 종료하거나 재사용하지 말고, 소유한 서버를 다른 포트에 띄워 MCP URL도 맞춥니다.

```bash
pnpm --filter @reason-hwang/fe-host storybook --port 16006 --ci --no-open
codex mcp add reason-hwang-storybook --url http://127.0.0.1:16006/mcp
```

대체 포트 사용 후 기본값으로 돌아갈 때는 같은 이름에 `http://127.0.0.1:6006/mcp`를 다시 등록합니다. Storybook addon의 도구 제공이 실제 story 테스트 성공을 의미하지는 않습니다.

### 4. Bruno CLI 준비

[Bruno 스킬](../../.agentic-playbook-rc/apb-bruno-api-tests/SKILL.md)을 먼저 읽고 기존 컬렉션·환경·시나리오를 사용합니다. 별도 전역 설치 없이 다음 명령으로 고정 버전을 준비할 수 있습니다.

```bash
npx -y @usebruno/cli@4.1.0 --version
```

패키지의 기존 실행 스크립트를 우선 사용합니다. CLI로 직접 실행할 때는 테스트 서버와 인증·DB를 준비한 뒤 해당 컬렉션 디렉토리에서 실행합니다. 예를 들어 BFF는 다음과 같습니다.

```bash
cd 2-bff-apps/bruno-api-tests
npx -y @usebruno/cli@4.1.0 run --env local
```

`pnpm bruno`는 Bruno 앱을 열 뿐 E2E 실행·통과를 대신하지 않습니다. 테스트 데이터 변경과 정리는 각 컬렉션의 정책을 따릅니다.

### 5. Codebase Memory MCP 설치 및 코드 탐색

[DeusData/codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp/tree/v0.11.0)를 사용합니다. 로컬에 `0.11.0`을 설치하고 Codex stdio 등록 및 실제 MCP 초기화·도구 호출을 확인했습니다.

```bash
npm install -g codebase-memory-mcp@0.11.0
codebase-memory-mcp --version
command -v codebase-memory-mcp
```

`codex mcp list`로 기존 등록을 먼저 확인한 뒤 다음과 같이 등록합니다. `command -v`가 실행 파일 경로를 출력하는 상태에서 실행하세요. 다른 머신에서는 아래 프로젝트 경로를 실제 절대 경로로 바꿉니다.

```bash
codex mcp add reason-hwang-codebase-memory \
  --env CBM_ALLOWED_ROOT=/Users/dodo/workspace/reason-ball/20-portfolio/1-reason-hwang \
  -- "$(command -v codebase-memory-mcp)"
```

stdio 방식이므로 별도 HTTP 서버나 포트는 필요하지 않습니다. `CBM_ALLOWED_ROOT`는 인덱싱할 저장소의 허용 루트를 제한하며, 모든 파일 접근을 차단하는 보안 샌드박스는 아닙니다. 등록은 사용자 범위이므로 다른 프로젝트에서도 보이지만, 이 이름의 서버에는 이 워크스페이스만 인덱싱합니다. 자동 에이전트 설정을 수행하는 `codebase-memory-mcp install` 명령은 여기서는 사용하지 않습니다. 위 수동 등록만으로 Codex에 연결합니다.

세션을 다시 연 뒤 다음 순서로 MCP 도구를 사용합니다.

1. 기본 캐시는 `~/.cache/codebase-memory-mcp`의 로컬 SQLite입니다. 각 패키지 루트의 `.cbmignore`로 `.env*`, `.config/`, 키 파일 및 생성물을 제외합니다. 중첩 `.cbmignore`는 읽지 않으므로 인덱싱 루트를 바꿀 때는 그 루트의 제외 정책을 먼저 준비하세요. 저장소 내부 스냅샷은 `persistence=false`로 비활성화하며, 실수로 생성된 `.codebase-memory/`도 프로젝트 `.gitignore`로 제외합니다.
2. `index_repository`에 패키지별 절대 경로와 이름을 전달합니다. 상위 `reason-ball` 전체가 아닌 아래 7개 패키지가 대상입니다. 예시:

   ```json
   {"repo_path":"/Users/dodo/workspace/reason-ball/20-portfolio/1-reason-hwang/1-fe-host","name":"reason-hwang-fe-host","persistence":false}
   ```

3. `index_status`로 상태를 확인하고 `list_projects`가 반환한 실제 프로젝트 식별자를 후속 조회에 사용합니다.
4. `get_architecture`로 구조를 파악하고, `get_graph_schema`로 지원 스키마를 확인한 뒤 `search_graph`로 심볼, `trace_path`로 호출 관계를 탐색합니다. 세부 인자는 연결된 도구 스키마를 따릅니다.
5. `get_code_snippet`과 실제 파일 읽기로 구현을 재확인합니다. `detect_changes`는 Git 변경의 영향 탐색에 활용합니다. 검색 누락·오래된 인덱스 가능성이 있으므로 `rg`와 직접 소스 확인을 병행하고, 대규모 이동 후에는 인덱싱 상태를 다시 확인합니다.

요청 예시: “이 프로젝트를 인덱싱하고 SEC 보고서 수집 API부터 PostgreSQL 저장까지 호출 경로를 찾아줘. 관련 심볼과 파일 위치를 제시하고 실제 소스로 확인해줘.”

코드 인덱스는 탐색용 파생 데이터입니다. SEC 보고서 원문을 저장하는 PostgreSQL `sec_collector`와 별개이며, [통합 설계 문서](docs/stock/INDEX.md)나 실행 기반 검증을 대체하지 않습니다.

| 패키지 경로 | 인덱스 프로젝트 이름 |
| --- | --- |
| `1-fe-host` | `reason-hwang-fe-host` |
| `2-bff-apps` | `reason-hwang-bff-apps` |
| `2-bff-apps/remotes/template` | `reason-hwang-remote-template` |
| `2-bff-apps/remotes/todo` | `reason-hwang-remote-todo` |
| `3-langgraph-fast` | `@reason-hwang/langgraph-fast-api` |
| `infra/1-infra-graph-rag` | `reason-hwang-infra-graph-rag` |
| `infra/2-codex-oauth-proxy` | `reason-hwang-codex-oauth-proxy` |

BFF 인덱스에는 그 하위 remotes도 포함됩니다. remote 전용 변경은 개별 인덱스로, BFF와 remote를 함께 탐색할 때는 BFF 인덱스로 조회합니다. 독립 인덱스 간 호출 관계가 자동으로 연결되었다고 가정하지 않습니다. 루트 패키지는 실행 소스 패키지와 별도로 인덱싱하지 않았습니다.

MCP 세션을 다시 열기 전에도 동일한 로컬 인덱스를 CLI로 조회·갱신할 수 있습니다.

```bash
codebase-memory-mcp cli list_projects
codebase-memory-mcp cli index_status --project reason-hwang-fe-host
codebase-memory-mcp cli index_repository --repo-path "$PWD/1-fe-host" --name reason-hwang-fe-host --persistence false
```

### 6. 연결 확인과 문제 해결

```bash
codex mcp list
codex mcp get playwright
codex mcp get chrome-devtools
codex mcp get reason-hwang-storybook
codex mcp get reason-hwang-codebase-memory
```

설정을 추가한 뒤 Codex 앱/CLI 세션을 다시 열고, CLI에서는 `/mcp`로 실제 연결 상태를 확인합니다. `list`에 enabled로 표시되는 것은 등록 확인이며 연결 성공 검증과는 다릅니다.

- Playwright: `browser_navigate`로 `about:blank`를 열고 `browser_snapshot` 호출을 확인합니다.
- Chrome DevTools: `list_pages`로 격리 브라우저 실행을 확인합니다.
- Storybook: 서버 실행 후 `stories-preview`, `stories-find-by-component`, `test-run` 등 실제 도구 목록을 확인하고 변경한 story를 테스트합니다.
- Codebase Memory: `list_projects` 호출로 연결을 확인합니다. 빈 목록은 최초 인덱싱 전에는 정상입니다. 인덱싱 후 `index_status`와 알려진 심볼의 조회 결과를 실제 파일과 대조합니다.
- MCP 도구가 없으면 Codex 세션을 재시작하고 설정 이름·실행 파일 PATH를 확인합니다.
- 최초 다운로드가 느려 시작 시간 제한에 걸리면 각 패키지의 `npx ... --help`를 먼저 실행하고, 필요하면 해당 MCP 설정의 `startup_timeout_sec = 60`을 지정합니다.
- Storybook 연결 거부는 서버 실행 여부와 MCP URL의 포트를 확인합니다. 일반 UI URL이 아닌 `/mcp`를 사용합니다.
- Chrome 실행 실패는 Chrome 설치 위치를 확인합니다. 기본 위치가 아니면 Playwright의 `--executable-path`, Chrome DevTools의 `--executablePath`를 사용합니다.

2026-09-20 설치 검증에서 두 브라우저 MCP의 초기화·도구 목록·브라우저 실행, 별도로 소유한 16006 포트 Storybook MCP의 초기화·도구 목록, Bruno CLI 버전을 확인했습니다. 이는 설치 점검이며 프로젝트 기능 E2E 결과는 아닙니다. 현재 검증 범위와 제한은 [검증 설계](docs/stock/INDEX.md#validation)에 유지합니다.

Codebase Memory MCP는 2026-09-20 실제 설치·등록 후 7개 패키지를 인덱싱했습니다. 별도 stdio 클라이언트로 MCP 초기화·도구 목록·`list_projects` 호출을 검증했습니다. 현재 Codex 대화의 도구 목록에 반영하려면 새 세션을 열어야 합니다. 상세 결과는 [코드 탐색 도구 운영](docs/stock/INDEX.md#code-explore-001)을 참고하세요.

공식 참고: [Playwright MCP](https://github.com/microsoft/playwright-mcp), [Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp), [Storybook MCP](https://storybook.js.org/docs/next/ai/mcp/overview/), [Codebase Memory MCP v0.11.0](https://github.com/DeusData/codebase-memory-mcp/tree/v0.11.0), [Codex MCP 설정](https://developers.openai.com/codex/mcp).

## LangGraph API 예시

FastAPI 시작 설정에서 OpenAI를 직접 사용하려면 `CHAT_LLM_PROVIDER=openai`와 `CHAT_LLM_OPENAI_API_KEY`를 지정합니다.

```bash
curl -X POST http://127.0.0.1:2981/graph/run \
  -H 'content-type: application/json' \
  -d '{"message":"Say hello in one sentence","provider":"openai"}'
```

로컬 OAuth 프록시를 통해 호출하려면 프록시를 먼저 실행하고 FastAPI의 공통 모델 설정을 지정합니다. [모델과 프록시 설정](docs/stock/INDEX.md#operations)

```bash
CHAT_LLM_PROVIDER=oauth-proxy CHAT_LLM_OAUTH_BASE_URL=http://127.0.0.1:2890/v1 \
pnpm --filter @reason-hwang/langgraph-fast-api dev
```

```bash
curl -X POST http://127.0.0.1:2981/graph/run \
  -H 'content-type: application/json' \
  -d '{"message":"한 문장으로 인사해줘","provider":"chatgpt-oauth-proxy"}'
```

## 운영 메모

- 이 디렉터리의 `package.json`과 `pnpm-lock.yaml`이 Reason Hwang 의존성과 작업을 독립적으로 관리합니다.
- `1-fe-host`는 로컬 프로필에서 `REMOTE_BFF_URL=http://127.0.0.1:2980`을 사용합니다.
- `2-bff-apps`는 로컬 프로필에서 `PORT=2980`을 사용합니다. `PORT`와 `APP_PORT` 미설정 시 코드 기본 포트는 2801입니다.
- `infra/1-infra-graph-rag`의 PostgreSQL 포트 예시는 `55432`이며 `.env`에서 변경할 수 있습니다.
- 빌드 산출물, 캐시, 가상환경, OAuth 토큰은 커밋 대상이 아닙니다.
