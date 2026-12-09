# SEC 모델링 1 운영 인수인계

## 이어받을 목표

고정 수집 원문 **159,503건 전체**를 모델링 1로 게시한다. 대상은 티커가 있는 기업의 10-K, 10-K/A, 10-Q, 10-Q/A, 8-K, 8-K/A 공시다. 원문이 없는 메타데이터 집계는 별개이며 이 작업의 분모는 고정 스냅샷의 수집 원문이다. 모델링 2·3은 별도 운영 작업이다. 이 인수인계의 모든 제출과 재시도에 `--source-only`를 사용한다.

모델링 1은 PostgreSQL에서 수집 원문을 읽어 Item을 만들고 본문을 청킹한다. 로컬 Ollama의 `POST /api/embed`에서 `embeddinggemma-2:270m-nvfp4-text`로 768차원 벡터를 만든 뒤 Neo4j에 Item과 함께 게시한다. 완료 조건은 원문 SHA-256이 계획과 일치하고, 양수의 `searchableChunks` 및 유효한 활성 원문 연결을 가진 모델링 1 게시가 있는 것이다. [업무 계약과 검증 기준](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-rag-모델링-1-본문-검색) · [대량 실행 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-106-대량-실행)

## 19:54 KST 모델링 1 추가 검증

18:49:30~19:54:22 KST 주 저널과 ERP 두 건·Spire 한 건의 별도 저널에서 게시가 관측된 여섯 양식의 공시 4,402건을 Neo4j 활성 세대와 대조했다. 고정 원문 SHA-256, 검색 청크 수, Item 19,290개 및 Gemma 768차원 벡터 182,668개의 모델·입력 버전·Item 연결에서 누락과 불일치는 0건이었다. 검증 전후 대상 활성 세대가 일치했다. `audit-model1-increment-after-evening.py`의 결과는 `model1-increment-after-evening.json`에 있으며 전량 게시는 진행 중이다. [모델링 1 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 19:52 KST Spire 공동 제출 복구

19:48 KST Spire Inc. 8-K `0001193125-24-199521`에서 공동 공시의 공통 XBRL 문맥에 Spire Missouri Inc.의 CIK `0000057183`이 들어 있어 모델링 1이 실패했다. SEC 제출 목록, 표지와 공통 문맥의 파일 번호 `001-16681`을 대조해 Spire Inc.의 CIK `0001126956`과 공통 양식·보고일을 확인했다. 고정 원문의 해시와 메타데이터로 범위를 제한해 이 공동 제출을 지원했다. 당시 미게시 Spire Inc. 원문 19건은 보완 후 읽기 전용 파싱을 모두 통과했다. [SEC 제출 목록](https://www.sec.gov/Archives/edgar/data/119312524199521/0001193125-24-199521-index.html) · [SEC 원문](https://www.sec.gov/Archives/edgar/data/1126956/000119312524199521/d845150d8k.htm) · [SEC XBRL 보고서](https://www.sec.gov/Archives/edgar/data/1126956/000119312524199521/R1.htm)

고정 계획을 유지하고 전용 FastAPI 네 대를 교체했다. 실패 한 건의 `--source-only` 재시도에서 활성 Item 1개와 그 Item에 연결된 768차원 Gemma 벡터 18개 및 고정 해시를 확인했다. SEC 회귀 145건, 격리 Bruno 17건, 운영 Bruno 3건을 통과했다. Playwright MCP에서 성공·실패 이력과 담보부 채권 발행 본문의 활성 근거를 확인했다. favicon 404 한 건과 모델링 API 오류 0건을 관측했고 격리 FastAPI·Neo4j·브라우저를 종료했다. 19:52 KST 감사 기준 97,324건 게시, 62,179건 잔여, 미복구 오류 0건이었다. 현재 운영 로그는 `source-remaining-spire-august-2024.log`, 감시 로그는 `monitor-model1-spire-august-2024.log`다. [문서 식별 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

## 19:47 KST ERP 사전 파싱과 운영 게시

ERP `0000931182` 고정 원문 29건을 읽기 전용으로 검사했다. 기존 리비전은 28건을 파싱했고, 공동 8-K `0000950170-24-033530`에서 원문 XBRL의 CIK `0001364169`와 SEC 제출 목록의 CIK `0000931182` 불일치를 재현했다. 당시 리비전 `ea1f00d7`의 파싱 실패를 실제 고정 원문으로 재실행해 `erp-march-2024-retry-target.ndjson`에 기록했다. 보고일·제출일 2024-03-19와 파일 번호 `000-24920`가 일치하는 이 원본을 기존 예외에 추가했다. 변경 후 29건 모두 파싱을 확인했다. [SEC 제출 목록](https://www.sec.gov/Archives/edgar/data/906107/000095017024033530/0000950170-24-033530-index.htm) · [SEC XBRL 보고서](https://www.sec.gov/Archives/edgar/data/906107/000095017024033530/R1.htm)

전용 FastAPI 네 대를 교체하고 고정 계획을 유지했다. 사전 파싱 실패 한 건을 별도 저널에서 `--source-only`로 게시했으며 Neo4j에서 고정 해시와 활성 Item 3개, Item에 연결된 768차원 Gemma 벡터 14개를 확인했다. SEC 회귀 144건, 격리 Bruno 17건, 운영 Bruno 3건을 통과했다. Playwright MCP에서 해당 8-K, 게시 성공 이력 및 이사 선임 본문의 활성 근거를 확인했다. favicon 404 한 건 및 모델링 API 오류 0건을 관측했다. 격리 검증용 FastAPI·Neo4j·브라우저를 종료했다. 19:47 KST Neo4j 감사에서 97,155건 게시, 62,348건 잔여, 미복구 오류 0건이었다. 운영 로그는 `source-remaining-erp-march-2024.log`, 정기 감사 로그는 `monitor-model1-erp-march-2024.log`다. [공동 제출 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

## 19:27 KST 원문 전용 작업 범위 감사

인수인계 기준인 2026-12-09 01:02:21 KST 이후 PostgreSQL에서 생성된 `sec-bulk-20261208` 태그 작업 46,392건의 단계, CIK, 접수번호, 원문 SHA-256을 고정 계획과 대조했다. 모델링 1 범위 위반은 0건이었다. 이 시점에 작업 4건이 실행 중이었으며, 별도 점검에서 `--require-terminal`이 실행 중인 작업을 검출해 종료 코드 1을 반환했다. 사전 증거는 `model1-handoff-run-scope-interim.json`이다. 전수 물리 검증이 통과하면 `audit-model1-handoff-run-scope.py --require-terminal`을 연달아 실행해 `model1-handoff-run-scope-final.json`에 최종 결과를 기록한다. [모델링 1 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 19:11 KST ERP 공동 제출 복구

19:08 KST 공동 8-K `0000950170-24-105173`의 ERP 모델링 1이 CIK 불일치로 실패했다. SEC 제출 목록의 CIK `0000931182`와 XBRL 법인 문맥의 CIK `0001364169`를 대조하고 같은 SEC 파일 번호 `000-24920`를 확인했다. 기존 공동 제출 규칙에 고정 해시와 법인 문맥이 일치하는 이 원본을 추가했다. [SEC 제출 목록](https://www.sec.gov/Archives/edgar/data/906107/000095017024105173/0000950170-24-105173-index.htm) · [SEC XBRL 보고서](https://www.sec.gov/Archives/edgar/data/906107/000095017024105173/R1.htm)

같은 고정 계획을 유지하고 전용 FastAPI 네 대를 교체했다. `--source-only`로 ERP 실패 한 건을 재시도했고 두 공동 제출자의 별도 활성 세대에 각 Item 3개, 768차원 Gemma 벡터 14개와 해당 Item 연결이 있었다. SEC 회귀 143건, 격리 Bruno 17건, 운영 Bruno 6건을 통과했다. Playwright MCP에서 ERP 보고일 2024-09-09, 제출일 2024-09-10과 채권 발행 본문의 활성 근거를 열었다. 브라우저에서는 favicon 404 한 건, 모델링 API 오류 0건을 관측했다. 격리 검증용 FastAPI와 Neo4j, 브라우저를 종료했다. 19:11 KST 감사에서 95,123건 게시, 64,380건 잔여, 미복구 오류 0건이었다. 배치는 `source-remaining-erp-september-2024.log`, 정기 감사는 `monitor-model1-erp-september-2024.log`에 기록한다. [공동 제출 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

## 18:55 KST 최종 검색 검사 사전 실행

`check-model1-handoff-six-form-search.py`에서 검증 후보의 양식과 SHA-256을 고정 계획과 즉시 대조하도록 보강했다. 운영 BFF의 여섯 양식에서 각각 두 개의 벡터 결과를 열었으며, 12개 발췌와 원문 Item의 공시·활성 세대·근거 ID·본문 일치를 확인했다. `--output ../.tmp/sec-modeling-bulk-20261208/model1-evening-six-form-search.json`으로 사전 실행 증거를 별도 보관했다. 정기 감시기는 전량 게시와 물리 감사 통과 후 같은 검사를 기본 출력 경로로 다시 실행한다. [현재 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 18:50 KST 모델링 1 추가 검증

16:14:00~18:49:30 KST 운영 저널에서 게시를 확인한 공시 5,259건을 Neo4j 활성 결과와 대조했다. 여섯 양식의 고정 원문 해시, 검색 청크 수, Item 28,108개와 768차원 Gemma 벡터 351,434개의 연결을 검사했고 누락 및 불일치는 0건이었다. BGSF 보고일 보완과 17:16 PostgreSQL 장애의 재시도도 이 범위에 포함됐다. `audit-model1-increment-through-evening.py`로 검사했고 결과는 `model1-increment-through-evening.json`에 있다. 18:47 KST 정기 감사에서는 게시 92,794건, 잔여 66,709건, 미복구 오류 0건이었다. [현재 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 18:36 KST 장애 구간 복구 검증

17:16 장애로 실패했던 원문 요청 1,204건의 재시도가 모두 모델링 1 활성 게시를 확인하고 종료했다. 18:35 KST Neo4j 감사에서 고정 대상 91,794건 게시, 67,709건 잔여, 실패 이력이 있는 공시 2,349건 중 미복구 0건을 확인했다. 장애 대상 전체의 물리 감사에서는 고정 SHA-256, 활성 Item 6,941개, 768차원 Gemma 검색 벡터 95,974개와 해당 Item 연결의 누락·불일치가 0건이었다. 검증 전후 활성 게시 세대가 일치했다. `audit-model1-pg-1716-physical-proof.py`로 적용 범위를 재현하며 결과는 `model1-pg-1716-physical-proof.json`에 있다. 메인 원문 전용 러너와 감시기는 계속 실행 중이다. [현재 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 17:16 KST PostgreSQL 연결 복구

PostgreSQL은 17:16:35 KST에 WAL 파일 열기 권한 오류로 PANIC을 기록하고, 서버 프로세스를 재초기화해 17:16:39 KST에 연결 수락을 재개했다. 권한 오류의 발생 원인은 확인 중이다. FastAPI 네 대와 PostgreSQL 복구 후 BFF 네 포트의 공시 상태 조회가 모두 성공했다. 메인 저널에서 해당 구간의 모델링 1 HTTP 500 요청 1,204건을 고정 계획의 CIK·접수번호와 대조해 `pg-1716-source-retry-target.ndjson`으로 추렸다. 같은 `--source-only` 계획으로 별도 저널 `pg-1716-source-retry.ndjson`에서 재시도를 시작했고 활성 게시가 다시 생성되는 것을 확인했다. 메인 러너도 게시를 계속한다. 이 구간 전체의 복구는 미복구 오류 감사에서 확인한다.

## 17:02 KST 모델링 1 BGSF 보고일 복구

BGSF 8-K `0001474903-24-000087`에서 SEC 제출 목록의 보고일 2024-11-05와 원문 표지·서명의 XBRL 날짜 2024-11-06이 달라 모델링 1 게시가 한 건 실패했다. 고정 SHA-256·제출 메타데이터와 원문 태그 값이 일치하는 공시 한 건을 기존 날짜 검증에 추가했다. 전용 FastAPI 네 대를 교체해 같은 계획과 저널에서 원문 전용 러너를 재개했다. 해당 공시 재시도 후 활성 Item 4개와 고정 해시, Item에 연결된 768차원 검색 벡터 13개를 확인했다. SEC 회귀 142건, 격리 Bruno 17건과 운영 Bruno 3건을 통과했다. Playwright MCP에서 보고일·제출일과 11월 6일 활성 원문 근거를 확인했다. 브라우저의 favicon 404 한 건과 모델링 API 오류 0건을 관측했다. 격리 FastAPI·Neo4j와 검증용 브라우저를 종료했다. 17:02 KST 기준 88,844건 게시, 70,659건 잔여, 미복구 오류 0건이었다. 최신 운영 로그는 `source-remaining-bgsf-november-2024.log`, 정기 감시 로그는 `monitor-model1-bgsf-november-2024.log`다. [보고일 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

## 16:14 KST 모델링 1 추가 검증

14:09:24~16:14:00 KST 운영 저널에서 게시가 관측된 공시 7,914건을 Neo4j 활성 결과와 대조했다. 이 범위의 Item 34,911개와 768차원 Gemma 검색 벡터 326,669개를 검사했고 게시 누락, 원문 해시 불일치, 청크 수와 모델·차원·입력 버전 불일치, 활성 Item 근거 연결 누락은 모두 0건이었다. 대상에는 ERP 공동 제출 재시도와 여섯 양식이 포함된다. 같은 명령 형식으로 `audit-model1-increment-after-halfway.py`를 실행하며 증거는 운영 디렉터리의 `model1-increment-after-halfway.json`에 있다. 배치는 계속 실행 중이다. [모델링 1 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 15:07 KST 모델링 1 ERP 공동 제출 복구

2024년 12월 공동 8-K `0001193125-24-281281`의 ERP 법인 문맥에서 SEC 제출 목록과 XBRL 태그의 CIK가 달라 ERP 공시가 한 건 실패했다. 해당 원문의 고정 SHA-256과 제출자 문맥을 기존 모델링 1 검증에 추가했다. 같은 계획과 운영 저널에서 원문 전용 러너를 재개했고, ERP 공시 한 건의 별도 재실행에서 모델링 1 게시 성공을 확인했다. 운영 로그는 `source-remaining-erp-december-2024.log`, 모니터 로그는 `monitor-model1-erp-december-2024.log`다. [공동 제출 식별 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

운영 Neo4j에서 두 제출자의 별도 활성 세대에 고정 원문 해시, Item 1개, 해당 Item에 연결된 768차원 Gemma 검색 벡터 25개가 각각 있음을 확인했다. SEC 회귀 141건, 격리 Bruno 17건, 운영 Bruno 6건이 통과했다. Playwright MCP에서 ERP의 보고일·제출일과 활성 원문 근거를 확인했다. 브라우저에 favicon 404 한 건이 있었으며 모델링 API 오류는 0건이었다. 검증용 브라우저와 격리 API·Neo4j를 종료했다. 15:07 KST 감사 기준 84,551건 게시, 74,952건 잔여, 미복구 오류 0건이다.

15:11 KST에 러너 교체 직후 이전 감시기가 잠금을 잠시 보유해 새 lease 감시기가 종료된 것을 확인했다. 기존 감시기 종료와 현재 러너 PID를 확인하고 감시기만 다시 시작했다. 이후 교체에서는 새 감시기가 현재 러너의 소유권을 확인하며 잠금이 풀릴 때까지 기다린다. 현재 감시 로그는 `source-lease-erp-december-2024-watch-restart.log`다.

## 14:10 KST 모델링 1 중간 검증

14:08 KST 활성 게시 감사에서는 79,758건 게시, 79,745건 잔여, 미복구 오류 0건이었다. 별도의 읽기 전용 감사에서 09:43:50~14:09:24 KST 운영 저널로 게시가 확인된 공시 5,259건과 Item 42,636개, 검색 벡터 525,455개를 Neo4j와 대조했다. 고정 원문 해시, 검색 청크 수, 활성 Item 연결, 임베딩 모델·입력 버전·768차원 검증에서 누락과 불일치가 0건이었다. 라이브 BFF에서 여섯 양식의 과거 공시 각 한 건을 검색해 활성 근거 12건을 열었다. 이 시점의 러너와 모니터는 계속 운영 중이었다.

`3-langgraph-fast/`에서 `PYTHONPATH=.:src uv run --no-sync --env-file .env python ../.tmp/sec-modeling-bulk-20261208/audit-model1-increment-through-halfway.py`와 같은 방식의 `check-model1-halfway-six-form-search.py`로 재현한다. 증거는 운영 디렉터리의 `model1-increment-through-halfway.json`과 `model1-halfway-six-form-search.json`에 있다. 증분 스크립트의 상한 시각은 실행 시작 시각이며 전량 검증은 배치 완료 후 실행한다. [모델링 1 현재 검증 범위](../stock/us-corporate-filings/sec-modeling.md#현재-검증-범위)

## 11:33 KST 운영 재개

11:31 KST에 모델링 1 전용 BFF 네 포트가 모두 응답을 중단했다. PostgreSQL과 FastAPI 네 대는 응답했으며 메인 저널에서 접속 실패 요청 8건을 확인했다. 러너를 정지하고, 기존 BFF 포트와 FastAPI 연결에 동일 태그·`source` 레인·4슬롯 설정으로 BFF를 다시 올렸다. BFF 네 포트에서 활성 세대 조회 결과가 일치했고, 실행 중인 원문 작업이 정리된 뒤 동일 계획 해시와 저널에서 원문 전용 러너를 재개했다. 11:33 KST 감사 시 활성 게시 76,814건, 미복구 요청 458건이었다. 접속 실패의 원인은 확인되지 않았다.

당시 러너는 PID `18359`, 모니터는 PID `18363`이다. 현 소유자는 잠금 파일과 `ps`로 대조한다. 운영 로그는 `source-remaining-bff-recovery.log`, 모니터 로그는 `monitor-model1-bff-recovery.log`, BFF별 로그는 `bff-recovery-<port>.log`다.

12:03 KST 감사에서는 활성 게시 77,302건, 잔여 원문 82,201건이었다. PostgreSQL과 BFF 장애 구간의 실패를 포함해 저널의 실패 이력이 있는 공시 1,143건을 Neo4j 활성 게시와 대조했고, 미복구 요청은 0건이었다.

## 10:45 KST 운영 재개

공동 8-K `0001104659-25-019378`에서 Union Electric의 보고일 태그는 2025-02-27이고, SEC 제출 목록과 원문의 공통 표지 및 Item 8.01은 2025-02-26을 기록한다. 모델링 1 전용 워커 네 대에 고정 해시와 Union Electric의 CIK·제출 메타데이터로 한정한 검증을 반영했다. Union Electric과 Ameren의 별도 활성 세대에서 각각 같은 고정 해시, Item 2개와 검색 청크 10개를 확인했다. SEC 회귀 140건, 격리 Bruno 17건과 두 공동 제출자의 운영 Bruno 6건이 통과했다. Playwright MCP에서 Union Electric의 보고일·제출일과 활성 Item 근거를 확인했다. 격리 FastAPI·Neo4j와 검증용 브라우저를 종료했다. [공동 제출 날짜 검증](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

10:43 KST PostgreSQL 백엔드 프로세스 하나가 중단됐으며 PostgreSQL이 자동 복구했다. 짧은 장애 구간의 제출 요청은 HTTP 500으로 남았다. 같은 계획·저널로 원문 전용 러너를 재개해 미게시 원문부터 처리 중이다. 10:45:13 KST 감사에서 활성 게시 76,175건과 미복구 제출 요청 1,097건을 확인했다. 당시 러너 PID는 `85822`이며, 현재 소유자는 잠금 파일과 `ps`로 확인한다. 러너 로그는 `source-remaining-pg-recovery.log`, 읽기 전용 감시 로그는 `monitor-model1-pg-recovery.log`다.

## 10:36 KST 운영 재개

Westwood Holdings Group 8-K `0001165002-25-000026`의 제출 목록·표지 날짜 2025-03-05와 숨겨진 XBRL 태그 날짜 2025-03-06을 확인했다. 고정 해시와 제출 메타데이터가 일치하는 원문만 허용하는 기존 날짜 검증에 추가했다. 전용 FastAPI 네 대에 반영 후 같은 계획에서 모델링 1 Item 3개와 검색 청크 5개를 게시했다. 10:36 KST 감사에서 활성 게시 76,009건과 미복구 오류 0건을 확인했다. [원문 날짜 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

메인 저널 잠금의 소유자는 당시 PID `78031`이며 현재 PID와 명령은 잠금 파일과 `ps`로 대조한다. 러너 로그는 `source-remaining-pinned-period.log`, 읽기 전용 감시 로그는 `monitor-model1-pinned-period.log`다. SEC 회귀 테스트 139건, 격리 Bruno 검색 테스트 17건과 운영 공시 Bruno 테스트 3건이 통과했다. Playwright MCP에서 보고일·제출일과 활성 원문 근거를 확인했다. 전용 브라우저와 격리 FastAPI·Neo4j를 종료했다.

## 07:38 KST 운영 재개

ERP Operating Limited Partnership의 공동 8-K `0000950170-25-062853`은 SEC 제출 목록의 CIK `0000931182`와 법인 문맥의 원문 XBRL CIK `0001364169`가 다르다. 고정 해시와 공시 메타데이터, 법인 문맥이 일치하는 원본 한 건에 제출 목록의 CIK를 사용하도록 보완했다. 같은 계획으로 모델링 1 전용 워커를 재개했고, 재실행 후 두 공동 제출자의 별도 활성 세대에서 같은 원문 해시와 각각 Item 3개·검색 청크 14개를 확인했다. 07:38 KST 감사에서 활성 게시 69,081건, 미복구 오류 0건이었다. [공동 제출 식별 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

메인 저널 잠금의 소유자는 당시 PID `50141`이며 현재 PID와 명령은 잠금 파일과 `ps`로 대조한다. 운영 로그는 `source-remaining-verified-issuer.log`, 읽기 전용 감시 로그는 `monitor-model1-verified-issuer.log`다. SEC 회귀 테스트 138건, 격리 Bruno 검색 테스트 17건과 ERP 운영 공시 Bruno 테스트 3건이 통과했다. Playwright MCP에서 접수번호와 CIK로 ERP 공시를 찾아 원문 근거를 확인했다. 전용 브라우저와 격리 FastAPI·Neo4j를 종료했다.

## 06:09 KST 운영 재개

ACCESS Newswire 8-K `0000843006-25-000018`의 SEC 제출 목록 보고일 2025-05-09와 원문 표지 날짜 2025-05-13을 확인했다. 고정 해시, 접수번호, SEC 원문 URL, CIK, 양식과 날짜가 모두 일치하는 원본 한 건에서 두 날짜를 보존하도록 보완했다. 모델링 1 전용 FastAPI 네 대에 반영 후 같은 계획의 메인 러너가 Item 3개와 검색 청크 13개를 게시했다. 06:09 KST 감사에서 활성 게시 66,236건, 미복구 오류 0건이었다. [표지와 보고일 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

메인 저널 잠금의 소유자는 당시 PID `89515`이며 현재 PID와 명령은 잠금 파일과 `ps`로 대조한다. 운영 로그는 `source-remaining-verified-period.log`, 읽기 전용 감시 로그는 `monitor-model1-verified-period.log`다. SEC 회귀 테스트 137건, 격리 Bruno 검색 테스트 17건과 운영 공시 Bruno 테스트 3건이 통과했다. Playwright MCP에서 제출일, 수집 보고일과 활성 원문 표지 날짜를 확인했다. 전용 브라우저와 격리 FastAPI·Neo4j를 종료했다.

## 05:22 KST 운영 재개

T-REX 10-Q `0001477932-25-004453`의 원문 날짜 표기 `March 31. 2025`를 인식하도록 모델링 1 전용 FastAPI 네 대에 적용했다. 고정 계획과 메인 저널을 유지했고, 별도 `--source-only` 재시도에서 원문 해시가 일치하는 Item 12개와 검색 청크 156개를 게시했다. 05:22 KST 감사에서 활성 게시 63,358건, 미복구 오류 0건을 확인했다. [보고 기간 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

메인 저널 잠금의 소유자는 당시 PID `44429`이며 현재 PID와 명령은 잠금 파일과 `ps`로 대조한다. 운영 로그는 `source-remaining-dot-year-date.log`, 읽기 전용 감시 로그는 `monitor-model1-dot-year-date.log`다. SEC 회귀 136건, 모델링 3 양식 검사 43건, 격리 Bruno 검색 테스트 17건과 운영 공시 Bruno 테스트 3건이 통과했다. Playwright MCP에서 보고일·제출일과 활성 원문 발췌를 확인했다. 전용 브라우저, 격리 FastAPI와 Neo4j를 종료했다.

## 05:11 KST 운영 재개

같은 고정 계획과 메인 저널로 모델링 1을 재개했다. 메인 저널 잠금의 소유자는 당시 PID `29086`이며 현재 PID와 명령은 잠금 파일과 `ps`로 대조한다. 운영 로그는 `source-remaining-signature-date.log`, 읽기 전용 감시 로그는 `monitor-model1-signature-date.log`다.

8-K `0001193125-25-143662`의 PostgreSQL 파일 접근 오류는 별도 소스 전용 재시도로 복구해 청크 26개를 게시했다. BGSF 8-K `0001474903-25-000076`의 표지 사건일과 서명일 검증 보완을 전용 FastAPI 네 대에 적용했다. 같은 계획으로 재개한 메인 러너가 Item 4개와 청크 16개를 게시했고, 대상 재시도 명령은 같은 해시의 활성 게시를 확인했다. 05:11 KST 감사에서 전체 활성 게시 62,157건, 미복구 오류 0건을 확인했다. [표지 및 서명 날짜 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

SEC 회귀 133건, 모델링 3 양식 검사 43건, 격리 Bruno 검색 테스트 17건, 운영 공시 Bruno 테스트 3건이 통과했다. Playwright MCP에서 보고일·제출일·게시 결과와 6월 13일 원문 발췌를 확인했다. 검증용 브라우저, 격리 FastAPI와 Neo4j를 종료했다.

## 03:49 KST 운영 재개

고정 계획과 메인 저널을 유지하고 모델링 1 전용 FastAPI 네 대에 표지 날짜 인식 보완을 적용했다. 메인 저널 잠금의 소유자는 당시 PID `51187`이며 현재 PID와 명령은 잠금 파일과 `ps`로 대조한다. 운영 로그는 `source-remaining-cover-date.log`, 읽기 전용 감시 로그는 `monitor-model1-cover-date.log`다. 이 감시기는 15분마다 감사하고, 러너가 종료된 뒤 159,503건의 활성 게시가 확인되면 최종 전수 검증과 여섯 양식 운영 검색을 실행한다.

PostgreSQL 파일 접근 오류가 난 10-Q `0001558370-25-010092`는 별도 `--source-only` 재시도로 검색 청크 341개를 게시했다. 표지 사건일 오류가 난 Greenlight Capital Re 8-K `0001385613-25-000081`는 워커 적용 후 같은 방식으로 Item 4개와 검색 청크 19개를 게시했다. 두 공시 모두 활성 세대의 원문 해시가 고정 계획과 일치한다. 03:49 KST 감사에서는 전체 활성 게시 57,231건, 미복구 오류 0건이었다. [표지 날짜 검증 계약](../stock/us-corporate-filings/sec-modeling.md#sec-modeling-101-문서-구조)

표지 날짜 보완은 `pnpm -C 3-langgraph-fast test:sec-modeling` 132건과 `tests/test_sec_model3_filing_forms.py` 43건으로 회귀 검증했다. 운영 공시의 검색·근거 조회 Bruno 테스트 3건과 격리 `45-sec-model1-rag` 17건이 통과했다. Playwright MCP에서 접수번호 검색, 실패·성공 이력, 게시 Item 4개와 활성 원문 발췌를 확인했다. 전용 브라우저, 격리 FastAPI와 Neo4j를 종료했다.

## 최초 인수 시 운영 스냅샷

2026-12-09 01:02:21 KST에 Neo4j에서 **49,974건 게시(31.3%)**, **109,529건 잔여**, **미복구 오류 0건**을 확인했다. 최근 1년 S&P 500 원문 **6,853건은 모두 모델링 1 게시 완료**이고, 남은 공시는 그 밖의 코호트에 있다. 에이전트 목표 상태는 일시정지이며, 아래 운영 러너는 조회 시점에 실행 중이었다.

| 양식 | 고정 원문 | 검색 가능 게시 |
|---|---:|---:|
| 10-K | 10,516 | 2,946 |
| 10-K/A | 1,000 | 297 |
| 10-Q | 31,235 | 10,648 |
| 10-Q/A | 422 | 135 |
| 8-K | 113,841 | 35,228 |
| 8-K/A | 2,489 | 720 |

00:25 스냅샷의 활성 게시 47,868건, Item 257,250개와 Gemma 벡터 2,935,202개를 전수 검사했고 불일치는 0건이었다. 여섯 양식의 최근 표본에서 원문 발췌 검색과 활성 Item 열기도 확인했다. 인수인계 시 Neo4j `/data`의 실사용은 약 39.8 GiB, 공유 볼륨의 가용 공간은 약 113.9 GiB였다. 이전 표본 추정의 모델링 1 추가 필요 공간은 약 68.5 GiB였으며 실제 사용량과 가용 공간은 아래 명령으로 다시 확인한다. [검증 기록](2026-12-09-sec-modeling-input-validation.md)

## 실행 위치와 운영 자원

작업 디렉터리는 `/Users/studio/workspace/projects/reason-ball/20-portfolio/1-reason-hwang`이다. 아래 명령은 이 독립 pnpm 워크스페이스 루트에서 실행한다. `.tmp/sec-modeling-bulk-20261208/`는 같은 머신에서 공유하는 로컬 운영 디렉터리이며 Git에 포함되지 않는다. 다른 머신에서 이어받는 경우 원본 계획과 저널의 사본에 먼저 접근해야 한다. 운영 스냅샷을 새로 생성하면 날짜와 원문 해시가 달라질 수 있으므로 기록된 파일의 해시를 대조한다.

| 항목 | 인수인계 시점 값 |
|---|---|
| 배치 태그 | `sec-bulk-20261208` |
| 고정 계획 | `.tmp/sec-modeling-bulk-20261208/manifest.json` |
| 계획 SHA-256 | `34991c7facd27e4b698f6d26fce6466ceeec4a47a83ef0677aa55a818a4270ae` |
| 메인 저널과 실행 잠금 | `manifest.json.remaining.source.ndjson` 및 같은 이름의 `.lock` |
| 메인 러너 로그 | `source-remaining-period-span-2104.log` |
| 운영 프로세스 | 조회 시 러너 PID `23158`, 연결된 `caffeinate` PID `23163`. 재조회로 현재 PID를 확인한다. |
| 소스 전용 BFF → FastAPI | `33064 → 33065`, `33072 → 33073`, `33078 → 33079`, `33082 → 33083` |
| 저장소 | 수집 원문 `reason-postgres`, 게시·검색 `reason-graph-neo4j` |

소스 전용 워커는 네 슬롯을 사용한다. 운영 문서 임베딩 요청 상한은 청크 128개이며 Item 압축과 묶음 쓰기가 켜져 있다. 추가 제출 중단 기준은 가용 공간 **10 GiB**다. `.env`, OAuth 토큰, 로그와 DB 볼륨은 운영 파일로 유지한다. `human-docs/` 및 기존 사용자 변경은 저장소 지침에 따라 보존한다.

## 첫 확인과 운영 명령

먼저 아래 읽기 전용 확인으로 스냅샷과 실제 로그 소유자를 대조한다. PID가 살아 있고 해당 소스 러너의 명령이 맞으면 기존 러너를 관찰한다.

```bash
work=.tmp/sec-modeling-bulk-20261208
shasum -a 256 "$work/manifest.json"
lock="$work/manifest.json.remaining.source.ndjson.lock"
if [ -s "$lock" ]; then
  owner=$(cat "$lock")
  ps -p "$owner" -o pid=,stat=,etime=,command=
fi
tail -n 3 "$work/source-remaining-bgsf-november-2024.log"
for port in 33065 33073 33079 33083; do
  curl -fsS --max-time 4 "http://127.0.0.1:$port/health"
done
docker exec reason-graph-neo4j df -h /data
```

실제 완료 건수와 오류는 러너의 누적 `failed` 대신 고정 원문을 활성 게시와 대조해 확인한다. 누적 실패가 재시도로 복구된 사례가 있다. 이 감사는 stdout으로 결과를 반환하고 로컬 증거 JSON을 갱신한다.

```bash
(
  cd 3-langgraph-fast
  PYTHONPATH=.:src uv run --no-sync --env-file .env python \
    ../.tmp/sec-modeling-bulk-20261208/audit-stage-scope-and-source-errors.py
) | jq '{asOf, published:([.forms[].model1]|add), forms:.forms, outstanding}'
```

이전 러너가 종료됐고 운영 재개가 승인된 경우에만 아래 명령으로 같은 계획을 이어서 실행한다. 기존 저널 잠금은 두 러너의 동시 실행을 막는다. 잠금이 남았다면 PID, 명령, PostgreSQL `sec_modeling.runs`의 해당 태그·단계 대기 및 실행 작업을 함께 확인해 소유자가 종료된 사실을 먼저 입증한다. 배치 도구는 같은 원문 해시의 활성 게시가 있으면 건너뛴다.

```bash
SEC_MODELING_WORKER_BATCH_TAG=sec-bulk-20261208 \
  pnpm -C 2-bff-apps sec:modeling:batch run --apply --cohort remaining --source-only \
    --bff http://127.0.0.1:33064/api/sec/modeling \
    --fastapi http://127.0.0.1:33065 \
    --manifest ../.tmp/sec-modeling-bulk-20261208/manifest.json
```

위 상대 경로는 `pnpm -C 2-bff-apps`의 실행 위치 기준이다. 신규 러너를 인계할 때는 별도 로그와 현재 소유자 PID를 남기고 머신 절전 설정을 확인한다. 이전 교체 스크립트는 과거 PID를 가정하므로 현재 소유권 확인에 사용하는 명령을 우선한다.

## 오류 복구와 완료 판정

- 감사에서 미복구 오류가 나오면 같은 공시·원문 SHA-256의 현재 활성 세대를 먼저 확인한다. 일시적 lease 중단은 기존 `watch-source-lease-retries.py`가 해당 러너에 연결돼 있으면 원래 저널의 오류를 한 번 재시도한다. 수동 복구가 필요하면 오류 원인을 확인하고 해당 계획 해시의 모델링 1 실패 행만 `--retry-from` 입력으로 사용한다. 재시도 결과는 `--journal`로 별도 파일에 기록하고 실제 활성 게시를 다시 확인한다.
- 용량 제한에 걸리면 가용 공간부터 해결한다. 전체 DB와 기존 볼륨을 보존하고 남은 요구량을 다시 산정한다. 반복되는 원문 파싱 오류는 공시 식별자와 고정 SHA-256으로 재현하고, 수정 후 그 공시 한 건의 검색 게시부터 검증한다.
- 완료는 고정 목록 **159,503건 전량**의 활성 게시와 양수 검색 청크를 대조한 뒤 판정한다. 최종 전수 물리 검증은 `3-langgraph-fast`에서 `PYTHONPATH=.:src uv run --no-sync --env-file .env python ../.tmp/sec-modeling-bulk-20261208/audit-model1-full-physical-search-final.py`로 실행하며 결과를 `model1-full-physical-search-final.json`에 기록한다. 계획 SHA-256과 768차원 Gemma 모델을 확인하고, 물리 검증 시작과 끝의 활성 세대를 대조한다. 이 검사에서 `0`은 전량 완료, `1`은 물리 불일치 또는 검증 중 활성 세대 변경, `2`는 스냅샷의 게시 미완료를 뜻한다. 실패 시 기존 활성 세대를 먼저 보존한다.
- 기능 변경 검증은 `pnpm -C 3-langgraph-fast test:sec-modeling`과 [모델링 1 검색 Bruno 시나리오](../../3-langgraph-fast/bruno-api-tests/45-sec-model1-rag/)를 사용한다. 최종 보고에 양식별 게시 건수, 미복구 오류, 벡터–원문 불일치, 검색 및 근거 조회 결과를 남긴다. [공통 검증 절차](../stock/tech-shared/test-design.md)
