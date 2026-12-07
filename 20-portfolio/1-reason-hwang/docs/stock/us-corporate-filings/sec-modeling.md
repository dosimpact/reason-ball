# SEC 모델링과 검색

결정 ID: SEC-MODELING-001. 모델링 1/2/3, PostgreSQL 작업 관리, Neo4j 게시·검색과 관리 화면의 현재 계약이다. 검증 범위는 아래 인수 기준 및 검증 항목을 따른다.

## 목적과 범위

모델링 1·2·3은 티커가 있는 기업의 `10-K`, `10-K/A`, `10-Q`, `10-Q/A`, `8-K`, `8-K/A`를 같은 지원 양식으로 사용한다. 관리 화면의 기본 메타데이터 합계는 제출일과 원문 보유 여부에 관계없이 해당 공시를 센다. 실행에는 비어 있지 않은 원문이 필요하며, 모델링 2는 현재 원문과 일치하는 모델링 1의 게시본도 필요하다. 전체 수집 원문의 모델링 1과 최근 1년 S&P 500의 모델링 1·2·3 실행 범위는 [대량 실행](#sec-modeling-106-대량-실행)에 정의한다.
미국·해외 상장 보통주 기업은 도메인 목표이며, 3,714/1,020개 수치를 고정 allowlist나 처리 상한으로 쓰지 않는다.
외국 기업도 해당 양식을 제출한 경우 처리할 수 있다. 모든 외국 기업이 10-K·10-Q를 제출한다는 가정은 하지 않는다.
검색 품질 골드셋은 AAPL·CPNG·NVDA 세 회사의 공시를 사용한다. 기존 실행 자원 검증은 별도로 선택한 반도체 기업 10-K를 대상으로 한다. 공시별 게시 성공·중단 원인과 계측 범위는 [실행 자원 리포트](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#sec-modeling-benchmark)에 기록한다.
수집 화면 `/sec-collector`와 모델링 관리 화면 `/sec-modeling`을 분리한다.
첫 검증 범위를 모든 회사·양식으로 일반화하지 않는다.

## 저장소와 실행 경계

| 소유자 | 저장·실행 책임 |
| --- | --- |
| BFF PostgreSQL | 수집 원본 HTML·메타데이터, 모델링 실행·단위 작업·이벤트 이력 |
| BFF 실행기 | 실행 접수, 중복 방지, lease, heartbeat, 취소·재시도, Python 호출 |
| FastAPI | HTML/XBRL 파싱, 청킹, 지식 추출, 임베딩, 검증과 그래프 게시 |
| Neo4j | 가공된 Item HTML·텍스트, lexical graph, XBRL 사실, 벡터, 활성 결과 버전 |
| Host | 상태 조회·실행 제어·결과 검토·검색 시험 |

원본은 PostgreSQL에만 보존한다. Neo4j 조회·화면 표시·검색은 PostgreSQL 원문 없이
동작해야 한다. sourceHash·sourceUrl은 추적 정보이며 원문 재조회 의존성이 아니다.
모델링 1·3 재실행 시 BFF가 원문을 명시적으로 전달한다. 모델링 2는 게시된 Item을 읽는다.
Redis, Qdrant, pgvector는 도입하지 않는다.

## SEC-MODELING-101: 문서 구조

`Company -FILED-> Filing -HAS_ITEM-> Item`을 구성한다.

| 노드 | 핵심 속성 |
| --- | --- |
| Company | id, cik, name, ticker |
| Filing | id, accessionNo, formType, filingDate, reportDate, sourceUrl, sourceHash, parserVersion |
| Item | id, partCode, itemCode, title, order, displayHtml, text, contentHash |

CIK와 accession number로 공시를 구분한다. 목차 링크만 믿지 않고 본문 제목·앵커·문서
순서로 Item 경계를 찾는다. Item 내부 제목·문단·목록·표를 유지한 displayHtml을 저장한다.
본문 XBRL wrapper는 값만 보존하고 숨겨진 메타데이터·실행 가능한 HTML·외부 자원은 제거한다.
text에도 표 헤더·단위·행과 열 의미가 남아야 한다. sourceLocator는 필수 저장 속성이 아니다. 10-K·10-Q의 `Item 1.A.` 같은 표기는 `1A`로 정규화한다. 10-Q는 Part별 반복 Item 번호를 분리하고 8-K는 소수점 Item 코드를 보존한다. 정정서는 실제 본문에 있는 Item을 게시한다. Item 경계를 확정할 수 있는 제목이 없는 과거 원문은 정제된 본문을 별도의 Item으로 보존한다.
모델링 1의 보고 기간 검증은 영어 일자 선행 표기, `Sept.` 및 `Nov.`처럼 마침표가 붙은 영어 월 약어, `November 5th, 2026` 같은 서수 표기, 쉼표 주변 공백·줄바꿈과 인라인 XBRL `continuedAt`으로 연결된 날짜를 정규화한다. 연결 대상의 누락·중복·순환과 원문 날짜 불일치는 검증 실패로 남긴다.
8-K·8-K/A에서는 SEC 제출 헤더의 보고일이 제출일과 같고 표지의 XBRL 최초 사건일이 그보다 앞선 경우 두 날짜를 허용한다. 모델링 1·3 모두 원문 발행사·양식 검증과 CIK·접수번호가 일치하는 HTTPS SEC 아카이브 원문 경로를 요구한다. 표지 사건일은 하나의 유효한 날짜여야 한다. 수집 메타데이터의 `reportDate`는 그대로 보존한다. [CRH 제출 헤더](https://www.sec.gov/Archives/edgar/data/849395/000162828026035552/0001628280-26-035552-index-headers.html) · [CRH 원문 표지](https://www.sec.gov/Archives/edgar/data/849395/000162828026035552/crh-20260511.htm)

실적을 발표하는 8-K·8-K/A는 제출 목록의 `reportDate`가 Item 2.02에 명시된 실적 기간 종료일이고, 표지의 최초 사건일과 태그 날짜가 실제 제출일과 일치하는 경우에도 허용한다. Mosaic `0001285785-26-000013`에서 실적 기간 종료일 2025-12-31과 최초 사건일 2026-02-24를 대조했다. 모델링 1 재실행은 원문 Item 3개와 벡터 청크 18개를 게시했다. Bruno 테스트 6개와 모델링 관리 화면에서 날짜와 게시 상태를 확인했다. 모델링 3은 분류 전 발행사 사실 후보 23개를 검증했다. [Mosaic SEC 제출 목록](https://www.sec.gov/Archives/edgar/data/1285785/000128578526000013/0001285785-26-000013-index.htm) · [Mosaic 8-K 원문](https://www.sec.gov/Archives/edgar/data/1285785/000128578526000013/mos-20260224.htm)
모델링 1의 공동 제출 공시는 요청 CIK·접수번호가 일치하는 HTTPS SEC 아카이브와 동일 제출자명의 `LegalEntityAxis` 문맥을 함께 확인해 명시 CIK가 없는 공동 제출자를 식별할 수 있다. 해당 문맥에 별도 CIK가 있거나 공시 양식·보고 기간 검증과 충돌하면 이 방식으로 통과하지 않는다.

### SEC-MODELING-101-RAG: 모델링 1 본문 검색

모델링 1은 Item을 구조화한 뒤 소제목·문단·표 경계를 따라 본문을 청킹하고 로컬 EmbeddingGemma로 768차원 벡터를 생성한다. Item과 검색용 Chunk·벡터를 같은 generation에 준비하고, 정상 완료 시 함께 게시한다. 각 청크는 발행사·공시·Item·원문 출처로 추적할 수 있다. 이 단계에서 진술·개체·관계·Topic 추출 모델을 호출하지 않는다.

모델링 1만 게시된 공시도 기존 검색 API와 리서치 캔버스에서 조회할 수 있다. 공시별로 현재 모델링 1과 연결된 활성 모델링 2가 있으면 모델링 2의 Chunk·Statement를 사용한다. 일치하는 모델링 2가 없고 활성 모델링 1의 `searchableChunks`가 0보다 크면 모델링 1의 Chunk를 검색한다. 같은 요청에 서로 다른 단계의 공시를 함께 지정할 수 있다. 질의 임베딩 장애 시 선택한 세대의 게시 청크에서 키워드 검색을 사용한다. 모델링 3의 XBRL 사실 조회는 원문에 독립적으로 의존한다.

FastAPI 워커의 `SEC_MODEL1_CROSS_ITEM_BATCHING=1`은 동일 공시 안에서 여러 Item의 청크를 한 묶음에 저장한다. 기본은 Item 경계에서 묶음을 마친다. 기본 저장 묶음은 최대 32개이며, 문서 임베딩 묶음을 64개로 설정하면 저장 묶음도 최대 64개로 늘어난다. 두 모드는 청크 ID·순서·임베딩 계약을 공유하며, Item 진행 이벤트는 해당 Item의 청크가 모두 저장된 뒤 순서대로 기록한다. 회귀 테스트는 저장 묶음 수, 근거 ID, 빈 Item의 진행 및 취소 시 후속 저장 중단을 검증한다.

전용 모델링 1 워커는 `SEC_OLLAMA_DOCUMENT_BATCH_SIZE`로 16·32·64개 중 문서 임베딩 요청 크기를 설정한다. 기본값과 검색 쿼리 묶음은 16개다. AMD·Synopsys·Micron 10-K의 청크를 64개씩 비교한 운영 Ollama 표본에서 32개씩 두 번 요청한 중앙값은 8.53초, 64개를 한 번 요청한 중앙값은 6.24초였다. 같은 입력의 벡터 192개와 토큰 수가 모두 일치했다. 이 측정은 임베딩 요청의 경과 시간이며 전체 공시 게시 속도는 별도로 집계한다.

64개 설정은 운영 전용 워커 네 대에 적용했다. 한 대에서 먼저 `10-K` `0000811156-26-000004`의 원문 해시, Item 23개와 768차원 벡터 317개를 대조했다. Bruno 테스트 5개에서 실행 결과, 벡터 검색 결과 3건과 활성 Item 근거를 확인했다. 네 대 모두 적용한 뒤 3분 관측 구간에 공시 92건과 청크 6,370개가 게시됐으며 실패는 0건이었다. 작업 구성은 이전 구간과 다르다.

기존 모델링 1 전용 공시에 검색을 추가하려면 관리 화면의 기존 모델링 1 실행으로 재게시한다. 기존 세대를 일괄 수정하지 않는다. 실행 결과의 `counts.chunks`와 게시 상태의 `searchableChunks`는 검색용 청크 수를 표시한다. 모델링 1의 단계별 결과 목록은 Item을 반환한다. 새 세대의 Item HTML과 텍스트는 해당 `Item` 노드에 한 번 저장한다. 결과 목록, 원문 근거 상세와 모델링 2 입력이 이 본문을 사용한다. 이전 세대의 `SecRecord`도 기존 결과와 인용에서 읽을 수 있다. 재실행에 실패하거나 취소하면 기존 활성 게시본을 유지한다. 새 모델링 1이 게시되면 옛 입력을 참조하는 모델링 2는 기존 규칙에 따라 stale이 되고 새 모델링 1의 청크가 검색 대상이 된다.

`SEC_MODELING_COMPRESS_ITEMS=1`인 모델링 1 워커는 청킹을 끝낸 뒤 Item의 `displayHtml`과 `text`를 각각 UTF-8 zlib으로 압축해 줄어드는 필드만 Neo4j 바이트 속성으로 저장한다. 결과 목록, 근거 상세, 모델링 2의 Item 로더는 기존 평문과 압축 속성을 공통 Item 형식으로 읽는다. API에는 복원한 원문 문자열을 반환한다. 운영에서 활성화할 때는 Item을 읽는 FastAPI 인스턴스를 먼저 갱신한 뒤 새 모델링 1 워커에 설정한다.

## SEC-MODELING-102: 본문 지식과 임베딩

GraphRAG Toolkit의 Source, Chunk, Topic, Statement, Fact, Entity 6종을 지원한다.
6종은 개념적 처리 순서이며 모든 노드를 단일 직렬 관계로 연결한다는 뜻은 아니다.
Item 하나당 Source 하나를 생성하고 toolkit Source ID와 Item ID를 명시적으로 연결한다.
Statement·Fact에서 Chunk와 Item까지 근거를 역추적할 수 있어야 한다.

1. Item의 소제목·문단·표 구조에 따라 청킹한다. 기본 목표 800토큰, 문장 경계의 overlap은
   최대 80토큰이다. Item 경계를 넘지 않고 표 헤더·단위·설명이 분리되지 않도록 한다.
   모델링 2는 페이지 구분선 직전의 가운데 정렬된 페이지 번호가 홀로 청크를 이룰 때 그 청크를 제외한다. `sec-chunker/7`은 `Item 6. (Reserved)`와 같은 예약 제목만 있거나 그 제목 뒤에 페이지 번호와 `Table of Contents` 푸터만 있는 Item을 모델링 2의 Source/Chunk 집계에서 제외한다. 첫 청크가 모델링 1에 있는 Item 번호·제목과 탐색용 페이지 표기만 포함할 때는 그 청크만 제외한다. 독립 탐색 청크와 선택적 Form 10-K Summary의 None/Not applicable 자리표시도 제외하지만, 같은 Item의 실제 Exhibit 본문이나 다른 Item의 부정적 공시는 보존한다. 다른 청크가 없는 경우 해당 Item의 Source를 만들지 않는다. `sec-chunker/8`은 이 필터를 유지하며, 분량 한도를 초과한 표 헤더·행과 긴 토큰 열을 유니코드 경계를 보존하여 나눈다. 회계 주석 제목 한 줄이 실제 원문에서 굵은 제목으로 확인되면 그 청크와 근거 연결은 보존하고 주제·진술을 만들지 않는다. 실질 본문이 있는 Item과 표 셀, 링크, iXBRL 수치, 모델링 1 원문은 유지한다.
2. OAuth proxy의 추출 모델로 Topic·Statement·Fact·Entity를 추출한다. 기본 sol,
   명시적 선택 luna이며 실패했다고 다른 모델로 자동 변경하지 않는다.
3. 청크의 중요한 설명·위험 메커니즘·성과 동인을 독립적으로 이해 가능한 진술로 묶고 전체 Chunk 본문은 보존한다.
   고정 개수 목표는 강제하지 않으며 모든 명제의 완전 열거를 보장하지 않는다.
   구조화 출력·참조 ID·근거·부정·가능성 표현을 검증한다. 미래 위험을 발생한 사실로 바꾸지 않는다.
4. Chunk·Statement를 로컬 Ollama의 `embeddinggemma-2:270m-nvfp4-text`, 768차원으로 임베딩한다.
5. Chunk·Statement의 Gemma 벡터를 Neo4j cosine 벡터 인덱스에 kind로 구분해 저장하고 두 검색 순위를 결합한다.

### SEC-MODELING-102-V3: 명제·관계 밀도와 최종 Topic 배정

모델링 2는 기존 공개 요청 필드를 유지한다. OAuth proxy의 선택된 sol/luna 모델로 일관된 설명·위험
메커니즘·성과 동인을 보통 1–3문장의 독립적인 중요한 명제로 묶는다. 고정 개수 목표는 강제하지 않는다.
날짜·수치·조건·부정·불확실성을 유지하며,
수식어마다 명제를 분할하거나 동일 의미를 반복하지 않는다. 전체 원문은 Chunk에 별도로 보존한다.
Topic/Fact 추출은 공급된 명제 각각을 정확히 한 번 보존하며 명제를 축약·분할하지 않는다.
명제 추출기가 빈 목록을 반환한 청크는 Toolkit의 원문 기반 Topic 추출을 건너뛴다. 청크 본문과 비어 있는 명제 증거는 보존하며, 명제 목록이 누락되거나 형식이 잘못되면 실패 처리한다.
Toolkit 파서의 내부 콜론 제거와 모델이 정확한 문장 조각으로 나눈 경우에는 원래 명제로 복구한다.
정규 Topic의 명제 헤더에 공급된 명제 전문이 그대로 있고 본문이 비어 있으면, 같은 문장을 상세 한 줄로
보완해 Toolkit이 관계 없는 Statement도 유지하게 한다. 캐시 응답과 재추출에 모두 적용하며 전체 명제 보존과
기존 Fact 검증을 계속 요구한다.
각 조각이 유일한 원명제에 대응하고 겹치지 않는 구간들이 원문 전체를 덮는지 확인하며, 공백·문장 마침표
외의 누락은 허용하지 않는다. 원래 명제 문자열을 복원하고 조각의 Fact/상세를 합친 뒤 다시 검증한다.
복구할 수 없는 응답은 캐시를 거치지 않고 청크 명제 전체를 다시 추출한다.
재추출 결과도 검증에 실패하면 해당 명제 묶음을 이분해 각 하위 묶음을 같은 규칙으로 처리한다.
검증을 통과한 결과를 합친 뒤 전체 명제의 정확한 보존을 다시 확인하며, 단일 명제 응답도
검증을 통과하지 못하면 실패로 끝낸다. 명제 N개당 재추출 호출은 최대 2N−1회다.

Entity는 명명된 기업·사업부·제품·서비스·프로그램·기관·지역을 중심으로 제한한다. 중요한 명시적
의존 관계에 꼭 필요한 구체적 자원·위험 메커니즘도 허용한다. 일반 고객·공급자·경쟁자 집단,
지표·채널·부차적 결과를 모두 노드로 승격하지 않는다. Fact는 핵심 사업·의존·위험 관계를 선택하고
분류용 Fact·중복 역관계·목록의 모든 조합을 만들지 않는다. 적절한 상대 Entity가 없는 중요한
특성·지표는 간결한 속성 Fact로 보존할 수 있다. Entity/Fact 최소 개수는 강제하지 않으며,
Fact가 없는 명제도 Statement로 남긴다. 이는 관계 그래프의 선별 정책이며 원문 정보 삭제가 아니다.

허용 Topic은 다음 8개다: `Business Model and Products`, `Competition and Growth`,
`Supply Chain and Operations`, `Product Quality and Security`, `Regulation and Legal`,
`Workforce and Intellectual Property`, `Financial Performance and Metrics`, `Macroeconomic Exposure`.
최종 Topic은 자유 생성 결과를 그대로 사용하지 않고 직접 OpenAI Decisions API `gpt-6-luna`의
Statement별 8지선다 확률로 다시 배정한다. 한 청크에서 최대 2개 Topic만 선택한다.
각 단일·쌍 후보에 대해 Statement별 후보 내 최대 확률을 더하고 가장 큰 합을 선택한다.
동률은 더 적은 Topic 수, 정책 목록 순서로 결정한다. 각 Statement는 선택된 Topic 중 최대 확률의
하나에 배정하며 동률은 목록 순서로 결정한다. Topic ID는 Toolkit의 Source 범위를 유지한다.

Decisions는 `SEC_DECISIONS_API_KEY` 또는 `OPENAI_API_KEY`를 사용하고 OAuth proxy로 fallback하지 않는다.
질문 ID·개수·중복·선택지·확률을 검증하며 거절·잘못된 응답·호출 실패는 빈 성공 결과로 게시하지 않는다.
일반 모델링 2 워커의 `SEC_MODEL2_TOPIC_WORKERS`는 한 Item 내 청크 주제 분류의 동시 요청 수를 1~4로 설정한다. 기본값은 1이며, 청크 순서와 분류 제공자·모델·입력·캐시·결과 검증을 유지한다. 같은 배치에서 동일한 분류 입력은 진행 중인 요청도 공유한다. 동일 로컬 캐시를 사용하는 모델링 프로세스는 기존 추출 응답과 주제 분류 캐시의 키별 파일 잠금으로 미적중 요청 하나를 공유한다. 성공한 응답만 원자적으로 게시하며 키 형식 및 기존 응답 검증은 유지한다. 벤치마크 계측은 별도의 `SEC_BENCHMARK_TOPIC_WORKERS`를 사용한다.

모델링 2는 현재 Item ID의 분류 응답 캐시를 우선 사용한다. 현재 캐시가 비어 있으면 같은 공시의 직전 모델링 2 게시본이 사용한 모델링 1 Item을 대조한다. 원문 해시, Item의 구조 ID·코드·제목·본문·HTML·콘텐츠 해시가 모두 같을 때 이전 Item ID로 캐시를 조회한다. 같은 분류 정책·청크·명제에 해당하고 응답 검증을 통과한 경우에만 재사용한다. 검색과 근거는 현재 Item으로 연결하고, 분류 응답의 출처 Item은 `classificationSourceItemId`에 기록한다. 캐시 재사용 조건이 충족되지 않으면 현재 Item으로 분류를 실행한다.
추출과 최종 배정의 정책·프롬프트·모델은 캐시와 게시 config hash에 반영한다. 이전 정책 캐시는 재사용하지
않으며 활성 결과는 성공한 새 generation의 검증·게시 전까지 보존한다. 기본 API 필드·6종 그래프·근거 및
Chunk/Statement 임베딩 계약은 유지한다. 같은 Source의 동일 Statement가 여러 Chunk에 나타나면
노드 ID는 공유하면서 모든 출현 Chunk로 근거 연결을 검증·보완한다. 이 build 정책은 추출 캐시와
별도로 버전 관리한다. 기존 게시 결과 유지보수는 실행 당시 config hash를 바꾸지 않고 별도 기록한다.
임베딩 전환 전 모델링 2 v3의 전용 HTTP 시나리오와 AAPL·CPNG·NVDA 실제 게시 표본에서 6종 노드, 근거 연결 및 1536차원 Chunk·Statement 벡터를 확인했다. CPNG 반복 본문 2개 Chunk에는 원문에 일치하는 기존 진술의 합집합과 새 Decisions가 보완되어 있으며 `recoveryReason`으로 식별한다. 수식 범위·관계 정밀도·원문 의미 보존과 검색 품질의 일반화는 미검증이다. [모델링 2 HTTP 시나리오](../../../3-langgraph-fast/bruno-api-tests/22-sec-model2-http/).

SEC 모델링 1·2, 근거 검색, lexical pilot 및 벤치마크가 Ollama의 `/api/embed`를 사용한다.
`SEC_OLLAMA_BASE_URL` 기본값은 `http://127.0.0.1:11434`이며 임베딩 API 키가 필요 없다.
검색 문서에는 `title: none | text: `, 질의에는 `task: search result | query: `를 붙인다.
벡터와 캐시의 입력 계약은 `gemma-retrieval/1`이며 모델·차원·입력 버전·프롬프트를 캐시 키에 포함한다.
[EmbeddingGemma 2 모델 카드](https://gemma.ai/models/embeddinggemma/model-card-v2/)

새 벡터는 `SecVector.gemmaEmbedding`과 `sec_evidence_embedding_gemma`에 저장한다.
Neo4j 5.26 워커에서 `SEC_MODELING_COMPACT_VECTOR_WRITES=1`을 설정하면 새 Gemma 벡터를 `db.create.setNodeVectorProperty`로 저장한다. 같은 프로퍼티와 색인을 사용하며 활성 세대의 노드와 근거 ID를 보존한다. 격리된 Neo4j 5.26.24 두 인스턴스에 각각 768차원 float32 벡터 2,048개를 저장한 뒤 체크포인트 기준 배열 파일이 13,639,680바이트에서 6,823,936바이트로 줄었다. 캐시가 동일한 값 목록을 반환했고 12개 공통 질의의 정확한 코사인 점수와 상위 10개 순서가 같았다. [Neo4j 벡터 색인 문서](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/)
기존 1536차원 벡터·색인, 활성 publication, 근거 ID를 보존한다.
`uv run --env-file .env python scripts/backfill_sec_gemma_vectors.py --all-active` 또는
`--filing-id <filing-id>`를 `3-langgraph-fast`에서 실행하면 게시된 모델링 2의 텍스트에서
로컬 벡터를 추가한다. 완료된 벡터는 재실행에서 건너뛴다. 아직 전환되지 않은 근거는 키워드 검색을 사용한다. 같은 세대의 일부 근거만 전환된 경우에도
두 종류의 결과를 함께 검색해 `hybrid` 모드와 항목별 점수를 반환한다.
Ollama 연결·응답 실패 시 운영 검색은 같은 게시 범위의 키워드로 검색한다.
기존 lexical pilot은 키워드와 그래프 경로로 조회할 수 있고 새 세대로 복제하면 Gemma 벡터를 만든다.
새 세대의 A/B/C 질의는 같은 모델로 임베딩하며 공유 질의 캐시는 입력 버전별로 분리한다.

Toolkit 패키지를 고정 버전으로 설치하고
ignored reference checkout에 런타임을 의존시키지 않는다. Neo4j vector adapter는 별도로 구현한다.

## SEC-MODELING-103: 선별형 XBRL 사실 (v2)

결정: SEC-MODELING-103-V2. Arelle 원본 파싱 → 정적 DROP → 원문 근거 연결 → 후보 배치 →
규칙·OpenAI Decisions 중요도 선별 및 단일 분류 → 결과 검증 → 게시. 모델링 1·2 결과에 의존하지 않으므로
여섯 양식 모두 수집 원문만으로 실행한다. 정상 HTML에 인라인 XBRL이 없으면 `hasInlineXbrl=0`과 0개의 사실을 게시한다. 인라인 태그가 있는 잘못된 원문이나 필수 taxonomy 해석 실패는 성공으로 게시하지 않는다. 공동 제출 공시는 명시된 문맥·법인 차원의 CIK에 따라 요청 기업의 사실만 선별하고, 타 발행사 사실 수를 `otherIssuerFacts`에 기록한다.

SEC 아카이브의 개별 taxonomy 첨부 파일을 가져오지 못하면 같은 공시 번호의 공식 전체 제출 텍스트(`.txt`)에서 일치하는 파일명을 찾는다. 제출 헤더의 공시 번호, 유일한 파일명, XML 루트를 확인하고 파일을 임시 경로에서 Arelle에 제공한다. 전체 제출본은 64 MiB, 개별 추출 파일은 16 MiB로 제한한다. 동일 공시에서 원본 taxonomy를 확보할 수 없는 경우에는 게시를 실패 처리한다.

### 정적 사전 제외

`3-langgraph-fast/src/domains/sec_modeling/model3_policy.json`을 버전 관리한다. 정책 변경 후 worker를 재시작하여 적용한다.
`^https?://fasb\.org/us-gaap/[0-9]{4}$` namespace의 Concept는 회사·차원·기간과 무관하게 무조건 DROP한다.
접두사 문자열이 아니라 namespace URI로 판단한다. 다른 표준 taxonomy와 기업 확장 Concept는
후보로 통과하며 자동으로 중요한 것으로 간주하지 않는다. 제품·지역별 매출이나 고객 집중도도
us-gaap이면 제외되는 정책상 손실을 수용한다. 원본과 모델링 1은 삭제하거나 변경하지 않는다.

### 선별 및 근거

OpenAI Decisions API `POST https://api.openai.com/v1/decisions`, `gpt-6-luna`를 직접 호출한다.
OAuth proxy·Chat Completions·Responses API로 대체하거나 자동 fallback하지 않는다.
`SEC_DECISIONS_API_KEY`가 있으면 사용하고, 없으면 공용 OpenAI API 키인 `OPENAI_API_KEY`를 사용한다.
기존 `OPENAI_BASE_URL`은 OAuth proxy일 수 있으므로 Decisions의 base URL로 사용하지 않는다.

후보별 predicate 질문으로 중요도 확률, choice 질문으로 단일 분류와 각 선택지 확률을 받는다.
초기 정책은 importanceProbability >= 0.7 및 categoryConfidence >= 0.6을 모두 만족할 때 선정한다.
이 임계값은 검증된 정확도 보장이 아닌 조정 가능한 초기값이다. `OTHER`도 동일한 중요도 기준을 적용한다.
거절 응답·불충분한 근거는 선정하지 않는다. 응답의 질문 ID·개수·중복·분류 enum·확률 범위를 검증한다.
값·단위·기간은 Arelle 결과를 그대로 저장한다. 표 행·헤더, 인접 본문과 Inline XBRL continuation을
길이 제한 안에서 추출하고, 잘린 근거에는 truncated를 표시한다. sourceFactId가 없으면 파서가 생성한
위치 기반 sourceXPath로 연결한다. 원문은 신뢰하지 않는 입력이며 그 안의 지시를 따르지 않는다.

Decisions는 자유 설명문을 생성하지 않는다. selectionReason은 모델이 작성한 설명이 아니라 반환 확률,
선택 분류와 임계값을 사용한 결정적 정책 판정문이다. 근거 ID도 모델이 생성하지 않고 원문 연결기의 ID를 사용한다.
importanceProbability, categoryConfidence, categoryProbabilities와 selectionProvider/Model을 저장한다.
잘못된 의미 해석을 기계 검증만으로 보증하지는 않는다.

후보는 메모리에서 처리하며 미선정 Fact를 그래프에 저장하지 않는다. 정책·프롬프트 hash를 기록한다.
배치 사이 취소와 generation 게시·fencing 경계를 유지하고 workUnitId 및 제공자 usage를 진행 이벤트로 전달한다.
로컬 결정 캐시는 정책/프롬프트/제공자/모델/후보 내용으로 구분하고 이전 OAuth 결과를 재사용하지 않는다.
API 응답의 확률과 분류를 캐시에서도 재검증한다. 캐시·키는 커밋하지 않는다.

공식 명세: [Decisions 가이드](https://developers.openai.com/api/docs/guides/decisions),
[Create a decision](https://developers.openai.com/api/reference/resources/decisions/methods/create).
요금은 호출 횟수 고정 가격이 아니라 입력 토큰·캐시에 따라 달라진다. 출력 토큰은 과금하지 않는다.

### 그래프 스키마

```text
Company -FILED-> Filing -HAS_XBRL_FACT-> XbrlFact -OF_CONCEPT-> Concept
```

- Company·Filing 재사용. 추가 도메인 노드는 XbrlFact·Concept 2종이다.
- XbrlFact: decimal 문자열 값, rawValue, valueType, decimals/scale/sign/format/isNil,
  기업 식별자, 기간 종류·날짜, sourceContextIds, dimensionsJson, unitJson, evidenceJson,
  sourceFactId/sourceXPath, duplicateGroup/conflict, parserVersion/taxonomyHash, filingId/generationId,
  analysisCategory, importanceProbability, categoryConfidence, categoryProbabilitiesJson, selectionReason,
  selectionPolicyVersion/Hash, selectionPromptHash, selectionProvider/Model.
- Concept: namespaceUri, localName, label, dataType, periodType, balance, taxonomyHash, generationId.
  namespace·taxonomy 차이를 무시해 기업 간 Concept를 병합하지 않는다.
- Context·Dimension·DimensionValue·Member·Unit 노드는 생성하지 않는다. 그 정보는 Fact 속성에 보존한다.
- XbrlFact에 SecRecord 라벨도 붙여 같은 물리 노드를 조회용으로 재사용한다. 별도 Fact 복제 노드는 만들지 않는다.
  공시별 조회에 SecRecord.generationId 인덱스를 사용한다. API는 기존 context/dimensions/unit 객체 형태를 유지한다. source evidence는 가공된 텍스트이며 원본 HTML 복사가 아니다.

### 단일 분류

`analysisCategory`는 다음 enum 하나이며 배열이나 `isBusinessKpi`는 사용하지 않는다.

| 값 | 범위 |
| --- | --- |
| OPERATING_PERFORMANCE | 기업 KPI·고객·판매량·제품/사업부/지역별 실적·수익성·운영 효율 |
| INVESTMENT_AND_RESTRUCTURING | 설비/지분 투자·인수·매각·사업 진출/철수 |
| DEPENDENCIES_AND_COMMITMENTS | 거래처/지역 집중·구매 약정·리스·공급자 금융 |
| CAPITAL_AND_SHAREHOLDER_RIGHTS | 일반 차입·발행·배당·자사주·의결권·희석 |
| LEGAL_REGULATORY_AND_INCIDENTS | 소송·규제·세무 분쟁·사이버 사고·보상 |
| OTHER | 나머지 중요한 사실; 근거 부족을 대신하지 않음 |

직접 측정한 대상을 기준으로 한다. 인수 대금은 투자, 인수 자금 차입은 자본 구조다.
신사업 매출은 운영 성과, 투자액은 투자다. 소송 보상은 지급 의무여도 법률·규제·사고다.
자사주 매입 승인은 자본 정책이며 미래 지급 의무로 바꾸지 않는다. 각 분류의 중요도는 별도 판단한다.

### 초기화와 지원 경계

`uv run --env-file .env python scripts/reset_sec_model3.py`는 삭제 대상만 계산하고 `--apply`로 실행한다.
생성된 모델링 3 도메인·조회·게시 노드만 대상으로 하며 실행 중인 작업이 있으면 중단한다.
Company/Filing/Item/SecVector는 보호하고, PostgreSQL 원본·실행 이력은 보존한다.
관리 화면은 그래프 게시 상태를 현재 결과의 기준으로 사용하여 과거 SUCCEEDED 이력을 현재 결과로 오인하지 않는다.
모델링 3는 선별 fact 스키마로 재구축하는 계약을 사용한다. 삭제·재처리 실행 여부와 샘플 품질은 현재 게시 상태 및 이 문서의 검증 범위로 확인한다.

## SEC-MODELING-104: 실행 상태와 결과 게시

PostgreSQL `sec_modeling` namespace에 jobs, runs, work_units, events를 관리한다.
공시·단계별 활성 실행의 중복을 DB에서 막는다. 짧은 transaction으로 claim한 뒤 DB lock을
유지하지 않고 Python을 호출한다. lease와 execution token으로 오래된 실행기의 갱신을 차단한다.
긴 Item을 처리하는 동안 Python은 진행 이벤트가 없는 15초마다 NDJSON 빈 줄을 보내 HTTP 연결을 유지한다. BFF는 빈 줄을 건너뛴다. 재시도는 새 run으로 생성하고 이전 오류·이벤트를 보존한다. 청크별 성공 결과를 검증 후 재사용한다.

Neo4j 결과는 generation별 staging으로 생성한 뒤 검증을 통과한 generation만 활성화한다.
검색·결과 목록은 활성 generation만 사용한다. 이미 게시된 과거 generation의 evidence ID는
인용 재현을 위해 조회할 수 있고 `isActive`로 현재 활성 여부를 함께 반환한다. staging 근거는 공개하지 않는다. 실패·취소로 기존 성공 결과가 사라지지 않아야 한다.
모델링 1 변경 시 이전 입력을 사용한 모델링 2를 stale로 표시한다. 모델링 3은 원본에 독립적으로
의존한다. 그래프 게시 후 BFF 상태 반영 전에 중단되면 게시 기록으로 복구한다.
모델링 1·2 및 공유 그래프는 보존한다. 모델링 3의 기존 생성 데이터는 SEC-MODELING-103-V2 초기화 대상이다. 과거 실행 이력을 만들어 넣지 않는다.

## SEC-MODELING-105: API와 Admin

BFF `/api/sec/modeling`은 공시 목록, 단계별 run 생성, run 상세·이벤트 조회, 취소·재시도,
단계별 결과 조회를 제공한다. 생성은 202, 잘못된 요청은 400, 입력 미준비·중복 실행은 409다.
내부 FastAPI 실행은 서비스 키와 execution token을 사용한다. 키는 브라우저에 전달하지 않는다.
Admin은 약 2초 polling과 해제 시 AbortController를 사용하고 상태·오류·진행 수·재시도·취소를 표시한다.
Item HTML/text, lexical 근거, 정형 사실과 검색 시험을 제공한다. 별도의 전체 인증 시스템은 이번 범위 밖이다.
‘모델링 2 추출 모델’ 선택은 모델링 2 실행 요청에만 적용한다. 모델링 1 실행은 추출 모델 없이 본문 검색 청크를 게시한다.

관리 통계는 필터에 맞는 공시의 전체·원문 보유 수를 한 번 집계하고, 최근 실행이 있는 공시만 단계별 상태 집계와 조인한다. 실행 이력이 없는 수는 전체 공시 수에서 단계별 최신 실행이 있는 수를 빼서 구한다. 운영 DB의 같은 읽기 스냅샷에서 기존·변경 집계 9개 조건의 결과가 일치했다. 실제 BFF에서 동시 전체 조회 4건과 최대 4개씩 실행한 전체·양식별 조회 7건이 모두 HTTP 200을 반환했다. Playwright MCP에서는 전체 원문 159,503건과 8-K/A 원문 2,489건을 확인했고, 8-K/A 메타데이터 19,537건이 세 단계에 동일하게 표시됐다.

| FastAPI 공개 인터페이스 | 책임 |
| --- | --- |
| POST /api/sec-analysis/search | query, filingIds, itemCodes, topK를 받아 근거 반환 |
| POST /api/sec-analysis/facts/query | 공시·Concept·기간·차원·단위·analysisCategory로 선별 사실 조회 |
| GET /api/sec-analysis/evidence/{evidenceId} | 검색 근거와 해당 Item 조회 |

검색은 회사·공시 필터를 강제하고 [공시별 활성 검색 범위](#sec-modeling-101-rag-모델링-1-본문-검색)만 조회한다. Chunk·Statement 검색 순위를 결합하고
근거를 중복 제거한다. 필터 후 ANN 후보가 부족하면 최초 3개 보고서 범위에서 exact cosine을
보완한다. topK 기본 10, 최대 50. 검색 API는 답변 문장을 생성하지 않으며 LangGraph Agent가
반환된 근거·사실을 사용해 설명한다.

정형 사실의 `conceptQName`과 차원 QName은 접두사 문자열 대신 `{namespaceUri}localName`을
사용한다. `unit` 필터에는 반환된 unit 객체(numerator/denominator measure 배열)를 JSON
문자열로 전달한다. JSON 키·공백·measure 순서는 비교 결과에 영향을 주지 않으며, 분자·분모와
measure 중복은 보존해 USD와 USD/share를 구분한다. 잘못된 단위 JSON은 일치 결과가 없다.
`USD`라는 단축 문자열을 자동 해석하지 않는다.

## SEC-MODELING-106: 대량 실행

- 모델링 1은 원문이 수집된 여섯 양식 전체를 대상으로 한다. 공개된 색인 세대의 원문 해시가 계획과 일치하면 건너뛴다.
- 모델링 2·3은 위 원문 보유 집합 중 기준일에 고정한 S&P 500 소속 CIK이고 제출일이 기준일 직전 1년인 공시에만 요청한다. 기준일을 포함하며 전년도 동일 날짜는 제외한다. 동일 회사의 복수 주식 종목을 동일 SEC CIK로 한 번만 매칭한다. 원문이 없는 최근 공시는 별도 수치로 남긴다.
- `2026-12-08` 기준 목록은 503개 종목·500개 CIK이며 로컬 회사 테이블에서 500개가 매칭됐다. 메타데이터 1,057,408건 중 원문 보유 159,503건이 모델링 1 범위다. 최근 1년 구성 기업의 메타데이터 8,346건 중 원문 보유 6,853건이 모델링 1·2·3 범위다. [기준일 구성 목록](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies) · [S&P DJI 지수 발표](https://www.spglobal.com/spdji/en/indices/equity/sp-500/)

`pnpm -C 2-bff-apps sec:modeling:batch plan --as-of YYYY-MM-DD --constituents <snapshot.json> --manifest <new-path.json>`은 읽기 전용 PostgreSQL 스냅샷으로 대상·원문 해시를 고정한다. 구성 파일은 `asOf`, `source`, `constituents[{cik,ticker}]`를 포함한다. 작업용 명단·대상·실행 로그는 Git에 넣지 않는다. `run --apply --manifest <path> --cohort sp500|remaining --bff <local-bff>`는 경로별 실행을 제출한다. `audit --manifest <path> --cohort all`은 감사 시작 시 활성 게시 목록을 조회하고 계획에 속한 게시 후보의 상세 상태만 요청한다. 계획 전체를 순회해 목록에 없는 공시는 미게시로 세고, 상세 응답의 원문 해시·모델링 1 검색 청크 집계·모델링 2 입력 세대를 확인한다.

단계나 재시도 범위를 지정하지 않은 감사에서 `completed.filings`는 코호트별 필수 단계가 모두 게시된 공시를 세고, `completed.recentSp500`는 이 중 모델링 1·2·3이 모두 게시된 최근 S&P 500 공시를 센다. CLI 검증에서는 모델링 1이 다시 게시되어 모델링 2의 입력 세대가 오래된 공시가 완료 집계에서 제외되는 경우를 확인했다. 운영에서는 고정된 전체 명단과 S&P 500 명단을 각각 끝까지 순회해 두 감사의 `completed.recentSp500` 결과가 일치했다.

전용 BFF 인스턴스와 러너는 동일한 `SEC_MODELING_WORKER_BATCH_TAG`를 사용한다. 같은 태그의 작업만 claim·lease 조정하며 기존 일반 큐의 대기 작업을 가져오지 않는다. 기본 워커는 단일 슬롯을 유지한다. 대량 실행에서는 워커를 별도 FastAPI 프로세스에 연결하고 `SEC_MODELING_WORKER_LANE`으로 작업을 제한한다. `source`는 1단계, `stage-2`는 2단계, `stage-3`은 3단계 작업을 맡는다. `analysis`는 2·3단계를 같은 워커에서 처리한다. 같은 태그의 단계별 동시 실행 수는 기본 1이며 동일 공시의 동시 실행을 차단한다. `source` 전용 BFF 인스턴스를 별도 FastAPI 프로세스에 추가할 때는 모두 같은 `SEC_MODELING_SOURCE_MAX_ACTIVE`(1~4)를 사용한다. 슬롯을 늘려도 다른 단계의 동시 실행 수는 바뀌지 않는다. 모델링 2를 별도 프로세스 두 개에 분산할 때 두 BFF 모두 `SEC_MODELING_STAGE2_MAX_ACTIVE=2`를 사용한다. 두 FastAPI가 같은 로컬 추출·주제 분류 캐시를 공유하도록 하고 각각 `SEC_MODEL2_EXTRACTION_THREADS=4`, `SEC_MODEL2_TOPIC_WORKERS=1`로 실행하면 기존 단일 워커의 추출 8스레드와 주제 분류 2슬롯 합계를 유지한다. 모델링 2 전용 러너는 최대 2개 공시를 접수한다. `--source-only`로 모델링 1을 별도로 제출하거나, `--cohort sp500 --analysis-stage 2|3`으로 S&P 500 범위의 한 단계만 제출할 수 있다. 모델링 1 전용 코호트와 3단계 전용 러너는 코호트당 최대 4개 공시를 먼저 접수해 별도 워커에 공급한다. XBRL 워커는 다른 단계가 처리 중인 공시를 건너뛰고 처리 가능한 공시를 접수 순서대로 실행한다. 모델링 1 전용 워커의 작업 확인 주기는 250ms이며, 실행 명령의 1단계 상태 확인 주기는 500ms다. 배치용 FastAPI는 개발 자동 재시작 없이 실행한다. 작업 제출과 세대 확인은 기존 API를 사용한다. 러너 종료 후 같은 스냅샷으로 다시 실행하면 실제 활성 결과를 확인하고 남은 작업을 선별한다. 실패 결과는 작업별 NDJSON에 남긴다. `run --retry-from <journal.ndjson>`은 같은 계획 해시에 속한 최신 미게시 실패 단계만 다시 접수한다. 기본 여유 공간 기준 아래로 내려가면 추가 작업 제출을 멈춘다. 격리 PostgreSQL에서 같은 태그라도 서로 다른 공시만 1·2·3단계 워커에서 동시에 claim되고, 같은 공시는 중복 실행되지 않는 것을 확인했다. 한 개의 모델링 1이 실행 중일 때 두 슬롯 조건으로 동시에 claim해 추가 한 건만 접수되는 것도 검증했다.

모델링 2 전용 러너에 `--wait-for-source`를 추가하면 현재 모델링 1 게시본을 기다리는 공시를 모아 다음 순회에서 15초 간격으로 다시 확인한다. 모델링 1 게시가 확인된 공시만 모델링 2에 접수한다. 이미 접수에 실패한 공시는 로그에 남기며 같은 프로세스에서 반복 요청하지 않는다. CLI 통합 테스트에서 먼저 준비된 공시와 나중에 준비된 공시가 각각 한 번씩 접수되고, 범위 밖 공시는 접수되지 않는 것을 확인했다.

로컬 대량 실행은 모델링 1 슬롯을 4개로 운영한다. 같은 길이의 280초 운영 구간에서 모델링 1 워커 3개는 공시 129건·청크 10,169개를, 워커 4개는 공시 170건·청크 10,409개를 게시했다. 두 구간의 공시 구성이 달랐으며, 네 슬롯 모두 동시 실행되는 것을 확인했다.

각 실행이 시작될 때 Neo4j 제약과 검색·세대 인덱스 상태를 두 개의 읽기 쿼리로 확인한다. 스키마가 준비된 일반 실행은 DDL 및 인덱스 대기 호출을 생략한다. 로컬 스키마가 준비되지 않았거나 명시적인 마이그레이션을 실행하면 기존 생성 절차를 사용하고 다시 검증한다. 격리 테스트에서 정상, 로컬 초기화, 배포 프로필의 스키마 누락을 재현했고 실제 배치 Neo4j에서 읽기 쿼리 두 건으로 사전 검증을 끝냈다.

Neo4j 모델링 드라이버는 30초 이상 유휴 상태인 풀 연결을 재사용하기 전에 연결 상태를 확인한다. 긴 Item의 추출·분류 후 다음 벡터를 저장할 때 끊어진 연결을 교체할 수 있다. 이미 전송된 그래프 쓰기를 이 검사로 다시 요청하지 않는다.

벡터 캐시는 입력 해시마다 같은 모델·입력 버전·차원의 기존 벡터 한 개를 조회한다. 처음 조회한 값이 유효하지 않으면 해당 해시의 다른 저장본을 확인하고 정상 벡터가 없을 때만 다시 임베딩한다. 실제 Neo4j의 중복이 많은 해시 32개에서 반환 행을 173개에서 32개로 줄였다. 이 표본은 전체 모델링 처리량과 별도로 측정했다.

직접 Decisions 요청이 일시적으로 HTTP 429를 반환하면 같은 요청을 최대 두 번 다시 보낸다. `Retry-After`의 초 값 또는 HTTP 날짜를 우선 적용하며, 유효한 값이 없으면 5초와 15초를 사용한다. 요청한 대기 시간이 60초를 초과하거나 응답이 사용량 한도·결제 한도 초과를 명시하면 즉시 실패로 남긴다. 모델링 2의 상위 분류 호출은 HTTP 429를 별도로 재시도하지 않는다. 확정된 한도 소진을 받으면 해당 모델링 2·3 배치 러너는 새 제출을 중단하고 접수한 작업을 끝까지 확인한다. 원문 전용 러너는 계속 진행한다. 모의 HTTP 전송과 러너 회귀 테스트로 재시도 상한과 접수 중단을 검증했다.


Decisions 할당량을 기다리는 동안 `3-langgraph-fast`에서 아래 명령으로 모델링 2의 OAuth 추출 응답 캐시를 채울 수 있다. 같은 계획의 최근 1년 S&P 500 중 원문 해시가 일치하고 `searchableChunks`가 기록된 모델링 1 활성 게시본을 읽는다. 모델링 2 게시본이 이미 유효한 공시는 건너뛴다. 현재 BFF 기업명, 동일한 프롬프트·청킹·모델과 기존 파일 잠금 캐시를 사용한다. 프로세스당 추출 스레드는 최대 4개다. OAuth 프록시가 `Too many concurrent requests`를 반환하면 해당 공시를 20초와 45초 뒤까지 두 번 재시도하며 앞서 채운 응답을 재사용한다. `extraction-warmed` 로컬 저널을 유지해 중단 이후 같은 입력 세대를 건너뛰며, 캐시를 초기화하면 새 저널로 재실행한다. 이 과정에서 Decisions 호출, Neo4j 쓰기, BFF 모델링 실행 접수 및 모델링 2 게시가 발생하지 않는다.

```bash
PYTHONPATH=src uv run --env-file .env python scripts/warm_sec_model2_extraction.py \
  --manifest ../.tmp/sec-modeling-bulk-20261208/manifest.json \
  --journal ../.tmp/sec-modeling-bulk-20261208/model2-extraction-warm.ndjson \
  --bff-url http://127.0.0.1:2980 --limit 1
```

격리 회귀에서는 동일 입력을 일반 Toolkit 추출 경로로 다시 처리해 명제와 주제의 캐시 키가 일치하고 새 모델 호출이 발생하지 않는 것을 확인했다. 검색 청크 지표가 없는 과거 게시본을 건너뛰고, 프록시 동시 요청 한도 오류에서만 재시도하는 조건도 CLI 회귀에서 확인했다. 실제 배치에서는 Hormel Foods `10-K` 266개 청크와 Becton Dickinson `8-K` 11개 청크의 추출 캐시를 준비했다. 워밍업 저널은 추출만 기록하며 활성 모델링 2 감사에는 포함하지 않는다.

운영 추출에서 `10-Q` `0001628280-26-069377`이 프록시 동시 요청 한도에 걸렸고, 20초 대기 후 자동 재시도로 완료했다. 완료 기록이 남은 Item 10개와 청크 296개를 캐시 파일만 사용해서 다시 읽었다.

운영 추출 저널의 공시 46건에서 고정 원문 해시와 현재 모델링 1 입력 세대를 대조하고 모델 호출을 차단해 재실행했다. 다섯 양식의 청크 3,220개를 캐시 응답 5,852개로 처리했다. 이 검증은 추출 완료 공시를 대상으로 했으며 결과는 모델링 2 활성 게시 감사와 별도로 관리한다.

## 인수 기준

| ID | Given / When / Then |
| --- | --- |
| SEC-VAL-101 | 실제 3개 보고서 / 모델링 1 실행 / 각 23 Item, 표·단위·수치 보존 및 위험 HTML 제거 |
| SEC-VAL-102 | 게시된 Item / 모델링 2 실행 / 6종 노드·근거 연결·Chunk·Statement 두 임베딩 종류 검증 |
| SEC-VAL-103 | 실제 XBRL / 모델링 3 실행 / decimal 값·기간·단위·차원·출현 근거 검증 |
| SEC-VAL-104 | 실행 중인 작업 / 중복·취소·실패·재시도·재시작 / 중복 방지와 이전 성공 결과 유지 |
| SEC-VAL-105 | KO 15개·EN 15개 gold 질문 / topK10 검색 / Recall@10 ≥90%, 다른 공시 혼입 0, 근거 연결 100% |
| SEC-VAL-106 | 실제 Admin / 실행·진행·결과·검색 조작 / MCP 브라우저에서 사용자 동작 검증 |
| SEC-VAL-107 | 모델링 1만 게시된 공시 / 검색 및 근거 상세 조회 / 768차원 벡터로 Chunk를 검색하고 같은 공시·Item의 원문을 확인한다. 활성 모델링 2가 연결된 공시와 섞어서 검색해도 각 공시의 올바른 세대를 사용한다. 재게시 후 이전 인용은 계속 열리며, 임베딩 장애로 재게시하지 못해도 직전 게시본에서 키워드 검색을 제공한다. |

Bruno API E2E, Storybook, lint/typecheck/단위 테스트를 해당 변경 범위에 수행한다.
실제 모델 호출·실제 보고서 검증과 fixture 기반 장애 검증을 구분한다. 검증 자원 정리까지
확인해야 완료이며 미실행 검증을 PASS로 기록하지 않는다.

## 현재 검증 범위

라이브 관리 API의 기본 범위에서 모델링 세 단계의 지원 건수는 각각 1,057,408건이었다. 이 중 원문 수집 완료 159,503건과 원문 미보유 897,905건을 확인했다. 최근 1년 S&P 500 계획의 실제 AMD `10-K/A`, Honeywell `10-Q/A`, Crown Castle `8-K/A`는 각각 검색 청크 41개, 52개, 16개를 게시했고, 각 공시로 범위를 제한한 검색에서 원문 Item과 이어진 벡터 결과 3건을 반환했다.

여섯 양식에서 모델링 1·2·3이 모두 게시된 실제 표본을 하나씩 확인했다. `10-K`는 `0001045810-26-000021`, `10-K/A`는 `0000002488-26-000021`, `10-Q`는 `0001660134-26-000087`, `10-Q/A`는 `0000773840-26-000127`, `8-K`는 `0000753308-26-000090`, `8-K/A`는 `0001051470-26-000091`이다. 각 공시의 세 단계 원문 해시를 계획과 대조하고 모델링 2의 입력이 현재 모델링 1 세대인지 확인했다. Honeywell `10-Q/A`의 활성 모델링 2에는 Chunk 52개, Statement 146개, Fact 143개가 있다.

전체 배치 감사에서는 모델링 1의 검색 청크 지표도 확인한다. 위 `10-K` 표본의 활성 세대는 세 단계 원문 해시와 모델링 2 입력이 일치했으나 모델링 1에 `searchableChunks`가 없었다. 감사 API 응답으로 이 공시가 모델링 1·2 재처리 대상으로 남고 모델링 3은 게시 건수에 포함되는 것을 확인했다. 동일한 기준으로 여섯 양식 모두에서 모델링 1 게시가 집계됐다.

라이브 Neo4j에서 전체 계획 159,503건의 감사 실행이 게시 목록을 먼저 조회하도록 바꾼 뒤 12.25초에서 0.91초로 줄었다. 두 감사 사이에 모델링 1 게시 한 건이 추가됐으며 모델링 2·3 집계는 같았다. 회귀 테스트는 목록 누락, 원문 해시가 다른 세대와 과거 모델링 1 입력을 참조하는 모델링 2가 완료로 집계되지 않는 것을 확인한다.

Xcel Energy `10-Q` `0000072903-26-000181`에서 `Sept.` 보고일 처리를 수정하고 모델링 1을 재실행했다. 계획과 일치하는 활성 세대의 청크 203개와 벡터 검색 결과 3개를 확인했다. Decisions API가 `insufficient_quota`를 반환하는 동안에도, 원문 해시가 일치하고 XBRL 태그가 없는 최근 S&P 500 공시 8건은 모델링 3을 게시했다. 여덟 게시본 모두 `hasInlineXbrl`, 후보 사실 및 선택 사실이 0이었다.

운영 배치의 `8-K` `0001171843-26-007176`은 원문 보고일 `November 5th, 2026`을 정규화해 원문 해시가 일치하는 새 세대에 Item 3개와 청크 12개를 게시했다. 벡터 검색 결과 3건이 활성 원문 근거로 연결됐다. 월 우선·일 우선 서수 표기와 다른 보고일의 거부를 포함해 SEC 회귀 테스트 98건이 통과했다.

운영 배치의 `8-K` `0001193125-26-447656`은 원문 보고일 `Nov. 4, 2026`을 정규화한 뒤 재실행해 Item 3개와 검색 청크 11개를 게시했다. 벡터 검색 결과 3건의 원문 근거 조회가 모두 활성 세대의 Item을 반환했다. 영문 월 약어의 마침표와 실제 보고일 불일치를 검증한 SEC 회귀 테스트 101건이 통과했다.

CRH `8-K` `0001628280-26-035552`는 원문 사건일과 SEC 제출 헤더 날짜를 구분한 후 재실행해 Item 4개와 검색 청크 18개를 게시했다. 격리 SEC 회귀 104건과 XBRL 양식 회귀 27건, 운영 Bruno 게시 상태·벡터 검색 2건이 통과했다. 같은 활성 세대에서 모델링 2 추출 캐시를 채우고, 모델 호출을 차단한 재실행에서 캐시 응답 26개를 읽어 청크 18개를 처리했다. 같은 저장 원문을 Arelle에서 읽어 모델링 3의 발행사·양식·날짜 검증을 통과한 후보 50개를 확인했다. 이 검증에서 모델링 2·3의 Decisions 분류와 게시는 실행하지 않았다.

Clorox `10-K` `0000021076-26-000034`의 계획과 해시가 일치하는 원문을 새 파서로 읽기 전용 재검사했다. 마침표가 있는 항목 번호를 정규화하여 표준 Item 23개를 구조화했고 SEC 회귀 105건이 통과했다. Clorox의 활성 모델링 1은 단일 본문 세대를 사용한다. 그 세대의 모델링 2 추출은 완료됐으며, 모델 호출을 차단한 재실행에서 캐시 응답 112개로 청크 60개를 처리했다.

Rise Gold `10-K` `0001062993-26-005608`의 보고일은 쉼표 앞에 줄바꿈이 있었다. 공백을 정규화한 뒤 운영에서 재실행하여 Item 24개와 검색 청크 198개를 게시했다. 벡터 검색 결과 3건은 모두 같은 활성 세대의 원문 Item으로 열렸다. SEC 회귀 106건이 통과했다.

모델링 1 배치에서 보고일 검증에 실패한 기록이 있는 공시 6건을 고정 목록 및 활성 Neo4j 게시본과 대조했다. 여섯 공시 모두 같은 원문 해시의 활성 세대를 갖고 있으며, 공시별 검색 청크 수와 실제 저장 벡터 748개의 768차원 임베딩 규격이 일치했다.

운영에서 단일 본문으로 게시된 정기보고서 290건을 대조해 새 파서에서 Item 경계를 복구할 수 있는 공시 5건을 확인했다. 이 가운데 `10-Q` 4건을 모델링 1에서 재게시했고, 공시마다 12개 Item을 복구했다. 네 공시의 검색 청크는 합계 694개이며, 벡터 검색 결과 12건이 모두 해당 공시의 활성 세대 Item으로 열렸다.

인라인 XBRL이 있는 공시는 공시 주체의 DEI `DocumentType`을 검증해야 한다. 정적 후보 제외는 US GAAP 네임스페이스에 적용되므로 검증을 통과한 인라인 공시는 DEI 후보를 최소 한 건 유지한다. Decisions 응답 캐시에 없는 후보가 있으면 정상 선별 경로에서 분류 호출이 필요하다.

공간 절약 옵션을 적용한 모델링 1 워커가 실제 `8-K` `0001437749-26-033685`에서 청크 23개를 게시했다. 원문 해시와 일치하는 활성 세대에서 벡터 검색 결과 3건과 해당 Item 근거를 확인했다.

저장 공간은 공시 6종별로 원문 크기를 16구간으로 나눠 각 구간의 중앙 표본을 검증했다. 계획의 159,503건에 구간별 표본을 가중하면 모델링 1의 Item 본문·HTML은 약 70.8GB, 청크 본문은 약 10.0GB, 청크는 약 897만 개다. 같은 Item 필드를 zlib으로 압축해 원본과 바이트 단위로 대조한 표본에서는 Item 본문·HTML의 가중 크기가 약 7.5GB였다. 수치는 벡터 속성, 색인, Neo4j 파일 오버헤드, 모델링 2·3의 저장 공간을 세지 않은 표본 추정이다. 압축 옵션을 켠 격리 Neo4j 5.26·Ollama에서 Bruno 본문 검색 요청 5건, 테스트 17건이 통과했다. 공시 6종의 게시, 현재·과거 Item 원문, 결과 목록, 원문 근거, 임베딩 장애 시 검색을 확인했다. 격리 DB에서 Item 49개의 HTML과 텍스트 31개가 압축 속성으로 기록됐다.

운영에서는 진행 중인 작업이 끝난 뒤 전용 워커를 교체했다. 한 워커로 게시한 `0001104659-26-123367`의 청크 228개를 확인했다. 표본 Item의 HTML은 1,043,624바이트에서 98,240바이트로 줄었다. 기본 FastAPI와 전용 FastAPI 등 8개 읽기 경로에서 원문이 바이트 단위로 일치했고, 기본 FastAPI의 벡터 검색 결과 3건은 활성 Item으로 연결됐다. 검증 후 모델링 1 전용 워커 4개에 압축 쓰기를 설정했다.

운영 활성 압축 게시본에서 여섯 양식을 모두 확인했다. 최근 S&P 500의 `10-K/A` `0000764180-26-000077`은 Item 2개를 압축 저장하고 검색 청크 11개를 게시했다. 운영 벡터 검색 결과 3건이 해당 공시의 활성 Item으로 연결됐다. 같은 게시본으로 모델링 2 추출 캐시를 채운 뒤 모델 호출을 차단한 재실행에서 청크 11개를 모두 처리했다.

전환 후 두 배치 범위의 활성 압축 게시본 120건을 읽기 전용으로 검사했다. 압축 Item 733개의 복원 HTML 해시는 게시본의 콘텐츠 해시와 일치했고, 공시 원문 해시는 고정 목록과 일치했다. 768차원 벡터 청크 11,581개도 게시 청크 수와 일치했다. 검사한 Item 본문·HTML의 UTF-8 원본은 127,681,163바이트였고 Neo4j 속성에 기록한 압축·평문 합계는 9,740,077바이트였다.

운영 API에서 같은 기업과 보고일에 해당하는 `10-Q`·`10-Q/A` 및 `8-K`·`8-K/A`를 각각 공시 ID로 제한해 검색했다. 네 게시본에서 반환된 결과 12건이 모두 지정한 공시의 활성 세대와 원문 Item으로 연결됐다.

최근 1년 S&P 500 계획의 `10-Q/A` 원문 1건(Honeywell `0000773840-26-000127`)은 세 단계가 모두 활성 게시됐다. 운영 검색 결과 3건이 활성 모델링 2 세대에서 검색되고 연결된 모델링 1 원문 Item으로 열렸다. 정정서는 표지·공시 정보 계열인 DEI XBRL 태그 44개를 담고 있다. 모델링 3이 44개를 파싱했고 선택한 사실은 0개였다. 결과 API도 같은 활성 세대에서 0건을 반환했다.

운영 배치에서 검색 청크 지표가 있는 활성 모델링 1 게시본 10,762건을 읽기 전용으로 전수 검사했다. 여섯 양식 모두 원문 해시가 고정 목록과 일치했고, 공시별 Item 수와 `searchableChunks`가 해당 활성 세대에 저장된 실제 Item 56,044개 및 벡터 청크 698,032개의 집계와 일치했다. 모든 벡터에서 768차원, 임베딩 모델 및 입력 버전을 확인했다.

2026-12-08 운영 집계에서 고정 원문 159,503건 중 모델링 1 활성 게시본 10,824건을 확인했다. 검색 청크가 0개인 활성 게시본은 발견되지 않았다. 최근 1년 S&P 500 원문 6,853건 중 단계별 활성 게시본은 모델링 1이 5,580건, 모델링 2가 28건, 모델링 3이 398건이다. 세 단계가 모두 게시된 공시는 28건이다.

같은 S&P 500 계획에서 기존 모델링 2 게시본의 입력 세대가 현재 검색용 모델링 1과 일치하지 않았던 10-K는 7건이다. Micron 재게시 후 6건이 남았다. 남은 6건 모두 검색용 모델링 1이 게시됐으며, AMD와 Synopsys는 검색 청크를 각각 205개와 258개 게시했다. 두 공시를 각각 검색해 반환된 벡터 결과 10건이 현재 모델링 1 세대에서 검색되고 활성 Item HTML로 열리는 것을 확인했다. 6건을 읽기 전용으로 다시 검사해 청크 346개에서 이전 Decisions 응답이 현행 검증을 통과함을 확인했다. Qualcomm 재실행은 새 Decisions 응답이 필요한 지점에서 HTTP 429로 종료됐고, 기존 모델링 2 게시본을 유지했다.

Micron `10-K` `0000723125-26-000023`을 현재 모델링 1 세대로 재게시했다. 동일 원문의 Item 16개에서 청크 174개와 진술 978개를 게시했다. 명제가 있는 청크 168개에 이전 Decisions 응답의 출처를 기록했고 6개에는 분류할 명제가 없었다. Bruno 테스트 6개에서 활성 결과 조회, 검색 결과 3건의 현재 모델링 2 세대와 연결된 활성 Item 근거를 확인했다. Playwright의 SEC 모델링 관리에서도 세 단계가 모두 게시됨으로 표시됐다.

최근 1년 S&P 500 계획에서 세 단계가 모두 활성 게시된 28건은 `10-K` 1건, `10-K/A` 1건, `10-Q` 4건, `10-Q/A` 1건, `8-K` 20건, `8-K/A` 1건이다. 고정 원문 해시와 현재 모델링 1에 연결된 모델링 2 세대를 함께 대조했다. NVIDIA `10-K` `0001045810-26-000021`의 추출 캐시와 실제 OAuth 보정을 사용한 읽기 전용 검사에서는 청크 189개 중 177개의 이전 Decisions 응답이 현행 검증을 통과했다. 5개에는 분류할 명제가 없었고 7개는 새 응답이 필요하다. Synopsys `10-K` `0000883241-25-000028`의 추출 캐시도 청크 258개에서 검증했다. 이전 Decisions 응답 223개가 검증을 통과했고, 2개에는 분류할 명제가 없었으며 33개에는 새 응답이 필요하다.

모델링 2 추출 캐시가 있고 청크가 30개 이하인 공시 중 현재 모델링 1 세대가 일치하는 35건에서 실제 분류 파이프라인의 캐시를 읽기 전용으로 검증했다. 35건 모두 새 Decisions 응답이 필요하며, 캐시가 비어 있는 청크는 합계 312개다.

최근 S&P 500의 압축 게시본 `10-Q` `0000070858-26-000394`와 `8-K` `0001140361-26-030989`를 모델링 2 Item 로더로 읽었다. 계획과 해시가 일치하는 원문을 다시 파싱해 비교했고, Item 본문·HTML·콘텐츠 해시와 청크 487개 및 15개가 각각 일치했다. 압축 게시본 `8-K` `0000352541-26-000042`는 실제 OAuth 추출로 청크 6개의 캐시를 채웠고, 캐시 파일만 사용해 6개를 다시 읽었다. 이 중 5개에는 새로운 Decisions 분류가 필요했다.

Hormel Foods 10-K `0000048465-26-000071`의 Item 4 보관 응답에서 네 청크를 다시 검증했다. 본문이 비어 있던 명제 한 건은 원래 문장 그대로 보존됐고 Fact는 추가되지 않았다. 이 검증은 보관 응답 재생까지 포함한다.
Becton Dickinson 8-K `0001140361-26-046120`의 PREAMBLE 보관 응답에서 명제가 없는 청크 다섯 개를 확인했다. 그중 공시 양식의 체크박스 안내를 원문 기반 Topic 추출이 새 명제로 해석해 검증에 실패했던 사례를 회귀 테스트로 재현했다. 빈 명제 청크의 Topic 호출 생략, 원문과 빈 증거 보존, 기존 유효 명제 응답의 캐시 재사용을 검증했다.

전체 원문 배치에서 새로 게시한 공시 `0000716634-26-000040`은 모델링 1 청크 172개로 검색 가능했다. 모델링 2 없이 검색 API가 벡터 모드로 해당 공시의 활성 세대에 연결된 Chunk 3건을 반환했다. IDEXX 8-K `0000874716-26-000154`의 모델링 2는 실패 후 재시도에서 활성 Neo4j 세대를 확인했다. HTTP 429 이후 모델링 3을 다시 실행한 `0001104659-26-124497`, `0001404912-26-000034`, `0001193125-26-453645`도 활성 게시본을 확인했다.

고정한 원문 목록에서 양식마다 가장 오래된 원문 6건과 제출일 순위의 5·10·25·50·75·90% 지점 6건을 읽기 전용으로 확인했다. 가장 오래된 제출일은 2021-12-06이었다. 표본 72건의 저장 원문 해시가 계획과 일치했고 모델링 1 파서와 청커가 7,702개 청크를 생성했다. 목록에서 가장 큰 원문인 `10-K` `0001558370-24-001056`은 31,571,431바이트이며 실제 배치에서 Item 24개와 검색 청크 571개를 게시했다. 이 공시의 벡터 검색 결과 3건은 모두 운영 DB의 활성 세대에 있는 원문 Item으로 연결됐다.

여섯 양식 확장에서 모델링 1의 실제 저장 공시 각 한 건이 native Gemma와 격리 Neo4j에서 게시됐고, 벡터 검색과 활성 근거 연결을 확인했다. 같은 경로의 Bruno 여섯 양식 시나리오도 통과했다. 2021~2025년 과거 표본 59건에서 발견한 공동 제출 2건과 두 자리 연도 정정서 1건은 보완 후 각각 다시 파싱·청킹했다. 모델링 3은 실제 저장 공시 각 한 건의 인라인 XBRL 파싱·식별자 검증을 확인했다. Bruno에서는 각 양식의 정상 무태그 HTML에 0개 사실이 게시되고, 잘못된 인라인 XBRL 재실행이 기존 게시본을 유지하는 12개 요청이 통과했다. 관리 Bruno 29건과 완료 필터 16건, Storybook 16건이 통과했다. Playwright MCP에서 격리 관리 화면이 일반·과거 공시를 같은 양식 집계에 포함하고 해당 8-K의 실행을 접수하는 것을 확인했다. 실제 DB의 초기 게시에서 S&P 500 공시의 모델링 1·2·3과 기타 공시의 모델링 1이 게시됐다. 전체 코호트의 작업은 진행 중이며 완료 수는 별도 `sec:modeling:batch audit`의 활성 세대 결과로 확인한다.


모델링 1 본문 검색 인수 시나리오는 [SEC-VAL-107](#인수-기준)의 [Bruno `45-sec-model1-rag`](../../../3-langgraph-fast/bruno-api-tests/45-sec-model1-rag/)에서 재현한다. 동일한 격리 Neo4j에 연결한 FastAPI 두 인스턴스를 시작한다. 정상 인스턴스는 실제 Ollama에, 장애 인스턴스는 연결할 수 없는 로컬 포트에 접근하도록 설정한다. `3-langgraph-fast/bruno-api-tests`에서 각 인스턴스 URL과 임시 서비스 키를 전달한다.

```sh
../node_modules/.bin/bru run 45-sec-model1-rag \
  --env-var "baseUrl=$SEC_TEST_FASTAPI_URL" \
  --env-var "outageBaseUrl=$SEC_TEST_OUTAGE_FASTAPI_URL" \
  --env-var "modelingKey=$SEC_TEST_MODELING_KEY"
```

격리 Neo4j 5.26와 실제 Ollama에서 Bruno 요청 4/4, 테스트 8/8, assertion 5/5를 통과했다. 모델링 1 단독 게시, Item 범위로 제한한 벡터 검색과 근거 조회, 재게시 후 이전 인용의 보존, Ollama 장애 시 기존 게시본의 키워드 검색을 확인했다. 합성 공시와 별도로, 저장된 AAPL 10-K `0000320193-26-000026`의 모델링 1 HTTP 실행은 Item 23개와 검색 청크 162개를 게시했다. 모델링 2 없이 Item 1A의 경제 여건 문장을 상위 5개 벡터 검색 결과에서 찾고 활성 청크와 원래 Item을 확인했다.

Playwright MCP에서 합성 `BOREAL` 10-K의 Item 1A를 묻는 모델링 1 전용 사용자 흐름을 확인했다. 전용 Host와 FastAPI, 테스트 공시 목록, 격리 Neo4j의 실제 Gemma 색인을 사용했다. 실제 `gpt-6.1-terra`가 벡터 검색과 게시 근거 상세를 호출했다. 소유한 검증 브라우저·서버·Neo4j를 종료하고 테스트 포트가 해제된 것을 확인했다.

Python 회귀 133건이 통과했다. `pnpm -C 3-langgraph-fast test:sec-modeling`과 같은 패키지에서 `uv run pytest tests/test_sec_model2_policy.py tests/test_research_canvas_sec_tools.py tests/test_sec_intelligent_ui.py tests/test_sec_admin_chat.py`를 실행했다. 모델링 1·2와 이전 세대가 함께 지정된 경우의 세대 선택도 포함한다. 해당 회귀 기록은 최초 모델링 1 본문 검색의 10-K 검증이다. 여섯 양식의 지원 확대는 아래 대량 실행의 검증 범위를 따른다.

관리 화면은 `pnpm -C 1-fe-host exec vitest run --project=storybook src/_pages/sec-modeling/ui/ModelingView.stories.tsx` 16건, `pnpm -C 1-fe-host typecheck`, 변경 파일의 ESLint를 통과했다.

768차원 전환 검증에서는 실제 Ollama로 문서와 질의를 각각 임베딩했다. 격리 Neo4j 5.26과 실제
FastAPI에서 Bruno `44-sec-gemma`의 혼합 코퍼스 검색, 기존 근거 ID 열람, pilot 인덱스와 호출 비용을 확인했다.
재현할 때는 새 격리 Neo4j를 지정해 `PYTHONPATH=src uv run python tests/fixtures/seed_sec_gemma.py`를
실행하고, Bruno에 `baseUrl`, `modelingKey`, `gemmaFilingId=filing:0000320193:0000320193-26-000026`,
`legacyFilingId=filing:0001045810:0001045810-26-000021`, `gemmaPilotGeneration=gemma-bruno`를 전달한다.
격리 공시의 backfill은 두 번 실행해 각각 1건과 0건이 수정됐다. 공유 그래프의 공개 모델링 2 활성 세대
8개에 9,306개 Gemma 벡터를 추가했고 기존 벡터 9,306개와 공시 근거를 확인했다.
두 번째 전체 backfill에서 수정된 벡터는 0개였으며 이전·현재 벡터 색인 모두 ONLINE이다.
`pnpm -C 3-langgraph-fast validate:sec-retrieval`로 AAPL·CPNG·NVDA 실제 공시를 재검증해
상위 10개 근거에서 30/30 문항이 일치했고 근거 상세 300/300건을 확인했다. 다른 공시 근거와 요청 오류는 0건이다.
운영 재검증에서는 모든 검색 결과의 세대를 활성 게시본과 대조했다. AAPL의 10문항은 모델링 1 청크로, CPNG와 NVDA의 각 10문항은 모델링 2 근거로 모두 통과했다. 한국어 15문항과 영어 15문항에서 각각 모두 기대 원문을 찾았다.
기존 `20-sec-modeling`의 게시 공시 HTTP 테스트, Ollama 연결 실패를 유도한
`42-sec-keyword-fallback`, `42-sec-lexical-pilot`의 A/B/C fixture HTTP 테스트도 통과했다.
새 모델을 사용한 전체 모델링 2 추출의 신규 실행은 이 검증 범위 밖이다.


AMD·QCOM·MU·LRCX·SNPS의 10-K 다섯 건은 모델링 1·2·3 게시를 완료했다. 관리 API의 완료 필터, 원문 해시, 실행 ID 및 모델링 2의 입력 세대를 대조했다. TXN·AMAT는 모델링 3만 추가 검증했다. 기존 AAPL·CPNG·NVDA 골드셋에서 같은 검색 후보를 사용해 비교한 결과, 본문 조각만 사용하면 24/30, 진술을 포함하면 26/30에서 상위 10개 근거가 적중했다. 각 방식의 근거 상세 조회는 300/300건이었다. 반도체 다섯 공시의 검색 정확도와 기업 간 관계 품질은 이 비교에서 측정하지 않았다. [공시별 리소스와 지연 분석](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#sec-modeling-benchmark)

### 격리 OAuth 리소스 비교

명시적인 벤치마크 설정은 격리 Neo4j와 로컬 OAuth 프록시에서 같은 다섯 10-K의 모델링을 다시 실행한다. 모델링 2 추출은 OAuth Chat Completions로 실행하고 모델링 2 주제 분류와 모델링 3 중요도·범주 분류는 OAuth Responses를 사용한다. 서수 점수 프로필 `sec-oauth-ordinal/2`는 0–100 정수 중요도와 범주별 상대 가중치의 형식·범위를 검증한다. 범주별 가중치는 합으로 정규화하고, 필수 응답이 잘못되면 질문을 최대 두 번 나눠 재시도한 뒤 유효한 결과만 수용한다. 모델링 2에서 문장별 주제 선택이 거절되면 유효 응답은 보존하고 해당 문장의 원래 근거와 질문 ID로 한 문항만 한 번 재시도한다. 다시 거절하거나 구조가 유효하지 않으면 해당 작업을 실패 처리한다. 정규화 값은 OAuth 모델의 추정치이며 Decisions의 확률과 구분한다. 기본 실행 경로의 Decisions 호출과 배포 데이터는 격리 벤치마크 밖에 있다.

모델링 2 벤치마크는 한 Item의 청크 분류를 기본 1개, 명시적으로 최대 4개까지 동시에 실행한다. 벤치마크 실행기는 검증된 대안으로 원래 청크의 추출 진술을 정확히 한 번 보존할 수 없었던 관계 추출에 한해 원래 진술과 청크 근거를 보존하고 해당 청크의 불확실한 Entity/Fact를 게시하지 않는다. 영향을 받은 청크와 진술 수를 기록하고 정규 주제 분류와 원문 근거 검증은 계속 요구한다. 일반 실행은 기본적으로 기존 실패 처리를 적용한다. 완화 동작을 운영에 쓰려면 FastAPI 워커에 `SEC_MODEL2_PRESERVE_UNRESOLVED_STATEMENTS=1`을 명시하고 재시작한 뒤 관리 화면의 모델링 2로 실행한다. 벤치마크 원장이나 별도 벤치마크 자격 증명은 필요하지 않다. 활성 세대와 상태 API는 `extractionPolicyHash`, `lexicalPolicyHash`, `unresolvedFactPolicy`, `unresolvedFactChunks`, `unresolvedFactStatements`를 공개하고 기존 결과 건수 집계는 유지한다. 누락된 관계 때문에 Fact·Entity 탐색과 교차 기업 연결 재현율이 낮아질 수 있으므로 완화 세대를 엄격 세대와 비교할 때 이 필드를 함께 확인한다. 별도 Neo4j에서 Bruno `43-sec-model2-generation-quality`의 인증된 상태 응답과 세대 메타데이터 게시를 확인했다. 벤치마크에서도 엄격 옵션을 선택할 수 있다. Toolkit 추출 복구와 결과 적용은 청크 순서를 유지한다. 공유 원장은 로컬 임베딩과 OAuth의 호출·응답·토큰을 기록한다. 현재 로컬 임베딩의 직접 API 비용은 0이며 기존 유료 임베딩의 과거 기록을 보존한다. 측정 및 실행 방법은 [벤치마크 안내](../../../assets/sec-modeling/README.md#five-filing-modeling-resource-benchmark)에 있다.

격리 비교에서 AMD·QCOM·MU·LRCX·SNPS 다섯 공시 모두 모델링 1·2·3을 게시했다. 모델링 2는 `sec-chunker/7`, OAuth 주제 분류 4개 워커와 검증된 캐시를 사용한 warm 실행이다. 성공한 게시 시간의 최소·평균·최대는 모델링 1에서 0.955·1.395·2.257초, 모델링 2에서 18.726·159.281·279.882초, 모델링 3에서 138.462·187.467·332.830초였다. 모델링 2의 실패 시도 시간 합계 5,465.828초는 병행 시도를 포함한 시도별 합이며 성공 시간과 구분한다. MU·SNPS 성공 세대에는 완화 정책을 켰지만 실제로 관계를 생략한 청크·진술은 0건이었다. MU Item 8의 제어된 검증에서는 복구 실패를 재현해 원래 진술의 청크 근거를 유지하고 미검증 관계를 제외했다. [공시별 자원·단계·재시도 결과](../../../assets/sec-modeling/industry-pilot-full-resource.json).

로컬 저장 10-K 기준 모델링 1 Item은 AAPL·CPNG·NVDA 각 23개, 모델링 3 게시 Fact는 각각 8·16·5개다. 세 공시 모두 모델링 2 활성 결과가 있다. Chunk / Statement는 AAPL 163 / 643, CPNG 516 / 1,264, NVDA 193 / 921이다. NVDA 공시 `0001045810-26-000021`의 게시 run은 `dd2ddfb0-47c9-4151-9e52-7e73b5be29ae`다. 모델링 1 활성 버전과의 연결, Source 23개·Topic 49개·Fact 1,040개·Entity 478개 및 Chunk·Statement 임베딩 게시 검사를 통과했다. 네 기업 10-K를 이전 청커와 비교해 NVDA Item 15의 단독 푸터 청크 ‘82’ 하나만 제외됐고 나머지 청크 본문과 순서는 같았다. 이 과거 10-K 표본에서는 네 공시 모두 23개 Item을 추출했다. 당시 10-Q 네 건은 벤치마크 표본에 포함하지 않았다.

2026-11-23 로컬 API에서 `pnpm -C 3-langgraph-fast validate:sec-retrieval`로 [한·영 골드 질문 30개](../../../assets/sec-modeling/retrieval-gold.json)를 검증했다. NVDA 모델링 2 게시 후 상위 10개에서 기대 원문을 찾은 질문은 18/30에서 26/30(86.7%)으로 늘었다. 회사별로 AAPL 9/10, CPNG 9/10, NVDA 8/10이며 합격 기준 27/30에는 한 문항 부족하다. 반환 근거 300건의 상세 조회가 모두 성공했고 다른 공시의 근거와 요청 오류는 0건이다. 미일치 네 문항을 별도 topK=50으로 실행하면 SEC-GOLD-004·014·028의 첫 일치는 각각 16·36·22위였다. SEC-GOLD-025의 기대 구절은 NVDA 게시 Chunk와 Statement에 각각 한 건 있으나 상위 50개에는 나타나지 않았다.

세 공시의 활성 generation, 공시 범위 검색과 근거 상세 연결에 대해 Bruno HTTP 테스트 18개가 통과했다. Playwright MCP로 관리 화면에서 NVDA 접수번호를 검색해 모델링 2 활성 결과 2,704건이 6개 유형 합계와 일치함을 확인했다. 검증용 브라우저·MCP·워커 및 별도 FastAPI 프로세스는 종료했고 32981 포트 해제를 확인했다. 전체 시장 검색 품질과 10-Q 모델링 2 게시는 이번 검증 범위 밖이다.

### 모델링 3 운영 명령

- `pnpm -C 3-langgraph-fast model3:sample`: 세 로컬 샘플의 입력 manifest만 확인.
- `pnpm -C 3-langgraph-fast model3:sample --execute`: AAPL·CPNG·NVDA 10-K를 실제 파싱·선별·게시.
- `pnpm -C 3-langgraph-fast test:model3:samples`: 세 회사 로컬 fixture 기반 계약 점검. fixture가 없으면 명시적으로 SKIP.
- `pnpm -C 3-langgraph-fast model3:reset`: 삭제 대상 dry run. `--apply`는 모델링 3 데이터 삭제.
- `pnpm -C 3-langgraph-fast test:model3:api --env-var baseUrl=http://127.0.0.1:<port>`:
  게시된 세 샘플을 읽기 전용으로 검증한다. 실행 프로세스에 `SEC_MODELING_KEY`가 설정되어야 한다.
- 실제10-Q 샘플 실행 시 `model3:sample --form 10-Q --metadata <JSON경로> --execute` 사용.
  metadata는 ticker별 정확한 accessionNo/sourceUrl/filingDate를 지정하며 추측한 accession은 사용하지 않는다.

### 모델링 3 샘플 검증

Decisions 정책 v3의 실제 10-K 샘플에서 AAPL 8 Fact/6 Concept, CPNG 16 Fact/11 Concept, NVDA 5 Fact/5 Concept를 확인했다. 기간·단위·차원·원문 값과 조회 근거 연결을 확인했으며 분류 정확도의 전체 범위는 미검증이다. [읽기 전용 샘플 API 시나리오](../../../3-langgraph-fast/bruno-api-tests/21-sec-model3-samples/).

모델링 2 추출 캐시가 준비된 최근 1년 S&P 500 공시 중 현재 모델링 3 게시본이 없는 19건을 읽기 전용으로 확인했다. 모든 원문이 고정 해시와 일치했고 Arelle 파싱 및 발행사·양식·보고일 검증을 통과했다. 파싱한 16,868개 사실 중 해당 발행사의 후보는 16,844개였으며, 이 검증 범위는 Decisions 분류 전까지다.
같은 코호트에서 활성 모델링 1은 있고 모델링 3 게시본은 없는 다음 50건을 추출 캐시 상태와 별개로 확인했다. 추가 50건이 같은 검증을 통과했고 해당 발행사 후보는 35,207개였다. 두 검사에서 확인한 합계는 공시 69건과 후보 52,051개다.

모델링 3은 `8-K`·`8-K/A`에 `DocumentPeriodEndDate` 태그가 없을 때 원문 표지의 명시적 보고일이 수집 메타데이터와 일치하는지 확인한다. 태그가 있는 공시에는 기존 XBRL 날짜 검증을 적용한다. IFF `8-K` `0000051253-26-000039`의 표지 보고일과 발행사 사실 후보 25개를 검증했다. 이 공시를 포함해 읽기 전용 사전 검증 누계는 공시 1,006건과 발행사 후보 504,236개다. IFF 운영 실행은 XBRL 검증을 거쳐 Decisions 분류에 진입한 뒤 할당량 초과 HTTP 429로 종료됐다. [IFF SEC 원문](https://www.sec.gov/Archives/edgar/data/51253/000005125326000039/iff-20261103.htm)

같은 코호트에서 모델링 3 실패 기록이 남은 68건을 다시 대조했다. 9건은 이후 원문 해시가 일치하는 활성 세대가 게시됐다. 나머지 59건은 원문 해시와 XBRL 유효성을 확인했고, 모두 새 Decisions 응답이 필요한 분류 배치에 도달했다. 세 공시에서 첫 미확보 배치 전에 총 26개 배치의 캐시를 검증했다.

## SEC-AGENT-001: 모델링 테스트 Deep Agent POC

검색은 [공시별 활성 Chunk·Statement](#sec-modeling-101-rag-모델링-1-본문-검색)를 사용한다. 질의 임베딩을 얻으면 벡터 유사도로 검색한다. 임베딩 서비스 장애 때는 같은 범위의 본문에서 검색어를 대소문자 구분 없이 찾아 일치한 용어의 비율로 정렬한다. 이때 응답에 `retrievalMode=keyword`와 `keywordScore`를 담는다. 키워드 검색에는 공시에 쓰인 언어의 구체적인 단어가 적합하다.

임베딩 크레딧이 소진된 환경에서 NVIDIA 10-K의 거래 상대방을 키워드로 찾아 실제 캔버스 답변의 근거를 확인했다. 이 실서비스 검증에서 사용한 검색 방식은 키워드였다. 회귀 사례는 [키워드 검색 Bruno 테스트](../../../3-langgraph-fast/bruno-api-tests/42-sec-keyword-fallback/)에서 확인할 수 있다.

리서치 캔버스 에이전트는 `graph_search_evidence_sec`와 `graph_query_xbrl_facts_sec`로 선택한 공시의 게시 근거를 조사한다. 회사별로 공시 ID와 출처를 유지해 복수 기업을 비교한다. [캔버스 동작과 시작 질문](../research-canvas/INDEX.md)

SEC Deep Agent는 그래프 검색·XBRL 수치·근거 상세 외에 `graph_get_modeling_status_sec`와 `graph_get_modeling_results_sec`를 직접 선택해 공시별로 모델링 1·2·3의 게시 상태와 단계별 결과를 확인할 수 있다. 모델링 테스트 에이전트에서 실제 모델로 AAPL 10-K를 조사해 그래프 조회 5개가 새 이름으로 호출되는 것을 확인했다.

Host `/langgraph-dev-chat`에서 **SEC 모델링 테스트** (`sec_modeling_agent`)를 선택한다. 기술적 분석 에이전트와
같은 `deepagents.create_deep_agent`, 공유 `chat_model()`, native `messages` 상태를 사용한다.
`prepare → inspect_modeling → END`로 실행하며 이전 presentation을 초기화하고 Markdown으로 답한다.
Host는 이 그래프를 채팅 모드로 분류하고 `values` 스트림을 소비한다. 별도 화면·OpenUI 템플릿은 추가하지 않는다.

- 회사·공시 탐색: `search_sec_companies`, `list_sec_filings`.
- 게시 상태·결과: `graph_get_modeling_status_sec`, `graph_get_modeling_results_sec`.
- 검색·근거: `graph_search_evidence_sec`, `graph_query_xbrl_facts_sec`, `graph_get_evidence_sec`.
- 실행 조회: `list_modeling_runs_sec`, `get_modeling_run_sec`.
- 명시적으로 요청된 실행 관리: `start_sec_modeling`, `cancel_sec_modeling_run`, `retry_sec_modeling_run`.

도구는 BFF `/api/sec/modeling/*`를 호출한다. 정확한 공시의 게시 상태를 위해
`GET /api/sec/modeling/filings/:cik/:accessionNo/status`를 제공한다.
실행은 BFF 영속 작업 관리 경로를 사용하며 LLM에 원본 HTML이나 executionToken 입력을 요구하지 않는다.
HTTP 202는 접수 성공이며 작업 완료가 아니다. 조회 질문이나 빈 결과를 이유로 자동 재실행하지 않도록
시스템 프롬프트에 규정한다. 실행 의도 판별은 POC의 LLM 지침이며 별도 승인 엔진은 아니다.

게시 상태·실행 이력·검색 결과를 구별한다. 모델링 2는 모델링 1에 의존하고 모델링 3은 독립적이다.
모델링 3 결과는 선별된 사실이며 원본 XBRL 전체나 분류의 완전한 정확도를 보장하지 않는다.
기존 `SEC_CHAT_BFF_URL`, `SEC_CHAT_MODEL`/공유 OpenAI 환경 설정을 재사용한다.

- `pnpm -C 3-langgraph-fast dev:langgraph`: `/langgraph-dev-chat`용 LangGraph OSS 런타임(기본 2982).
- `pnpm -C 3-langgraph-fast test:sec-modeling-agent`: 도구·상태 계약 테스트.
- `pnpm -C 3-langgraph-fast test:sec-modeling-agent:api`: BFF 상태 경로 Bruno 검증.
- `pnpm -C 3-langgraph-fast validate:sec-modeling-agent`: 별도 포트 32982에서 실제 읽기 전용
  OSS 실행 검증. BFF·FastAPI·DB·LLM 연결이 필요하며 생성한 스레드와 서버를 정리한다.
- 질문 예: “저장된 AAPL 최신 10-K의 모델링 1·2·3 결과와 근거를 비교해줘. 재실행하지 마.”

읽기 전용 OSS 실행과 BFF 상태 조회를 검증했다. Playwright MCP로 모델링 채팅의 ‘AAPL 모델 상태’를 실행해 10-K 접수번호·원문 링크·세 단계 게시 상태를 관리 화면과 대조했다. [모델링 테스트 시나리오](../../../3-langgraph-fast/bruno-api-tests/22-sec-modeling-agent/).

## SEC-MODELING-ADMIN-002: 공시 중심 관리와 API Testing

`/sec-modeling`은 모델링 관리/API Testing 탭을 제공한다. 관리 화면의 기본 목록은 공시별 상태의 페이지네이션 표이며 공시를 펼쳐 모델링1/2/3의 현재 상태, 실행·실패·취소·재시도와 게시 결과를 확인한다. 수집 원문이 없는 상태와 미처리, 양식 미지원, stale 게시 결과, 최신 run 오류, 게시 상태 조회 불가를 구분한다. 과거 SUCCEEDED run이 있다고 현재 결과를 ready로 표시하지 않는다.

### 목록과 통계의 범위

`GET /api/sec/modeling/filings`는 limit1~100/offset0~1000000과 `cik`, `q`, `formType`, `sourceStatus`, `completedStages`를 받는다. `q`는 최대 100자의 회사명·티커·CIK·접수번호 부분 문자열이며 원문 조건은 `all`/`collected`/`missing`이다. 양식 필터와 기본 목록의 조회 범위는 수집 대상인 `10-K`, `10-K/A`, `10-Q`, `10-Q/A`, `8-K`, `8-K/A`다. 목록과 `GET /api/sec/modeling/overview`는 같은 필터 조건을 사용한다. 범위 밖 페이지는 빈 `items`와 전체 `total`을 유지한다.

여섯 수집 양식을 세 단계의 지원 집계에 포함한다. 실행 생성은 티커와 수집 원문을 확인하고 모델링 2에는 현재 모델링 1의 게시를 요구한다. 조건을 충족하지 못하면 HTTP 409를 반환한다.

overview는 `scope:filtered`, filters, totalFilings, sourceCollected/sourceMissing, 단계별 supported/unsupported, latestRuns(QUEUED/RUNNING/SUCCEEDED/FAILED/CANCELLED/unprocessed), retrievedAt을 반환한다. latestRuns는 지원 공시의 `jobs.latest_run_id` 기준이며 과거 실행을 중복 집계하지 않는다. 전체 filtered 범위의 PostgreSQL 집계이지 현재 페이지 개수나 전역 게시 ready 통계가 아니다. retrievedAt은 조회 시각이며 마지막 모델링 완료 시각이 아니다. 목록과 통계는 별도 요청이므로 원자적 단일 snapshot을 보장하지 않는다.

페이지의 최신 run은 일괄 PG 조회, 게시 상태는 Python의 인증된 `POST /internal/sec-modeling/filings/status`로 한 번에 조회한다. body는 중복 없는 filings(CIK·accessionNo)1~100개다. 응답에 각 identity와 stages를 보존한다. 게시 상태 조회에 실패하거나 일부 identity가 빠지면 목록 행을 삭제하거나 미처리 성공으로 바꾸지 않고 unavailable/serviceError로 표시한다. overview의 PG 실행 이력 집계와 게시 상태 조회 실패는 별개다. 기존 개별 status GET은 유지한다.

### SEC-MODELING-ADMIN-003: 완료된 모델링 필터

공시별 진행 상태의 ‘완료된 모델링’에서 모델링 1·2·3을 각각 선택하고 ‘공시 필터 적용’을 누른다.
여러 단계는 모두 충족(AND)하며 선택하지 않으면 완료 여부를 제한하지 않는다. ‘전체 공시’는 이 조건도
초기화한다. 필터 적용 시 첫 페이지로 이동하고 기존 기업·양식·원문 조건과 함께 목록·통계에 반영한다.

`filings`와 `overview`의 `completedStages` query는 쉼표로 구분한 단계(예: `1,3`, `1,2,3`)다.
완료는 지원 양식·보유 원문에 대해 현재 원문 hash와 일치하는 활성 게시 결과가 있는 상태다.
모델링 2는 현재 모델링 1의 generation과 원문 hash까지 일치해야 한다. 과거 실행 성공 이력만 있는
공시나 재처리 필요 결과는 포함하지 않는다. 새 실행이 실패하거나 진행 중이어도 유효한 이전 게시 결과가
남아 있으면 완료 조건을 충족한다. 결과 건수가 0인 정상 게시도 유효한 게시로 취급한다.

서버는 인증된 내부 API에서 활성 공시별 generation 식별자·원문 hash·입력 generation 요약을 읽고,
PostgreSQL 목록과 통계의 동일 필터에 적용한 뒤 페이지네이션한다. 페이지 내 행만 거르지 않는다.
PostgreSQL은 요약 목록에서 선택한 단계가 모두 활성인 `(CIK, 접수번호, 원문 hash)` 집합을 먼저 계산하고, 공시 테이블과 대조한다.
완료 필터에서 게시 조회가 실패하면 503으로 알리고 빈 결과로 대신하지 않는다. 완료 조건이 없으면
기존 조회 동작을 유지한다. 목록과 통계는 별도 요청이므로 동시 게시 변경에 대한 단일 snapshot은 아니다.
운영 BFF에서 약 7,500개 활성 게시본으로 검증했을 때 모델링 1 완료 목록·통계는 각각 2.2초·2.4초, 세 단계 완료는 1.0초·1.2초에 응답했다. 이전 모델링 1 완료 통계 요청은 25초 내에 응답하지 않았다. Playwright MCP에서 세 단계 동시 선택 시 원문 미보유 0건과 세 단계 완료 공시 31건을 확인했다. 현재 활성 게시 요약 전체를 요청 단위로 전달하므로 159,503건이 게시된 규모는 아직 측정하지 않았다.

완료 조건의 교집합, 페이지 total, 실패 503은 격리 PostgreSQL과 게시 fixture로 검증했다. [완료 필터 HTTP 시나리오](../../../2-bff-apps/bruno-api-tests/09-modeling-completion/).

### API Testing 계약

고정된15개 preset은 overview, filings, runs, run 상세, events, 공시 status, 단계 results, 모델링1/2/3 생성, cancel, retry, search, facts/query, evidence다. method와 path 템플릿은 고정하고 경로 값·query·JSON body를 편집한다. preset 선택만으로 호출하지 않으며 same-origin 모델링 proxy 밖 URL과 임의 header를 실행하지 않는다. JSON 문법은 확인하되 `null`·배열·업무상 잘못된 필드는 서버 검증을 위해 원문대로 전달해 HTTP400 응답을 확인할 수 있다.

실행 생성·취소·재시도는 명시적인 확인을 요구한다. 두 탭은 마운트를 유지하고 HTTP 요청 잠금을 공유해 요청 중 중복 전송을 막는다. 탭 전환은 진행 중 연결·현재 전송 snapshot·결과를 지우지 않는다. HTTP202는 접수이며 완료가 아니다. 응답 대기 중단은 fetch 연결 중단이며 서버 job 취소를 보장하지 않는다. 실제 서버 취소는 별도 cancel API다.

응답 검사기는 HTTP status/headers/elapsed/JSON 또는 text와 실제 요청·응답 복사를 제공한다. HTML은 실행하지 않고 text로 취급한다. 현재 모델링 events API는 cursor 기반 JSON 페이지이며 SSE 완료 이벤트를 만들어내지 않는다. 실제 Content-Type이 SSE인 응답에만 공통 stream parser를 적용하고 HTTP 오류·네트워크 오류·stream 종료 오류를 구분한다. 대용량 응답의 표시 제한·truncated 상태를 유지한다. 서비스 키는 BFF 내부에서만 사용하며 브라우저 요청에 넣지 않는다.

### 검증과 남은 범위

격리 PostgreSQL·Nest와 인증된 Python router/storage fixture로 Bruno `08-modeling-admin` 27건, `09-modeling-completion` 16건을 통과했다. 관리 fixture는 기본 설정으로 시작하고 완료 필터는 `SEC_COMPLETION_FIXTURE=1`로 새로 시작한다. Storybook `ModelingView.stories.tsx` 16건과 Playwright MCP의 fixture 연동 화면에서 6개 양식 옵션, 추가 3개 양식의 조회 및 통계 전환, `8-K/A`의 3개 실행 버튼 비활성화, 전체 공시 초기화를 확인했다. 검증용 Chromium·서버·DB 컨테이너와 임시 fixture를 정리했다. 현재 `pnpm -C 2-bff-apps test`는 원문 다운로드, 응답 크기 제한, 관리 조회, 대량 실행 접수 중단과 전체 계획 감사를 포함한 BFF 테스트 39건을 통과했다.

Host executor 실제 HTTP 2개 시나리오는 별도 격리 검증에서 통과했다. Playwright MCP에서 AAPL 접수번호 검색, 행 펼치기, 실행 이력 조회, 모델링 1(23개)에서 3(8개)으로의 결과 전환을 확인했다. 검증용 Chrome을 종료하고 프로세스 정리를 확인했다. 전용 테스트 스레드 삭제 후 404를 확인했다. Research Chat의 ‘애플 공급망 위험’과 ‘애플 매출원’은 Host API를 통해 준비·응답·공시 식별자·Item 인용·OpenUI 유효성 검사를 각각 통과했다(약 116초·147초). 두 검증 스레드를 삭제하고 임시 서버를 종료했다. 모바일·테마·접근성 및 전체 시장 성능은 미검증이다. [관리 HTTP 시나리오](../../../2-bff-apps/bruno-api-tests/08-modeling-admin/).

모델링 관리의 실행(1·2·3)·취소·실패 작업 재시도 버튼은 파란색 primary 배경과 primary-foreground 글자를 사용한다. 비활성 상태는 기존 조건과 투명도를 유지한다.

가공 결과 선택 버튼은 `모델링 1 결과 · 문서 구조`, `모델링 2 결과 · 본문 검색·근거`, `모델링 3 결과 · SEC 도메인 지식`으로 표시한다.

상세 결과를 갱신하는 동안 이전·다음 페이지 버튼을 잠근다. 조회 실패 시 오류 옆의 ‘다시 조회’로 현재 선택을 유지한 채 새로고침할 수 있고, 2페이지 이상에서는 이전 페이지로 이동할 수 있다. Storybook의 `ResultsRefreshing`과 `ResultsRefreshFailed`가 이를 검증한다.

### 기업 간 검색 실험의 적용 범위

실험 기준선은 커밋 `2acfb7ae`다. 원래 게시 포인터 26개의 실험 전후 목록이 일치했다. 실험용 세대와 물리 색인은 별도 Neo4j에서 검증했다. 3,245개 조각에서 물리 색인의 상위 10개 결과는 정확 검색과 6~9개가 일치했다. 좁은 날짜 조건에서는 후보 보충 때문에 물리 색인 검색 시간이 늘었다. 관측값을 전체 공시 백만 건의 서비스 성능 보장으로 사용할 수 없다. [원시 색인 측정](../../../assets/sec-modeling/industry-index-validation.json)

동일한 단일 공시에서 찾는 회귀 문항은 공시별 결과 수 제한을 조정한 후 세 방식 모두 26/30이다. 반환된 900건의 발췌가 모두 열렸으며 다른 공시로 연결된 건은 0건이다. 사전 목표인 27/30에는 한 문항이 부족하다. 독립된 산업 질문 30개에서는 두 공시의 필수 근거를 모두 찾은 질문이 세 방식 모두 6개였다. 현재 운영 기본 검색을 유지하며, 실험 경로의 결과는 runbook에서 별도로 비교한다. [단건 회귀](../../../assets/sec-modeling/industry-single-filing-regression.json) · [산업 질문 검증](../../../assets/sec-modeling/industry-confirmation-results.json) · [실험 보고서](../../human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#sec-lexical-rag)

동일한 AMD·QCOM·MU·LRCX·SNPS 10-K 다섯 건에서 모델링 1, 모델링 2(v7), 모델링 3(OAuth 순위 점수 v2)가 모두 게시됐다. 최종 모델링 2는 앞선 시도의 캐시를 재사용해 공시당 18.726~279.882초, 평균 159.281초였다. 재시도까지 포함한 비용·시간 및 단계별 분해는 별도 집계다. MU와 SNPS는 근거가 불명확한 관계를 생략하는 옵션으로 실행했고 실제 생략한 진술은 둘 다 0건이었다. [공시별 자원 측정](../../../assets/sec-modeling/industry-pilot-full-resource.json)
