# SEC Collector 운영 화면

## SEC-COLLECTOR-001: 목적과 경계

Host `/sec-collector`는 기존 SEC BFF API를 명시적으로 호출해 기업·공시 수집 상태를 조회하고 수집을 실행하는 내부 운영 화면이다. 별도 Agent/LLM을 거치지 않는다. 기존 `/sec-api-agent`·`/sec-chat` 분석 화면과 별개다. BFF API와 DB schema는 [공시 시스템 설계](system-design.md)의 계약을 유지한다.

## 조회와 선택

상단 기업 목록 동기화는 기업 정보만 갱신한다. 기업 카드 두 개는 각각 DB의 전체 기업 수와 공백을 제외한 티커가 있는 기업 수를 표시한다. 공시 카드 두 개는 다음 조건을 공유한다.

| 카드 | 집계 조건 |
| --- | --- |
| 수집 대상 공시 | 현재 티커가 있는 기업의 CIK에 연결된 전체 저장 기간의 메타데이터 중 백필 대상 양식인 10-K, 10-Q, 8-K와 각 수정본(/A)을 센다. 원본과 수정본을 각각 한 건으로 집계한다. |
| 수집 대상 중 원문 보유 공시 | 같은 수집 대상 중 실제 저장된 원문이 NULL 또는 빈 문자열인 행을 제외하고 센다. |

각 카드의 도움말에서 집계 조건을 확인한다. 두 공시 수치는 목록의 검색·날짜 필터 및 개별 백필의 실행 기간과 독립적이다. 전체 SEC에 존재하나 아직 로컬 DB에 메타데이터가 없는 공시는 분모에 포함할 수 없다. 별도로 펼치는 양식별 통계는 티커 유무와 무관하게 DB의 전체 공시를 보여준다.

기업 목록은 기존 티커 보유 범위로 조회한다. 기업 선택 작업 바는 선택한 기업을 페이지 간 유지하고 목록 확인·개별 해제·수집 설정 이동을 제공한다. 기업 행을 펼치면 해당 CIK의 공시를 양식·제출일 범위·실제 원문 보유 여부로 서버에서 필터링하며 별도 페이지로 조회한다. 원본과 수정본은 별도 행이며 저장된 원문은 원문 보기와 XBRL 보기로 연다. XBRL 지원 여부는 문서에 따라 달라질 수 있다. 수집 실패 시 사유와 재시도를 표시한다.

## 수집과 실행 기록

공시 행의 `원문 수집`은 CIK와 accessionNo를 지정하는 단일 공시 SSE API를 호출한다. 실제 원문 보유 행은 다시 실행하지 않으며 원문이 없는 행은 같은 공시만 수집한다. 일괄 기업 동기화·선택 기업 백필·전체 기업 수집은 `일괄 수집 작업` 안에서 계속 제공한다. 기본 수집 기간은20년이며 공시 원문을 서버에 저장하는 옵션을 제공한다. 전체 수집은 티커 보유 회사 범위와 실행 규모를 설명하고 자동 시작하지 않는다.

POST streaming fetch로 started/progress/completed/error를 읽는다. HTTP200만으로 성공을 판단하지 않는다. failed>0 완료는 부분 실패, error event는 실패, terminal event 없는 EOF는 연결 중단이다. 같은 화면에서 중복 수집을 실행하지 않는다. 최근 기업 목록 동기화·단일 공시·일괄 수집의 종류, 대상, 서버가 제공한 진행 수치와 종료 상태를 기본 화면에 표시한다. 원시 이벤트와 요청/응답 검사는 오른쪽 디버깅 drawer에서 표시한다. 확인한 조건이 변경되면 확인은 무효화하며 다시 준비해야 한다. 확인 화면은 대상·기간·원문 저장 여부를 표시하고 원시 JSON은 접힌 상세로 제공한다. 작업 기록은 현재 페이지 세션에만 남는다. 기업 조회 중이거나 실패한 경우 이전 기업 행을 숨기며 마지막 성공 조회 시각, 검색 초기화 및 재시도를 제공한다. 통계는 마지막 성공 시각과 갱신 실패를 표시하고 재시도할 수 있다. 최대20개 실행·실행당100개 이벤트·최근50개 HTTP trace 및 현재 조회 page의 bounded 요청/응답을 표시하며 영구 job 이력·runId·자동 재연결·완전한 resume는 제공하지 않는다. 페이지 이탈로 요청을 중단해도 이미 저장된 DB 데이터는 유지된다.

