// 그래프 구조: 메모리 파일을 읽어 모델 호출의 시스템 메시지에 지침을 추가한다.
// 테스트 입력 예시: "근거가 없는 수치를 어떻게 처리하나요?"
// 쉽게 이해하기: memory.md는 에이전트에 지속적으로 적용할 지침 파일이다.
// 미들웨어는 지정한 파일만 읽어 그 내용을 시스템 메시지에 추가한다.

import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { AIMessage, SystemMessage } from "@langchain/core/messages";
import { createMemoryMiddleware, FilesystemBackend } from "deepagents";
import { createAgent } from "langchain";
import { scriptedModel } from "./scripted-model.mjs";

const source = "/memory.md";
const backend = new FilesystemBackend({
  rootDir: fileURLToPath(new URL("../../../assets/deep_agents/", import.meta.url)),
  virtualMode: true,
});

const model = scriptedModel((messages) => {
  const system = messages.find(SystemMessage.isInstance);
  assert.match(system.text, /기본 응답 지침에 따라 답하세요/);
  assert.match(system.text, /확인하지 않은 수치는 추측하지 않는다/);
  assert.match(system.text, /MEMORY_KO/);
  return new AIMessage("확인한 수치만 답변에 포함합니다.");
});

const agent = createAgent({
  model,
  systemPrompt: "기본 응답 지침에 따라 답하세요.",
  middleware: [createMemoryMiddleware({ backend, sources: [source] })],
});

const result = await agent.invoke({ messages: [{ role: "user", content: "근거가 없는 수치를 어떻게 처리하나요?" }] });
assert.match(result.memoryContents[source], /MEMORY_KO/);
assert.equal(result.messages.at(-1).text, "확인한 수치만 답변에 포함합니다.");
console.log("메모리 파일의 지침이 모델의 시스템 메시지에 포함됐습니다.");
