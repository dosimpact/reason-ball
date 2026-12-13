const assert = require('node:assert/strict');
const { execFile } = require('node:child_process');
const { createHash } = require('node:crypto');
const { mkdtemp, readFile, rm, writeFile } = require('node:fs/promises');
const { createServer } = require('node:http');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const test = require('node:test');
const { promisify } = require('node:util');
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
  stages[1].searchableChunks = 0;
  assert.equal(published(stages, filing, 1), false);
  assert.equal(published(stages, filing, 2), false);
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

test('a stop result prevents new submissions while the other in-flight filing settles', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const accepted = [];
  const items = [0, 1, 2, 3];
  const pending = processPage(items, items, 2, new AbortController(), async filing => {
    accepted.push(filing);
    if (filing === 0) await gate;
    if (filing === 1) return false;
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(accepted, [0, 1]);
  release();
  assert.equal(await pending, false);
  assert.deepEqual(accepted, [0, 1]);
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

test('audit verifies current publication only for catalog entries and counts every planned filing', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'sec-modeling-audit-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const manifest = join(directory, 'manifest.json');
  const filings = [1, 2, 3, 4, 5, 6].map(number => ({
    cik: '0000000001', accessionNo: `0000000001-26-00000${number}`,
    sourceHash: 'a'.repeat(64), recentSp500: number === 2 || number === 5,
  }));
  await writeFile(manifest, JSON.stringify({ version: 1, filings }));
  const candidates = [filings[1], filings[3], filings[4], filings[5]];
  const requests = [];
  const server = createServer(async (request, response) => {
    assert.equal(request.headers['x-sec-modeling-key'], 'test');
    const reply = data => response.writeHead(200, { 'content-type': 'application/json' })
      .end(JSON.stringify(data));
    if (request.url === '/internal/sec-modeling/filings/publications') {
      requests.push('catalog');
      return reply({ items: [...candidates, { cik: '0000000002', accessionNo: '0000000002-26-000001' }] });
    }
    if (request.url === '/internal/sec-modeling/filings/status') {
      const bytes = [];
      for await (const chunk of request) bytes.push(chunk);
      const { filings: selected } = JSON.parse(Buffer.concat(bytes));
      requests.push(selected.map(filing => filing.accessionNo));
      return reply({ items: selected.map((filing, index) => ({
        ...filing,
        stages: index === 1 ? { 1: { generationId: 'old', sourceHash: 'stale', searchableChunks: 1 } }
          : {
            1: { generationId: 'current', sourceHash: candidates[index].sourceHash, searchableChunks: 2 },
            ...(candidates[index].recentSp500 && {
              2: { generationId: 'graph', sourceHash: candidates[index].sourceHash,
                inputGenerationId: index === 0 ? 'old' : 'current' },
              3: { generationId: 'facts', sourceHash: candidates[index].sourceHash },
            }),
          },
      })) });
    }
    response.writeHead(404).end();
  });
  t.after(() => new Promise(resolve => server.close(resolve)));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  await assert.rejects(promisify(execFile)(process.execPath, [
    require.resolve('../scripts/sec-modeling-batch.cjs'), 'audit',
    '--fastapi', base, '--manifest', manifest,
  ], { env: { SEC_MODELING_KEY: 'test' }, timeout: 5000 }), error => {
    assert.equal(error.code, 2);
    assert.deepEqual(JSON.parse(error.stdout), {
      selected: 6, visited: 6, published: { 1: 3, 2: 1, 3: 2 }, failed: 0, pending: 4,
      completed: { filings: 2, recentSp500: 1 },
    });
    return true;
  });
  assert.deepEqual(requests, ['catalog', candidates.map(filing => filing.accessionNo)]);

  const retries = join(directory, 'retries.ndjson');
  const digest = createHash('sha256').update(await readFile(manifest)).digest('hex');
  const retryOrder = [filings[3], filings[4], filings[1]];
  await writeFile(retries, retryOrder.map(filing => JSON.stringify({
    manifest: digest, cik: filing.cik, accessionNo: filing.accessionNo, stage: 2,
  })).join('\n'));
  for (const [flags, first] of [[[], filings[1]], [['--retry-order'], filings[4]]]) {
    requests.length = 0;
    await assert.rejects(promisify(execFile)(process.execPath, [
      require.resolve('../scripts/sec-modeling-batch.cjs'), 'audit',
      '--fastapi', base, '--manifest', manifest, '--cohort', 'sp500', '--analysis-stage', '2',
      '--retry-from', retries, '--limit', '1', ...flags,
    ], { env: { SEC_MODELING_KEY: 'test' }, timeout: 5000 }), error => {
      assert.equal(error.code, 2);
      assert.equal(JSON.parse(error.stdout).selected, 2);
      return true;
    });
    assert.deepEqual(requests, ['catalog', [first.accessionNo]]);
  }
});

test('stage 2 runner completes a limited batch and revisits only filings waiting for source publication', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'sec-modeling-batch-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const manifest = join(directory, 'manifest.json');
  const filings = [1, 2, 3, 4].map(number => ({
    cik: '0000000001', accessionNo: `0000000001-26-00000${number}`,
    sourceHash: 'a'.repeat(64), recentSp500: number !== 4,
  }));
  await writeFile(manifest, JSON.stringify({ version: 1, filings }));
  const [early, late] = filings;
  const started = [];
  const batches = [];
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://localhost');
    const reply = data => response.writeHead(200, { 'content-type': 'application/json' })
      .end(JSON.stringify(data));
    const run = accession => ({ runId: accession, stage: 2, sourceHash: early.sourceHash,
      status: 'SUCCEEDED', config: { batchTag: 'test' } });
    if (url.pathname === '/internal/sec-modeling/filings/status') {
      const bytes = [];
      for await (const chunk of request) bytes.push(chunk);
      const { filings: requested } = JSON.parse(Buffer.concat(bytes));
      batches.push(requested.map(filing => filing.accessionNo));
      return reply({ items: requested.map(filing => {
        const accession = filing.accessionNo;
        const source = { generationId: 'source', sourceHash: early.sourceHash, searchableChunks: 1 };
        const graph = { generationId: 'graph', sourceHash: early.sourceHash, inputGenerationId: 'source' };
        const stages = started.includes(accession) ? { 1: source, 2: graph }
          : accession === early.accessionNo || started.length ? { 1: source } : {};
        return { ...filing, stages };
      }) });
    }
    if (url.pathname === '/api/sec/modeling/runs') {
      const accession = url.searchParams.get('accessionNo');
      return reply({ items: started.includes(accession) ? [run(accession)] : [] });
    }
    const submit = url.pathname.match(/\/filings\/\d+\/([^/]+)\/model-2\/runs$/);
    if (submit) {
      started.push(submit[1]);
      return reply(run(submit[1]));
    }
    response.writeHead(404).end();
  });
  t.after(() => new Promise(resolve => server.close(resolve)));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const { stdout } = await promisify(execFile)(process.execPath, [
    require.resolve('../scripts/sec-modeling-batch.cjs'), 'run', '--apply',
    '--cohort', 'sp500', '--analysis-stage', '2', '--wait-for-source', '--limit', '2',
    '--bff', base + '/api/sec/modeling', '--fastapi', base,
    '--manifest', manifest, '--min-free-gib', '0',
  ], { env: { SEC_MODELING_WORKER_BATCH_TAG: 'test', SEC_MODELING_KEY: 'test' }, timeout: 22000 });
  assert.deepEqual(started, [early.accessionNo, late.accessionNo]);
  assert.deepEqual(batches, [[early.accessionNo, late.accessionNo], [early.accessionNo],
    [late.accessionNo], [late.accessionNo]]);
  const progress = stdout.trim().split('\n').map(line => JSON.parse(line));
  assert.equal(progress.at(-1).selected, 3);
  assert.deepEqual(progress.map(item => [item.visited, item.published[2], item.pending]), [[2, 1, 1], [2, 2, 0]]);
  const journal = await readFile(manifest + '.sp500.stage-2.ndjson', 'utf8');
  assert.equal(journal.trim().split('\n').length, 2);
});

