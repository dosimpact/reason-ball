# 모델링 활성 publication 배치 조회

## SEC-MODELING-UI-002: 내부 읽기 계약

POST `/internal/sec-modeling/filings/status`는 기존 X-SEC-Modeling-Key 인증을 그대로 사용한다. body는 filings 배열이며 각 항목은10자리 cik와 표준 accessionNo이다.1~100개의 서로 다른 공시를 허용하고 중복·빈 배열·초과·잘못된 식별자는422다.

응답 items는 요청 순서를 유지하고 cik/accessionNo/stages를 반환한다. stages의1/2/3은 현재 SecPublication ACTIVE 관계가 가리키는 SecGeneration 속성과 generationId다. 게시 결과가 없으면 stages={}이며 이를 서비스 장애와 혼동하지 않는다.

새 모델링 1 세대의 `searchableChunks`는 해당 세대가 게시한 검색용 본문 청크 수다. 이전 세대에는 이 속성이 없을 수 있다. 모델링 1의 단계별 상태와 본문 검색 가능 여부는 구분한다. 검색 시 공시별 세대 선택은 [모델링 1 본문 검색](../../us-corporate-filings/sec-modeling.md#sec-modeling-101-rag-모델링-1-본문-검색)을 따른다.

GraphStore.active_many는 요청한 최대300개 publication ID를 parameter binding한 한 번의 읽기 Cypher로 조회한다. 전체 generation scan, 새 모델 실행, 새 generation 생성, schema 변경을 하지 않는다. 기존 개별 GET `/internal/sec-modeling/filings/{cik}/{accession}/status`는 유지한다.

BFF는 페이지 범위에서 이 API를 한 번 호출하고 실제 publication 준비 상태를 계산한다. 전체 통계는 별도 PostgreSQL 최신 run 집계이며 이 읽기 결과를 페이지 밖의 전역 readiness로 확대하지 않는다. 상세 책임은 [BFF 모델링 관리 조회](../2-bff-apps/sec-modeling-dashboard.md)를 따른다.

테스트는 GraphStore query fixture와 실제 FastAPI router HTTP를 사용한다. 외부 Neo4j/SEC/모델링 작업 없이 정상·인증·입력 경계를 확인한다. FastAPI 패키지에서 `PYTHONPATH=src uv run uvicorn sec_modeling_bulk_status_app:app --app-dir tests/fixtures --host 127.0.0.1 --port 3997`로 fixture를 시작한다. 패키지의 `bruno-api-tests/`에서 `bru run 02-modeling/graph/52-sec-modeling-publications --env-var publicationFixtureUrl=http://127.0.0.1:3997`로 배치·요약 7건을 실행한 뒤 fixture를 종료한다. 화면 계약은 [SEC 모델링](../../us-corporate-filings/sec-modeling.md)을 따른다.

BFF와 Python을 함께 배포하며 Python API 추가를 먼저 배포하는 순서를 권장한다. 새 BFF가 이전 Python에 연결되면 batch 요청 실패를 unavailable로 명시하고 행·PG 통계는 유지한다.
