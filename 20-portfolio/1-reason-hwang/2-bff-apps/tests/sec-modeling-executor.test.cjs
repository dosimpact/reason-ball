const assert = require('node:assert/strict');
const { test } = require('node:test');
const { readEnvironment } = require('../dist/shared/config.service');
const { SecModelingExecutor } = require('../dist/us-corporate-filings/service/sec-modeling.executor');

test('modeling stream inactivity setting defaults and validates Node timer bounds', () => {
  assert.equal(readEnvironment({}).secModelingStreamInactivityMs, 120000);
  assert.equal(readEnvironment({}).secModelingStreamProgressTimeoutMs, 1800000);
  assert.equal(readEnvironment({ SEC_MODELING_STREAM_INACTIVITY_MS: '800' }).secModelingStreamInactivityMs, 800);
  for (const value of ['0', '-1', '1.5', '2147483648']) {
    assert.throws(() => readEnvironment({ SEC_MODELING_STREAM_INACTIVITY_MS: value }), /SEC_MODELING_STREAM_INACTIVITY_MS/);
    assert.throws(() => readEnvironment({ SEC_MODELING_STREAM_PROGRESS_TIMEOUT_MS: value }), /SEC_MODELING_STREAM_PROGRESS_TIMEOUT_MS/);
  }
});

test('only configured workers repair terminal units, retrying transient failure before claiming', async t => {
  const calls = [];
  const store = {
    reconcileTerminalUnits: async () => {
      calls.push('repair');
      if (calls.length === 1) throw new Error('Transient database outage');
    },
    expired: async () => { calls.push('expired'); return []; },
    claim: async () => { calls.push('claim'); return null; },
  };
  const disabled = new SecModelingExecutor(store, {}, { secModelingWorkerEnabled: false, secModelingKey: 'fixture' });
  const missingKey = new SecModelingExecutor(store, {}, { secModelingWorkerEnabled: true });
  const worker = new SecModelingExecutor(store, {}, { secModelingWorkerEnabled: true, secModelingKey: 'fixture' });
  t.after(() => [disabled, missingKey, worker].forEach(executor => executor.onModuleDestroy()));
  t.mock.method(worker.logger, 'warn', () => {});
  disabled.onModuleInit();
  missingKey.onModuleInit();
  assert.equal(disabled.timer, undefined);
  assert.equal(missingKey.timer, undefined);
  worker.onModuleInit();
  assert.deepEqual(calls, []);
  await worker.tick();
  assert.deepEqual(calls, ['repair']);
  await worker.tick();
  await worker.tick();
  assert.deepEqual(calls, ['repair', 'repair', 'expired', 'claim', 'expired', 'claim']);
});

test('recovery retries an unavailable remote status without guessing durable run outcome', async t => {
  const run = { id: 'fixture-run', stage: 2, executionToken: 'fixture-secret' };
  const finish = t.mock.fn(async () => true);
  const cancel = t.mock.fn(async () => {});
  const client = { cancel, runStatus: async () => { throw new Error('fixture-secret'); } };
  const store = { expired: async () => [run], claim: async () => null, finish };
  const worker = new SecModelingExecutor(store, client, {});
  const log = t.mock.method(worker.logger, 'warn', () => {});
  await worker.tick();
  assert.equal(finish.mock.callCount(), 0);
  assert.equal(cancel.mock.callCount(), 0);
  const [entry] = log.mock.calls[0].arguments;
  assert.equal(entry.runId, run.id);
  assert.equal(entry.reason, 'lease_expired');
  assert.equal(entry.outcome, 'retry_after_lease');
  assert.doesNotMatch(JSON.stringify(entry), /fixture-secret/);
});

test('restart recovery retains the recorded quota failure in the run detail', async t => {
  const run = { id: 'fixture-run', stage: 3, executionToken: 'fixture-token' };
  const error = { code: 'FAILED', message: 'OpenAI Decisions API failed with HTTP 429 (quota exhausted)' };
  const finish = t.mock.fn(async () => true);
  const client = { cancel: async () => {}, runStatus: async () => ({ status: 'FAILED' }) };
  const store = {
    expired: async () => [run],
    claim: async () => null,
    run: async () => ({ cancelRequested: false }),
    terminalError: async id => { assert.equal(id, run.id); return error; },
    finish,
  };
  const worker = new SecModelingExecutor(store, client, {});
  t.mock.method(worker.logger, 'log', () => {});
  await worker.tick();
  assert.deepEqual(finish.mock.calls[0].arguments, [run, 'FAILED', error, true]);
});
