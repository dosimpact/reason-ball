const { createHash } = require('node:crypto');
const { appendFile, open, readFile, statfs, unlink } = require('node:fs/promises');
const { dirname } = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { parseArgs } = require('node:util');

const forms = ['10-K', '10-K/A', '10-Q', '10-Q/A', '8-K', '8-K/A'];
const active = ['QUEUED', 'RUNNING'];
const filingIdentity = /^\d{10}$/;
const sourceRecheckMs = 15000;
const decisionsQuotaExhausted = 'OpenAI Decisions API failed with HTTP 429 (quota exhausted)';
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const isCollected = 'octet_length(f.document_content) > 0';

function validDate(value) {
  const parsed = new Date(value + 'T00:00:00Z');
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(+parsed)
    && parsed.toISOString().slice(0, 10) === value;
}

async function plan(options) {
  if (!validDate(options['as-of'])) throw new Error('Provide --as-of YYYY-MM-DD');
  const rosterRaw = await readFile(options.constituents);
  const roster = JSON.parse(rosterRaw);
  if (roster.asOf !== options['as-of'] || typeof roster.source !== 'string') {
    throw new Error('The roster must identify its source and the same as-of date');
  }
  const members = [...new Set(roster.constituents.map(row => row.cik))].sort();
  if (members.length !== 500 || !members.every(cik => filingIdentity.test(cik))) {
    throw new Error('Expected 500 unique valid issuer CIKs in the constituents');
  }

  const db = new (require('pg').Client)({
    host: process.env.POSTGRES_HOST, port: Number(process.env.POSTGRES_PORT),
    user: process.env.POSTGRES_USER, password: process.env.POSTGRES_PASSWORD,
    database: process.env.POSTGRES_DB, application_name: 'sec-modeling-batch-plan',
  });
  await db.connect();
  try {
    await db.query("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY");
    await db.query("SET LOCAL statement_timeout = '90s'");
    const args = [forms, members, options['as-of']];
    const population = `
      FROM filings f JOIN companies c USING (cik)
      WHERE f.form_type = ANY($1::text[]) AND NULLIF(BTRIM(c.ticker),'') IS NOT NULL`;
    const recent = `f.cik = ANY($2::text[]) AND f.filing_date > ($3::date - INTERVAL '1 year')
      AND f.filing_date <= $3::date`;
    const { rows: totals } = await db.query(`SELECT f.form_type AS "formType",
      count(*)::int AS metadata, count(*) FILTER (WHERE ${isCollected})::int AS collected,
      count(*) FILTER (WHERE ${recent})::int AS "sp500Metadata",
      count(*) FILTER (WHERE ${recent} AND ${isCollected})::int AS "sp500Collected"
      ${population} GROUP BY f.form_type ORDER BY f.form_type`, args);
    const { rows: filings } = await db.query(`SELECT f.cik, f.accession_no AS "accessionNo",
      f.form_type AS "formType", f.checksum AS "sourceHash",
      COALESCE(${recent},false) AS "recentSp500" ${population}
      AND ${isCollected} ORDER BY f.filing_date DESC NULLS LAST, f.cik, f.accession_no`, args);
    const { rows: [{ dbMembers }] } = await db.query(`SELECT count(*)::int AS "dbMembers"
      FROM companies WHERE cik = ANY($1::text[]) AND NULLIF(BTRIM(ticker),'') IS NOT NULL`, [members]);
    await db.query('COMMIT');
    if (filings.some(filing => !/^[a-f0-9]{64}$/.test(filing.sourceHash))) {
      throw new Error('Collected filing is missing its SHA-256 source digest');
    }
    const header = { version: 1, asOf: options['as-of'], rosterSource: roster.source,
      rosterSha256: sha256(rosterRaw), members: members.length, dbMembers, totals };
    const file = await open(options.manifest, 'wx', 0o600);
    try {
      await file.writeFile(JSON.stringify({ ...header, filings }) + '\n');
      await file.sync();
    } finally {
      await file.close();
    }
    console.log(JSON.stringify(header, null, 2));
  } finally {
    await db.end();
  }
}

