# LangGraph 디렉터리와 의존성

새 그래프는 `agents/<이름>/`, 여러 그래프에서 재사용하는 실행 흐름은 `subgraphs/<이름>/`에 둡니다. 한 그래프에서만 쓰는 하위 그래프는 그 그래프의 `subgraphs/<이름>/`에 둡니다. 작은 공통 구성 요소는 `graph/shared/`에 둡니다. 노드는 `nodes/`에 둡니다. LLM 공급자 구현은 `infrastructure/llm/`이 소유합니다.

## 읽는 순서

1. `workflow.py`에서 실행 순서와 분기를 확인합니다. 외부 Python 호출자에게는 `__init__.py`에서 공개하는 함수와 타입을 제공합니다. 두 파일은 필수입니다.
2. `state.py`와 `schemas.py`에서 상태와 입력·출력을 확인합니다. 계약 파일은 노드나 도구를 실행하지 않습니다.
3. `nodes/`에서 단계별 작업을 읽고 `routing/`에서 다음 단계를 결정합니다. 분기 판단은 순수 함수로 작성합니다.
4. `composition.py`에서 모델, 도구와 미들웨어의 조립 순서를 읽습니다. 기존 LangGraph 등록 경로를 유지할 때는 workflow가 이 파일의 팩토리를 호출할 수 있습니다. 두 모듈이 서로 import하면 순환으로 검출됩니다.

나머지 구성 요소는 필요한 것만 만듭니다. 도구는 `tools/`, 모델 지시문은 `prompts/`, 호출 전후 처리는 `middleware/`, 실행 조건은 `policies/`, 결과 표현은 `presentation/`에 둡니다. Agent 간 직접 import는 금지합니다. 공용 하위 그래프도 패키지 공개 API로 호출합니다.

[Unified Chat](agents/unified_chat_agent/workflow.py)의 실행 순서는 prepare → analyze → present → finalize입니다. [조립 코드](agents/unified_chat_agent/composition.py)에서 SEC 도구와 에이전트를 구성합니다. [미들웨어](agents/unified_chat_agent/middleware/business_tools.py)는 모델에 보여 줄 도구를 고른 뒤 호출 시점에도 [같은 쓰기 정책](agents/unified_chat_agent/policies/sec_authorization.py)을 적용합니다.

## 검사

`3-langgraph-fast`에서 실행합니다.

```sh
pnpm lint:architecture --graph-layout
pnpm lint:architecture
pnpm lint:architecture --strict
pnpm test -q tests/architecture
```

- `lint:architecture --graph-layout`는 경로와 그래프 간 경계를 예외 없이 검사합니다. 이전 경로·import(ARCH-009), Agent 및 공용 그래프 경계(GRAPH-001·002·006·007), 디렉터리 구성과 진입 파일(GRAPH-008·010), [등록 파일](../../langgraph.json)의 워크플로와 심볼(GRAPH-011)을 검사합니다. 파일 경로와 점으로 구분한 Python 모듈 경로를 모두 지원합니다.
- `lint:architecture`는 위 검사와 나머지 계층·구성 요소 규칙을 함께 실행합니다. 기본 검사는 [기준 목록](../../scripts/architecture-baseline.txt)에 없는 위반이나 더 이상 발생하지 않는 항목이 있으면 실패합니다. 해결한 항목은 목록에서 지웁니다. 변경 전후의 전체 위반을 보려면 `--strict`를 사용합니다.
- `--write-baseline`은 현재 위반으로 목록 전체를 교체합니다. 변경을 검토할 때는 `--baseline <별도 파일>`에 먼저 출력합니다.
- [계층 검사](../../scripts/lint_architecture.py)는 정적 import와 순환 참조를, [그래프 검사](../../scripts/graph_rules.py)는 경로와 구성 요소 간 의존성을 검사합니다. 동적 로딩, 실제 외부 호출 여부와 함수 내부 추상화 수준은 코드 리뷰 및 동작 테스트에서 확인합니다.
