const assert = require('node:assert/strict');
const { createServer } = require('node:http');
const test = require('node:test');
const { SecModelingClient } = require('../dist/lib/sec-modeling/sec-modeling.client');

const filing = { cik: '0000000001', accessionNo: '0000000001-26-000001' };
const other = { cik: '0000000002', accessionNo: '0000000002-26-000001' };
const generation = { generationId: 'generation-1', sourceHash: 'a'.repeat(64), inputGenerationId: null };
const publication = { ...filing, stages: { 1: generation } };
const runId = 'modeling-run';
const invalidResponse = { status: 502, message: 'Invalid response from modeling service' };

async function withClient(t) {
  let response;
  const server = createServer((req, res) => {
    req.resume();
    res.end(response);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => {
    server.close(resolve);
    server.closeAllConnections();
  }));
  return {
    client: new SecModelingClient({
      secModelingUrl: `http://127.0.0.1:${server.address().port}`,
      secModelingKey: 'fixture-only',
    }),
    reply: value => { response = JSON.stringify(value); },
    replyText: value => { response = value; },
  };
}

test('publication validation keeps missing and historical stages distinct from a malformed response', async t => {
  const { client, reply } = await withClient(t);
  reply({ stages: {} });
  assert.deepEqual(await client.status(filing.cik, filing.accessionNo), { stages: {} });
  const stages = { 1: { ...generation, sourceHash: '', qualityAssessment: { version: 1 } } };
  reply({ stages });
  assert.deepEqual(await client.status(filing.cik, filing.accessionNo), { stages });
  for (const malformed of [null, [], { stages: [] }, { stages: { 4: generation } },
    { stages: { 1: {} } }, { stages: { 1: { ...generation, sourceHash: 42 } } },
    { stages: { 2: { ...generation, inputGenerationId: {} } } }]) {
    reply(malformed);
    await assert.rejects(client.status(filing.cik, filing.accessionNo), invalidResponse);
  }
});

test('batch statuses cover exactly the requested filings and publication summaries reject duplicates', async t => {
  const { client, reply } = await withClient(t);
  const empty = { ...other, stages: {} };
  reply({ items: [publication, empty] });
  assert.deepEqual(await client.statuses([filing, other]), [publication, empty]);
  reply({ items: [] });
  assert.deepEqual(await client.publications(), []);
  await assert.rejects(client.statuses([filing]), invalidResponse);
  reply({ items: [empty] });
  await assert.rejects(client.statuses([filing]), invalidResponse);
  reply({ items: [publication, publication] });
  await assert.rejects(client.publications(), invalidResponse);
  await assert.rejects(client.statuses([filing, other]), invalidResponse);
});

test('result pages preserve record payloads and require matching pagination', async t => {
  const { client, reply } = await withClient(t);
  const page = { stage: 2, generationId: 'g2', items: [{ type: 'Chunk', contents: 'fixture' }],
    total: 11, offset: 10, limit: 5 };
  reply(page);
  assert.deepEqual(await client.results(filing.cik, filing.accessionNo, 2, 5, 10), page);
  for (const malformed of [{ ...page, offset: 0 }, { ...page, stage: 3 }, { ...page, items: [null] }]) {
    reply(malformed);
    await assert.rejects(client.results(filing.cik, filing.accessionNo, 2, 5, 10), invalidResponse);
  }
});

test('run lookup and cancel require usable status and acknowledgement before reconciliation', async t => {
  const { client, reply, replyText } = await withClient(t);
  reply({ status: 'UNKNOWN' });
  assert.deepEqual(await client.runStatus(runId), { status: 'UNKNOWN' });
  const completed = { id: runId, status: 'SUCCEEDED', generationId: generation.generationId, counts: { items: 1 } };
  reply(completed);
  assert.deepEqual(await client.runStatus(runId), completed);
  for (const malformed of [{}, { status: 'QUEUED' }, { status: 'SUCCEEDED' },
    { ...completed, id: 'different-run' }, { ...completed, counts: { items: '1' } }]) {
    reply(malformed);
    await assert.rejects(client.runStatus(runId), invalidResponse);
  }
  replyText('not JSON');
  await assert.rejects(client.runStatus(runId), invalidResponse);
  reply({ accepted: false });
  await assert.rejects(client.cancel(runId, 'token'), invalidResponse);
  reply({ accepted: true });
  await client.cancel(runId, 'token');
});

test('the NDJSON client validates frames before invoking durable event handling', async t => {
  const { client, replyText } = await withClient(t);
  const progress = { runId, type: 'progress', workUnitId: 'item-1', status: 'RUNNING' };
  const completed = { runId, type: 'completed', generationId: generation.generationId, counts: { items: 1 } };
  const events = [];
  let activity = 0;
  const execute = () => client.execute(
    1, { runId }, AbortSignal.timeout(5000),
    async event => { events.push(event); },
    () => { activity += 1; },
  );
  replyText(`\n${JSON.stringify(progress)}\n\n${JSON.stringify(completed)}`);
  await execute();
  assert.deepEqual(events.splice(0), [progress, completed]);
  assert.equal(activity, 5, 'Successful response, two blank keepalives and two valid events');
  for (const malformed of [null, { ...progress, type: 'unknown' }, { ...progress, runId: 'different-run' },
    { ...progress, workUnitId: [] }, { ...progress, status: 'UNKNOWN' }, { ...progress, total: '3' },
    { runId, type: 'completed' }, { ...completed, counts: { items: -1 } },
    { ...completed, workUnitId: 'item-1' }, { runId, type: 'error', message: {} }]) {
    replyText(`${JSON.stringify(malformed)}\n`);
    await assert.rejects(execute(), invalidResponse);
    assert.deepEqual(events, []);
  }
  replyText('{incomplete');
  await assert.rejects(execute(), invalidResponse);
  assert.deepEqual(events, []);
});