function published(stages, filing, stage) {
  const current = stages[String(stage)];
  if (!current?.generationId || current.sourceHash !== filing.sourceHash) return false;
  if (stage === 1) {
    return Number.isInteger(current.searchableChunks) && current.searchableChunks > 0;
  }
  if (stage === 2) {
    return published(stages, filing, 1) && current.inputGenerationId === stages['1'].generationId;
  }
  return true;
}

function requiredStages(filing) {
  return filing.recentSp500 ? [1, 2, 3] : [1];
}

function stageSelection(options) {
  const stage = options['analysis-stage'];
  if (stage === undefined) return options['source-only'] ? 1 : null;
  if (!['2', '3'].includes(stage) || options['source-only'] || options.cohort !== 'sp500') {
    throw new Error('Use --analysis-stage 2 or 3 with --cohort sp500');
  }
  return Number(stage);
}

function retryStages(journal, manifestHash) {
  const byFiling = new Map();
  for (const line of journal.split('\n').filter(line => line.trim())) {
    const event = JSON.parse(line);
    if (event.manifest !== manifestHash) throw new Error('Retry journal does not match the pinned manifest');
    const key = `${event.cik}/${event.accessionNo}`;
    const stages = byFiling.get(key) || new Set();
    if (event.observedPublication) stages.delete(event.stage);
    else stages.add(event.stage);
    if (stages.size) byFiling.set(key, stages);
    else byFiling.delete(key);
  }
  return byFiling;
}

