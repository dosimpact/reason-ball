import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { AIMessage, HumanMessage, ToolMessage } from '@langchain/core/messages';
import { MemorySaver } from '@langchain/langgraph';
import { createDeepAgent } from 'deepagents';
import { scriptedModel } from './scripted-model.mjs';

// 그래프 구조: 부모가 다른 스레드에 작업을 제출하고, 후속 요청에서 상태와 결과를 조회한다.
// 루프백 HTTP 서버는 수업에 필요한 Agent Protocol 응답만 재현한다.
const graphId = 'report-graph';
const threadId = randomUUID();
const runId = randomUUID();
const assignment = '연습 보고서의 검토 결과를 요약하세요.';
const report = '검토 완료. 연습 보고서 항목 3개를 확인했습니다.';
const launchPrompt = '보고서 검토를 백그라운드에서 시작해 주세요.';
const statusPrompt = '백그라운드 작업 상태를 확인해 주세요.';

function createAgentServerFixture() {
  const requests = [];
  const threadPath = `/threads/${threadId}`;
  const runPath = `${threadPath}/runs/${runId}`;
  let complete = false;
  const server = createServer(async (request, response) => {
    try {
      const route = `${request.method} ${request.url}`;
      requests.push(route);
      let payload;
      switch (route) {
        case 'POST /threads':
          payload = { thread_id: threadId, status: 'idle' };
          break;
        case `POST ${threadPath}/runs`: {
          const chunks = [];
          for await (const chunk of request) chunks.push(chunk);
          const input = JSON.parse(Buffer.concat(chunks).toString());
          assert.equal(input.assistant_id, graphId);
          assert.deepEqual(input.input.messages, [{ role: 'user', content: assignment }]);
          payload = { run_id: runId, thread_id: threadId, status: 'pending' };
          break;
        }
        case `GET ${runPath}`:
          payload = { run_id: runId, thread_id: threadId, status: complete ? 'success' : 'running' };
          break;
        case `GET ${threadPath}`:
          assert.ok(complete);
          payload = {
            thread_id: threadId,
            status: 'idle',
            values: { messages: [{ role: 'assistant', content: report }] },
          };
          break;
        default:
          response.writeHead(404).end();
          return;
      }
      response.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(payload));
    } catch (error) {
      response.writeHead(400, { 'Content-Type': 'application/json' })
        .end(JSON.stringify({ detail: error.message }));
    }
  });
  return { server, requests, finish: () => { complete = true; } };
}

function taskIdFromLaunch(message) {
  assert.ok(ToolMessage.isInstance(message));
  const taskId = /^Launched async subagent\. taskId: (\S+)$/.exec(message.text)?.[1];
  assert.ok(taskId, message.text);
  return taskId;
}

function respond(messages) {
  // 최신 사용자 요청 뒤에 자동 완료 알림이 추가될 수 있다.
  const userIndex = messages.findLastIndex((message) => HumanMessage.isInstance(message) &&
    (message.text === statusPrompt || message.text === launchPrompt));
  const last = messages.slice(userIndex + 1).findLast((message) => ToolMessage.isInstance(message));
  if (ToolMessage.isInstance(last)) {
    if (last.tool_call_id === 'launch') return new AIMessage(`작업을 제출했습니다. 작업 ID는 ${taskIdFromLaunch(last)}입니다.`);
    const status = JSON.parse(last.text);
    return new AIMessage(status.status === 'success' ? status.result : '작업이 진행 중입니다.');
  }
  if (messages[userIndex].text === statusPrompt) {
    const launch = messages.find((message) => ToolMessage.isInstance(message) && message.tool_call_id === 'launch');
    const taskId = taskIdFromLaunch(launch);
    return new AIMessage({
      content: '',
      tool_calls: [{ id: randomUUID(), name: 'check_async_task', args: { taskId } }],
    });
  }
  return new AIMessage({
    content: '',
    tool_calls: [{ id: 'launch', name: 'start_async_task', args: { agentName: 'reviewer', description: assignment } }],
  });
}

const fixture = createAgentServerFixture();
fixture.server.listen(0, '127.0.0.1');
await once(fixture.server, 'listening');
try {
  const agent = createDeepAgent({
    model: scriptedModel(respond),
    checkpointer: new MemorySaver(),
    subagents: [{
      name: 'reviewer',
      description: '별도 스레드에서 보고서를 검토한다.',
      graphId,
      url: `http://127.0.0.1:${fixture.server.address().port}`,
    }],
  });
  const config = { configurable: { thread_id: 'parent-review' } };
  const ask = (content) => agent.invoke({ messages: [{ role: 'user', content }] }, config);

  const launched = await ask(launchPrompt);
  assert.equal(launched.asyncTasks[threadId].status, 'running');
  assert.deepEqual(fixture.requests.slice(0, 2), ['POST /threads', `POST /threads/${threadId}/runs`]);
  assert.ok(!fixture.requests.includes(`GET /threads/${threadId}`));
  console.log(launched.messages.at(-1).text);

  const running = await ask(statusPrompt);
  assert.equal(running.asyncTasks[threadId].status, 'running');
  assert.equal(running.messages.at(-1).text, '작업이 진행 중입니다.');
  console.log(running.messages.at(-1).text);

  // 시간 대기 없이 원격 작업 완료를 재현한 뒤 새 사용자 요청으로 결과를 조회한다.
  fixture.finish();
  const completed = await ask(statusPrompt);
  assert.equal(completed.asyncTasks[threadId].status, 'success');
  assert.equal(completed.messages.at(-1).text, report);
  assert.ok(fixture.requests.includes(`GET /threads/${threadId}`));
  const checks = completed.messages.flatMap((message) => message.tool_calls ?? [])
    .filter((call) => call.name === 'check_async_task');
  assert.deepEqual(checks.map((call) => call.args.taskId), [threadId, threadId]);
  console.log(completed.messages.at(-1).text);
} finally {
  await new Promise((resolve, reject) => {
    fixture.server.close((error) => error ? reject(error) : resolve());
  });
}
