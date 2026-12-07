const assert = require('node:assert/strict');
const test = require('node:test');
const { processPage, published, requiredStages, retryStages, stageSelection, validDate } = require('../scripts/sec-modeling-batch.cjs');

test('only the recent S&P 500 subset schedules relationship and XBRL modeling', () => {
  assert.deepEqual(requiredStages({ recentSp500: false }), [1]);
  assert.deepEqual(requiredStages({ recentSp500: true }), [1, 2, 3]);
  assert.equal(validDate('2026-02-29'), false);
  assert.equal(validDate('2024-02-29'), true);
});

test('single analysis stage requires the S&P 500 cohort', () => {
  assert.equal(stageSelection({ cohort: 'sp500', 'analysis-stage': '2' }), 2);
  assert.equal(stageSelection({ cohort: 'sp500', 'analysis-stage': '3' }), 3);
  assert.equal(stageSelection({ cohort: 'all', 'source-only': true }), 1);
  assert.throws(() => stageSelection({ cohort: 'remaining', 'analysis-stage': '3' }), /--cohort sp500/);
  assert.throws(() => stageSelection({ cohort: 'sp500', 'source-only': true, 'analysis-stage': '3' }), /--cohort sp500/);
});

test('audit checks source, indexed model 1, and matching model 2 lineage', () => {
  const filing = { sourceHash: 'digest' };
  const stages = {
    1: { generationId: 'new', sourceHash: 'digest', searchableChunks: 12 },
    2: { generationId: 'graph', sourceHash: 'digest', inputGenerationId: 'old' },
    3: { generationId: 'facts', sourceHash: 'digest', counts: '{"hasInlineXbrl":0}' },
  };
  assert.equal(published(stages, filing, 1), true);
  assert.equal(published(stages, filing, 2), false);
  assert.equal(published(stages, filing, 3), true);
  stages[2].inputGenerationId = 'new';
  assert.equal(published(stages, filing, 2), true);
  delete stages[1].searchableChunks;
  assert.equal(published(stages, filing, 1), false);
  assert.equal(published(stages, filing, 2), false);
  assert.equal(published(stages, { sourceHash: 'changed' }, 3), false);
});

test('bounded XBRL lookahead advances past a blocked head filing', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const completed = [];
  const items = [0, 1, 2, 3];
  const pending = processPage(items, items, 2, new AbortController(), async filing => {
    if (filing === 0) await gate;
    completed.push(filing);
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(completed, [1, 2, 3]);
  release();
  await pending;
  assert.deepEqual(completed, [1, 2, 3, 0]);
});

test('retry selection retains only failures not followed by a verified publication', () => {
  const entry = { manifest: 'snapshot', cik: 'issuer', accessionNo: 'filing' };
  const history = [
    { ...entry, stage: 1, status: 'FAILED', observedPublication: false },
    { ...entry, stage: 2, status: 'request_failed' },
    { ...entry, stage: 3, status: 'published', observedPublication: true },
    { ...entry, stage: 1, status: 'published', observedPublication: true },
  ].map(event => JSON.stringify(event)).join('\n');
  assert.deepEqual(retryStages(history, 'snapshot'), new Map([['issuer/filing', new Set([2])]]));
  assert.throws(() => retryStages(history, 'other-snapshot'), /pinned manifest/);
});
