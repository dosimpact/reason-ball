'use strict';

const { parseArgs } = require('node:util');
const { setTimeout: sleep } = require('node:timers/promises');
const { statfsSync } = require('node:fs');
const { createServer } = require('node:net');
const { once } = require('node:events');

const FORMS = ['8-K', '10-Q', '10-K', '8-K/A', '10-Q/A', '10-K/A'];
const BATCH_SIZE = 100;
const LOCAL_API = 'http://127.0.0.1:2980/api/sec/';
const MIN_FREE_BYTES = 15 * 1024 ** 3;
const COLLECTOR_LOCK_PORT = 32987;

async function json(api, path, options = {}) {
  const url = new URL(path, api);
  url.search = new URLSearchParams(options);
  const response = await fetch(url, { signal: AbortSignal.timeout(60_000) });
  if (!response.ok) throw new Error(`HTTP ${response.status} from ${path}`);
  return response.json();
}

function remaining({ total, content }, percent) {
  if (!Number.isSafeInteger(total) || !Number.isSafeInteger(content) || total <= 0 || content < 0 || content > total) {
    throw new Error('Invalid collector coverage');
  }
  return Math.max(0, Math.ceil(total * percent / 100) - content);
}

function outcome(stream) {
  const records = stream.split(/\r?\n\r?\n/);
  const terminal = records.filter(record => /^event: (completed|error)\r?\n/.test(record));
  if (terminal.length !== 1) throw new Error('Expected one terminal download event');
  const data = terminal[0].split(/\r?\n/).find(line => line.startsWith('data: '));
  if (!data) throw new Error('Missing terminal download data');
  const result = JSON.parse(data.slice(6));
  if (terminal[0].startsWith('event: error')) throw new Error(`Download API: ${result.statusCode} ${result.message}`);
  if (result.skipped === true) return 'skipped';
  if (result.downloaded === 1 && result.failed === 0) return 'downloaded';
  if (result.downloaded === 0 && result.failed === 1) return 'failed';
  throw new Error('Unexpected download counters');
}

async function download(api, row) {
  const path = `filings/${encodeURIComponent(row.cik)}/${encodeURIComponent(row.accessionNo)}/download-jobs`;
  const response = await fetch(new URL(path, api), {
    method: 'POST', headers: { accept: 'text/event-stream' }, signal: AbortSignal.timeout(120_000),
  });
  if (!response.ok) throw new Error(`Download HTTP ${response.status} for ${row.accessionNo}`);
  return outcome(await response.text());
}

async function report(api, percent) {
  const { collectorFilings } = await json(api, 'overview');
  const missing = remaining(collectorFilings, percent);
  console.log(JSON.stringify({ at: new Date().toISOString(), total: collectorFilings.total,
    content: collectorFilings.content, targetPercent: percent, remaining: missing }));
  return missing;
}

async function collect(api, percent) {
  let needed = await report(api, percent);
  while (needed > 0) {
    let candidates = 0;
    for (const formType of FORMS) {
      const disk = statfsSync(__dirname);
      if (disk.bavail * disk.bsize < MIN_FREE_BYTES) {
        throw new Error('Under 15 GiB available on the workspace filesystem');
      }
      const { items } = await json(api, 'filings', {
        status: 'pending', hasContent: 'false', includeAmendments: 'false',
        formType, pageSize: String(Math.min(needed, BATCH_SIZE)),
      });
      candidates += items.length;
      for (const row of items) {
        const result = await download(api, row);
        console.log(JSON.stringify({ at: new Date().toISOString(), accessionNo: row.accessionNo, formType, result }));
        if (result === 'failed') {
          const filingDate = row.filingDate ? { since: row.filingDate, until: row.filingDate } : {};
          const details = await json(api, 'filings', {
            cik: row.cik, formType, ...filingDate,
            includeAmendments: 'false', pageSize: '500',
          });
          const error = details.items.find(item => item.accessionNo === row.accessionNo)?.errorMessage;
          if (!/^SEC request failed \((404|410)\)$/.test(error ?? '')) {
            throw new Error(`Download failed for ${row.accessionNo}: ${error ?? 'upstream status unavailable'}`);
          }
        }
        if (result === 'downloaded') needed--;
        await sleep(1000);
      }
      if (needed === 0) break;
    }
    needed = await report(api, percent);
    if (needed > 0 && candidates === 0) {
      throw new Error('No pending source documents remain; inspect existing failed downloads');
    }
  }
}

async function main() {
  const { values } = parseArgs({ options: {
    execute: { type: 'boolean' }, percent: { type: 'string', default: '30' }, help: { type: 'boolean' },
  } });
  if (values.help) {
    console.log('Usage: node scripts/collect-sec-coverage.cjs [--percent 30] [--execute]');
    return;
  }
  const percent = Number(values.percent);
  if (!Number.isInteger(percent) || percent < 1 || percent > 100) throw new Error('Percent must be an integer from 1 to 100');
  if (!values.execute) return report(LOCAL_API, percent);
  // A loopback bind is released by the OS even if the collector is terminated.
  const lock = createServer(socket => socket.destroy());
  lock.listen(COLLECTOR_LOCK_PORT, '127.0.0.1');
  await once(lock, 'listening');
  try {
    await collect(LOCAL_API, percent);
  } finally {
    lock.close();
  }
}

module.exports = { remaining, outcome };
if (require.main === module) {
  main().catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
