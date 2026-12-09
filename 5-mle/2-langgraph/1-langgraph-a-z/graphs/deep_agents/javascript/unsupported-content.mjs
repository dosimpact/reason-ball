// 그래프 구조
// 이미지가 있는 도구 결과를 두 모델에 전달해, 모델의 지원 여부에 따라 요청 블록이 어떻게 바뀌는지 확인한다.
// messages → wrapModelCall에서 model.profile 검사 → 모델 요청 → 고정 응답 → 종료
//
// 쉽게 이해하기
// 이미지 블록을 처리할 수 없는 모델에는 미들웨어가 파일명과 형식을 담은 텍스트를 전달한다.
// 지원 모델에는 원래 블록이 전달된다. 그래프 상태에는 두 경우 모두 원본이 남는다.
// 아래 입력은 read_file이 이미지 하나를 반환한 시점의 대화 이력이다.

import assert from "node:assert/strict";
import { AIMessage, HumanMessage, ToolMessage } from "@langchain/core/messages";
import { FakeBuiltModel } from "@langchain/core/testing";
import { createUnsupportedContentMiddleware } from "deepagents";
import { createAgent } from "langchain";

const filePath = "/sample.png";
const toolCallId = "call-read-image";
const text = { type: "text", text: "학습용 이미지입니다." };
const image = {
  type: "image",
  source_type: "base64",
  mime_type: "image/png",
  data: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rL2QAAAAASUVORK5CYII=",
};

class ImageProfileModel extends FakeBuiltModel {
  constructor(imageInputs) {
    super();
    this.imageInputs = imageInputs;
  }

  get profile() {
    return { imageInputs: this.imageInputs };
  }
}

async function runWithImageSupport(imageInputs) {
  const messages = [
    new HumanMessage("샘플 이미지의 읽기 결과를 확인해 줘."),
    new AIMessage({
      content: "",
      tool_calls: [
        { id: toolCallId, name: "read_file", args: { file_path: filePath } },
      ],
    }),
    new ToolMessage({
      name: "read_file",
      tool_call_id: toolCallId,
      content: [text, image],
    }),
  ];
  const model = new ImageProfileModel(imageInputs).respond(new AIMessage("도구 결과를 확인했습니다."));
  const agent = createAgent({
    model,
    middleware: [createUnsupportedContentMiddleware()],
  });
  const state = await agent.invoke({ messages });
  assert.equal(model.callCount, 1);

  const modelResult = model.calls[0].messages.find(ToolMessage.isInstance);
  const stateResult = state.messages.find(ToolMessage.isInstance);
  assert.equal(modelResult.tool_call_id, toolCallId);
  assert.equal(stateResult.tool_call_id, toolCallId);
  assert.deepEqual(stateResult.content, [text, image]);
  return modelResult.contentBlocks;
}

const textOnlyBlocks = await runWithImageSupport(false);
assert.deepEqual(textOnlyBlocks.map((block) => block.type), ["text", "text"]);
assert.equal(textOnlyBlocks[0].text, text.text);
assert.ok(textOnlyBlocks[1].text.includes(filePath));
assert.ok(textOnlyBlocks[1].text.includes("image/png"));

const imageEnabledBlocks = await runWithImageSupport(true);
assert.deepEqual(imageEnabledBlocks.map((block) => block.type), ["text", "image"]);
assert.equal(imageEnabledBlocks[1].data, image.data);

console.log("검증 통과: 이미지 미지원 모델에는 대체 텍스트를, 지원 모델에는 원본 이미지를 전달했습니다.");
console.log(textOnlyBlocks[1].text);