test('source runner recovers interrupted reads and reconciles a lost submission response', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'sec-modeling-reconnect-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const manifest = join(directory, 'manifest.json');
  const filing = { cik: '0000000001', accessionNo: '0000000001-26-000001',
    sourceHash: 'a'.repeat(64), recentSp500: false };
  await writeFile(manifest, JSON.stringify({ version: 1, filings: [filing] }));
  const run = { runId: 'accepted-run', stage: 1, status: 'SUCCEEDED', sourceHash: filing.sourceHash, config: { batchTag: 'test' } };
  let submissions = 0, publications = 0, polls = 0;
  const server = createServer((request, response) => {
    const { pathname } = new URL(request.url, 'http://localhost');
    const reply = data => response.writeHead(200, { 'content-type': 'application/json' })
      .end(JSON.stringify(data));
    if (pathname === '/internal/sec-modeling/filings/status') {
      if (submissions && ++publications === 1) return response.writeHead(503).end('Restarting');
      const stages = { 1: submissions
        ? { generationId: 'current', sourceHash: filing.sourceHash, searchableChunks: 1 }
        : { generationId: 'empty', sourceHash: filing.sourceHash, searchableChunks: 0 } };
      return reply({ items: [{ ...filing, stages }] });
    }
    if (pathname === '/api/sec/modeling/runs') {
      if (submissions && ++polls === 1) return response.destroy();
      return reply({ items: submissions ? [run] : [] });
    }
    if (pathname.endsWith('/model-1/runs')) {
      assert.equal(request.headers['x-expected-source-hash'], filing.sourceHash);
      submissions++;
      return response.destroy();
    }
    response.writeHead(404).end();
  });
  t.after(() => new Promise(resolve => server.close(resolve)));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  await promisify(execFile)(process.execPath, [
    require.resolve('../scripts/sec-modeling-batch.cjs'), 'run', '--apply',
    '--cohort', 'remaining', '--source-only', '--bff', base + '/api/sec/modeling',
    '--fastapi', base, '--manifest', manifest, '--min-free-gib', '0',
  ], { env: { SEC_MODELING_WORKER_BATCH_TAG: 'test', SEC_MODELING_KEY: 'test' }, timeout: 10000 });
  const event = JSON.parse(await readFile(manifest + '.remaining.source.ndjson', 'utf8'));
  assert.equal(submissions, 1);
  assert.equal(publications, 2);
  assert.equal(event.runId, run.runId);
  assert.equal(event.status, 'published');
  assert.equal(event.observedPublication, true);
});

