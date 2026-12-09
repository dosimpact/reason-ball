import assert from 'node:assert/strict';
import { AIMessage, ToolMessage } from '@langchain/core/messages';
import { createDeepAgent } from 'deepagents';
import { tool } from 'langchain';
import { scriptedModel } from './scripted-model.mjs';

// 그래프 구조: 부모 → task → 전문가 → 자료 조회 → 전문가 답변 → 부모 답변.
// 모델의 도구 선택을 고정하고 실제 Deep Agents 위임과 도구 실행을 관찰한다.
const lookupSample = tool(() => JSON.stringify({ a: 10, b: 20, source: 'fixture://comparison' }), {
  name: 'lookup_sample',
  description: '연습용 A, B 수치와 자료 출처를 조회한다.',
  schema: { type: 'object', properties: {}, additionalProperties: false },
});

const analyst = {
  name: 'analyst',
  description: '연습 자료의 두 수치를 비교한다.',
  systemPrompt: 'lookup_sample로 수치와 출처를 확인한 뒤 차이를 보고하세요.',
  tools: [lookupSample],
  model: scriptedModel((messages) => {
    const last = messages.at(-1);
    if (ToolMessage.isInstance(last)) {
      const { a, b, source } = JSON.parse(last.text);
      return new AIMessage(`차이는 ${b - a}입니다. 출처는 ${source}입니다.`);
    }
    return new AIMessage({
      content: '',
      tool_calls: [{ id: 'lookup', name: 'lookup_sample', args: {} }],
    });
  }),
};

const agent = createDeepAgent({
  model: scriptedModel((messages) => {
    const last = messages.at(-1);
    if (ToolMessage.isInstance(last)) return new AIMessage(`분석 결과를 받았습니다. ${last.text}`);
    return new AIMessage({
      content: '',
      tool_calls: [{
        id: 'delegate',
        name: 'task',
        args: { subagent_type: 'analyst', description: 'A와 B 수치의 차이와 출처를 보고하세요.' },
      }],
    });
  }),
  subagents: [analyst],
});

const result = await agent.invoke({
  messages: [{ role: 'user', content: '전문 분석가에게 A와 B 비교를 맡겨 주세요.' }],
});
const toolResults = result.messages.filter((message) => ToolMessage.isInstance(message));
assert.deepEqual(toolResults.map((message) => message.tool_call_id), ['delegate']);
assert.equal(toolResults[0].text, '차이는 10입니다. 출처는 fixture://comparison입니다.');
assert.equal(result.messages.at(-1).text, `분석 결과를 받았습니다. ${toolResults[0].text}`);
console.log(result.messages.at(-1).text);
