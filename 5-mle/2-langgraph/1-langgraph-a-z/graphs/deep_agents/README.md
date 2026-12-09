# Deep Agents 미들웨어 실습

JavaScript 실습에서는 모델의 응답을 고정하고 실제 Deep Agents 도구와 미들웨어를 실행한다. 같은 주제를 Studio에서 살펴보고 싶을 때는 표의 Python 예제를 사용한다.

## 실행

`1-langgraph-a-z` 루트에서 아래 명령을 실행한다. JavaScript 실습은 별도 pnpm 패키지이며 모델 API 키가 필요 없다.

```bash
pnpm -C graphs/deep_agents/javascript install --frozen-lockfile
node graphs/deep_agents/javascript/memory.mjs
pnpm -C graphs/deep_agents/javascript lessons
```

개별 파일은 입력, 모델 응답, 관찰 결과를 함께 담고 있다. 검증식이 실패하면 해당 명령은 오류로 종료한다.

## Deep Agents JavaScript 미들웨어

아래 표는 npm `deepagents@1.17.2`로 실행하는 8개 실습이다. Python 열은 관련 개념을 비교할 수 있는 실습이며 두 언어의 API와 지원 범위는 다를 수 있다. [공식 JavaScript API 색인](https://reference.langchain.com/javascript/deepagents)

| 미들웨어 · JS 실습 | 공식 API | 관찰할 동작 | 관련 Python 실습 |
| --- | --- | --- | --- |
| [Skills](javascript/skills.mjs) | [createSkillsMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createSkillsMiddleware) | 모델이 스킬 목록을 본 뒤 필요한 지침 본문을 읽는다. | [09 스킬 선택과 로딩](3-memory_and_context/09_progressive_skills.py) |
| [Memory](javascript/memory.mjs) | [createMemoryMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createMemoryMiddleware) | 학습용 `memory.md`에 적은 응답 지침이 모델의 시스템 메시지에 들어간다. | [08 메모리 지침](3-memory_and_context/08_memory_instructions.py) |
| [Filesystem](javascript/filesystem.mjs) | [createFilesystemMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createFilesystemMiddleware) | 에이전트가 도구로 가상 파일을 쓰고 내용을 다시 읽는다. 셸 실행 가능 여부는 백엔드가 결정한다. | [04 상태 기반 파일시스템](2-filesystem_and_backends/04_state_filesystem.py) |
| [SubAgent](javascript/subagent.mjs) | [createSubAgentMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createSubAgentMiddleware) | 부모가 전문가에게 비교를 맡기고, 전문가가 조회한 수치의 차이와 출처를 돌려받는다. | [12 전문가 위임](4-subagents_and_delegation/12_specialized_subagent.py) |
| [AsyncSubAgent](javascript/async-subagent.mjs) | [createAsyncSubAgentMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createAsyncSubAgentMiddleware) | 작업을 시작한 뒤 ID로 상태와 결과를 조회한다. 원격 서비스의 응답은 로컬에서 재현한다. | [13 병렬 위임과 격리](4-subagents_and_delegation/13_parallel_isolation.py) · 병렬 실행 개념 비교 |
| [Summarization](javascript/summarization.mjs) | [createSummarizationMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createSummarizationMiddleware) | 긴 대화의 오래된 부분을 요약하고 최근 메시지와 보관된 원문을 확인한다. | [11 대화 요약](3-memory_and_context/11_conversation_summary.py) |
| [PatchToolCalls](javascript/patch-tool-calls.mjs) | [createPatchToolCallsMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createPatchToolCallsMiddleware) | 중단된 호출에 취소 응답을 채우고, 대응하는 호출이 없는 도구 응답을 제거한다. | [14 사람의 승인과 재개](5-control_and_reliability/14_human_approval.py) · 중단 맥락 비교 |
| [UnsupportedContent](javascript/unsupported-content.mjs) | [createUnsupportedContentMiddleware](https://reference.langchain.com/javascript/deepagents/middleware/createUnsupportedContentMiddleware) | 같은 이미지 도구 결과를 두 모델 프로필에 전달해 요청 내용과 원본 상태를 비교한다. | 직접 대응 예제 없음 |

SubAgent와 AsyncSubAgent 예제에서는 `createDeepAgent({ subagents })`로 미들웨어를 구성한다. 전자는 부모가 `task`의 결과를 받아 답하고, 후자는 부모 스레드에 작업 ID를 보관해 다음 요청에서 조회한다.

공식 색인에는 같은 함수가 여러 진입점에 실린다. 이전 메모리 API는 `createMemoryMiddleware`로 대체됐고, 현재 Deep Agents는 비동기 작업 완료를 부모에게 직접 알린다. [이전 메모리 API](https://reference.langchain.com/javascript/deepagents/index/createAgentMemoryMiddleware) · [이전 완료 콜백 API](https://reference.langchain.com/javascript/deepagents/middleware/createCompletionCallbackMiddleware)
