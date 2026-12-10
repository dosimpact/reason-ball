# CHAT-LLM-001: 공통 채팅 LLM provider

`3-langgraph-fast/.env`의 `CHAT_LLM_PROVIDER` 하나로 모든 채팅 LLM과 OpenUI 출력 LLM을 전환한다.
기본값은 `oauth-proxy`이며 `openai`를 선택하면 OpenAI API 키로 직접 호출한다.

```dotenv
CHAT_LLM_PROVIDER=oauth-proxy
CHAT_LLM_OAUTH_BASE_URL=http://127.0.0.1:2890/v1
CHAT_LLM_OAUTH_MODEL=gpt-6.1-terra
CHAT_LLM_OAUTH_API_KEY=chatgpt-oauth-placeholder
CHAT_LLM_OPENAI_BASE_URL=https://api.openai.com/v1
CHAT_LLM_OPENAI_MODEL=gpt-4.1-mini
CHAT_LLM_OPENAI_API_KEY=
```

OpenAI로 전환할 때는 실제 키와 지원 모델을 `CHAT_LLM_OPENAI_*`에 설정하고 flag를 `openai`로 바꾼다.
provider가 설정되지 않으면 OAuth proxy를 사용한다. 잘못된 flag나 OpenAI 키 누락은 오류다.
OAuth 모델은 서버의 `CHAT_LLM_OAUTH_MODEL`로 선택한다. `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`를 사용할 수 있다.
이 변수가 비어 있으면 기존 `OPENAI_MODEL`을 읽고, 둘 다 비어 있으면 `gpt-6.1-terra`를 선택한다.
주소·키도 기존 `OPENAI_*` 설정을 fallback으로 읽을 수 있다. [프록시 목록과 검증](../infra/2-codex-oauth-proxy/1-infra-l2-codex-proxy.md#oauth-model-001-모델-목록과-기본값).
OpenAI 모드는 기존 `OPENAI_BASE_URL`과 `OPENAI_MODEL`을 읽지 않으며 기본 공식 주소와 모델을 사용한다.
직접 API 키는 전용 키가 없으면 `OPENAI_API_KEY`를 읽지만 placeholder는 허용하지 않는다.

이전 `SEC_CHAT_MODEL*`, `SEC_CHAT_API_KEY`, `OPENUI_MODEL*`, `OPEN_UI_MODEL*`는 공통 선택을
덮어쓰지 않는다. 프로그래밍 방식의 명시적 모델 주입은 테스트용으로 유지한다.
`main_graph`의 기존 provider 입력은 호환성을 위해 검증하지만 실제 채팅 provider는 환경 flag로 선택한다.

채팅·도구 호출은 기존 Chat Completions 방식, OAuth OpenUI 출력은 기존 Responses 방식과
system→developer 호환 변환을 유지한다. provider 통합은 API 전송 형식을 전부 같게 만든다는 뜻이 아니다.
SEC 임베딩은 로컬 Ollama의 `SEC_OLLAMA_BASE_URL`을 사용한다. 추출 `SEC_EXTRACTION_*`과 직접 Decisions API는 별도 설정이다.
`OPENAI_API_KEY`를 다른 직접 API 클라이언트가 사용하고 있다면 그 키를 보존한다.

수정 후 FastAPI와 LangGraph 프로세스를 재시작한다. 모델 객체는 그래프를 로드할 때 생성될 수 있다.
기존 실행 중인 작업에 설정을 즉시 바꾸는 기능은 제공하지 않는다.

## 리서치 캔버스의 도구 검색

일반 조사 루프는 OAuth Responses의 `gpt-6.1-terra`에서 공급자 도구 검색을 사용한다. 같은 질문을 기존 방식과 비교하려면 검증 서버에서 `RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH=0`으로 실행한다. 다른 모델과 전용 처리 경로는 각각의 기존 도구 제공 방식을 따른다. 프록시가 검색 기능을 명시적으로 거절하면 남은 모델 호출 예산 안에서 그 턴의 허용 도구를 직접 제공한다. 이때 완료된 로컬 도구 호출과 결과는 이력에 보존한다. [캔버스 도구 검색 계약](../../research-canvas/INDEX.md#rc-tool-search-001) · [Responses Tool Search](https://developers.openai.com/api/docs/guides/tools-tool-search)

## 검증

`bruno-api-tests/01-langgraph/chat/36-chat-provider/`의 로컬 upstream fixture로 provider 기본값, 두 provider의 SDK 요청 주소·모델·인증 헤더, 잘못된 설정과 키 누락 오류를 확인했다.
`uv run pytest tests/test_chat_model_settings.py`로 Terra 기본값과 세 모델 선택의 우선순위를 확인했다.
실제 OAuth 프록시에서 서버 설정으로 선택한 세 모델이 각각 응답했고, 리서치 캔버스와 같은 Responses 클라이언트의 기본 응답 모델은 `gpt-6.1-terra`였다. FastAPI와 LangGraph 재시작 후 상태 응답 및 프로세스의 Terra 환경값을 확인했다.

## RC-RUNTIME-001 리서치 캔버스 개인용 에이전트

`3-langgraph-fast/.env`에서 `RESEARCH_CANVAS_AGENT_RUNTIME` 하나로 캔버스에서 조사 작업을 수행할 에이전트를 선택한다. 실제 서비스를 실행하는 OS 사용자가 해당 CLI에 먼저 로그인한다. 설정을 바꾸면 FastAPI와 Studio 및 관련 워커를 다시 시작한다.

| 설정 | 실행 방식 |
| --- | --- |
| 미설정 | 기존 LangGraph 조사 루프가 공통 모델 설정을 사용한다. |
| `codex-cli` | 로그인된 공식 Codex CLI의 `codex exec`에 질문과 턴 전용 MCP 서버를 전달한다. |
| `agy-acp` | 공식 Antigravity CLI의 `agy acp`에서 세션별 기본 모델 Gemini 4 Hydrogen (Medium)을 선택하고 질문과 같은 MCP 서버를 전달한다. |

실행 전 서버 OS 계정에서 Codex는 `codex login status`, AGY는 `agy models`로 로그인 상태를 확인한다. 검증한 버전은 Codex CLI 0.175.0과 AGY CLI 1.5.28이다. 실행 중인 서버에서는 턴의 실행 활동에 나타나는 “Codex CLI” 또는 “Antigravity ACP”로 선택된 경로를 확인한다. 선택한 실행 파일이나 인증에 문제가 있으면 해당 턴에서 오류를 반환한다.

AGY는 질문을 보내기 전에 ACP 세션에서 `model=gemini-4-hydrogen`과 `thought_level=medium`을 설정하고, 최종 응답의 두 `currentValue`가 모두 일치하는지 검사한다. 값이 다르면 추론 전에 중단한다. 이 선택은 해당 캔버스 세션에만 적용된다.

두 CLI 모드는 개인이 자신의 로그인으로 실행하는 로컬 캔버스용이다. AGY 작업 위임 프록시와 Codex HTTP 프록시를 별도로 기동할 필요가 없다. 일반 채팅·SEC 추출·임베딩은 각 기능의 기존 설정을 따른다. [캔버스 턴과 도구](../../research-canvas/INDEX.md#rc-runtime-001-외부-에이전트와-공유-도구)

## AGY-TASK-001 Antigravity 작업 provider

개인 로컬 환경에서 Antigravity에 독립된 작업을 맡길 때 아래 변수를 `3-langgraph-fast/.env`에 설정한다. `AGENT_TASK_PROVIDER=disabled`가 배포 예시와 미설정 시 기본값이다.

```dotenv
AGENT_TASK_PROVIDER=agy-oauth-proxy
AGY_TASK_BASE_URL=http://127.0.0.1:2891
```

1. 로그인한 OS 사용자로 `pnpm -C infra/4-agy-oauth-proxy start`를 실행한다.
2. 설정을 바꾼 뒤 사용할 FastAPI 또는 LangGraph 서버를 재시작한다. 개인 로컬 LangGraph 서버는 `cd 3-langgraph-fast && uv run langgraph dev --no-browser --port 2982`로 실행한다.
3. 모델 호출을 전부 Antigravity에 맡길 단일 작업은 `agy_task` 그래프로 보낸다. LangGraph 개발 서버 예시:

```sh
curl --fail-with-body http://127.0.0.1:2982/runs/wait \
  -H 'Content-Type: application/json' \
  -d '{"assistant_id":"agy_task","input":{"task":"화요일 점검 담당자가 민수라는 메모를 공지 한 문장으로 정리해 줘."}}'
```

완료 결과는 `result` 문자열이다. 기존 일반 채팅에서는 `simple_llm`에 “이 메모 요약을 agy에 위임해 줘”라고 요청한다. 이 경우 대화를 처리하고 도구를 선택하는 모델에는 `CHAT_LLM_PROVIDER`가 적용되며, 위임한 작업은 Antigravity가 처리한다. OpenUI와 다른 그래프의 공통 모델 설정은 독립적이다. 스위치를 끄면 일반 채팅 도구 목록에서 위임 도구를 제외하고 `agy_task` 실행은 프록시 호출 전에 설정 오류를 반환한다.

호출자는 단일 작업과 필요한 맥락만 보내며 프록시의 동시 작업 제한(HTTP 429)·로그인 오류 등을 호출자에게 전달한다. 자동 재시도하지 않는다. 계정 로그인·사용량·프록시 동작은 [Antigravity 작업 위임 계약](../infra/4-agy-oauth-proxy/INDEX.md)을 따른다.

### 작업 위임 검증

로그인된 실제 CLI와 임시 로컬 서버에서 `50-agy-task` Bruno 요청과 브라우저의 `POST /runs/wait` 요청이 각각 HTTP 200을 반환했고, 결과에 각 메모의 담당자와 요일이 포함됐다. `simple_llm`에 명시적으로 위임을 요청했을 때 실제 `delegate_agy_task` 도구 메시지에서도 해당 작업의 담당자·요일을 확인했다. 검증용 프로세스는 실행 후 종료했다. 사용량 청구 내역은 검증 범위 밖이다.

재현하려면 위 두 서비스를 실행한 뒤 `3-langgraph-fast/bruno-api-tests`에서 `../node_modules/.bin/bru run 01-langgraph/chat/50-agy-task --env-var baseUrl=http://127.0.0.1:2982`를 실행한다.
