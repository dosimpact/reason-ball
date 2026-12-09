# OpenUI Lang 고난도 모델 비교

2026-12-09 KST · 로컬 OAuth Responses · [1차 실험](openui-model-benchmark-2026-12-09.md)

## 고정 문항 결과

요구사항에 여러 상태와 필터, 중첩 `@Each`, 인용 객체 키, 함수와 산식 조합을 추가했다. 세 모델에 동일한 문항을 먼저 각각 두 번 실행했다. 기본 고난도 5문항과 손상 초안 이관 1문항에서 **Sol과 Terra는 최초 문법 오류 0/12, Luna는 4/12(33.3%)**였다. Luna의 오류는 Excel 변환, 대출 약정 워크북, 손상 초안 이관에서 나왔다.

| 모델 | 최초 문법 오류 | 최초 기타 검증 실패 | 최초 기술 검증 통과 | 한 번의 복구 후 최종 통과 |
| --- | ---: | ---: | ---: | ---: |
| `gpt-6.2-sol` | **0/12** | 0/12 | 12/12 | 12/12 |
| `gpt-6.1-terra` | **0/12** | 0/12 | 12/12 | 12/12 |
| `gpt-6-luna` | **4/12** | 3/12 | 5/12 | 9/12 |

첫 응답에 문법 오류가 있으면 그 턴은 문법 오류 열에 한 번만 넣었다. 기타 검증에는 카탈로그 인수와 참조가 포함된다. 최종 통과는 첫 통과와 한 번 복구 후 통과의 합이다. [원본 응답과 채점](openui-model-benchmark-2026-12-09-advanced-evidence.json)

| 문항 | 추가한 난점 | Sol 문법 오류 | Terra 문법 오류 | Luna 문법 오류 |
| --- | --- | ---: | ---: | ---: |
| Treasury 노출 | 3개 시나리오·3개 지역·4개 만기, 카드 안에 차트·표와 각각의 반복식 | 0/2 | 0/2 | 0/2 |
| 월별 현금과 감사 | 24행, 고객·모드·한도 전환, 요약과 다중 분기 | 0/2 | 0/2 | 0/2 |
| 중첩 부분 편집 | 네 선언 변경, 두 표와 차트, 선택 상태와 나머지 블록 유지 | 0/2 | 0/2 | 0/2 |
| 대출 약정 워크북 | 36행, 두 필터와 두 슬라이더, 중첩 발행자 카드와 복수 축 차트 | 0/2 | 0/2 | 2/2 |
| Excel 산식 이관 | 8행, 거듭제곱과 중첩 분기, 반응형 계산 배열·표·차트 | 0/2 | 0/2 | 1/2 |
| 손상 결산 초안 이관 | 여섯 패널과 24개 원자료 행을 유지하며 흩어진 구문 오류 복구 | 0/2 | 0/2 | 1/2 |

Luna의 실제 첫 출력에서는 인용하지 않은 한글 객체 키, 중첩 카드의 닫는 괄호·구분자, OpenUI 문법에 없는 `??`가 확인됐다. 손상 초안 이관에서는 인덱스 문자열의 여는 큰따옴표를 작은따옴표로 닫았고, 두 번째 출력은 닫는 괄호 검사를 통과하지 못했다. 다른 Luna 응답에서는 등록되지 않은 `Callout`과 선언되지 않은 차트·표 참조가 별도로 검출됐다. [원본 응답과 채점](openui-model-benchmark-2026-12-09-advanced-evidence.json)

## Sol의 첫 기술 검증 실패

