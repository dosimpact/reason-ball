# Graph DB 설계 및 운영

## 문서 목적

이 문서는 `3-langgraph-fast`가 Neo4j에 저장하는 10-K 지식 그래프의 현재 구현을 설명한다.
Neo4j 컨테이너·볼륨·exporter provisioning은
[infra setup](../infra/1-infra-graph-rag/1-infra-l1-setup.md)이 소유하고, 공시 수집과 원문 저장
규칙은 [US Corporate Filings](../../us-corporate-filings/INDEX.md)이 소유한다.

## 결론과 책임 경계

### SEC-LIGHT-V1

`light-v1`은 모델링 2·3의 운영 프로필이다. `SecPublication`의 모델링 1 포인터에서 단계별 `SecLightPublication`을 찾고, `LIGHT_ACTIVE`와 `USES_SOURCE`가 현재 입력 세대를 가리킬 때 조회한다. 게시 트랜잭션에서 입력 세대를 잠그고 SHA와 세대 ID를 확인한 뒤 관계·지표와 프로필 포인터를 함께 기록한다. `rollback_light`는 예상 세대 ID가 현재 프로필 포인터일 때 이전 포인터로 되돌린다. 현재 관리 화면의 완료 수는 이전 모델링 2·3의 게시 포인터를 기준으로 한다. [모델링 2·3 운영 계약](../../us-corporate-filings/sec-modeling.md#sec-modeling-light-001-경량-본문-관계와-재무지표)

- `POST /api/sec-analysis/light-v1/search`는 기존 `SearchRequest`를 받아 현재 모델링 1 Chunk를 검색하고 각 Chunk에 경량 Fact, 근거 위치, 인용, 출처 URL을 붙인다. Fact를 조회하는 쿼리에서 검색에 사용한 경량 게시 세대가 현재 입력에 연결되어 있는지 확인한다. 게시본이 바뀌거나 철회된 공시의 Chunk를 제외하고 반환 건수를 다시 센다. 게시본이 여전히 유효한 Chunk는 연결된 Fact가 없어도 반환한다.
- `GET /api/sec-analysis/light-v1/filings/{cik}/{accession}/metrics?offset=0&limit=50`은 활성 경량 재무지표를 최대 200건씩 반환한다. 두 경로는 기존 SEC 모델링 서비스 키 인증을 사용한다.
- `pnpm -C 3-langgraph-fast modeling:light:pilot --help`는 표본 선정과 10건 실행 옵션을 출력한다. `pnpm -C 3-langgraph-fast test:modeling:light`로 경량 프로필 회귀 테스트를 실행한다.

#### 경량 배치 재개

워크스페이스 루트에서 다음 명령을 사용한다.

```sh
# 현재 입력과 게시 및 검증 결과 조회
pnpm -C 3-langgraph-fast modeling:light:resume

# 동일한 범위의 미완료 공시 처리
pnpm -C 3-langgraph-fast modeling:light:resume --execute
```

명령은 `.tmp/sec-modeling-bulk-20261208/manifest.json`의 고정 SHA-256과 최근 1년 S&P 500 공시 6,853건을 확인한다. 현재 모델링 1 원문 해시·세대에 연결된 두 경량 게시 세대가 `light-full` 또는 `light-pilot-ten`의 공시별 검증 결과와 일치할 때 완료로 집계한다. 인수 없는 조회는 운영 데이터를 읽는다. 전체 자료 디렉터리를 이동했으면 `--data-dir`로 위치를 지정한다.

실행은 `3-langgraph-fast/.env`의 Neo4j 연결, 수집 BFF(`--bff` 기본 2980), 로컬 OAuth 프록시(`SEC_EXTRACTION_BASE_URL` 기본 2890/v1)를 사용한다. 기본 워커는 3개이며 같은 자료 디렉터리의 `light-full/run.lock`으로 중복 실행을 제한한다. 추출 체크포인트와 검증 결과는 `light-full`에 유지한다. 체크포인트는 공시·원문 해시·입력 세대·프로필·모델이 모두 일치할 때 재사용한다. 키가 다르면 현재 입력을 다시 추출하고 성공 시 체크포인트를 원자적으로 교체한다.

모델링 실행 NDJSON 스트림은 GraphStore 생성 실패 시에도 종결 오류를 전송한다. GraphStore 종료 예외는 로그에 기록하며 스트림은 이미 전송한 종결 결과를 유지하고 닫힌다. 종결 동작은 `uv run pytest tests/test_sec_modeling.py`로 검증한다. `test:modeling:light`는 게시본 전환과 체크포인트 교체를 검증하며, `SEC_LIGHT_TEST_BOLT`에 격리 Neo4j 5.26을 지정하면 실제 Fact 조회와 롤백도 검사한다. Bruno에서 격리 Neo4j의 검색·지표 조회 및 장애 주입 시 게시 전환·스트림 종료를 검증했다. 이 검증은 fixture 데이터와 검색 키워드 fallback을 사용한다.

모델링 2에서 프록시가 HTTP 성공 상태와 함께 읽을 수 없는 구조화 응답을 반환하면 해당 청크 묶음만 15초 뒤 재시도한다. 오류가 지속되면 60초 뒤 같은 입력으로 재무·사업 관계를 다시 요청하고 인용을 80자 이하로 제한한다. 모든 재시도는 기존 원문 인용 검증을 거친다. 앞서 검증한 묶음은 같은 공시 처리에서 재사용한다. 응답 형식 오류가 계속되면 해당 공시는 `DEFERRED`로 기록하고 나머지 공시를 처리한다. 보류 공시는 완료 집계에서 제외되며 실행 종료 코드는 1이다. 일시적 통신·429·500·502·503·504 오류는 공시별 15초, 60초 뒤 재시도한다. 다른 오류가 복구되지 않으면 새 제출을 멈추고 진행 중인 공시를 마친 뒤 실패로 종료한다. 원인을 해소한 뒤 같은 명령으로 이어간다. 전체 완료 시 그래프와 보고서를 다시 대조한다.

2026-12-10 18:33 KST에 고정 공시 6,853건 전량의 모델링 2·3 게시를 확인했다. 읽기 전용 감사에서 두 단계 모두 현재 모델링 1의 원문 해시·세대와 공시별 검증 보고서에 일치했다. 조회 명령은 `verified=6853 pending=0`을 반환했다. 실행 프로세스 종료와 배치 잠금 해제를 확인했다.

같은 날 앞서 OAuth 응답 형식 오류로 중단된 TPR `10-Q` `0001116132-26-000031`을 운영 배치에서 재실행했다. 모델링 2에서 관계 30개와 원문 인용 30개, 모델링 3에서 XBRL 지표 79개를 검증하고 게시했다. 실제 검색 API가 반환한 인용 17개를 모델링 1 청크의 원문 구간과 대조했고, 지표 API가 반환한 79개에서 원문 XPath·단위·문맥을 확인했다. `pnpm -C 3-langgraph-fast test:modeling:light`에서 실패 묶음만 재시도하는 경우와 재시도 상한을 포함해 22건이 통과했다. 격리 Neo4j를 요구하는 선택 테스트 2건은 이번 실행에 포함되지 않았다.

같은 배치에서 QCOM `10-K` `0000804328-26-000128`의 여섯 번째 OAuth 요청이 구조화 응답 검증에 실패했다. 15초 뒤 해당 묶음만 재시도했고 여덟 묶음의 처리를 마쳤다. 모델링 2 관계와 원문 근거 각 40개, 모델링 3 XBRL 지표 78개를 게시하고 다시 읽어 검증했다.

TDG `8-K` `0001260221-26-000033` 두 번째 묶음의 스트리밍 응답에서 `response.incomplete`와 사유 `content_filter`를 확인했다. 해당 공시를 보류해 나머지 공시를 게시했다. 이후 마지막 재시도에서 80자 이하 인용을 사용해 같은 입력의 완료 응답을 받아 두 단계 모두 게시했다. 모델링 2 관계 7개와 인용 7개를 원문 및 검색 API에서 대조했다. 오류가 난 묶음에서 나온 인용 2개는 80자 이하였고, 모델링 3 지표 API는 지정 지표 0개를 반환했다. `pnpm -C 3-langgraph-fast test:modeling:light`의 26개 테스트가 통과했다. 이 범위에는 마지막 재시도의 길이 제한, 원문 불일치 거부, 보류 후 계속 처리와 다른 오류에서의 중단이 포함되며, 격리 Neo4j를 사용하는 선택 통합 테스트 2건은 이번 실행에 포함되지 않았다.

#### 경량 프로필 검증 범위

6종 양식을 포함한 서로 다른 발행사 10곳에서 검색 가능한 모델링 1 Chunk 738개를 참조했다. 3개 워커가 OAuth 호출 36회를 수행했고 공시 처리의 신규 임베딩 호출은 0회였다. 관계·속성 후보 198개 중 185개를 게시하고 185개 인용 위치를 Chunk에서 복원했다. 선별한 XBRL 수치 424개는 원문 XPath·개념·문맥을 검증하고 게시 후 값 전체를 다시 대조했다. 표본 10건에서 이전 모델링의 게시 세대 ID를 보존했다. 작업 시작부터 완료까지 148.7초였으며, 최초 게시 쿼리 오류의 수정과 체크포인트 재시작을 포함한다. 6,853건 전체의 지속 처리량과 관계 의미 정확도는 이 표본의 검증 범위를 벗어난다.

격리 Neo4j 5.26에서 동시 게시·재시도·롤백·입력 세대 변경을 검증했다. Bruno `49-sec-light-profile`에서 검색과 지표 조회를 검증했다. Swagger UI의 실제 TROW 질의에서 Gemma 검색 결과 Chunk 5개와 인용 6개의 원문 일치를 확인했다. 기본 관리 UI에서 경량 프로필 실행 및 완료 건수를 표시하는 기능은 후속 범위다.

### SEC-MODEL1-001: 세 보고서 문서 구조 PoC

`domains.tenk.document_structure`와 `scripts/tenk_model1_sample.py`는 독립 실행 가능한 모델링 1 PoC 경로다. LLM을 호출하지 않는다.
현재 지원·검증 대상은 사용자 제공 AAPL `aapl-20260926-10k.htm`, CPNG `cpng-20251231-10k.htm`,
NVDA `nvda-20260125-10k.htm` 세 10-K 파일이다. 표지·목차·Item 전 본문 및 마지막 SIGNATURES 이후는
Item에 포함하지 않고 제외한 텍스트 길이를 summary에 기록한다. 외부 이미지도 복제하지 않는다.

```text
로컬 HTML + 명시적 공시 metadata
  → 원문 DEI의 CIK / form / 보고기간 일치 검증
  → 실제 body Item 제목·순서 확인 (목차 링크와 분리)
  → Item별 inert HTML 정제 / 표 셀 구분을 유지한 text
  → Company -FILED-> Filing -HAS_ITEM-> Item
  → JSON·HTML preview 내보내기 / opt-in Neo4j MERGE
```

| Label | ID | 속성 |
| --- | --- | --- |
| Company | `company:{CIK}` | `cik`, `name`, `ticker` |
| Filing | `filing:{CIK}:{accessionNo}` | `accessionNo`, `formType`, `filingDate`, `reportDate`, `sourceUrl`, `sourceHash`, `parserVersion`, `model=sec-model1` |
| Item | `{filingId}:item:{partCode}:{itemCode}` | `partCode`, `itemCode`, `title`, `order`, `displayHtml`, `text`, `contentHash`, `parserVersion` |

- `displayHtml`은 제목·목록·표·병합 셀·허용된 표시 스타일을 유지하고 script·외부 자원·숨김
  metadata를 제거한다. Inline XBRL은 태그만 벗기고 표시값을 남긴다. `text`는 인라인 숫자를
  쪼개지 않으며 표 셀을 탭으로 구분한다. 원본 HTML 전체는 Neo4j에 넣지 않는다.
- 공시 수준 URL·원본 해시는 출처 식별용이다. 필수 `sourceLocator`나 PostgreSQL 읽기 연결은
  없으며 가공 결과만으로 표시·후속 청킹할 수 있다. 원본 재파싱은 별도 재반입이 필요하다.
- 샘플 CLI는 세 파일 각각 23개 Item을 검증한 후에만 export/write한다. 경계 중복·역순·없는
  Item 또는 원문 식별자 불일치는 실패한다. 범용 parser의 `expected_codes`는 선택사항이다.
  body 직계 블록에서 제목을 찾는 지원 범위이며 모든 SEC 레이아웃을 지원한다고 간주하지 않는다.
- 기본 명령은 DB에 쓰지 않는다. `--write-neo4j`는 기존 `Neo4jWriter`의 ID 기반 MERGE를 사용한다.
  삭제·원문 보관·기존 노드 전체 초기화는 하지 않는다. writer의 batch transaction 한계는 동일하다.
- 이 CLI는 파일 기반 모델링 1 검증 전용이다. 통합 앱/API와 모델링 2/3은 아래 새 실행 경로를 사용한다.
- 기존 PoC 그래프를 새 실행 이력으로 간주하지 않는다. 앱 검색은 게시된 새 generation을 대상으로 한다.

```sh
# 독립 workspace root 기준
pnpm -C 3-langgraph-fast model1:sample
pnpm -C 3-langgraph-fast test:model1
pnpm -C 3-langgraph-fast model1:sample --write-neo4j
```

기본 산출물은 `3-langgraph-fast/.tmp/model1-three-filings/`의 `graph.json`, `summary.json`,
`index.html`, 회사별 `preview.html` 및 개별 Item HTML이다. 런타임 산출물은 커밋하지 않는다.
API 또는 제품 View 변경이 아닌 CLI와 정적 preview이며 실제 MCP 브라우저·DB 검증을 수행한다.
특히 NVDA는 Item 8이 참조 문구이고 재무표는 Item 15에 있으므로 Item 8 표 존재를 일반화하지 않는다.

[도메인 저장 경계](../../us-corporate-filings/system-design.md#sec-model1-001-분석용-문서-구조의-저장-경계)

## SEC-MODELING-001: 통합 모델링 경로

현재 구현은 `src/domains/sec_modeling/`의 모델링 1/2/3 실행과 검색을 사용한다.
승인된 데이터·실행·검증 계약은 [SEC 모델링](../../us-corporate-filings/sec-modeling.md)에 둔다.
이 문서의 PoC 실행 결과는 통합 경로 전체의 검증 결과를 의미하지 않는다.

- BFF가 PostgreSQL 원문과 실행 요청을 내부 FastAPI에 전달한다. 모델링 2는 Neo4j Item을 입력으로 사용한다.
- 모델링 1 빌더는 공유 청커와 Neo4j 벡터 어댑터를 사용한다. Item과 본문 청크를 동일 generation에 준비하고 기존 게시 경계에서 함께 활성화한다. 공시별 검색 세대 선택은 [모델링 1 본문 검색](../../us-corporate-filings/sec-modeling.md#sec-modeling-101-rag-모델링-1-본문-검색)을 따른다.
- 내부 `/internal/sec-modeling/*`은 서비스 키와 execution token으로 제어한다.
- 검색은 `/api/sec-analysis/search`, `/api/sec-analysis/facts/query`, `/api/sec-analysis/evidence/{id}`로 분리한다.
- 공개 BFF proxy를 사용하는 LangChain tools는 SEC Deep Agent에 등록한다. 검색 결과에는 근거와 사실을 반환하며 답변 생성은 Agent 책임이다.
- 기존 mock `ParserPipeline`, extractor, graph mapper와 `/api/tenk/*` 라우터는 제거한다.
- 기존 `RetrievalService` 호출자는 정확한 CIK+접수번호를 지정한 새 검색 계약을 사용한다. Risk·Metric·SectionText 기반 검색과 임의 점수는 사용하지 않는다.
- 공유 SEC client, 원문 문서 구조 파서, 기존 PoC 실행기와 기존 Neo4j 데이터는 보존한다.

## 저장 경계와 버전

Neo4j에는 원본 전체가 아닌 가공 Item HTML·text, lexical graph와 XBRL 사실을 저장한다.
새 결과는 generation별로 staging한 뒤 게시하며 검색·결과 목록은 활성 generation만 사용한다.
게시된 과거 evidence ID는 인용 재현을 위해 조회할 수 있으며 `isActive`로 현재 여부를 표시한다.
게시되지 않은 staging 근거는 조회하지 않는다.
`SecGeneration`, `SecPublication`, `SecRun`은 결과 게시와 복구를 위한 제어 메타데이터다.
신규 모델링 1 결과의 원본은 `Filing`에 연결된 해당 generation의 `Item` 노드다. 같은 Item의 HTML·텍스트를 `SecRecord`에 중복 저장하지 않는다. 기존 `SecRecord` 기반 Item과 다른 단계의 결과는 이전 계약으로 계속 읽을 수 있다.
Toolkit lexical tenant는 generation과 연결한다. 이전 PoC 노드를 삭제하거나 과거 run을 생성하지 않는다.

Neo4j 5.26의 내장 벡터 인덱스를 사용한다. 임베딩은 애플리케이션에서 생성하므로 GenAI plugin,
Qdrant, pgvector를 추가하지 않는다. 모델링 1은 Chunk를, 모델링 2는 Chunk와 Statement를 검색용으로 게시한다.
검색 근거의 상세 조회는 현재·과거 게시 세대에 연결된 원래 Item을 반환한다.
외부 모델 호출 실패를 빈 추출 성공으로 처리하지 않는다.

## SEC-MODELING-102-V3: 모델링 2 정책 버전 경계

명제 보존·제한된 Entity/Fact·8개 허용 Topic과 청크당 최대 2개 Topic의 최종 배정은
[도메인 계약](../../us-corporate-filings/sec-modeling.md#sec-modeling-102-v3-명제관계-밀도와-최종-topic-배정)을 따른다.
OAuth 추출 모델과 직접 Decisions `gpt-6-luna`의 역할을 분리한다. 추출 캐시와 Topic 배정 캐시는
각 정책·프롬프트·제공자·모델 및 입력 내용으로 구분하며 이전 추출 정책 결과를 섞지 않는다.
`runtime.py`의 모델링 2 config hash는 이 정책·프롬프트·모델 구성과 별도의 build 정책 hash를 포함한다.
Toolkit이 Source 범위에서 동일 Statement를 병합해도 `model2_support`는 저장된 명제 배정과 기존
Toolkit ID를 대조하여 모든 Chunk 출현에 대한 근거 연결을 검증·보완한다. 노드·벡터는 복제하지 않는다.
추출 프롬프트의 정책 표시는 본문 뒤가 아닌 지시 prefix에 둔다. 이전 동일 의미 프롬프트 캐시는
`LegacyValidatedPromptCache`가 정확한 이전 key로만 찾고 현재 검증을 통과한 출력에 한해 재사용한다.
자기 정책 표시가 Fact 없는 가짜 명제로 나온 경우만 제외할 수 있으며 정책 표시로 Fact를 만들었거나
실제 내용이 누락되면 재추출한다. 추출 캐시 hash, 검증 runtime hash, build hash를 분리해 검증·근거 연결
보완만으로 모든 LLM 결과를 무조건 재추출하지 않는다.
Decisions sidecar는 전체 Toolkit Chunk ID의 hash로 구분하고 파일 안의 Chunk ID도 대조해 동일
Item의 동일 본문 반복 출현을 섞지 않는다. 기존 게시 generation의 유지보수는 실행 당시 config hash를
덮어쓰지 않고 별도 이력으로 기록한다. 근거 메타데이터 복구 시 원래 추출 이력을 재현할 수 없는 경우
그 한계와 recoveryReason을 명시하며, 원문에 확인되는 진술의 비파괴적 합집합과 새 Decisions 배정을
유지보수 근거로 저장할 수 있다. 이를 원래 개별 추출 응답의 복원으로 표현하지 않는다.
최종 Topic 배정 또는 검증 실패 시 publish에 도달하지 않으므로 기존 활성 publication은 유지한다.
공개 요청 필드 추가와 Neo4j schema 변경 없이 generation staging·게시·취소 경계를 유지한다.
AAPL·CPNG 두 공시의 v3 실행에서 활성 generation의 명제·Topic·근거·벡터와 API 조회를 확인했다. 상세 범위는 [도메인 모델링 검증](../../us-corporate-filings/sec-modeling.md)에서 관리한다.

## 검증 상태

파일 기반 PoC는 Neo4j 반복 적재와 69개 Item preview 링크를 검증했다. 통합 경로의 게시·근거 검증 결과는 [도메인 모델링 검증](../../us-corporate-filings/sec-modeling.md#현재-검증-범위)에서 관리한다.
청커 회귀 테스트는 `uv run pytest tests/test_sec_structural_chunking.py -q`로 실행한다.
검색 gold 질문은 `assets/sec-modeling/retrieval-gold.json`의 한국어 15개·영어 15개이며,
보고서 선택 후 Item 필터 없이 실제 근거 문장의 검색 여부를 평가한다.

## 현재 Neo4j schema 준비

`ENV_PROFILE=local`은 Company/Filing/Item 및 XBRL 7종의 ID 제약10개와
SecGeneration/SecRecord/SecPublication/SecRun/SecVector의 제어 제약5개를 준비한다.
Neo4j native vector index는 ONLINE 상태, 1536차원, cosine 설정을 확인하고
embedding cache key 조회용 index도 확인한다. non-local profile은 DDL 없이 필요한 schema를
검증한다. 기존 Risk/Metric/SectionText 데이터·제약은 삭제하지 않지만 새 부팅 필수 조건으로
요구하지 않는다. 명시적 schema initializer는 앱을 올리기 전 준비하는 운영 경로다.
