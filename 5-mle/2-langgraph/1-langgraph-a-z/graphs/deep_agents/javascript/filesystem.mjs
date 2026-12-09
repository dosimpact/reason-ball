// 그래프 구조: 가상 파일에 메모를 쓰고 같은 실행에서 다시 읽는다.
// 테스트 입력 예시: "회의 메모를 가상 파일에 저장하고 읽어 주세요."
// 쉽게 이해하기: StateBackend는 파일 내용을 그래프 상태의 files에 보관한다.
// write_file 호출이 상태를 갱신하고 read_file 호출이 내용을 도구 메시지로 반환한다.

import assert from "node:assert/strict";
import { AIMessage, ToolMessage } from "@langchain/core/messages";
import { createFilesystemMiddleware, StateBackend } from "deepagents";
import { createAgent } from "langchain";
import { scriptedModel } from "./scripted-model.mjs";

const filePath = "/meeting.md";
const memo = "결정 사항: 금요일까지 비교표를 작성한다.";
const model = scriptedModel((messages) => {
  const last = messages.at(-1);
  if (!ToolMessage.isInstance(last)) {
    return new AIMessage({
      content: "",
      tool_calls: [{ id: "write-memo", name: "write_file", args: { file_path: filePath, content: memo } }],
    });
  }
  if (last.name === "write_file") {
    assert.notEqual(last.status, "error");
    return new AIMessage({
      content: "",
      tool_calls: [{ id: "read-memo", name: "read_file", args: { file_path: filePath } }],
    });
  }
  assert.equal(last.name, "read_file");
  assert.ok(last.text.includes(memo));
  return new AIMessage(memo);
});

const agent = createAgent({
  model,
  middleware: [
    createFilesystemMiddleware({
      backend: (runtime) => new StateBackend(runtime),
      tools: ["read_file", "write_file"],
    }),
  ],
});

const result = await agent.invoke({ messages: [{ role: "user", content: "회의 메모를 가상 파일에 저장하고 읽어 주세요." }] });
assert.ok(result.files[filePath]);
assert.deepEqual(result.messages.filter(ToolMessage.isInstance).map(({ name }) => name), [
  "write_file",
  "read_file",
]);
assert.equal(result.messages.at(-1).text, memo);
console.log(`가상 파일 ${filePath}에서 회의 메모를 읽었습니다.`);
