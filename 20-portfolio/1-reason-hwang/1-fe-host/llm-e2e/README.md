# 리서치 캔버스 LLM 회귀

실제 모델과 데이터 경로로 시작 질문 그룹을 검증한다. Playwright는 새 Chromium 컨텍스트의 빈 캔버스에서 [테스트 자산](test-assets/cases.md)의 사용자 입력을 전송한다. 입력과 문항 ID를 [시작 질문 목록](../src/_pages/research-canvas/model/starter-groups.ts)과 대조한다.

## 디렉터리

- [테스트 자산](test-assets/cases.md)은 질문마다 사용자 입력 한 줄과 평가 기준 목록을 갖는다. 상단의 공통 기준은 모든 문항에 적용한다. Playwright 시나리오도 `test-assets/`에 둔다.
- [회차별 리포트](reports/rounds/)는 공개할 판정 JSON을 회차 번호순으로 보관한다. 공개에서 내린 판정은 [보관함](reports/archive/)으로 이동한다. 실행별 PNG·JSON·Playwright HTML·생성된 Markdown은 `reports/runs/<run-id>/`에 둔다.
- [공개 런북](../../docs/human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#llm-regression)의 **테스트 자산**과 회차별 리포트는 같은 시작 질문 그룹과 문항 순서를 사용한다. 질문은 처음부터 보인다. 질문을 펼치면 테스트 자산에는 문항 기준이, 리포트에는 문항·공통 기준별 판정 아이콘과 근거, 해당 실행의 화면이 표시된다.

| 회차 | 보관된 판정 |
| --- | --- |
| 3회차 | [전체 회귀 수정과 후속 재검증](reports/rounds/03-2026-12-02-issues-verified.json) |
| 4회차 | [3회차 실패 문항 3개 재검증](reports/rounds/04-2026-12-02-round04-verified.json) |
| 5회차 | [그리드 변경 후 실모델·실조회·패널 조작 검증](reports/rounds/05-2026-12-03-round05-grafana.json) |
| 6회차 | [1·2열 템플릿·자동 정렬과 전체 33문항 검증](reports/rounds/06-2026-12-03-round06-verified.json) |
| 7회차 | [가격·RSI와 조회 설정 2문항, 실모델 연결 작업본 검증](reports/rounds/07-2026-12-04-round07-final.json) |
| 8회차 | [NVDA 차트와 답변의 수정주가·RSI 일치 검증](reports/rounds/08-2026-12-11-adjusted-chart-prices.json) |

## 실행

실제 LLM과 데이터 공급자에 연결된 검증용 Host와 그래프를 준비한다. 실행 위치, 코드 커밋, 모델과 공급자 이름을 평가에 기록한다. 실행에는 모델 호출과 외부 데이터 조회가 발생한다. 기본은 한 워커이며, 서비스 제한을 확인한 환경에서는 `--workers=4`처럼 명시할 수 있다.

공시 분기 실조회에는 FastAPI에 EDGAR 요청용 `SEC_USER_AGENT`를 설정한다. 설정 키는 [FastAPI 환경 예시](../../3-langgraph-fast/.env.example)에서 확인한다.

별도 작업 체크아웃에서 로컬 FastAPI(2981)에 연결하는 Host 실행 예다. 서비스 준비 절차는 [시작 가이드](../../docs/human-docs/시작가이드.md)를 따른다.

```sh
NEXT_DIST_DIR=.next-llm-e2e FASTAPI_RUNTIME_API_URL=http://127.0.0.1:2981 \
  pnpm -C 1-fe-host dev --port 32996
```

```sh
# 프로젝트 루트에서 케이스 목록과 평가표 동기화 확인
LLM_E2E_BASE_URL=http://127.0.0.1:32996 LLM_E2E_RUN_ID=catalog-check \
  pnpm -C 1-fe-host test:e2e --project=llm-e2e --list

# 전체 라이브 실행
LLM_E2E_BASE_URL=http://127.0.0.1:32996 LLM_E2E_RUN_ID="$(date +%Y%m%d-%H%M%S)-live" \
  pnpm -C 1-fe-host test:e2e --project=llm-e2e --workers=1

# 동일 문항 재검증은 새 실행 ID로 보관
LLM_E2E_BASE_URL=http://127.0.0.1:32996 LLM_E2E_RUN_ID=nvda-recheck \
  pnpm -C 1-fe-host test:e2e --project=llm-e2e --grep 'company-filings-01'
```

기존 Playwright 프로젝트는 라이브 환경변수 없이 실행한다. 새 실행 ID를 사용해 이전 증거에 덮어쓰지 않는다. 정리 단계에서 해당 브라우저 실행이 직접 생성한 테스트 스레드를 삭제한다. 별도로 시작한 검증 서버는 실행 뒤 종료하고 브라우저와 사용 포트가 해제됐는지 확인한다.

## 수집과 직접 평가

1. 실행 전에 공통 기준과 질문별 기준을 확정한다. 최신 수치보다 기간, 단위, 공시 형태, 비교 방식, 화면 속 실제 값에 초점을 둔다. 시점이 달라질 수 있는 값은 실행 당시의 근거와 비교한다.
2. `reports/runs/<run-id>/cases/`에서 각 문항의 `canvas.png`와 `evidence.json`을 연다. 사진에는 캔버스와 펼친 실행 활동 및 대화가 담긴다. JSON에는 사용자 입력, 블록 및 표 텍스트, 링크, 알림과 HTTP 상태가 들어 있다. `draft.json`이 있으면 저장된 OpenUI 프로그램과 대화 상태도 확인한다. Playwright HTML 보고서는 수집 성공 및 실패와 첨부물을 보여준다.
3. 평가자가 이미지와 텍스트를 모두 확인한다. 차트가 실제 값으로 그려졌는지, 표와 답변의 숫자·기간·단위가 일치하는지, 누락을 알리고 있는지 확인한다. 접기·선택·재계산·저장 등이 기준이면 실제로 조작하고 전후 값을 남긴다. 클릭 증거가 없으면 해당 기준을 `UNVERIFIED`로 표시한다.
4. 기준별 `PASS`, `PARTIAL`, `FAIL`, `UNVERIFIED`와 함께 숫자, 날짜, 블록 제목, 오류 문구 등 판단의 근거를 기록한다. 전체 `PASS`는 모든 기준을 확인한 경우다. 사용 가능한 결과에 일부 누락이나 미확인 사항이 있으면 `PARTIAL`, 핵심 결과가 비었거나 중대한 오류가 있으면 `FAIL`, 서비스 장애 등으로 품질 판단이 불가능하면 `BLOCKED`다. 실행 기록이나 평가가 없으면 `UNVERIFIED`다. 할 일 완료·도구 완료·HTTP 200은 결과 품질의 최종 증거로 사용하지 않는다.
5. `reports/runs/<run-id>/review.json`에 직접 판정한 값을 저장하고 보고서를 생성한다. 전체 결과에 `PARTIAL`, `FAIL`, `BLOCKED`, `UNVERIFIED`가 있으면 보고서를 작성한 뒤 명령이 종료 코드 1을 반환한다. 이 종료 코드는 품질 평가가 통과하지 않았음을 뜻한다.

```json
{
  "runId": "2026-12-02-live",
  "environment": "KST 실행 시각, 코드 버전, 브라우저, Host, 모델, 공급자",
  "findings": ["요약 결함과 확인 범위"],
  "assessments": {
    "company-filings-01": {
      "shared": ["FAIL", "UNVERIFIED", "FAIL"],
      "criteria": ["FAIL", "FAIL", "FAIL"],
      "outcome": "FAIL",
      "notes": "공시와 가격 조회는 완료됐으나 마지막 편집 실패 후 캔버스 블록이 0개였다."
    }
  }
}
```

```sh
run_id=2026-12-02-round04-verified
pnpm -C 1-fe-host exec tsx llm-e2e/reports/render-report.ts "$run_id" "llm-e2e/reports/rounds/04-$run_id.json"
```

보고서는 `reports/runs/<run-id>/REPORT.md`와 독립적으로 열 수 있는 `REPORT.html`에 생성된다. 회차를 확정하면 수동 판정 JSON을 `reports/rounds/`에 회차 번호와 실행 ID로 저장하고 같은 실행의 증거와 함께 렌더링한다. 문항을 바꿀 때는 `test-assets/cases.md`의 해당 제목 아래 `> 사용자 입력` 한 줄과 `- 평가 기준` 목록을 갱신한다. Playwright 목록을 실행해 시작 질문과 입력이 일치하는지 확인한다. 이전 보고서의 결과를 새 실행의 판정으로 재사용하지 않는다. 동작을 비교할 때 질문, 평가 기준, 모델과 데이터 범위의 변경 여부를 함께 기록한다. 캡처, 저장 응답, 로컬 실행 로그는 Git에서 제외된다.

통합 E2E를 함께 공개하려면 판정 JSON의 `integrationRunId`에 별도 실행 ID를 지정한다. 해당 실행 폴더의 `summary.json`에는 `title`, `sourceCommit`, `checks`(`name`, `result`, `scope`), `findings` 문자열 배열, `links`(`label`, `path`)를 둔다. 링크는 그 폴더 안에 실제 존재하는 파일만 허용한다. 보고서와 런북은 이 요약을 함께 표시하되 LLM 품질 판정과 합산하지 않는다.

일부 문항만 재검증할 때는 Playwright의 `--grep`에 문항 ID를 전달하고 판정 JSON에 `caseIds` 배열로 같은 범위를 명시한다. Markdown과 공개 런북은 지정 문항만 집계한다. 이전 회차와 비교할 때는 해당 회차와 재실행 문항 ID를 기록한다.

## 공개 런북 갱신

공개 런북 갱신을 요청받으면 회차 JSON의 실행 ID에 해당하는 `evidence.json`과 `canvas.png`를 준비한다. 조작 전후 사진이 있으면 해당 문항에 함께 싣는다. 전체 실행과 후속 확인을 합친 경우 회차 JSON의 실행 환경에 각 범위를 적고, 해당 실행 ID의 `cases/`를 최종 증거와 연결한다. 재생성 전에 과거 회차의 질문과 기준이 평가 당시 버전과 같은지 확인한다.

프로젝트 루트에서 WebP 인코더 `cwebp`를 사용할 수 있는 상태로 실행한다.

```sh
pnpm -C 1-fe-host exec tsx llm-e2e/reports/render-runbook.ts
```

스크립트는 런북에서 지정된 회귀 블록만 교체한다. 공개 페이지에서 그룹·질문이 접힌 상태에서도 보이는지, 질문을 펼쳤을 때 기준별 판정과 사진이 나오는지, 새 회차로 바로 이동할 수 있는지 확인한다.

## 증분 편집 한계 검증

[편집 시나리오와 사전 기준](test-assets/edit-reliability-criteria.md)은 시작 질문 33문항과 별도로 평가한다. NVDA 분기 공시 추가, 기존 FRED Query를 공유하는 중첩 편집, 미선택 대상의 복합 수정과 안전한 거절을 실제 모델로 수집한다. 전용 Host·FastAPI를 준비한 뒤 새 실행 ID를 사용한다.

```sh
LLM_E2E_BASE_URL=http://127.0.0.1:32996 LLM_E2E_RUN_ID=edit-limits-live \
  pnpm -C 1-fe-host test:llm:edit-reliability a b c d-ambiguous d-unavailable d-capacity
```

실행 전에 기준을 동결하고, 수집한 화면·SSE·저장본·조회 응답을 직접 대조해 실행 폴더의 `review.json`을 작성한다. 같은 환경 변수로 `test:llm:edit-reliability --verify-review`를 실행하면 누락·미충족을 검출한다. 수집 성공은 품질 통과가 아니다. 실행기는 소유 스레드와 브라우저를 정리하며 별도로 시작한 서버는 호출자가 종료한다. 장애 유형과 현재 계약은 [편집 신뢰성 설계](../../docs/stock/INDEX.md#canvas)에서 확인한다.

## 기존 검증 참고

- 실제 모델의 응답과 브라우저 화면을 대조한 초기 검증 자료. [실행 기록](../../docs/assets/research-canvas/deep-agent-validation/runs.json) · [캔버스 화면](../../docs/assets/research-canvas/deep-agent-validation/liquidity.png)
- 문항별 핵심 조건과 판정 근거. [테스트 자산](test-assets/cases.md) · [회차별 판정 결과](reports/rounds/)
- 질문을 다시 실행해 비교한 실제 데이터와 화면 기록. [화면 개선 검증](../../docs/assets/research-canvas/ux-review/report.html)

### SEC Graph RAG 회귀

Graph RAG 전용 Playwright 프로젝트는 실제 질문, 최종 답변, Canvas와 공시 발췌 화면을 수집한다. 사전에 고정한 기대 기업·공시·원문·기준일을 답변과 대조한 문항별 판정은 `reports/graph-rag/`에 둔다. 질문당 OAuth 환산액과 임베딩 사용액은 별도 열에 기록한다. [원본 평가 문항](../../assets/sec-modeling/industry-confirmation-gold.json) · [runbook 평가 탭](../../docs/human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html#sec-lexical-rag)

EmbeddingGemma 비교는 [고정 홀드아웃 6문항](../../assets/sec-modeling/gemma-graph-holdout.json)을 사용한다. 모드마다 분리한 FastAPI와 Host를 준비한다. 양쪽 FastAPI에서 같은 `SEC_LEXICAL_PILOT_GENERATION`과 `SEC_PILOT_FILING_CONTEXT=1`을 사용하고 `SEC_LEXICAL_PILOT_MODE`를 각각 `A`, `B`로 설정한다.

```sh
SEC_PILOT_GEMMA_HOLDOUT=1 LLM_E2E_BASE_URL=http://127.0.0.1:32973 LLM_E2E_RUN_ID=sec-gemma-canvas-a \
  pnpm -C 1-fe-host test:e2e --project=graph-rag-e2e --workers=1
```

홀드아웃은 화면에 표시된 답변의 주장과 실제로 열어 본 공시 발췌를 평가한다. Playwright의 통과는 증거 수집에 대한 결과다. [Canvas 답변·공시·판정](../../assets/sec-modeling/gemma-graph-canvas-results.json)은 [통제된 검색·답변 비교](../../assets/sec-modeling/gemma-graph-protocol.md)와 별도로 기록한다.

워크스페이스 루트에서 `python3 1-fe-host/llm-e2e/reports/graph-rag/render.py --metrics-only`로 커밋된 자원 측정치만 갱신할 수 있다. 새 회차의 답변과 화면까지 반영할 때는 같은 스크립트를 옵션 없이 실행한다. 이때 해당 실행의 `reports/runs/<runId>/cases`에 실제 캡처 파일이 있어야 한다.

## 고정 문항과 일반화 검증 · RC-QA-003

`CANVAS_SUITE=fixed`는 원문 47개, `CANVAS_SUITE=transfer`는 별도 일반화 3개다. 위 Playwright 명령에서 선택한다. 지정하지 않으면 기존 시나리오를 유지한다. 케이스 파일과 참조값은 테스트에서만 읽는다. 한 워커로 실행한다.

```sh
# 모델 호출 없이 라우팅, 독립 계산, 시점이 고정된 공개 자료 검산
pnpm -C 3-langgraph-fast test:canvas:quality
pnpm -C 3-langgraph-fast test:canvas:quality --suite transfer

# 별도 실행 허가와 기존 로컬 모델 프록시, 검증용 Host가 필요하다.
# 호출마다 비어 있는 고유 절대 경로를 쓴다. --only 생략 시 전체를 순차 호출한다.
pnpm -C 3-langgraph-fast test:canvas:capture "$FIRST" --only 21 30 31
pnpm -C 3-langgraph-fast test:canvas:capture "$RETRY" --only 21

# 저장된 응답만 판정한다. 실제 웹 수집 폴더도 --capture로 전달할 수 있다.
pnpm -s -C 3-langgraph-fast test:canvas:quality --capture "$FIRST" --rerun "$RETRY" --only 21 30 31
```

그래프는 메모리 체크포인트와 새 작업본으로 실행한다. 사례별 `evidence.json`에 원문, 응답, 활동, 경과 시간, 블록과 링크를 남기고 `draft.json`에 문서와 OpenUI 프로그램을 보관한다. 웹은 실제 표 본문 행 수와 선 그래프 경로 수도 수집한다. 화면에 관측된 도구 활동은 내부 HTTP 요청 수와 다르다. 토큰과 캐시 토큰은 모델 콜백이 모두 제공할 때만 기록한다. 결정론적 경로에 누락된 토큰은 0으로 환산하지 않는다.

평가자는 실행 전 `quality.py`의 RUBRIC과 문항별 기준을 확인한다. `--review` 파일은 두 캡처 파일을 순서대로 연결한 SHA-256 해시별 객체다. facts·analysis·sources·fulfillment·ux·efficiency는 각 기준 순서대로 `{"pass":true,"evidence":"판정 근거"}` 배열을 사용한다. gates의 number·unit·period·provenance는 각각 같은 형식의 단일 객체다. 관련 근거가 없으면 비워 둔다. 25·25·15·15·15·5점 중 일부만 검증됐을 때 총점과 평균은 null이다. 효율은 관측된 90초·16회 이내와 도구 오류 유무를 확인한다. 자동 검사는 위반한 축을 감점하며 의미 평가는 대체하지 않는다. 실패·미평가·재시도 이력을 보존하고 미완료 시 종료 코드 1을 반환한다. 저장 시점이 다른 자료는 기준일과 참조 자료를 함께 검토한다.
