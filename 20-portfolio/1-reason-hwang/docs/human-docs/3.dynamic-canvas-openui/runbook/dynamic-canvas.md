# 디테일 사항

- [디테일 사항](#디테일-사항)
- [용어 정립](#용어-정립)
- [\[Canvas\]](#canvas)
  - [Canvas Lock - 사람이 캔버스 수정하는 도중에 AI가 동시편집하는 이슈](#canvas-lock---사람이-캔버스-수정하는-도중에-ai가-동시편집하는-이슈)
  - [Open UI 지원 스콥 - Open UI 는 Canvas에서만 or Chat에서도 나타다는가 ?](#open-ui-지원-스콥---open-ui-는-canvas에서만-or-chat에서도-나타다는가-)
  - [캔버스는 Open UI Lang 상태 설계](#캔버스는-open-ui-lang-상태-설계)
    - [캔버스는 Open UI Lang의 루트가 몇 개인가?](#캔버스는-open-ui-lang의-루트가-몇-개인가)
    - [캔버스의 상태 저장(Persistance)는 어떻게 해 ?](#캔버스의-상태-저장persistance는-어떻게-해-)
  - [캔버스는 Open UI Lang 기능 설계](#캔버스는-open-ui-lang-기능-설계)
    - [AI는 캔버스 아이템의 삭제·이동·부분 수정 중 무엇을 할 수 있나?](#ai는-캔버스-아이템의-삭제이동부분-수정-중-무엇을-할-수-있나)
    - ['캔버스에 추가' 버튼은 선택한 캔버스 아이템 자식으로 들어가는거야?](#캔버스에-추가-버튼은-선택한-캔버스-아이템-자식으로-들어가는거야)
    - [AI의 캔버스의 부분 업데이트 지원 여부](#ai의-캔버스의-부분-업데이트-지원-여부)
    - [AG UI 프로토콜의 필요성이 있는가?](#ag-ui-프로토콜의-필요성이-있는가)
  - [기본 캔버스 기능들](#기본-캔버스-기능들)
    - [캔버스의 제목은 수정 가능 해야한다.](#캔버스의-제목은-수정-가능-해야한다)
  - [Canvas 컴포넌트 HoC](#canvas-컴포넌트-hoc)
  - [Grafana 방식의 grid layout system](#grafana-방식의-grid-layout-system)
  - [한계 테스트](#한계-테스트)
  - [생성을 했을때 기존 기능에 이슈 없음을 어떻게 증명하는가?](#생성을-했을때-기존-기능에-이슈-없음을-어떻게-증명하는가)
- [\[Langgraph\] 에이전트](#langgraph-에이전트)
  - [push ui messages](#push-ui-messages)
  - [Context compression](#context-compression)
  - [agent plan](#agent-plan)
  - [Tool calling limit budget](#tool-calling-limit-budget)
  - [Reasoning depth setup](#reasoning-depth-setup)
  - [thinking between tools](#thinking-between-tools)



# 용어 정립
- inline chat: 오른쪽의 chat   
- dynamic canvas : 왼쪽의 캔버스  
- canvas item : 캔버스안에서 추가, 삭제, 핀, 되는 변경의 단위  
- research_canvas_agent : 에이전트 이름  

# [Canvas]

## Canvas Lock - 사람이 캔버스 수정하는 도중에 AI가 동시편집하는 이슈  
- 동시편집은 불가능하다. AI가 작업중일때는 Canvas가 readonly가된다.


## Open UI 지원 스콥 - Open UI 는 Canvas에서만 or Chat에서도 나타다는가 ? 
- 둘 다 표현 가능하다. 
- 채팅에 렌더링된 OpenUI 블록에만 ‘캔버스에 추가’가 나타납니다. 
  - 챗팅 Context가 이 경계를 나눈다.  
  - AI 실행 중에는 버튼이 비활성화. 
  - 캔버스 추가 : 클릭하면 블록 ID와 현재 입력 상태를 넘깁니다
    - 이름 충돌없는 UUID로 Deep copy로 캔버스 끝에 추가한다.  


## 캔버스는 Open UI Lang 상태 설계 

### 캔버스는 Open UI Lang의 루트가 몇 개인가?
- 캔버스당 단일 root와 단일 Renderer입니다. 이는 컨버스간 변수 공유(즉 상태공유)가 가능.
- 인라인 답변에 OpenUI가 있으면 그 턴은 자체 root와 Renderer를 가진다.
- 상단에 필터 UI Item을 추가하면 하단에 이 변수를 참조하는 Item들이 모두 동기화 된다.  

### 캔버스의 상태 저장(Persistance)는 어떻게 해 ?

선택 1, 브라우저 저장소를 사용, langgraph에서는 canvas status를 몰라서 frontend side에서 매번 canvas 상태를 넘겨주는구조

선택 2, canvas status를 langgraph state(thread id 단위별로)에 저장하고 langgraph state update/patch를 이용해서 서버가 상태관리하는 형태.
- › langgraph oss api중에 state를 업데이트하는게 있나?


## 캔버스는 Open UI Lang 기능 설계 

### AI는 캔버스 아이템의 삭제·이동·부분 수정 중 무엇을 할 수 있나?
새 블록 추가와 선택한 선언의 내용 교체를 지원합니다. 블록 삭제·이동·핀은 사람이 화면에서 조작합니다.

### '캔버스에 추가' 버튼은 선택한 캔버스 아이템 자식으로 들어가는거야?
- 자식을 담을 수 있는 블록을 정확히 하나 선택한 경우에만, 채팅의 ‘캔버스에 추가’ 결과가 그 블록 안에 들어갑니다.
- 그 외에는 캔버스 최상위에 들어간다.
- 캔버스 아이템 선택하면 inline chat에 선택한 아이템이 표기되고, 이를 지울 수 있다.

### AI의 캔버스의 부분 업데이트 지원 여부 
- 삭제, 이동 지원 여부  ?

### AG UI 프로토콜의 필요성이 있는가?
- AG-UI 프로토콜이란? 그리고 event status, patch, answer, done은 커스텀 이벤트인가?
- AG-UI 프로토콜이 도입되면 무슨 장점이 있는가? 트레이드 오프는?


## 기본 캔버스 기능들 

### 캔버스의 제목은 수정 가능 해야한다.


## Canvas 컴포넌트 HoC
- 공용 Open UI 라이브러리 중에서도, 캔버스 편집 경계 목록이 필요하다. '캔버스 편집 경계 목록     어떤 요소를 선택·이동·핀·삭제할 블록으로 인식할지    boundaryComponents로 별도 정의' 
- 선택 1, 경계도 open ui lang으로 정의하고 llm이 만든다.
- 선택 2, programatic으로 HOC를 넣는다. 
- *이미 경계에 대한 결정을 LLM에게 판단 할 필요없이 Card, Chart 등 몇가지 뿐이다.  

## Grafana 방식의 grid layout system 
- boundaryComponents의 수준이 canvas에서 움직이고 사이즈를 늘리는 단위가 된다.  
- 기능 : 리사이징, 핀 고정, 드래그 드랍, 선택(컨트롤, 쉬프트 조합키 멀티 선택 방식), 추가정보(데이터 출처 등), 전체화면으로 보기 


## 한계 테스트 
- Open UI 는 증분업데이트를 한다. 그러면 open ui 가 아무리 복잡해도 생성이 실패하는 케이스는 없는가?  
- canvas edit이 실패하는 케이스들을 깊게 분석해서, 유형별로 나누고, 어떻게 대처해야하는지 조취를 취하고 runbook report에 보고해라.  


## 생성을 했을때 기존 기능에 이슈 없음을 어떻게 증명하는가?  



# [Langgraph] 에이전트  

## push ui messages  

## Context compression  


## agent plan
- 사용자의 의도를 분석해서 type을 정한다. : canvas explan,  

## Tool calling limit budget 


## Reasoning depth setup 

## thinking between tools  

- claude code : 'thinking: {type: "between_tools" } - https://platform.claude.com/docs/en/build-with-claude/thinking#progress-updates
- gpt api : reasoning.summary - Reasoning Summary — 모델의 추론을 사용자에게 보여줄 수 있도록 요약한 내용. OpenAI Responses API의 설정은 reasoning.summary입니다. - https://developers.openai.com/ko-KR/api/docs/guides/reasoning?api-mode=responses#reasoning-summaries