# SEC OpenUI 화면 범위

## OPENUI-SEC-REMOVE-001: SEC 전용 데모 제거

`/open-ui/sec`(이전 `/a2ui/sec`)의 회사 검색·공시 선택·보고서 생성 데모와
전용 `generative_ui` SEC mode/action은 제공하지 않는다. 해당 화면의
`SEC-OPEN-UI-01`~`09` 요구사항은 현재 구현 범위에서 폐기한다.

현재 SEC 업무 화면은 [Deep Agent Chat](../tech-shared/unified-chat.md)의 `/deep-agent-chat`이다. 공통 OpenUI 출력으로 기업·공시 근거와 모델링 결과를 제공한다.

## 관련 설계

- [SEC Intelligent UI](intelligent-ui.md)
- [공시 수집·저장 시스템](system-design.md)
- [OpenUI 공통 계약](../tech-shared/openui-migration.md)
- [LangGraph 구현](../tech-shared/3-langgraph-fast/open-ui.md)
