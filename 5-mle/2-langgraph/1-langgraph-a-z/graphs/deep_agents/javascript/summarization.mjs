// 그래프 구조: 메시지 수가 임계값에 도달하면 이전 대화를 저장하고 요약과 최신 메시지를 모델에 전달한다.
// 테스트 입력 예시: 프로젝트 이름과 마감일을 알려준 뒤 "지금 할 일은 무엇인가요?"라고 묻는다.
// 쉽게 이해하기: 모델의 입력에는 요약과 최신 질문이 들어가고 원문은 백엔드에서 다시 조회할 수 있다.
// 이 예제는 작은 메시지 수 기준으로 요약을 유발하고 임시 디렉터리에서 보관 결과를 확인한다.

import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { AIMessage } from "@langchain/core/messages";
import { createSummarizationMiddleware, FilesystemBackend } from "deepagents";
import { createAgent } from "langchain";
import { scriptedModel } from "./scripted-model.mjs";

const original = "프로젝트 이름은 봄입니다.";
const latest = "지금 할 일은 무엇인가요?";
const summary = "요약: 봄 프로젝트의 마감일은 금요일입니다.";
const answer = "금요일까지 봄 프로젝트의 비교표를 작성하세요.";
const directory = await mkdtemp(join(tmpdir(), "deepagents-summarization-"));

try {
  const backend = new FilesystemBackend({ rootDir: directory, virtualMode: true });
  const summaryRequest = "이전 대화의 요약을 작성하세요.";
  const model = scriptedModel((messages) => {
    const summaryInput = messages.find((message) => message.text.startsWith(summaryRequest));
    if (summaryInput) {
      assert.ok(summaryInput.text.includes(original));
      return new AIMessage(summary);
    }
    assert.ok(messages.some((message) => message.text.includes(summary)));
    assert.ok(messages.some((message) => message.text === latest));
    assert.ok(!messages.some((message) => message.text === original));
    return new AIMessage(answer);
  });
  const agent = createAgent({
    model,
    middleware: [
      createSummarizationMiddleware({
        summaryPrompt: summaryRequest + "\n{conversation}",
        backend,
        trigger: { type: "messages", value: 5 },
        keep: { type: "messages", value: 1 },
      }),
    ],
  });

  const result = await agent.invoke({
    messages: [
      { role: "user", content: original },
      { role: "assistant", content: "봄 프로젝트를 기록했습니다." },
      { role: "user", content: "금요일까지 비교표를 작성합니다." },
      { role: "assistant", content: "마감일을 기록했습니다." },
      { role: "user", content: latest },
    ],
  });
  const history = await backend.ls("/conversation_history");
  assert.equal(history.files.length, 1);
  const archive = await backend.read(history.files[0].path);
  assert.ok(archive.content.includes(original));
  assert.ok(archive.content.includes("금요일까지 비교표를 작성합니다."));
  assert.equal(result.messages.at(-1).text, answer);
  console.log("모델 입력의 요약과 최신 질문, 백엔드의 대화 원문을 확인했습니다.");
} finally {
  await rm(directory, { recursive: true, force: true });
}
