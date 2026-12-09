# Antigravity CLI 작업 위임 서버

개인용 로컬 앱에서 하나의 작업을 Google Antigravity CLI(`agy`)에 맡기고 완성된 결과를 받는다. 예를 들어 LangGraph 도구에서 변경 설명을 건네고 검토 항목 작성을 위임할 수 있다. 클라이언트는 `POST /v1/tasks`에 작업을 전달하고 CLI가 에이전트 실행을 담당한다. [Google이 지원하는 도구·서브에이전트 사용 범위](https://antigravity.google/docs/faq/)

## 로그인과 실행

[공식 설치 안내](https://antigravity.google/docs/cli/install/)에 따라 `agy`를 설치한다. 프로젝트 루트에서 로그인 명령을 실행하고 Google AI Pro를 구독 중인 **개인 Google 계정**을 선택한다. 인증을 마치고 CLI를 종료한 뒤, 같은 OS 사용자로 서버를 실행한다.

```sh
pnpm -C infra/4-agy-oauth-proxy oauth
pnpm -C infra/4-agy-oauth-proxy start
```

구독 한도만 사용하려면 Antigravity 설정의 **AI Credit Overages**를 **Never**로 선택한다. Gemini API 키나 Google Cloud 종량제 프로필을 선택하면 해당 결제 방식이 적용된다. 계정과 요금제는 Antigravity에서 확인한다. [Google 요금제](https://antigravity.google/docs/plans/)

## 작업 호출

다른 터미널에서 로컬 CLI 상태를 확인하고 작업을 한 번 제출한다. `cliAvailable`은 서버가 CLI 실행 파일을 찾았는지 알려준다. 실제 로그인과 작업 수행은 두 번째 요청의 결과로 확인한다.

```sh
curl --fail-with-body http://127.0.0.1:2891/health

curl --fail-with-body http://127.0.0.1:2891/v1/tasks \
  -H 'Content-Type: application/json' \
  -d '{"task":"다음 변경의 검토 항목을 두 개 작성해 줘. 결제 영수증 이메일 발송을 비동기 큐로 옮긴다."}'
```

응답의 `result` 필드에 에이전트가 작성한 텍스트가 담긴다. 포트를 바꾸려면 시작할 때 `AGY_PROXY_PORT`를 지정한다. 포그라운드 서버는 해당 터미널에서 Ctrl+C로 종료한다.

## 검증

```sh
pnpm -C infra/4-agy-oauth-proxy test:api
```

[HTTP 계약과 검증 범위](../../docs/stock/tech-shared/infra/4-agy-oauth-proxy/INDEX.md)

런타임은 Node.js 24 이상이다. API 테스트에는 Python 3 및 PATH에서 실행할 수 있는 Bruno CLI(`bru`)가 필요하다. 테스트는 임시 CLI를 사용하며 개인 계정의 사용 한도를 소비하지 않는다.