조회 재실행은 현재 선택과 필터를 유지한다. 기존 downloaded 원문을 보존하고 실패분을 다시 시도하는 동작은 서버의 백필 정책을 따른다.

## 기술 경계와 검증

루트 `app/sec-collector`는 FSD `_pages/sec-collector` 화면을 연결한다. api/model/ui 경계를 유지하며 기존 Host `/api/remote-proxy/api/sec/*`가 `REMOTE_BFF_URL`의 BFF로 전달한다. 새 서버 endpoint·DB 모델을 만들지 않는다.

격리 Nest·PostgreSQL에서 `pnpm -C 2-bff-apps test:filing-routes:e2e`의 Bruno 요청 59건과 `test:companies:e2e`의 28건이 통과했다. 티커 없음·빈 문자열·공백, 지원 외 양식, 수정본, 실제 원문과 다운로드 상태가 다른 경우, 빈 집합을 검사했다. 대상 14건·원문 11건인 fixture에서 전체 양식 통계는 26건·원문 21건이었다. BFF 전체 단위 회귀의 기존 `sec-content.test.cjs` 실패 4건은 변경 전에도 동일하게 재현됐다.

Chromium UI 회귀 7건, 대시보드 Storybook 14건과 Host 수집 화면 모델·전송 테스트 11건을 통과했다. 격리 Playwright MCP에서 네 카드의 마우스·키보드 도움말, Escape, 390px 터치 화면에서 탭으로 열기와 재탭·바깥 탭으로 닫기를 확인했다. 실제 Host의 두 카드 값과 각 툴팁의 양식 목록을 같은 요청의 BFF 응답과 대조했다. 검증용 전체 백필 요청은 격리 fixture에서 실행했다. [Collector 브라우저 시나리오](../../../1-fe-host/tests/e2e/sec-collector.spec.ts)

## SEC-COLLECTOR-002: API Testing

`수집 관리`와 `API Testing` 탭은 같은 화면 안에서 상태를 유지한다. Testing은 기존6개 API preset의 method/path를 고정하고 query/path 값과 raw JSON body만 편집한다. 브라우저는 기존 same-origin proxy의 allowlist 경로만 호출하며 임의 origin·URL·method·header는 받지 않는다. JSON 문법 오류는 전송 전 표시하지만 유효한 JSON의 업무 schema 오류는 서버 검증을 위해 그대로 전송한다. API·탭 선택만으로 호출하지 않는다. 단일 공시 다운로드는 행의 수집 버튼 전용 경로로 실행한다.

Send 후 실제 전송 요청 snapshot과 HTTP status/statusText·응답headers·경과시간·raw response text/JSON·SSE events를 표시한다. HTTP 오류, 네트워크 오류, HTTP200의 SSEerror·partial·terminal없는 EOF·요청 연결 중단을 구분한다. SSE예상 endpoint가200 JSON/empty를 반환해도 성공으로 표시하지 않는다. 원문 HTML은 pre 텍스트로만 표시하며 실행하지 않는다. 표시본문은1Mi문자, SSE이벤트는1000개로 제한하고 잘림을 표시한다. 현재 요청과 마지막 전송 요청을 각각 복사할 수 있다. 응답에는 전송 당시 API 이름·메서드·시각을 표시한다.

운영 수집과 Testing은 실행 lock을 공유한다. 탭 전환이 진행중 연결을 끊거나 결과·기록을 초기화하지 않는다. 중단 버튼은 브라우저 fetch만 중단하며 서버 작업 취소/rollback을 보장하지 않는다. 전체기업 preset은 별도확인 후 실행하고 body 변경 시 확인을 해제한다. 기본수집body는20년/원문포함이며 실제대량실행은 사용자가명시적으로 수행한다.

[API Testing 단위 시나리오](../../../1-fe-host/tests/sec-collector/apiTesting.test.ts).

## SEC-COMPANY-COUNTS-001: 기업별 공시 메타데이터 집계