test('terminal Decisions quota failure stops submissions even if publication reads fail', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'sec-modeling-quota-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const manifest = join(directory, 'manifest.json');
  const journal = join(directory, 'journal.ndjson');
  const sourceHash = 'a'.repeat(64);
  const filings = Array.from({ length: 8 }, (_, index) => ({
    cik: '0000000001', accessionNo: `0000000001-26-00000${index + 1}`, sourceHash, recentSp500: true,
  }));
  const quota = 'OpenAI Decisions API failed with HTTP 429 (quota exhausted)';
  const runs = new Map();
  let statusReads = 0;
  await writeFile(manifest, JSON.stringify({ version: 1, filings }));
  const server = createServer((request, response) => {
    const url = new URL(request.url, 'http://localhost');
    const reply = (data, status = 200) => response.writeHead(status, { 'Content-Type': 'application/json' })
      .end(JSON.stringify(data));
    if (url.pathname === '/internal/sec-modeling/filings/status') {
      if (++statusReads > 1) return reply({}, 503);
      return reply({ items: filings.map(filing => ({ ...filing, stages: {} })) });
    }
    if (url.pathname === '/runs') {
      const run = runs.get(url.searchParams.get('accessionNo'));
      return reply({ items: run ? [run] : [] });
    }
    const submitted = url.pathname.match(/\/filings\/\d+\/([^/]+)\/model-3\/runs$/);
    if (submitted) {
      const runId = submitted[1];
      runs.set(runId, { runId, stage: 3, sourceHash, status: 'FAILED', config: { batchTag: 'test' }, error: { message: quota } });
      return reply({ runId, status: 'QUEUED' }, 202);
    }
    return reply({}, 404);
  });
  t.after(() => {
    server.closeAllConnections();
    return new Promise(resolve => server.close(resolve));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  await assert.rejects(promisify(execFile)(process.execPath, [
    require.resolve('../scripts/sec-modeling-batch.cjs'), 'run', '--apply', '--cohort', 'sp500',
    '--analysis-stage', '3', '--manifest', manifest, '--journal', journal, '--min-free-gib', '0',
    '--bff', base, '--fastapi', base,
  ], { env: { SEC_MODELING_KEY: 'test', SEC_MODELING_WORKER_BATCH_TAG: 'test' }, timeout: 5000 }), error => {
    assert.equal(error.code, 2);
    assert.match(error.stderr, /Decisions quota exhausted/);
    return true;
  });
  const entries = (await readFile(journal, 'utf8')).trim().split('\n').map(JSON.parse);
  assert.ok(runs.size > 0 && runs.size <= 4);
  assert.equal(statusReads, 1);
  assert.equal(entries.length, runs.size);
  assert.ok(entries.every(entry => entry.status === 'FAILED' && entry.error.message === quota));
});

test('the source runner uses a free slot on the next status page', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'sec-modeling-source-pages-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const manifest = join(directory, 'manifest.json');
  const filings = Array.from({ length: 101 }, (_, index) => ({
    cik: '0000000001', accessionNo: '0000000001-26-' + String(index + 1).padStart(6, '0'),
    sourceHash: 'a'.repeat(64), recentSp500: false,
  }));
  await writeFile(manifest, JSON.stringify({ version: 1, filings }));
  const publishedAccessions = new Set(filings.slice(0, 96).map(filing => filing.accessionNo));
  const held = new Map();
  const submitted = [];
  const initialPageSizes = [];
  let maxActive = 0;
  let priorPageStillActive = 0;
  const source = { generationId: 'source', sourceHash: filings[0].sourceHash, searchableChunks: 1 };
  const run = accession => ({ runId: accession, stage: 1, status: 'SUCCEEDED', sourceHash: source.sourceHash, config: { batchTag: 'test' } });
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://localhost');
    const reply = data => response.writeHead(200, { 'content-type': 'application/json' })
      .end(JSON.stringify(data));
    if (url.pathname === '/internal/sec-modeling/filings/status') {
      const bytes = [];
      for await (const chunk of request) bytes.push(chunk);
      const { filings: requested } = JSON.parse(Buffer.concat(bytes));
      if (requested.length === 100 || (requested[0].accessionNo === filings[100].accessionNo &&
          !publishedAccessions.has(requested[0].accessionNo))) initialPageSizes.push(requested.length);
      return reply({ items: requested.map(filing => ({
        ...filing, stages: publishedAccessions.has(filing.accessionNo) ? { 1: source } : {},
      })) });
    }
    if (url.pathname === '/api/sec/modeling/runs') {
      const accession = url.searchParams.get('accessionNo');
      return reply({ items: publishedAccessions.has(accession) ? [run(accession)] : [] });
    }
    const submit = url.pathname.match(/\/filings\/\d+\/([^/]+)\/model-1\/runs$/);
    if (!submit) return response.writeHead(404).end();
    const accession = submit[1];
    submitted.push(accession);
    if (accession === filings[100].accessionNo) priorPageStillActive = held.size;
    held.set(accession, () => {
      held.delete(accession);
      publishedAccessions.add(accession);
      reply(run(accession));
    });
    maxActive = Math.max(maxActive, held.size);
    if (submitted.length === 4) held.get(accession)();
    if (submitted.length === 5) for (const publish of held.values()) publish();
  });
  t.after(() => {
    server.closeAllConnections();
    return new Promise(resolve => server.close(resolve));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const { stdout } = await promisify(execFile)(process.execPath, [
    require.resolve('../scripts/sec-modeling-batch.cjs'), 'run', '--apply',
    '--cohort', 'remaining', '--source-only', '--bff', base + '/api/sec/modeling',
    '--fastapi', base, '--manifest', manifest, '--min-free-gib', '0',
  ], { env: { SEC_MODELING_WORKER_BATCH_TAG: 'test', SEC_MODELING_KEY: 'test' }, timeout: 5000 });
  assert.deepEqual(initialPageSizes, [100, 1]);
  assert.equal(maxActive, 4);
  assert.equal(priorPageStillActive, 3);
  assert.equal(submitted.length, 5);
  const progress = stdout.trim().split('\n').map(line => JSON.parse(line));
  assert.deepEqual(progress.map(item => [item.visited, item.published[1]]), [[100, 100], [101, 101]]);
});
