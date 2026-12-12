# SEC BFF Bruno requests

Bruno 요청은 `sec/`(회사·공시 수집과 조회)와 `modeling/`(공시 모델링 실행과 관리)으로 구성한다. 실행할 때는 아래 시나리오를 선택한다.

- `sec/companies`: 전체 회사 동기화, 회사 목록·페이지 조회 (최대 100000).
- `sec/filing-jobs`: 특정 기업 메타데이터→원문 SSE, 메타데이터만 수집하는 변형.
- `sec/filings`: 공시 목록, 원본·수정본 원문, 10-K/A 연결 조회.
- `sec/backfill-jobs`: 전체 기업 백필 SSE. 기본 20년, 원문 포함.
- `modeling/runs`: 공시별 준비 상태와 실행 이력 조회.
- `modeling/admin`: 관리 조회, 배치 상태 및 장애 처리.
- `modeling/completion`: 완료 단계 필터, 요약 및 장애 처리.

`pnpm --filter @reason-hwang/bff-apps bruno`로 연다. local 환경의 baseUrl/sampleCik/sampleTicker를 확인한다. 회사별 공시 건수를 대조할 때는 먼저 회사 목록(02)을 실행하고, 그 응답의 CIK로 공시 건수를 비교하는 요청(04)을 실행한다.

백필은 `Accept: text/event-stream`, HTTP 200이다. 완료 응답의 마지막 이벤트가 completed이고 failed=0이어야 전체 성공이다. error나 failed>0이면 원문 수집이 미완료다. `downloadDocuments=false`는 메타데이터만 적재한다. 진행 중인 대량 백필을 확인하려고 시작 요청을 다시 실행하지 않는다.

공시 조회는 includeAmendments=true가 기본이다. 각 항목의 original, amendments, amendmentLinkStatus를 확인한다. 수정본이 원본 전체를 대체한다고 가정하지 않는다. includeContent=true는 각 원문을 별도로 포함하며 자동 병합하지 않는다. 페이지 번호는 검색된 공시 행 기준이다. 원본 후보가 없거나 모호하면 original=null이다.

구형 상태 조회·다운로드·재시도·parser-status 요청은 제거했다. 이전 환경의 backfillRunId 등 미사용 변수는 요청에서 참조하지 않는다.

격리 HTTP 회귀: `(cd 2-bff-apps && pnpm build && node scripts/verify-company-pagination.cjs --filing-routes)` (SEC fixture + 임시 PostgreSQL). 실제 전체 백필은 `data/runs/20-year-backfill.log`를 확인한다.

로컬 baseUrl은 `http://127.0.0.1:2801/api/sec`를 사용한다. 서버 기본 APP_HOST=0.0.0.0은 IPv4이며 localhost가 IPv6 ::1로 해석되면 ECONNREFUSED가 발생할 수 있다.

## 단일 원문 조회

`sec/filings/05-raw-content.bru`: 목록에서 downloaded 공시의 cik/accessionNo를 골라 환경의 sampleCik/accessionNo에 설정한 후 실행한다. HTML/XML/text를 JSON 없이 반환한다. 초기 accessionNo는 교체가 필요한 placeholder다.

전체 기업 백필은 DB ticker가 비어 있지 않은 회사만 대상으로 한다. 회사 동기화 후 실행하며, 기존 티커 없는 공시는 삭제하거나 다운로드하지 않는다.

## SEC-QUERY-TICKER-001: 목록 조회의 기본 범위

GET /companies와 GET /filings는 DB companies.ticker가 NULL·빈 문자열·공백이 아닌 회사만 반환한다. 별도 파라미터 없이 기본 적용하며 cik/ticker/q 등 기존 필터와 AND로 결합한다. totalItems/totalPages에도 동일 조건이 적용된다. 티커 없는 회사 CIK를 지정하면 빈 목록이다. 회사 데이터나 공시를 삭제하지 않으며 현재 상장 여부를 의미하지 않는다. CIK+accessionNo로 이미 저장된 단일 원문을 조회하는 API는 이 목록 필터와 별개로 유지한다.

이전 법인 공시는 `sec/filings`의 목록 요청에서 CIK와 `includeFormerRegistrants=true`를 함께 지정해 조회한다. 기본 조회는 티커가 있는 회사만 반환한다.

## Modeling 검증

실행 이력과 상태 전이는 워크스페이스 루트에서 `(cd 2-bff-apps && pnpm build && node scripts/verify-sec-modeling.cjs)`로 확인한다. 이 명령은 임시 PostgreSQL과 Nest에서 실행한다.

관리 조회는 루트에서 `node 2-bff-apps/scripts/serve-sec-modeling-admin-fixture.cjs`를 실행하고 준비 로그를 기다린다. 별도 터미널의 컬렉션 디렉터리에서 다음 명령을 실행한 뒤 fixture를 Ctrl+C로 종료한다.

```sh
bru run modeling/admin --env local --env-var baseUrl=http://127.0.0.1:3980/api/sec --env-var fixtureUrl=http://127.0.0.1:3986
```

완료 단계 필터는 `SEC_COMPLETION_FIXTURE=1`을 설정해 fixture를 새로 시작하고 같은 명령의 폴더를 `modeling/completion`으로 바꿔 실행한다. 각 시나리오는 순서대로 장애를 재현하고 정상 상태로 복구한다.