`기업 및 공시` 테이블은 각 기업의 `수집 공시 전체`와 `양식별 수집`을 표시한다.
집계는 CIK별 현재 DB에 저장된 전체 기간의 공시 메타데이터이며 최근 3년 수집량이나 원문 보유 건수가 아니다.
`10-K/A` 등 수정본은 별도 formType으로 표시한다. 0건은 0/수집 공시 없음, 구버전 응답의 필드 부재는 집계 미제공으로 구분한다.
기업 선택·확장·검색·페이지 이동과 원문 작업은 유지한다.

## SEC-DAILY-INDEX-001 일별 증분 수집

기존 회사 동기화로 저장한 기업 중 티커가 있는 CIK를 대상으로 한다. BFF는 SEC 동부시간 기준 시작일부터 분기별 `index.json`을 확인하고, 공개된 `master.YYYYMMDD.idx` 중 성공 기록이 없는 날짜를 오래된 순서로 읽는다. 미공개 날짜는 다시 목록에서 발견할 수 있도록 완료로 기록하지 않는다. 일별 파일에서 `10-K`, `10-Q`와 두 양식의 수정본을 고른다.

수집 범위는 인덱스에 나온 `(CIK, accessionNo)`다. 원문이 있는 공시는 건너뛰고, 원문만 빠진 공시는 저장된 메타데이터로 재시도한다. 필요한 신규 메타데이터는 대상 CIK의 submissions에서 찾아 기존 `filings` 형식으로 저장한다. 날짜 내 모든 대상의 원문이 준비되면 성공으로 처리한다. 대상이 없는 공개 날짜도 성공이다. 실패한 날짜에서 현재 실행을 멈추고 다음 실행에 그 날짜를 재시도한다.

`sec_daily_index_runs` 한 테이블에 날짜별 실행 시도와 결과를 남긴다. 날짜별 성공 시도는 한 건으로 제한한다. PostgreSQL 세션 잠금으로 수동·자동 실행과 BFF 인스턴스 간 중복을 방지하며, 서버 중단으로 남은 실행 중 시도는 다음 작업이 잠금을 얻으면 실패로 기록한다. 일별 인덱스는 신규 공개를 발견하는 데 사용한다. 공개 이후 SEC에서 소급 철회한 공시의 대조는 별도 운영 절차다.

`SEC_DAILY_INDEX_START_DATE`에 시작일을 지정하면 POST를 사용할 수 있다. `SEC_DAILY_INDEX_INTERVAL_MINUTES`는 기본 0이며, 양수로 지정하면 BFF가 해당 분 간격으로 같은 수집 서비스를 호출한다. 회사 범위를 넓혀 과거 날짜를 재수집해야 할 때에는 기존 백필을 사용한다. [API 요청·응답](../../../2-bff-apps/src/us-corporate-filings/.docs/api-spec.md#daily-index-sync)

### 검증

- VAL-API-001 — `pnpm -C 2-bff-apps test:daily-index:e2e`에서 실제 Nest 및 임시 PostgreSQL, SEC 고정 응답으로 Bruno 9건 통과. 중복 POST, 미공개 날짜 건너뛰기, 성공 날짜 재다운로드 방지, 원문 실패 후 복구, 수정 공시와 대상 외 공시를 검증했다. 실행 로그는 `2-bff-apps/bruno-api-tests/reports/daily-index-fixture.log`에서 확인할 수 있다.
- VAL-BROWSER-001 — Playwright MCP로 BFF Swagger의 GET 200과 시작일 미설정 POST 503을 확인했다. 수집 성공 흐름은 시작일이 설정된 격리 Bruno 환경에서 검증했다.
- 실제 SEC 읽기 검증 — BFF HTTP 클라이언트로 2026-11-20과 2025-03-03의 분기 목록과 일별 파일을 가져와 파싱했다. 기업 필터를 적용하기 전 대상 양식은 각각 47건과 157건이었다. 실제 공시 원문 저장은 격리 fixture에서 확인했다.
- VAL-CLEANUP-001 — 검증용 탭과 임시 Nest 리스너, Docker PostgreSQL 및 임시 파일을 정리하고, 검증용 Chromium 프로세스와 임시 컨테이너가 남지 않은 것을 확인했다.
- 타입 검사 통과. BFF 전체 회귀는 30건 중 26건 통과이며, 실패한 `sec-content.test.cjs` 4건은 구현 전 커밋 `2203e792`에서도 재현됐다.
