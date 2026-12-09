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
| 블록 배치 작업 | `CanvasOperation` | 선택한 블록과 이동 위치 또는 삭제 대상을 구조화한 서버 검증 입력. |
| 이전 캔버스 열 설정 | `$researchCanvasColumns` | 과거 작업본의 열 수 메타데이터. 현재는 값과 관계없이1열로 표시하고 새 편집에 이 설정을 추가하지 않는다. 픽셀 높이는 콘텐츠에 맞춰 측정한다. |
| 캔버스 그리드 | `CanvasGrid` | 편집 경계를 같은 자식 슬롯의 연속 그룹별로 배치하는 내부 렌더링 어댑터. AI 생성 카탈로그와 저장 프로그램에는 노출하지 않는다. |
| 캔버스 경계 | `withCanvasBoundary`, `CanvasBlockBoundary` | 블록 ID·제목과 렌더된 콘텐츠를 호스트의 이동·선택·고정 UI에 연결하는 공용 React HOC와 적용 컴포넌트. |
| 공통 기간 | `$researchCanvasPeriod` | 연결된 가격 패널에 같은 조회 기간과 봉 빈도를 적용하는 작업본 설정. |
| 이전 기간 비교 | `$researchCanvasComparePrevious` | 동일한 관측 기준의 두 연속 기간을 비교하는 작업본 설정. |

브라우저 저장과 그래프 결과의 경계는 [리서치 캔버스 설계](../research-canvas/INDEX.md#캔버스와-분석-대화)에서 확인한다.

## SEC 모델링

| 용어 | 표준 식별자 | 의미 |
| --- | --- | --- |
| 모델링 1 | 모델링 단계 `1` | 공시 원문에서 Item과 검색용 청크·벡터를 만든다. |
| 모델링 2 | `light-v1`, 단계 `2` | 모델링 1의 청크에서 핵심 관계·속성을 추출하고 원문 근거를 연결하는 운영 경로. |
| 모델링 3 | `light-v1`, 단계 `3` | 공시 XBRL에서 지정된 US-GAAP 재무지표를 선별하는 운영 경로. |
| 이전 모델링 2·3 | 기존 `SecPublication`의 단계 `2`·`3` | 본문 지식 그래프와 모델 기반 XBRL 선별을 처리한 이전 구현. 관리 화면과 호환 API 및 이력에서 참조하며 신규 운영 배치의 대상에서 제외한다. |

`light-v1`은 구현 식별자다. 운영 문서와 진행 보고에서는 모델링 2·3으로 표기한다. 운영 명령과 완료 기준은 [SEC 모델링 설계](../us-corporate-filings/sec-modeling.md#sec-modeling-light-001-경량-본문-관계와-재무지표)에서 확인한다.

### SEC 모델링 조회 도구

에이전트가 호출하는 SEC 모델링 조회 도구 이름은 `_sec`로 끝난다. 게시된 Graph DB 자료(모델링 1·2·3)를 읽는 도구에는 `graph_` 접두사도 붙인다. 실행 이력 조회는 `_sec`만 붙인다. 에이전트별 도구 목록은 [SEC 모델링 설계](../us-corporate-filings/sec-modeling.md)에서 확인한다.
