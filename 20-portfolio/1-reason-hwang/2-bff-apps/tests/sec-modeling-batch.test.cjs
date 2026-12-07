const assert = require('node:assert/strict');
const test = require('node:test');
const { published, requiredStages, validDate } = require('../scripts/sec-modeling-batch.cjs');

test('only the recent S&P 500 subset schedules relationship and XBRL modeling', () => {
  assert.deepEqual(requiredStages({ recentSp500: false }), [1]);
  assert.deepEqual(requiredStages({ recentSp500: true }), [1, 2, 3]);
  assert.equal(validDate('2026-02-29'), false);
  assert.equal(validDate('2024-02-29'), true);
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
