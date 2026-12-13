
- [용어 정립](#용어-정립)
- [\[Open UI Lang\] Generative UI](#open-ui-lang-generative-ui)
  - [Best practices for LLM generation](#best-practices-for-llm-generation)
  - [하위 호환성을 지키면서 컴포넌트 카탈로그를 관리하는 방법?](#하위-호환성을-지키면서-컴포넌트-카탈로그를-관리하는-방법)
  - [open ui library에서 시스템 프롬프트에 영향을 미치는 설정들?](#open-ui-library에서-시스템-프롬프트에-영향을-미치는-설정들)
  - [open ui에서 defineComponent는 몇 개까지 가능한가?](#open-ui에서-definecomponent는-몇-개까지-가능한가)
  - [Reliability 측정](#reliability-측정)
- [\[Langgraph\] 에이전트](#langgraph-에이전트)
  - [System prompt 위치와 sync 방법](#system-prompt-위치와-sync-방법)
  - [어떻게 langgraph에 Open UI 생성 단계가 붙는가?](#어떻게-langgraph에-open-ui-생성-단계가-붙는가)
  - [Canvas state 정의 및 상태 동기화](#canvas-state-정의-및-상태-동기화)
  - [open ui state를 state awareness](#open-ui-state를-state-awareness)
  - [Research Canvas 그래프의 실행 노드 구성](#research-canvas-그래프의-실행-노드-구성)
  - [미들웨어 - SummarizationMiddleware (Context compression)](#미들웨어---summarizationmiddleware-context-compression)
  - [미들웨어 - TodoListMiddleware](#미들웨어---todolistmiddleware)
  - [agent plan](#agent-plan)
  - [open ui lang의 검증 방법](#open-ui-lang의-검증-방법)
  - [push ui messages](#push-ui-messages)
  - [thinking between tools](#thinking-between-tools)
  - [Reasoning depth setup  \& Tool calling limit budget](#reasoning-depth-setup---tool-calling-limit-budget)
  - [어떤 모델을 사용?](#어떤-모델을-사용)
  - [평가는 어떻게 진행?](#평가는-어떻게-진행)
  - [추적해야 할 시스템 메트릭](#추적해야-할-시스템-메트릭)
  - [최종 open ui lang 생성 단계가 실패하면?](#최종-open-ui-lang-생성-단계가-실패하면)
  - [복합 편집은 어디까지 한 번에 확정되는가?](#복합-편집은-어디까지-한-번에-확정되는가)
  - [미들웨어 - SummarizationMiddleware](#미들웨어---summarizationmiddleware)
  - [미들웨어  - Provider Tool Search](#미들웨어----provider-tool-search)
  - [미들웨어 - SkillsMiddleware](#미들웨어---skillsmiddleware)
  - ['실행 활동' Activity Status](#실행-활동-activity-status)
- [\[UI Composer\] 재사용 가능한 UI 컴포넌트 맥락](#ui-composer-재사용-가능한-ui-컴포넌트-맥락)
  - [UI Example prompt scope management](#ui-example-prompt-scope-management)
  - [UI Pattern Layer](#ui-pattern-layer)
  - [Widget Layer](#widget-layer)
- [\[Canvas\]](#canvas)
  - [Open UI 지원 범위 - Open UI는 Canvas에서만 나타나는가, Chat에서도 나타나는가?](#open-ui-지원-범위---open-ui는-canvas에서만-나타나는가-chat에서도-나타나는가)
  - [기본 캔버스 기능들](#기본-캔버스-기능들)
    - [캔버스의 제목은 수정할 수 있어야 한다.](#캔버스의-제목은-수정할-수-있어야-한다)
  - [캔버스의 Open UI Lang 상태 설계](#캔버스의-open-ui-lang-상태-설계)
    - [캔버스는 Open UI Lang의 루트가 몇 개인가?](#캔버스는-open-ui-lang의-루트가-몇-개인가)
    - [캔버스의 상태 저장(Persistence)은 어떻게 해?](#캔버스의-상태-저장persistence은-어떻게-해)
  - [Canvas 컴포넌트 HoC](#canvas-컴포넌트-hoc)
  - [Grafana 방식의 grid layout system](#grafana-방식의-grid-layout-system)
  - [캔버스의 Open UI Lang 기능 설계](#캔버스의-open-ui-lang-기능-설계)
    - [AI는 캔버스 아이템의 삭제·이동·부분 수정 중 무엇을 할 수 있나?](#ai는-캔버스-아이템의-삭제이동부분-수정-중-무엇을-할-수-있나)
    - [AI의 캔버스 부분 업데이트 지원 여부](#ai의-캔버스-부분-업데이트-지원-여부)
    - ['캔버스에 추가' 버튼을 누르면 선택한 캔버스 아이템의 자식으로 들어가는 거야?](#캔버스에-추가-버튼을-누르면-선택한-캔버스-아이템의-자식으로-들어가는-거야)
    - [AG UI 프로토콜의 필요성이 있는가?](#ag-ui-프로토콜의-필요성이-있는가)
  - [Canvas Lock - 사람이 캔버스를 수정하는 도중에 AI가 동시에 편집하는 문제](#canvas-lock---사람이-캔버스를-수정하는-도중에-ai가-동시에-편집하는-문제)
  - [한계 테스트](#한계-테스트)
  - [생성했을 때 기존 기능에 문제가 없음을 어떻게 증명하는가?](#생성했을-때-기존-기능에-문제가-없음을-어떻게-증명하는가)
  - [`Slash Command Menu(슬래시 커맨드 메뉴)` slash skill](#slash-command-menu슬래시-커맨드-메뉴-slash-skill)
  - [Explainable block](#explainable-block)
  - [Composer scope](#composer-scope)
  - [Canvas HoC](#canvas-hoc)
    - [1. 다른 블록을 안으로 받을 수 있는 컴포넌트 (9종)](#1-다른-블록을-안으로-받을-수-있는-컴포넌트-9종)
    - [2. 독립 블록으로 드래그할 수 있는 컴포넌트 (27종)](#2-독립-블록으로-드래그할-수-있는-컴포넌트-27종)


# 용어 정립

- Inline chat: 오른쪽의 chat 영역  
- Dynamic canvas : 왼쪽의 캔버스 영역  
- Canvas item : 캔버스 안에서 추가, 삭제, 핀 고정이 가능한 변경 단위  
- Research_canvas_agent : poc 중인 에이전트 이름  


# [Open UI Lang] Generative UI  

## Best practices for LLM generation  

1, Component props는 flat하게 유지하는 게 좋다. 복잡한 객체를 props로 전달하지 않도록 한다.  

2, 필수 속성을 먼저, 선택적 속성을 나중에 배치.  
- LLM이 생성 과정에서 가장 먼저 접하는 속성이므로 가장 중요하거나 특징적인 속성은 0번째 위치에 있어야 합니다.

3, 컴포넌트 이름을 구체적으로 작성하기
- llm은 이름으로도 컴포넌트를 고른다. Table3보다는 PricingTable이 더 나음.

4, 컴포넌트 카탈로그는 적을수록 좋다.   

5, 자식 요소를 조합하는 경우 .ref로 정의한다.   

```
Use .ref for composition, not deep nesting
- z.array(ChildComponent.ref) is the idiomatic way to compose. The LLM generates each child as a separate line, which streams and validates independently.
```

```tsx
export const MapMarker = defineComponent({
  name: "MapMarker",
  props: z.object({
    label: z.string(), ...
  }),
  description: "A place on a Map; icon is one emoji, else the pin shows its number.",...
});

export const MapView = defineComponent({
  name: "Map",
  props: z.object({
    markers: z.array(MapMarker.ref), ...
  }),
  description: "Street map fitted to its markers. route draws the road path in marker order; selected holds the clicked marker's label.",
  component: function MapComponent({ props, statementId }) {...
```

6, Provide examples in PromptOptions 및 Use componentGroups with notes 사용하기  
- examples in PromptOptions : 퓨샷 프롬프팅의 개념  
- componentGroups with notes : LLM이 그룹 안에서 선택할 수 있도록 함. 


## 하위 호환성을 지키면서 컴포넌트 카탈로그를 관리하는 방법?

>하위 호환성을 지키면서 컴포넌트 카탈로그를 관리하는 방법? renderer는 컴포넌트를 지원하되, system prompt에서는 해당 컴포넌트를 더 이상 생성하기 어렵게 해야 할 듯 

1, 신규 : 새 open ui dsl 확장은 괜찮다.  
2, 수정 : 기존 open ui props의 인자 확장은 신중해야 한다. 전달되는 props는 위치가 고정되어 있다.    
3, 컴포넌트 폐기 : defineComponent에서는 제거하지만 과거 화면을 위해서 렌더러는 과거 컴포넌트를 모두 지원해야 한다.  


## open ui library에서 시스템 프롬프트에 영향을 미치는 설정들?
>defineComponent, toolProvider 등, system prompt가 바뀌는 설정에는 뭐가 있지?  

1, 데이터, 함수, 액션의 세 요소 정의부터 시작   
(1) `defineComponent` UI 컴포넌트 선언 
  - `name`, `description`, Zod `props` 선언 후 'createLibrary'에 등록  

(2.1) `actions`: 
  - @ToAssistant(message, context?)	: AI에게 물어보는 메시지  
  - @OpenUrl(url)	브라우저 새탭 열기
  - @Set($var, value)	$variable 설정 
  - @Reset($a, $b, ...)	$variables 초기화 
  - @Run(ref)	Runs a Mutation or Query 
  - @CustomName(...): 직접 액션을 정의할 수 있다.

(2.2) `toolProvider` : 
  - 주로 query, mutation을 정의한다. tool provider에 등록하면 알아서 시스템 프롬프트에 들어간다. 
  - 즉시 호출 : dsl의 query는 렌더링 즉시 호출, Lazy 호출 : @Run으로 감싸면 클릭과 같은 이벤트가 있어야 호출된다.  

(3) `functions` : 순수 함수 등록

2, 라이브러리 구성 옵션
- 최상위 컴포넌트 지정 (root)  
- 추가 규칙 지정 : `additionalRules`
- 조합 및 도구 예제 : `examples`, `toolExamples`
- `editMode`와 `inlineMode`는 편집·인라인 출력 지침을 제어


## open ui에서 defineComponent는 몇 개까지 가능한가?
>open ui에서 defineComponent는 몇 개까지 가능한가? 만약 너무 많은 경우 컴포넌트 카탈로그를 어떻게 정의해야 하나? 몇 개를 정의해야 컴포넌트가 충분하거나 도메인 내용을 포괄한다고 볼 수 있을까? 

- 라이브러리 차원의 별도 상한은 없다. 하지만 최대한 그룹화를 진행한다.  
- 그래도 커지면 LLM에 Router 기능을 추가한다. (예를 들어 이번 구현에는 어떤 component Groups를 사용할지 먼저 선택한 후 자세한 카탈로그를 보도록 한다.)


## Reliability 측정 

문제점 : OpenUI로 과업을 완전히 수행한 비율은 92.9%이다. (프론티어 모델은 99.5%, not 100%.)

무엇을 측정? 
- 토큰 비용, 생성 시간, 오류 여부, 과업 수행 완성도
- 디버그 용도 : Open UI DSL 

Reliability 완화 방법
- 1, Syntax Check and re-generation Loop (or Autofix) 
- 2, Fallback to markdown 
- 3, 프롬프트 튜닝 : Few shot prompt example



# [Langgraph] 에이전트  

## System prompt 위치와 sync 방법

- Frontend Side에서 open ui dsl system prompt를 생성한다.  
- 이곳에는 dsl생성 방법 및 어떤 component들이 있는지 내용있다. 
- 생성된 프롬프트는 langgraph agent의 시스템 프롬프트로 직접 넣는다. 



## 어떻게 langgraph에 Open UI 생성 단계가 붙는가?
>after agent로 open ui 생성 레이어가 붙어 있는가? 

1, `after agent` 방식
- inline chat과 같은 상황에서 markdown으로 에이전트의 답변을 다시 한 번 open ui lang dsl로 만들 수 있다.  
- 기존 마크다운 messages의 ID를 join key로 사용해 변환된 open ui dsl을 Push ui message로 붙인다.  

2, `tool calling`
- canvas가 붙는 경우 `edit_canvas`와 같은 툴을 이용해서 dsl 상태가 있는 canvas state를 읽고 이를 수정함.



## Canvas state 정의 및 상태 동기화
>Open ui lang은 langgraph state를 기준으로 어디에 위치하는가? 이 상태를 업데이트하면 client side에 어떻게 전달되는가? sse가 있는가? 턴 마지막에 sync 1번으로 끝나는가?

상태 업데이트 
- 1, 실행 중(런타임 실시간 업데이트)에는 상태 업데이트는 SSE로 진행 상황을 받는다. 
- 2, 턴이 끝나면 최종 상태를 확정해서 langgraph state를 업데이트 받는다. 

상태 위치 
- 왼쪽 캔버스의 선언문은 `canvasDocument.program`
- 변수에 바인딩된 현재 입력값은 `canvasDocument.state`
- 오른쪽 채팅의 표·차트는 해당 턴의 `canvasDocument.conversation[].inlineChatProgram`  
- `answer`에는 답변과 선택적인 인라인 open ui dsl이 담기고, `done`은 실행 완료를 알린다.


요구사항 
- open ui dsl의 최신 state 관리가 필요하다. 
- canvas의 blocks에 대한 메타성 정보(핀 여부 등)가 필요하다. 
- inline chat도 선택한 블록이 뭔지 메타성 정보로 상태가 확장되어야 한다.  
- 다중 탭에서 중복 실행으로 덮어쓰는 문제 해결

```py
# canvas state
  {
      "turnId": "turn-005" , # 이 중복 실행을 막는다 (다중 탭에서 중복 실행으로 덮어쓰는 문제 해결)  
      "canvasRevision": 5, # 사람이 한 편집과 AI가 저장한 변경을 모두 추적
      "expectedRevision": 5, # 어느버전에서 수정을 요청하는지 기록하고 중복 수정을 맏는다.
      "canvasDocument": {
          "id": "canvas-123",           # canvas id 
          "threadId": "thread-123",     # cavnas thread id 1:1  key 
          "title": "분기 실적 리서치",      # canvas title
          # 왼쪽 캔버스 DSL
          "program": "root = Col([])",  # canvas dsl
          #  Open ui DSL 변수값. DSL에 $period = 60이 있는경우
          "state": {
            "$period": 30,
          },                  
          # DSL 선언을 캔버스에서 선택하고 편집할 수 있게 연결하는 인덱스
          # canvas에는 layout 상황, 고정된 패널, 드래그 드랍 가능한 요소 등 메타성 정보가 있다. 
          "blocks": [
            {
              "id": "block-42",
              "declaration": "summary",
              "title": "실적 요약",
              "layout": {"x": 0, "y": 0, "w": 24, "h":10},
              "pinned": True,
            },
          ],                        # 블록과 배치

      },
      # 오른쪽 Inline chat ui 입력값
      "conversation": [
          {
              "id": "turn-005",
              "question": "분기 실적을 요약해줘",
              "status": "complete",
              "answer": "분기 실적을 정리했습니다.",
              "inlineChatProgram": 'root = Col([Text("분기 실적 요약")])',
              "inlineChatState": {}, # inline chat은 state 구지 유지 필요없다.
              "selectedBlocks": [],
              "activities": [],
          },
      ],
  }
```

## open ui state를 state awareness
>매번 시스템 프롬프트에 넣으면 되는가? main agent(orchestrator), subagent가 분리되어도 다 넣으면 되는가?

- 메인 에이전트 : 사용자 질문에 대해 판단할때 open ui 블록 구조에 대한 컨텍스트가 필요하면 넣으면 된다.  
- 편집 서브에이전트 : 당연히 넣어야 할 듯  

## Research Canvas 그래프의 실행 노드 구성

구성:  START → prepare_turn → commit_turn → END
- prepare_turn은 작업본 버전과 턴 ID를 확인 ( canvas version, turn id 체크용도  )
- Deep Agents 조사 흐름은 commit_turn 내부에서 실행  


## 미들웨어 - SummarizationMiddleware (Context compression)
>Context compression은 어떻게 하는가? open ui lang은 압축 대상이 아니며, 이를 제외하고 context compact를 해야 함. 원래 context compact를 하는 langgraph의 방식이 뭐지? 

발동 조건
- max_input_tokens 있는 경우, 모델 최대 입력 토큰의 85%가 차면 10% 분량만 남기고 요약해버린다.
- max_input_tokens 없음 경우, 170,000토큰일대 트리거, 최근 메시지 6개 남기고 요약  
```py
  summarization = SummarizationMiddleware(
      model=chat_model,
      backend=backend,
      trigger=("tokens", 24_000),
      keep=("messages", 12),
      summary_prompt=(
          "사용자 목표, 확정한 결정, 출처와 관측일, "
          "참조 블록 ID, 미완료 작업을 보존하라.\n\n"
          + DEEPAGENTS_DEFAULT_SUMMARY_PROMPT
      ),
  )
```
- 커스텀 미들웨어로도 정의 가능 


## 미들웨어 - TodoListMiddleware  
>AI가 어떻게 작업할지에 대한 중간 계획을 추적하고 디버깅하기 위한 미들웨어다. canvas 생성·수정 같은 요청이 오면 어떻게 ui를 변경할지에 대한 내용도 있는가?

```py
import { createDeepAgent } from "deepagents";
import { todoListMiddleware } from "langchain";

const agent = await createDeepAgent({
  model: model,
  tools: myTools,
  middleware: [
    todoListMiddleware({
      systemPrompt: `
        복잡한 작업에만 TodoList를 사용한다.
        계획은 최대 5단계로 구성한다.
        사용자에게 보여줄 작업명을 한국어로 작성한다.
        작업 완료 즉시 상태를 갱신한다.`,
      toolDescription: `
        복잡한 작업의 계획과 진행 상태를 관리한다.
      `}),],
});
```


## agent plan
> 사용자의 의도를 분석해서 type을 정하는가? canvas에 대한 에이전트의 행동 계획이 어떻게 되는가? 캔버스를 단순히 설명할지, 수정할지 등 분기가 있을 텐데?

사용자 요청 유형 분기 로직 

서버가 먼저 작업본 유무, 인용, 답변 모드, 정형 요청 여부를 보고 실행 경로를 선택한다. 연결형 캔버스 경로에서는 모델이 질문과 블록 정보를 읽고 응답이나 도구 호출을 결정한다. 별도의 계획 생성 경로는 `Plan`의 `explain_canvas`, `edit_ids`, `add_to_canvas`, `inline` 같은 필드로 행동을 표현한다.

- “선택한 차트의 마지막 값이 왜 낮아?” 선택 블록의 표시 데이터와 조회 조건을 읽고 채팅에서 설명한다.
- “채팅에 표로 보여 줘” `create`의 `destination="inline"`으로 해당 답변에 표를 붙인다.
- “캔버스에 매출 차트를 추가해 줘” 필요한 근거를 조회하고 `destination="canvas"`로 블록을 생성한다.
- “두 번째 카드 설명을 줄이고 표를 그 위로 옮겨 줘” 대상 ID를 확인해 `update`와 `move`를 순서 있는 목록으로 제출한다.

선택은 참고 범위를 알려준다. 질문만 하면 설명하고, 편집을 요청하면 명시한 대상을 수정한다. 삭제 대상이 둘로 해석되면 확인 질문을 하도록 지시한다. 빈 캔버스의 조사 질문에는 유용한 화면을 만들 수 있지만 “값만”, “채팅으로만”이라는 요구가 우선한다.

## open ui lang의 검증 방법
>langgraph 단에서 검증 루프가 있는가? open ui lang의 문법을 코드로 검사할 수 있는가?

- open ui dsl의 문법은 모델 없이 파서로 검사할 수 있다.
- 선택지 1. fix dsl syntax error with validation loop.
- 선택지 2. fallback to markdown.  


## push ui messages  
>push ui message로 마크다운 messages의 join key로 붙고 있는가?  

LangGraph 공식 예제에서는 그렇다. 서버가 `push_ui_message(..., message=...)`로 UI에 AI 메시지를 연결하고, React가 `ui.metadata.message_id === message.id`로 해당 메시지 아래의 UI를 찾는다. Markdown 본문은 표시할 내용이고, 연결 키는 메시지 ID다. UI 자체의 `ui.id`는 스트리밍 중 같은 UI를 갱신할 때 쓴다.

현재 캔버스는 별도의 UI 메시지 목록을 조인하지 않는다. 서버가 커스텀 `answer` 이벤트에 본문과 선택적 `program`을 함께 싣고, 작업본의 같은 `conversation[]` 항목에 `id`, `answer`, `inlineChatProgram`을 기록한다. Host는 실행 완료 후 작업본을 다시 읽고 턴 ID로 해당 항목을 찾아 렌더링한다. 채팅에 표가 보이지 않을 때는 해당 턴에 `inlineChatProgram`이 저장됐는지부터 확인하면 된다.


## thinking between tools  
>tool call 사이에 llm의 중간 추론 과정을 보여 주는 ui는 어떻게 만드는가? 아래 자료를 기반으로 설명.  

화면에서 도구 사이에 보이는 글은 공급자가 사용자에게 공개한 진행 설명 또는 추론 요약이다. 어느 이벤트를 받았는지에 따라 표시할 내용이 달라진다.

- Claude Messages API의 `thinking: {type: "between_tools"}`는 Sonnet 5.5에서 `high` 이하 effort로 쓰는 설정이다. 시작 전 thinking을 생략하고, 도구 사이에서 “무엇을 찾았고 다음에 무엇을 할지”를 담은 사용자용 진행 설명을 별도 `thinking` 블록으로 받을 수 있다. 이 설정의 지원 범위는 모델에 따라 다르다.
- OpenAI Responses API에서는 `reasoning.summary="auto"`를 요청하고 반환된 `summary_text`를 표시한다. 스트리밍 중에는 요약 조각을 받아 갱신하고 완료 응답으로 본문을 확정할 수 있다. `summary`는 공개용 요약을 요청하는 옵션이고 `effort`는 추론 강도다.

현재 캔버스는 OpenAI 요약을 `reasoning_summary` 이벤트로 전달한다. Host는 첫 조각에 실행 활동 항목을 만들고 같은 모델 호출 ID의 후속 조각은 그 자리에서 갱신한다. 다음 호출에서 새 요약이 오면 첫 요약 → 도구 호출 → 다음 요약 순서로 보인다. 공급자가 요약을 주지 않은 호출에는 추론 항목이 생기지 않는다. 성공한 턴은 `activities`를 저장해 새로고침 후에도 같은 순서를 복원한다.

## Reasoning depth setup  & Tool calling limit budget 
>deepagent 관련 질문인데 추론의 깊이가 깊으면 조사를 더 많이 하는데, 사실 리서치의 시간과 비용이 클수록 정확도가 높아지지만 그 상한선이 있을 것 같다. 계속 찾는다고 답이 나오는 것도 아니고, 그래서 이러한 tool calling의 깊이 제한에 대한 메커니즘이 궁금하다. 또한 이러한 추론 깊이를 설정하는 방법이 궁금하다. 모델 단에서 effort를 설정할 수도 있고, 아니면 다른 방법도 있는가? 

추론 깊이는 모델 호출과 조사 실행 두 곳에서 제어한다. `effort`는 모델이 한 번의 응답을 판단하는 데 들이는 추론 강도다. 조사 횟수와 시간은 에이전트 루프가 별도로 센다. 현재 프로젝트의 일반 조사 경로에 적용되는 값은 다음과 같다.

- 모델 추론 강도 OAuth 프록시의 GPT-6 계열에서 각 모델 호출에 `medium`을 적용한다.
- 조사 모델 턴 최대 12회. 한 턴에서 여러 도구를 요청할 수 있다. 12번째 턴에 요청된 도구는 실행하지 않는다.
- 조회·계산 도구 최대 16회. 할 일 갱신과 편집은 이 횟수에서 제외한다.
- 캔버스 편집 최대 3회 시도. 검증 거절 후 다시 시도하는 편집도 포함한다.
- 조사 경과 시간 90초. 모델·도구 대기를 포함한 조사 루프의 한도다. 연결형 조사 미완료 시 임시 편집을 저장하지 않는다.

“얼마나 더 찾아야 하나”에는 작업별 종료 조건도 필요하다. 예를 들어 전년 동기 매출 비교라면 두 기간의 매출·단위·원문이 확보됐을 때 조사를 끝낼 수 있다. 호출을 늘려도 같은 원문만 반복해서 나온다면 미확인 항목을 표시하는 편이 낫다. 이 조건은 품질을 판단하는 설계 예시이고, 위 숫자는 코드가 집행하는 상한이다.

다른 LangChain 에이전트에서는 `ToolCallLimitMiddleware`로 실행별·스레드별·특정 도구별 상한을 둘 수 있다. LangGraph의 `recursion_limit`은 그래프 실행 스텝을 센다. 이 프로젝트처럼 한 노드 안에서 여러 도구를 호출하면 도구별 예산은 내부 루프에서 직접 집행해야 한다.


## 어떤 모델을 사용?
>너무 저렴한 모델은 open ui lang 문법 오류율을 높일 수 있다. 실험을 통해 비용 최적화를 시도한다.

로컬 리서치 캔버스는 OAuth 프록시를 통해 `gpt-6.1-terra`를 사용하도록 설정돼 있다. 기존 실모델 편집 회귀에서도 이 모델로 결과를 확인했다. 저비용 모델에서 문법 오류가 늘어나는지는 별도 비교가 필요한 가설이다.

비용 최적화 실험안

1. 같은 코드·카탈로그·프롬프트·조회 결과·초기 작업본에서 OpenUI 생성 모델만 바꾼다. 새 표 만들기, 변수에 연결된 차트 만들기, 기존 블록 부분 수정 등 난도가 다른 문항을 모델별로 같은 횟수만큼 반복한다.
2. 최초 생성의 문법 통과율, 참조·바인딩 오류율, 복구 후 최종 통과율을 따로 기록한다. 이후 실제 사용자 질문부터 저장·복원까지 실행해 수치와 단위가 맞고 요청한 블록만 바뀌었는지도 판정한다.
3. 품질 통과 턴 1건당 비용은 실패·복구·재시도를 포함한 전체 실험 비용을 통과 턴 수로 나눈 값이다. 호출별 청구액을 알 수 없는 OAuth 환경에서는 입력·출력 토큰과 지연을 기록하고, 단가로 환산한 값은 추정치로 표시한다. 품질 하한과 지연 상한을 실험 전에 정하고 이를 만족한 후보끼리 비교한다.


## 평가는 어떻게 진행?
>사용자 의도와 llm의 평가는 결정적이지 않다. 그러면 어떻게 llm의 출력물을 검증할 수 있을까?  

사용자 의도를 답변이 반드시 만족해야 하는 관찰 가능한 조건으로 바꿔 실행 전에 적는다. 예를 들어 “A를 참고해 B의 설명을 줄여 줘”에는 정답 문장이 여러 개다. 그래도 A가 그대로인지, B만 짧아졌는지, 핵심 수치·단위가 보존됐는지, 새로고침 후 수정본이 보이는지는 확인할 수 있다.

- 자동 검사로 OpenUI 파싱, 선언·바인딩 참조, 변경된 블록 ID와 저장 상태를 확인한다. 재현 가능한 계산은 원자료의 값·기간·단위와 대조한다.
- 내용 평가는 실제 모델을 실행한 뒤 평가자가 화면 캡처, 실제 표시된 데이터와 출처, 저장된 작업본(있는 경우)을 함께 읽고 수행한다. 차트와 답변이 같은 기간의 값을 설명하는지, 인용 원문이 주장을 뒷받침하는지 확인한다. 조작이 요구사항이면 직접 조작하고 전후 결과를 남긴다.
- 판정에는 기준별 근거와 함께 `PASS`, `PARTIAL`, `FAIL`, `UNVERIFIED`를 기록한다. 서비스 장애로 품질 판정 자체가 불가능하면 전체 결과는 `BLOCKED`다. Playwright 수집 성공과 품질 판정은 따로 기록한다. 모델 간 비교에서는 동일 입력을 반복해 문항별 통과 건수와 전체 시도 수도 함께 제시한다.


## 추적해야 할 시스템 메트릭
>무엇을 추적해야 시스템의 신뢰성을 입증할 수 있을까? 

현재 저장소에는 Prometheus의 컨테이너·Postgres·Neo4j 수집 설정, 조사 한도 도달 로그, 문항별 품질 평가가 있다. SEC 파일럿에서는 클릭한 인용 894건이 모두 HTTP 200이었지만, 엄격한 답변 기준을 통과한 문항은 세 방식에서 각각 30건 중 1건이었다. 링크 가용성과 답변 품질을 따로 측정해야 하는 실제 사례다.

운영 지표 제안

- 요청이 끝까지 처리됐나? 시작한 턴 중 최종 답변이 표시된 비율. 편집 요청에서는 변경 저장 성공률과 재열기 검증에서의 복원 성공률도 측정한다. 사용자 취소와 시스템 실패 건수를 구분한다.
- 원하는 결과가 나왔나? UI 생성 시도 중 최초 파싱·참조 검증 통과율, 복구 후 통과율, 렌더 오류율. 별도 평가 표본에서는 의도·근거·수치 기준을 모두 통과한 건수와 표본 수를 기록한다.
- 얼마나 기다렸나? 제출부터 첫 피드백까지, 제출부터 결과를 조작할 수 있을 때까지 각각 p50·p95를 본다. 완료되지 않은 요청의 시간 초과 건수도 함께 표시한다.
- 어디서 비용과 실패가 늘었나? 턴당 모델·도구 호출 수, 토큰, 복구 횟수, 품질 통과 턴당 비용을 본다. 도구별 오류율·지연, 모델 턴 한도와 조사 시간 초과를 구분한다.

릴리스별 추세는 같은 집계 기간과 분모로 비교하고, 모델 버전과 설명·생성·편집 유형별로 나눠 본다. 목표치는 기준선을 측정한 뒤 정한다. 목표 이탈 시 개별 턴의 실행 기록에서 조회·생성·검증·저장 중 실패한 단계를 확인한다.

## 최종 open ui lang 생성 단계가 실패하면?
>최종 open ui lang 생성 단계가 실패해서 messages의 마크다운과 open ui lang 표현 계층 사이의 괴리가 생기면 이를 처리할 수 있는가?  

답변 텍스트와 화면 생성의 성공 여부를 따로 판정한다. 인라인 답변에는 본문이 있고 open ui dsl은 선택 사항이다. 유효한 open ui dsl 없이 텍스트 답변만 완료한 턴은 채팅 본문으로 표시할 수 있다. 편집을 요청한 턴에서는 답변에 “추가했다”는 문장이 있어도 검증된 블록이 저장돼야 편집 성공이다.

- 공용 생성기는 첫 형식·문법 오류를 모델에 돌려주고 한 번 수정한다. 시각 패널 경로에서는 그래도 화면 구성이 실패하면 확인된 자료에 맞춰 가격 차트, 분기 사업부 표, 데이터 패널 또는 설명 문단으로 대체할 수 있다.
- 편집 후보가 끝내 거절되면 해당 변경을 적용하지 못한 이유를 답변에 표시한다. 실행 자체가 실패한 경우에는 이전 작업본을 유지한다. 모든 오류에서 완성된 Markdown 답변까지 복구한다는 보장은 없다.
- SSE 미리보기나 답변 도착만으로 성공을 표시하지 않는다. Host가 마지막에 서버 작업본을 다시 읽고 같은 턴의 저장 상태와 실제 블록을 확인한다. 형식 검사를 통과한 답변과 차트가 서로 다른 기간·수치를 설명하는 문제는 별도의 내용 평가로 잡는다.

## 복합 편집은 어디까지 한 번에 확정되는가?
> “A의 설명을 줄이고 B를 그 위로 옮겨 줘”에서 두 번째 작업이 실패하면 첫 번째 수정도 취소되는지? 

한 번의 `edit_canvas`에 묶은 작업 목록이 확정 단위다. A 수정과 B 이동을 같은 목록에 담으면 서버는 임시 작업본에서 순서대로 적용하고 전체를 검증한다. B가 고정돼 이동할 수 없다면 그 목록의 A 수정도 저장하지 않는다. 둘 다 성공하고 턴이 완료되면 변경과 대화가 한 리비전에 기록되고, 사용자는 한 번에 되돌릴 수 있다.

별도 호출로 나누면 동작이 다르다. 이미 검증된 목록을 그대로 재요청하면 같은 후보를 재사용한다. 그 뒤에 다른 목록을 보내면 후속 목록을 거절하고 앞서 검증한 후보를 유지한다. 따라서 둘 중 하나라도 실패할 때 모두 취소해야 하는 요청은 처음부터 한 목록에 담는다.


## 미들웨어 - SummarizationMiddleware
>main messages context가 복잡해지면 요약이 필요하다. 이때 open ui lang을 제외하고 나머지 주 컨텍스트만 요약할 수 있는가? 

## 미들웨어  - Provider Tool Search
>툴이 불필요하게 호출되는 경우가 있다. 이를 llmToolSelectorMiddleware의 프롬프트 조정으로 해결한다. 또한 도구가 많을 때 검색 기능을 개선한다.  



## 미들웨어 - SkillsMiddleware
>SkillsMiddleware를 사용하면 사용자가 선택한 업무별 지침을 주입하고 워크플로우를 재사용할 수 있다.  

1, 재사용 가능한 워크플로우 자산은 스킬로 만들어 카탈로그에서 관리한다.  
2, 스킬 목록은 langgraph fast api 단에서 관리하고 API로 제공한다. SSOT는 server side에 있다.
3, frontend side에서는 textarea(inline chat)에서 스킬 목록을 조회해 목록으로 표시할 수 있고, 선택하면 스킬이 textarea에 별도의 색상 텍스트로 추가된다. 사용자는 스킬을 선택한 뒤에도 질문을 계속 입력할 수 있다. ( FE에서 스킬은 /(slash)를 입력하면 목록이 textarea상단에 쭉 나온다. 단어검색포함으로 리스팅이 되도록 한다. )
4, 스킬이 추가되면 user prompt에 스킬 프롬프트가 추가된다.



## '실행 활동' Activity Status


- 표시 위치 — 각 채팅 턴의 질문 아래, 답변 위에 표시한다. 첫 이벤트 전에는 준비 안내를 보여 준다. 실행 중에는 기본으로 펼치고, 완료된 턴은 기본으로 접는다. 실행 중 접으면 최근 상태 메시지나 도구 호출 상태를 요약해 보여 준다.

- 이벤트 계약 — LangGraph의 `custom` SSE를 사용한다. `status`는 진행 문구이며, `activity`가 있으면 같은 호출 ID의 도구 상태를 실행 중·완료·실패로 갱신한다. `todos`는 최신 할 일 목록과 완료 개수를 표시한다. `reasoning_summary`는 모델 제공자가 공개한 추론 요약을 같은 모델 호출 ID의 항목에서 갱신한다.

- 저장과 복원 — 성공한 턴은 실행 활동을 답변과 함께 작업본의 `conversation[].activities`로 제공한다. 작업본을 다시 열면 해당 턴에서 활동 기록을 펼쳐 볼 수 있다.


# [UI Composer] 재사용 가능한 UI 컴포넌트 맥락 

## UI Example prompt scope management
>Generative UI를 다룰 때 inline chat, dynamic canvas 영역마다 생성되는 UI Catalog와 이를 조합하는 방식이 다르다. UI 조립 지침은 프롬프트에 넣는다. 

## UI Pattern Layer  

[1] AI 기능성
- AI Insight Summary : LLM의 응답과 더불어 서두에 AI가 핵심 내용만 1~3줄로 요약해주는 요약 카드. 
- AI Ask(유형 : Help | AI Summary | AI Insight) : 이해하기 어려운 문장이라서 용어 설명과 쉬운 해설이 필요한 경우, 많은 내용들을 요약해야 하는 경우, 복잡한 차트 시각화 등이 나온 경우 설명이 필요한 경우.  
- AI Next Reco question : 다음 맥락에 오면 좋을 추천 질문 목록들.   

## Widget Layer  

[2] ****


# [Canvas]

## Open UI 지원 범위 - Open UI는 Canvas에서만 나타나는가, Chat에서도 나타나는가? 
- 둘 다 표현 가능하다. 
- 채팅에 렌더링된 OpenUI 블록에만 ‘캔버스에 추가’가 나타납니다. 
  - 채팅 Context가 이 경계를 나눈다.  
  - AI 실행 중에는 버튼이 비활성화된다. 
  - 캔버스 추가 : 클릭하면 블록 ID와 현재 입력 상태를 넘깁니다
    - 이름 충돌을 피해 블록과 의존 선언을 복사한다. 자식을 받을 수 있는 블록 하나를 선택하면 그 안에, 그 외에는 캔버스 최상위에 추가한다.  


## 기본 캔버스 기능들 

### 캔버스의 제목은 수정할 수 있어야 한다.

상단 제목 옆 연필 버튼으로 수정한다. Enter나 저장 버튼으로 적용하고 Escape나 취소 버튼으로 입력을 버린다. 앞뒤 공백을 제거한 뒤 빈 제목과 기존 제목은 제출할 수 없다. 현재 리비전과 제목만 서버에 보내므로 다른 블록이나 본문은 바뀌지 않는다. 다른 탭의 저장으로 버전이 충돌하면 최신 작업본을 읽고 입력한 제목을 유지해 다시 저장할 수 있다.


## 캔버스의 Open UI Lang 상태 설계 

### 캔버스는 Open UI Lang의 루트가 몇 개인가?
- 캔버스당 단일 root와 단일 Renderer입니다. 같은 캔버스 안의 블록들은 하나의 상태를 공유한다.
- 인라인 답변에 OpenUI가 있으면 그 턴은 자체 root와 Renderer를 가진다.
- 상단에 필터 UI Item을 추가하면 하단에 이 변수를 참조하는 Item들이 모두 동기화된다.  

### 캔버스의 상태 저장(Persistence)은 어떻게 해?

선택 1, 브라우저 저장소를 사용, langgraph에서는 canvas status를 몰라서 frontend side에서 매번 canvas 상태를 넘겨주는 구조

선택 2, canvas status를 langgraph state(thread id별로)에 저장하고 langgraph state update/patch를 이용해서 서버가 상태를 관리하는 형태.
- › langgraph oss api 중에 state를 업데이트하는 게 있나?

현재 구현은 선택 2다. 서버가 스레드별 체크포인트에 `canvasDocument`와 `canvasRevision`을 저장한다. 브라우저는 화면 입력과 미리보기를 임시 보유하고, 직접 편집은 `PATCH /research-canvas/drafts/{threadId}`에 변경분과 `expectedRevision`을 보낸다. 새로 열면 서버 작업본에서 복원한다.

LangGraph OSS에는 동기 `update_state`와 비동기 `aupdate_state`가 있다. 프로젝트 서버도 일반 스레드에 `POST /threads/{thread_id}/state`를 제공한다. 캔버스 화면에서는 전용 작업본 API를 사용해야 문서 구조 검증과 리비전 충돌 처리를 함께 거친다.


## Canvas 컴포넌트 HoC
- 공용 Open UI 라이브러리 중에서도, 캔버스 편집 경계 목록이 필요하다. '캔버스 편집 경계 목록     어떤 요소를 선택·이동·핀·삭제할 블록으로 인식할지    boundaryComponents로 별도 정의' 
- 선택 1, 경계도 open ui lang으로 정의하고 llm이 만든다.
- 선택 2, 코드로 HOC를 넣는다. 
- *이미 경계에 대한 결정을 LLM에게 판단할 필요 없이 Card, Chart 등 몇 가지 뿐이다.  

현재 채택한 방식은 선택 2다. Host가 open ui dsl을 읽고 등록된 경계 컴포넌트에 선택·이동·핀 도구를 붙인다. 예를 들어 카드 안에 표와 차트가 있으면 카드와 두 자식에 각각 ID가 생긴다. 카드 핸들로는 묶음 전체를, 표 핸들로는 표만 옮긴다. 모델은 화면 내용을 생성하고, 같은 화면을 다시 열었을 때도 같은 편집 단위를 인식하는 책임은 Host가 맡는다.

## Grafana 방식의 grid layout system 
- 편집 경계가 선택·이동·핀의 단위다. 형제 블록은 한 열에 배치되고 높이는 콘텐츠에 맞춰 자동 조정된다. 수동 리사이징과 블록 전체 화면은 제공하지 않는다.
- 드래그로 순서나 부모를 바꾸고 Ctrl/⌘ 또는 Shift로 여러 블록을 선택한다. 출처가 있는 블록에는 출처 링크가 표시된다. 


## 캔버스의 Open UI Lang 기능 설계 

### AI는 캔버스 아이템의 삭제·이동·부분 수정 중 무엇을 할 수 있나?
AI는 새 블록 생성, 지정한 선언 수정, 블록 이동·삭제를 지원한다. 사용자도 화면에서 이동·삭제할 수 있고, 핀 고정과 해제는 사용자가 직접 조작한다.

### AI의 캔버스 부분 업데이트 지원 여부 
- 삭제와 이동도 지원하는가?

지원한다. 수정은 작업이 지정한 블록의 선언을 기존 open ui dsl에 병합하고 전체 참조를 다시 검증한다. 이동은 같은 부모 안 순서 변경이나 다른 컨테이너로 옮기기, 삭제는 지정한 블록과 그 하위 요소 제거를 지원한다. 다른 블록에서도 쓰는 조회·상태 바인딩은 유지한다. 참조로 선택한 A를 그대로 두고 명시적으로 지목한 B만 수정할 수도 있다.

### '캔버스에 추가' 버튼을 누르면 선택한 캔버스 아이템의 자식으로 들어가는 거야?
- 자식을 담을 수 있는 블록을 정확히 하나 선택한 경우에만, 채팅의 ‘캔버스에 추가’ 결과가 그 블록 안에 들어갑니다.
- 그 외에는 캔버스 최상위에 들어간다.
- 캔버스 아이템을 선택하면 inline chat에 선택한 아이템이 표기되고, 이를 지울 수 있다.


### AG UI 프로토콜의 필요성이 있는가?

AG-UI 프로토콜이란? 그리고 event status, patch, answer, done은 커스텀 이벤트인가?
- AG-UI는 에이전트와 프런트엔드가 실행 시작·종료, 메시지, 도구 활동, 상태 변경을 공통 이벤트 형식으로 주고받는 프로토콜.
- 현재 캔버스는 SSE로 LangGraph 커스텀 이벤트로 전달한다. 
- `status`는 진행 활동, `patch`는 임시 화면 변경, `answer`는 본문과 선택적 인라인 open ui dsl, `done`은 실행 완료 등

AG-UI 프로토콜이 도입되면 무슨 장점이 있는가? 트레이드오프는?
- 여러 에이전트 백엔드나 별도 클라이언트가 같은 UI를 공유해야 한다면 AG-UI가 공통 메시지·도구 이벤트 처리를 재사용하는 데 유리하다.
- 단 Fast API, Langgraph middleware 쪽 지원도 필요하다. 왜냐하면 UI단에서 반대로 langgraph state업데이트 요청을 할 수 있다.
- subgraph이 namespace 작업 통일 로직 등이 들어간다.  

## Canvas Lock - 사람이 캔버스를 수정하는 도중에 AI가 동시에 편집하는 문제  
- 동시 편집은 불가능하다. AI가 작업 중일 때는 Canvas가 읽기 전용이 된다.


## 한계 테스트 
- Open UI는 증분 업데이트를 한다. 그러면 open ui가 아무리 복잡해도 생성이 실패하는 케이스는 없는가?  
- canvas edit이 실패하는 케이스들을 깊게 분석해서, 유형별로 나누고, 어떻게 대처할지 조치를 정하고 runbook report에 보고해라.  

증분 생성도 실패할 수 있다. 새 선언만 생성해도 저장 전에는 기존 선언과 합친 전체 open ui dsl을 검증한다. 실패 유형에 따라 대응이 달라진다.

- 문법·참조·구조 오류 — 미정의 참조, 잘못된 부모, 기존 선언 덮어쓰기 등을 검사한다. 복구가 허용된 오류는 새 표시 선언만 한 번 고친 뒤 전체를 다시 검사한다.
- 용량·복잡도 초과 — 캔버스 한도는 중첩 포함 100블록, 합성 open ui dsl은 UTF-16 기준 256,000단위다. 같은 요청을 반복하기보다 작업을 줄인다. 기존 중첩 실험에서는 길이 21,021자의 단일 표현식도 깊이 3,000에서 파싱에 실패했다. 이 값은 특정 입력의 관측 결과다.
- 조회·모델·실행 예산 실패 — 필요한 원자료가 없으면 미확인 수치를 채우지 않는다. 도구나 시간 한도에 닿으면 완료한 조회와 적용하지 못한 변경을 구분하고, 검증하지 못한 후보는 저장하지 않는다.
- 버전 충돌·스트림 중단 — 최신 작업본을 읽고 원래 턴 ID가 이미 저장됐는지 확인한다. 서버 저장 직후 연결이 끊긴 경우까지 고려해야 블록을 중복 추가하지 않는다.


## 생성했을 때 기존 기능에 문제가 없음을 어떻게 증명하는가?  

검증 전에 바뀌어야 할 값과 그대로 남아야 할 값을 함께 적는다. 예를 들어 “A를 참고해 B의 문장을 줄이고 표를 추가해 줘”라면 B와 새 표가 변경 대상이고, A의 내용·기존 ID·핀·조회 바인딩은 보존 대상이다.

1. 고정된 작업본으로 생성 전후를 비교한다. 새 선언이 파싱되는지, 참조·부모 관계가 유효한지, 대상 밖의 값이 유지되는지 검사한다. 두 번째 작업을 실패시키는 사례도 넣어 첫 작업이 남지 않는지 본다.
2. API와 브라우저에서 같은 편집을 실행한다. SSE 미리보기, 최종 저장된 턴과 리비전, 새로고침 복원, 한 번의 되돌리기까지 확인한다. 저장 직후 연결 중단과 다른 탭에서의 충돌도 별도 사례로 다룬다.
3. 모델·도구·프롬프트가 바뀌면 실제 모델로 대표 질문을 반복하고 화면·저장본·원자료를 대조한다. 자동 검사는 상태 보존을, 직접 평가는 사용자 의도와 수치의 정확성을 확인한다. 검증한 문항·모델·데이터 범위와 미확인 항목을 함께 기록한다.




## `Slash Command Menu(슬래시 커맨드 메뉴)` slash skill
>사용자는 과연 어떤 재사용 가능한 워크플로우를 사용할 수 있을지 알까? textarea 입력창에 똑똑한 사람이 입력해야 똑똑한 결과가 나온다. 프롬프트 템플릿과 같은 기능이 필요하다.  

SkillsMiddleware

## Explainable block 
>리서치 캔버스가 딱 만들어지고 처음 보면 역시 익숙해지는 데 시간이 걸린다. 그래서 애초에 최상위 블록에 ‘llm에게 질문하기’ 버튼을 만드는 게 나을 수 있다.   

## Composer scope 
>컴포넌트 조합에 대한 가이드가 적용되는 범위를 명시하는게 필요하다. 


## Canvas HoC

Open UI DSL Definecomponent는 Canvas에서 재사용 되며, 이를 위해 2가지 HoC를 제공.

### 1. 다른 블록을 안으로 받을 수 있는 컴포넌트 (9종)

- 카드·패널: `Card`, `CanvasItem`
- 레이아웃: `Col`, `Row`, `Box`, `Grid`
- 폼·조회·접기: `Form`, `QueryPanel`, `Disclosure`

### 2. 독립 블록으로 드래그할 수 있는 컴포넌트 (27종)

- 컨테이너 9종: `CanvasItem`, `Card`, `Col`, `Row`, `Box`, `Grid`, `Form`, `QueryPanel`, `Disclosure`
- 표·데이터·편집기: `Table`, `ResearchCanvasData`, `RichTextEditor`
- 차트: `Chart`, `FinancialChartPlot`, `FinancialSeriesChart`, `ResearchCanvasRsi`, `RadarChart`, `WaterfallChart`, `SankeyDiagram`, `Heatmap`, `Treemap`
- 기타 표시: `Map`, `Carousel`, `HtmlView`
- 기존 저장본 호환용: `FinancialChart`, `FinancialChartSummary`, `DeskData`

