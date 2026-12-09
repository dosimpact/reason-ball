// 그래프 구조
// 중단된 도구 호출 이력을 에이전트에 넣으면, 미들웨어가 호출과 결과를 맞춘 뒤 모델에 전달한다.
// messages → beforeAgent에서 상태 보정 → wrapModelCall에서 요청 재확인 → 고정 응답 → 종료
//
// 쉽게 이해하기
// AIMessage의 tool_calls에 있는 각 id는 결과를 담은 ToolMessage의 tool_call_id와 연결된다.
// 결과가 사라진 호출에는 취소를 나타내는 결과가 필요하고, 호출이 없는 결과는 제거해야 한다.
// 아래 입력에는 정상 쌍, 결과가 누락된 호출, 짝이 없는 결과가 각각 하나씩 들어 있다.

import assert from "node:assert/strict";
import { AIMessage, HumanMessage, ToolMessage } from "@langchain/core/messages";
import { fakeModel } from "@langchain/core/testing";
import { createPatchToolCallsMiddleware } from "deepagents";
import { createAgent } from "langchain";

const messages = [
  new HumanMessage("두 파일의 내용을 확인해 줘."),
  new AIMessage({
    content: "",
    tool_calls: [
      { id: "call-complete", name: "read_file", args: { file_path: "/a.txt" } },
    ],
  }),
  new ToolMessage({
    content: "첫 번째 파일의 내용",
    name: "read_file",
    tool_call_id: "call-complete",
  }),
  new AIMessage({
    content: "",
    tool_calls: [
      { id: "call-interrupted", name: "read_file", args: { file_path: "/b.txt" } },
    ],
  }),
  new ToolMessage({
    content: "호출 정보가 없는 결과",
    name: "read_file",
    tool_call_id: "call-orphan",
  }),
  new HumanMessage("남아 있는 결과를 알려 줘."),
];

const model = fakeModel().respond(new AIMessage("첫 번째 파일의 결과만 남아 있습니다."));
const agent = createAgent({
  model,
  middleware: [createPatchToolCallsMiddleware()],
});
const state = await agent.invoke({ messages });

assert.equal(model.callCount, 1);
const modelMessages = model.calls[0].messages;
for (const history of [modelMessages, state.messages]) {
  const results = history.filter((message) => ToolMessage.isInstance(message));
  assert.deepEqual(results.map((message) => message.tool_call_id), [
    "call-complete",
    "call-interrupted",
  ]);
  assert.equal(results[0].content, "첫 번째 파일의 내용");
  assert.equal(results[1].name, "read_file");
  assert.equal(results[1].status, "error");
  const interruptedCallIndex = history.findIndex(
    (message) => AIMessage.isInstance(message)
      && message.tool_calls.some((call) => call.id === "call-interrupted"),
  );
  assert.equal(history[interruptedCallIndex + 1], results[1]);
}

console.log("검증 통과: 정상 결과를 보존하고, 누락된 결과에 오류 메시지를 추가하고, 짝 없는 결과를 제거했습니다.");
console.log(state.messages.at(-1).content);
