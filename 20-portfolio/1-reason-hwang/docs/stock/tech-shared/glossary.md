# 프로젝트 용어사전

코드와 문서에서 같은 개념에 같은 이름을 사용한다. 도메인 동작과 저장 계약은 각 도메인 설계에서 정의한다.

## 인라인 채팅과 캔버스

| 용어 | 표준 식별자 | 의미 |
| --- | --- | --- |
| 인라인 채팅 | `inlineChat` | 채팅의 한 답변 턴 안에서 OpenUI 프로그램을 직접 표시하는 방식. TypeScript와 JSON에서는 관련 필드에 `inlineChat` 접두사를, Python 식별자에는 `inline_chat_` 접두사를 사용한다. |
| 인라인 채팅 프로그램 | `inlineChatProgram` | 해당 답변 턴의 OpenUI Lang 소스. Python 변수명은 `inline_chat_program`이다. |
| 인라인 채팅 상태 | `inlineChatState` | 해당 답변 턴의 Renderer가 관리하는 입력 바인딩 값. |
| 추론 요약 | `reasoning_summary` | 모델 제공자가 보낸 요약 텍스트. 리서치 캔버스는 모델 호출별로 실행 활동에 추가하고 성공한 턴의 `activities`에 저장한다. |
| 캔버스 프로그램·상태 | `program`, `state` | 작업본의 최상위 OpenUI 프로그램과 입력 바인딩 값. 인라인 블록을 가져오면 필요한 선언과 바인딩을 여기에 병합한다. |
| 서버 작업본 | `canvasDocument` | Research Canvas 스레드 체크포인트에 저장한 편집 가능한 문서. |
| 작업본 버전 | `canvasRevision`, `expectedRevision` | 각각 서버가 저장한 버전과 편집 요청이 기준으로 삼은 버전. |

브라우저 저장과 그래프 결과의 경계는 [리서치 캔버스 설계](../research-canvas/INDEX.md#캔버스와-분석-대화)에서 확인한다.