function localBase(value) {
  const url = new URL(value);
  if (!['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
      !['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
    throw new Error('Modeling batch targets must be local services');
  }
  return url.href.replace(/\/$/, '');
}

async function jsonRequest(url, body, headers, signal) {
  const response = await fetch(url, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'content-type': 'application/json', ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.any([signal, AbortSignal.timeout(45000)]),
  });
  if (!response.ok) {
    const error = new Error(`HTTP ${response.status} ${new URL(url).pathname}`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

function isTransientRequestError(error) {
  return [502, 503, 504].includes(error.status) || error.name === 'TimeoutError'
    || (error instanceof TypeError && error.cause !== undefined);
}

async function retryRead(read, signal) {
  for (const wait of [250, 1000, 2500, 5000]) {
    try {
      return await read();
    } catch (error) {
      signal.throwIfAborted();
      if (!isTransientRequestError(error)) throw error;
      await delay(wait, undefined, { signal });
    }
  }
  return read();
}

function services(options, signal) {
  const bff = localBase(options.bff || 'http://127.0.0.1:2980/api/sec/modeling');
  const fast = localBase(options.fastapi || process.env.SEC_MODELING_URL || 'http://127.0.0.1:2981');
  const key = process.env.SEC_MODELING_KEY;
  if (!key) throw new Error('SEC_MODELING_KEY must match the local FastAPI service');
  const fastHeaders = { 'X-SEC-Modeling-Key': key };
  return {
    local: (path, body, headers = {}) => {
      const send = () => jsonRequest(bff + path, body, headers, signal);
      return body === undefined ? retryRead(send, signal) : send();
    },
    publicationKeys: async () => {
      const { items } = await retryRead(() => jsonRequest(
        fast + '/internal/sec-modeling/filings/publications', undefined, fastHeaders, signal,
      ), signal);
      if (!Array.isArray(items)) throw new Error('Modeling publication catalog is incomplete');
      const keys = new Set();
      for (const item of items) {
        if (typeof item.cik !== 'string' || typeof item.accessionNo !== 'string') {
          throw new Error('Modeling publication catalog returned mismatched filing identities');
        }
        keys.add(filingKey(item));
      }
      return keys;
    },
    status: async filings => {
      const { items } = await retryRead(() => jsonRequest(fast + '/internal/sec-modeling/filings/status', {
        filings: filings.map(({ cik, accessionNo }) => ({ cik, accessionNo })),
      }, fastHeaders, signal), signal);
      if (items.length !== filings.length || filings.some((filing, index) =>
        items[index].cik !== filing.cik || items[index].accessionNo !== filing.accessionNo)) {
        throw new Error('Modeling status returned incomplete or mismatched filing identities');
      }
      return items.map(item => item.stages);
    },
  };
}

function filingKey({ cik, accessionNo }) {
  return `${cik}/${accessionNo}`;
}

async function auditPageStatuses(api, page, publicationKeys) {
  const candidates = page.filter(filing => publicationKeys.has(filingKey(filing)));
  if (!candidates.length) return page.map(() => ({}));
  const current = await api.status(candidates);
  const byFiling = new Map(candidates.map((filing, index) => [filingKey(filing), current[index]]));
  return page.map(filing => byFiling.get(filingKey(filing)) ?? {});
}

async function settle(api, filing, stage, batchTag, signal) {
  const { cik, accessionNo, sourceHash } = filing;
  const latest = async () => {
    const { items } = await api.local(`/runs?cik=${cik}&accessionNo=${accessionNo}&limit=50`);
    return items.find(run => run.stage === stage);
  };
  let run = await latest();
  if (!run || !active.includes(run.status)) {
    const previousRunId = run?.runId;
    try {
      run = await api.local(`/filings/${cik}/${accessionNo}/model-${stage}/runs`, {}, { 'X-Expected-Source-Hash': sourceHash });
    } catch (error) {
      if (error.status !== 409 && !isTransientRequestError(error)) throw error;
      run = await latest();
      if (!run || run.runId === previousRunId || run.config?.batchTag !== batchTag) throw error;
    }
  }
  const runId = run.runId;
  for (;;) {
    const current = await latest();
    if (current?.runId !== runId) throw new Error(`Run was superseded: ${runId}`);
    if (current.config?.batchTag !== batchTag) throw new Error(`Run belongs to another queue: ${runId}`);
    if (current.sourceHash !== sourceHash) throw new Error(`Run source differs from the batch manifest: ${runId}`);
    if (!active.includes(current.status)) return current;
    await delay(stage === 1 ? 500 : 2500, undefined, { signal });
  }
}

async function processFilings(entries, width, stop, visit) {
  let accepting = true;
  await Promise.allSettled(Array.from({ length: width }, async () => {
    try {
      while (accepting) {
        stop.signal.throwIfAborted();
        const entry = await entries.next();
        stop.signal.throwIfAborted();
        if (!accepting || entry.done) break;
        if (await visit(...entry.value) === false) accepting = false;
      }
    } catch (error) {
      stop.abort(error);
    }
  }));
  stop.signal.throwIfAborted();
  return accepting;
}

function* pageEntries(filings, statuses) {
  for (const [index, filing] of filings.entries()) yield [filing, statuses[index]];
}

function processPage(filings, statuses, width, stop, visit) {
  return processFilings(pageEntries(filings, statuses), Math.min(width, filings.length), stop, visit);
}

async function processManifest(mode, options) {
  const snapshot = await readFile(options.manifest);
  const manifest = JSON.parse(snapshot);
  const manifestHash = sha256(snapshot);
  if (manifest.version !== 1 || !Array.isArray(manifest.filings)) throw new Error('Invalid filing manifest');
  const cohort = options.cohort || 'all';
  if (!['all', 'sp500', 'remaining'].includes(cohort)) throw new Error('Invalid cohort');
  const stageFilter = stageSelection(options);
  const waitForSource = options['wait-for-source'];
  if (waitForSource && (mode !== 'run' || stageFilter !== 2)) {
    throw new Error('Use --wait-for-source with run --cohort sp500 --analysis-stage 2');
  }
  const retryFrom = options['retry-from'];
  if (options['retry-order'] && !retryFrom) throw new Error('Use --retry-order with --retry-from');
  const retries = retryFrom && retryStages(await readFile(retryFrom, 'utf8'), manifestHash);
  const stagesFor = filing => requiredStages(filing).filter(stage =>
    (!stageFilter || stage === stageFilter) &&
    (!retries || retries.get(`${filing.cik}/${filing.accessionNo}`)?.has(stage)));
  const filings = manifest.filings.filter(filing =>
    (cohort === 'all' || (cohort === 'sp500' ? filing.recentSp500 : !filing.recentSp500)) &&
    (!retries || stagesFor(filing).length));
  if (options['retry-order']) {
    const order = new Map(Array.from(retries.keys(), (key, index) => [key, index]));
    filings.sort((left, right) => order.get(`${left.cik}/${left.accessionNo}`)
      - order.get(`${right.cik}/${right.accessionNo}`));
  }
  const limit = options.limit ? Number(options.limit) : filings.length;
  if (!Number.isSafeInteger(limit) || (options.limit && limit < 1)) throw new Error('Invalid filing limit');
  const selectedFilings = filings.slice(0, limit);
  const stop = new AbortController();
  const api = services(options, stop.signal);
  const stats = { selected: filings.length, visited: 0, published: { 1: 0, 2: 0, 3: 0 }, failed: 0, pending: 0 };
  const completed = mode === 'audit' && !stageFilter && !retries
    ? { filings: 0, recentSp500: 0 }
    : null;
  if (completed) stats.completed = completed;
  const suffix = stageFilter === 1 ? '.source' : stageFilter ? `.stage-${stageFilter}` : '';
  const journal = options.journal || `${options.manifest}.${cohort}${suffix}${retries ? '.retry' : ''}.ndjson`;
  const batchTag = process.env.SEC_MODELING_WORKER_BATCH_TAG?.trim();
  const minFreeGiB = Number(options['min-free-gib'] ?? '10');
  if (!Number.isFinite(minFreeGiB) || minFreeGiB < 0) throw new Error('Invalid disk floor');
  const stopPolling = () => stop.abort();
  let locked = false;
  if (mode === 'run') {
    if (!options.apply || !batchTag) {
      throw new Error('Use --apply and the dedicated SEC_MODELING_WORKER_BATCH_TAG to enqueue work');
    }
    const lease = await open(journal + '.lock', 'wx', 0o600);
    locked = true;
    try { await lease.writeFile(String(process.pid) + '\n'); } finally { await lease.close(); }
  }
  process.once('SIGINT', stopPolling);
  process.once('SIGTERM', stopPolling);
  let quotaExhausted = false;
  try {
    const publicationKeys = mode === 'audit' ? await api.publicationKeys() : null;
    let width = 1;
    if (mode === 'run') {
      if (stageFilter === 2) width = 2;
      else if (stageFilter === 1 || stageFilter === 3 || cohort === 'remaining') width = 4;
    }
    async function processPass(candidates, firstPass) {
      const awaitingSource = [];
      const pageSize = 100;
      async function visit(filing, initial) {
        stop.signal.throwIfAborted();
        if (quotaExhausted) return false;
        if (firstPass) stats.visited++;
        let stages = initial;
        const required = stagesFor(filing);
        if (completed && required.every(stage => published(initial, filing, stage))) {
          completed.filings++;
          if (filing.recentSp500) completed.recentSp500++;
        }
        for (const stage of required) {
          if (quotaExhausted) return false;
          if (published(stages, filing, stage)) {
            stats.published[stage]++;
            continue;
          }
          if (mode === 'audit' || (stage === 2 && !published(stages, filing, 1))) {
            if (waitForSource) awaitingSource.push(filing);
            else stats.pending++;
            continue;
          }
          const { bsize, bavail } = await statfs(dirname(options.manifest));
          if (bsize * bavail < minFreeGiB * 1024 ** 3) {
            throw new Error(`Available local disk dropped below ${minFreeGiB} GiB`);
          }
          if (quotaExhausted) return false;
          let event;
          try {
            const run = await settle(api, filing, stage, batchTag, stop.signal);
            const hitQuota = stage !== 1 && run.error?.message === decisionsQuotaExhausted;
            if (hitQuota) quotaExhausted = true;
            else [stages] = await api.status([filing]);
            const complete = !hitQuota && published(stages, filing, stage);
            event = { runId: run.runId, status: complete ? 'published' : run.status,
              observedPublication: complete, error: complete ? undefined : run.error };
          } catch (error) {
            stop.signal.throwIfAborted();
            event = { status: 'request_failed', error: error.message };
          }
          await appendFile(journal, JSON.stringify({ at: new Date().toISOString(),
            manifest: manifestHash, cik: filing.cik, accessionNo: filing.accessionNo, stage, ...event,
          }) + '\n', { mode: 0o600 });
          if (event.observedPublication) stats.published[stage]++;
          else stats.failed++;
        }
        return !quotaExhausted;
      }
      if (mode === 'run' && stageFilter === 1) {
        async function* sourceEntries() {
          for (let offset = 0; offset < candidates.length; offset += pageSize) {
            stop.signal.throwIfAborted();
            const page = candidates.slice(offset, offset + pageSize);
            yield* pageEntries(page, await api.status(page));
          }
        }
        let processed = 0;
        await processFilings(sourceEntries(), Math.min(width, candidates.length), stop, async (...entry) => {
          const keepAccepting = await visit(...entry);
          processed++;
          if (processed % pageSize === 0) console.log(JSON.stringify({ ...stats, visited: processed }));
          return keepAccepting;
        });
        if (processed % pageSize !== 0) console.log(JSON.stringify(stats));
        return awaitingSource;
      }
      for (let offset = 0; offset < candidates.length; offset += pageSize) {
        const page = candidates.slice(offset, offset + pageSize);
        const statuses = publicationKeys
          ? await auditPageStatuses(api, page, publicationKeys)
          : await api.status(page);
        await processPage(page, statuses, width, stop, visit);
        if (!waitForSource) console.log(JSON.stringify(stats));
        if (quotaExhausted) break;
      }
      if (waitForSource) {
        stats.pending = awaitingSource.length;
        console.log(JSON.stringify(stats));
      }
      return awaitingSource;
    }
    let awaitingSource = await processPass(selectedFilings, true);
    while (!quotaExhausted && awaitingSource.length) {
      await delay(sourceRecheckMs, undefined, { signal: stop.signal });
      awaitingSource = await processPass(awaitingSource, false);
    }
  } finally {
    process.removeListener('SIGINT', stopPolling);
    process.removeListener('SIGTERM', stopPolling);
    if (locked) await unlink(journal + '.lock');
  }
  if (quotaExhausted) console.error('Decisions quota exhausted. Stopped submitting modeling 2 and 3 for this run.');
  if (stats.failed || stats.pending || stats.visited !== selectedFilings.length) process.exitCode = 2;
}

async function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: Object.fromEntries(['as-of', 'constituents', 'manifest', 'cohort', 'limit', 'journal', 'bff', 'fastapi', 'min-free-gib', 'analysis-stage', 'retry-from']
      .map(name => [name, { type: 'string' }]).concat(['apply', 'source-only', 'wait-for-source', 'retry-order']
        .map(name => [name, { type: 'boolean' }]))),
  });
  const [command] = positionals;
  if (!values.manifest || positionals.length !== 1 || !['plan', 'run', 'audit'].includes(command)) {
    throw new Error('Use plan|run|audit --manifest PATH');
  }
  if (command === 'plan') await plan(values);
  else await processManifest(command, values);
}

if (require.main === module) main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});

module.exports = { processPage, published, requiredStages, retryStages, stageSelection, validDate };
