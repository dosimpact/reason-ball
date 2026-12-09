// 모델 응답만 고정한다. 도구 실행과 상태 갱신은 실제 미들웨어가 담당한다.
import { BaseChatModel } from "@langchain/core/language_models/chat_models";

class ScriptedModel extends BaseChatModel {
  constructor(respond) {
    super({});
    this.respond = respond;
  }

  _llmType() {
    return "lesson-scripted";
  }

  bindTools() {
    return this;
  }

  async _generate(messages) {
    const message = await this.respond(messages);
    return { generations: [{ text: message.text, message }] };
  }
}

export function scriptedModel(respond) {
  return new ScriptedModel(respond);
}
