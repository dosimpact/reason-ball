// 그래프 구조: 메타데이터로 스킬을 발견하고 read_file 호출로 본문을 가져온다.
// 테스트 입력 예시: "출처가 있는 비교 보고서를 작성해 주세요."
// 쉽게 이해하기: 시스템 메시지에 스킬의 이름·설명·경로가 먼저 들어간다.
// 보고서 작성 절차는 모델이 SKILL.md를 요청한 뒤 도구 메시지에서 확인할 수 있다.

import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { AIMessage, SystemMessage, ToolMessage } from "@langchain/core/messages";
import { createFilesystemMiddleware, createSkillsMiddleware, FilesystemBackend } from "deepagents";
import { createAgent } from "langchain";
import { scriptedModel } from "./scripted-model.mjs";

const skillPath = "/skills/report/SKILL.md";
const bodyMarker = "REPORT_SKILL_APPLIED";
const backend = new FilesystemBackend({
  rootDir: fileURLToPath(new URL("../../../assets/deep_agents/", import.meta.url)),
  virtualMode: true,
});

const model = scriptedModel((messages) => {
  const system = messages.find(SystemMessage.isInstance);
  assert.match(system.text, /출처가 있는 비교 보고서를 작성하는 절차/);
  assert.ok(system.text.includes(skillPath));
  assert.ok(!system.text.includes(bodyMarker));

  const readResult = messages.find(ToolMessage.isInstance);
  if (!readResult) {
    return new AIMessage({
      content: "",
      tool_calls: [{ id: "report-skill", name: "read_file", args: { file_path: skillPath } }],
    });
  }
  assert.equal(readResult.name, "read_file");
  assert.match(readResult.text, /비교 표와 한계 항목을 작성한다/);
  assert.ok(readResult.text.includes(bodyMarker));
  return new AIMessage("비교 보고서의 작성 절차를 확인했습니다. REPORT_SKILL_APPLIED");
});

const agent = createAgent({
  model,
  middleware: [
    createFilesystemMiddleware({ backend, tools: ["read_file"] }),
    createSkillsMiddleware({ backend, sources: ["/skills/"] }),
  ],
});

const result = await agent.invoke({ messages: [{ role: "user", content: "출처가 있는 비교 보고서를 작성해 주세요." }] });
assert.deepEqual(result.skillsMetadata.map(({ name, path }) => ({ name, path })), [
  { name: "report", path: skillPath },
]);
assert.match(result.messages.at(-1).text, /REPORT_SKILL_APPLIED/);
console.log("스킬 메타데이터를 발견하고 read_file로 본문을 확인했습니다.");
