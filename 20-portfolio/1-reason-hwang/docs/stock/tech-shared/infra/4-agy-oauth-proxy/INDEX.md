# Antigravity CLI 작업 위임

## AGY-TASK-001 개인 로컬 작업 위임

호출자가 독립된 작업 하나를 제출하면 로컬 서버가 공식 `agy` CLI를 헤드리스 모드로 실행하고 에이전트의 최종 응답을 반환한다. 프로젝트의 LangGraph 연결은 [작업 provider 설정·호출 예시](../../3-langgraph-fast/chat-llm-provider.md#agy-task-001-antigravity-작업-provider)를 따른다. Google은 외부 에이전트에 범용 추론 백엔드를 제공하거나 여러 사용자가 개인 구독을 공유하는 사용을 제한한다. [Google FAQ](https://antigravity.google/docs/faq/) · [헤드리스 실행](https://antigravity.google/docs/cli/headless/)

서버는 `127.0.0.1:2891`에서 수신한다. `AGY_PROXY_PORT`로 포트를 변경할 수 있다. CLI 로그인과 서버 실행에는 같은 OS 사용자 계정을 사용한다. 개인 Google 계정에 적용되는 구독·사용 한도·초과 크레딧은 Google이 결정한다. 서버는 요금제를 조회하거나 확인하지 않는다. [인증 문서](https://antigravity.google/docs/cli/install/) · [패키지 실행 안내](../../../../../infra/4-agy-oauth-proxy/README.md)

| HTTP | 입력 | 성공 응답 |
| --- | --- | --- |
| `GET /health` | 없음 | `cliAvailable` 불리언. CLI 실행 파일 탐색 결과 |
| `POST /v1/tasks` | `application/json` 본문에 비어 있지 않은 `task` 문자열 | `result` 문자열. 작업 완료 후 에이전트가 반환한 텍스트 |

작업은 임시 작업 디렉터리에서 하나씩 실행한다. 입력 본문은 최대 32 KiB이고, 요청에는 `task`만 담는다. `/`로 시작하는 CLI 명령은 HTTP 400으로 처리한다. 이미 작업이 실행 중이면 HTTP 429, 실행 파일이 없으면 HTTP 503을 반환한다.

## 검증 범위

`pnpm -C infra/4-agy-oauth-proxy test:api`로 HTTP 계약을 검사한다. 실제 계정의 OAuth 세션까지 확인하려면 사용자가 로그인한 후 [작업 호출 예시](../../../../../infra/4-agy-oauth-proxy/README.md#작업-호출)를 실행한다.

격리된 CLI 대역으로 Bruno 요청 3개(실행 파일 탐색, 작업 결과 반환, 빈 작업 거부)가 통과했다. 테스트는 임시 포트의 자체 서버를 종료하고 테스트 디렉터리를 제거한다. 사용자가 개인 계정으로 로그인한 환경에서 공식 CLI 1.5.26에 한국어 메모 요약 작업을 위임하고 HTTP 200 및 기대한 요약 결과를 확인했다. 사용량 청구 내역은 검증 범위에 포함하지 않았다. 격리된 홈에서 실행한 미로그인 CLI 검사는 시간 제한으로 종료되어 로그인 오류 메시지 형식은 미확인이다.