Sol 단독 보정 중 액션 워크벤치 3회차에서 `hasLimit = @Default($limit, null) != null && $limit >= 0`를 반환했다. Host의 카탈로그 검증은 필수 `fallback` 인수가 `null`이라 거절했다. 처음에는 64.030초, 복구에는 58.149초가 걸렸으며 복구 출력의 `@Default($limit, -1) >= 0`는 검증을 통과했다. 한 출력에서 같은 인수 진단이 여러 번 발생했으므로 실패는 턴당 한 건으로 집계했다. 문법 검사는 두 출력 모두 통과했다. [함수 구현](../../../../1-fe-host/src/shared/lib/openui-functions/text.ts#L156) · [원본 보정 실행](openui-model-benchmark-2026-12-09-advanced-evidence.json)

같은 액션 문항으로 새 요청을 모델별로 세 번 보냈다. **Sol은 이 비교에서도 같은 `@Default($limit, null)` 오류를 한 번 재현했고, 한 차례 복구 후 통과했다.** Terra도 `@Remove(..., null)`에서 필수 인수 검증 실패가 한 번 있었고 복구했다. Luna는 미해결 참조 두 건을 복구했고, 인용 키의 닫는 따옴표가 잘못된 한 턴은 복구 후에도 거절됐다.

| 모델 | 액션 최초 문법 오류 | 액션 최초 기타 검증 실패 | 액션 최초 기술 검증 통과 | 액션 최종 통과 |
| --- | ---: | ---: | ---: | ---: |
| `gpt-6.2-sol` | 0/3 | 1/3 | 2/3 | 3/3 |
| `gpt-6.1-terra` | 0/3 | 1/3 | 2/3 | 3/3 |
| `gpt-6-luna` | 1/3 | 2/3 | 0/3 | 2/3 |

공통 비교 45턴에서 최초 문법 오류는 Sol **0/15**, Terra **0/15**, Luna **5/15(33.3%)**였다. Sol의 별도 보정 25턴까지 포함하면 최초 문법 오류는 **0/40**이다. Sol의 카탈로그 실패는 액션에서 보정·비교 각 1건이 재현됐으며 두 건 모두 복구했다. 고난도 비교와 보정까지 실행한 전체 건수는 최초 70회, 복구 포함 86회다. [원본 응답과 채점](openui-model-benchmark-2026-12-09-advanced-evidence.json)

## 편집의 사용자 요구 검증

정규화한 기존 결산 작업본으로 Host의 편집 준비·커밋·JSON 재로딩을 재현했다. 여섯 편집 결과는 모두 대상 밖 선언과 작업본 상태를 보존했다. 시나리오 2종 × 지역 2곳 × 경보 한도 2개에서 차트와 두 표의 수치 및 상태를 검사한 결과, Sol과 Terra는 각각 **2/2**, Luna는 **0/2**였다. Luna의 한 결과는 경보 행을 누락했고, 다른 결과는 원본에 없는 `표시` 필드로 경보 표를 필터링했다. 카탈로그를 통과한 결과에도 이런 업무 오류가 남았다. 이 실험은 실제 브라우저 클릭이나 체크포인트 DB 저장을 포함하지 않았다. [편집 판정 코드](../../../../3-langgraph-fast/scripts/openui-model-benchmark/audit.mjs)

## 조건과 재현

- 같은 로컬 OAuth Responses, `medium` 추론 강도, 공용 생성 프롬프트와 Host 카탈로그를 사용했다. 요청에는 가상 데이터만 넣었다. 최초 생성과 검증 오류를 전달한 한 차례 복구를 기록했다. 파서 통과, 카탈로그·참조·선언 범위, 업무 결과는 독립적으로 판정했다.
- 첫 보정은 `b8395e03`, 고난도 5문항 비교는 `e369d3b8`, 손상 초안과 액션 비교는 `696c54af` 시점의 로컬 작업 트리에서 실행했다. 각 묶음의 기준 커밋과 문항별 프롬프트 해시는 원본 데이터에 기록했다. 카탈로그는 1차 실험과 동일한 SHA-256 `f48b9573af5e3ea0bfefebdf9caf0e4bf2646587d1b979e68d5e5e9855fa7dbc`를 사용했다. `pnpm -C 1-fe-host openui:check`가 통과했다.
- 첫 Sol 보정 실행의 편집 문항은 기존 데이터 선언까지 보호 대상으로 잡았다. 실제 편집의 보호 목록에 맞게 블록 선언을 명시하고 텍스트를 감싼 카드가 편집 대상이 되도록 고친 후 대칭 비교를 시작했다. 보정 실행의 범위 실패 3건은 모델의 문법 오류나 대칭 비교 점수에 포함하지 않았다.
- 각 문항의 표본은 2~3회다. 오류 없이 통과한 모델 사이의 전체 순위나 운영 오류율은 이 자료로 판정할 수 없다. Sol에서 오류가 나온 문항도 다른 모델이 항상 더 많이 틀린다는 근거가 되지는 않는다.

[기본 고난도 문항](../../../../3-langgraph-fast/scripts/openui-model-benchmark/advanced-cases.json) · [대출 약정과 Excel](../../../../3-langgraph-fast/scripts/openui-model-benchmark/advanced-escalation.json) · [손상 초안 이관](../../../../3-langgraph-fast/scripts/openui-model-benchmark/advanced-migration-case.json) · [액션 워크벤치](../../../../3-langgraph-fast/scripts/openui-model-benchmark/advanced-actions-case.json) · [원문 보존](../../../../3-langgraph-fast/scripts/openui-model-benchmark/advanced-archival-case.json) · [TypeScript 수식](../../../../3-langgraph-fast/scripts/openui-model-benchmark/advanced-translation-case.json)

워크스페이스 루트에서 기존 OAuth 프록시를 사용한다. 아래처럼 동일한 문항 파일을 세 모델에 실행하거나 `--model gpt-6.2-sol`로 특정 모델을 보정할 수 있다. 출력 경로는 실행마다 새로 지정한다.

```sh
export PYTHONPATH=3-langgraph-fast/src
benchmark=3-langgraph-fast/scripts/openui-model-benchmark
mkdir -p .tmp
jq -s add "$benchmark/advanced-cases.json" "$benchmark/advanced-escalation.json" \
  > .tmp/openui-advanced-cases.json
3-langgraph-fast/.venv/bin/python "$benchmark/run.py" --cases .tmp/openui-advanced-cases.json \
  --repeats 2 --concurrency 8 --output .tmp/openui-advanced-fixed.jsonl
3-langgraph-fast/.venv/bin/python "$benchmark/run.py" --cases "$benchmark/advanced-migration-case.json" \
  --repeats 2 --output .tmp/openui-advanced-migration.jsonl
3-langgraph-fast/.venv/bin/python "$benchmark/run.py" --cases "$benchmark/advanced-actions-case.json" \
  --repeats 3 --concurrency 9 --output .tmp/openui-advanced-actions.jsonl
```
