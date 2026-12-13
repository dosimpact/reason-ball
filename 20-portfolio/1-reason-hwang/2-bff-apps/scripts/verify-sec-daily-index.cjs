const assert = require('node:assert/strict');
const { execFileSync, spawn } = require('node:child_process');
const { Client } = require('pg');
const { randomUUID } = require('node:crypto');
const { mkdtempSync, mkdirSync, rmSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { createConnection } = require('node:net');
const path = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');

const container = `sec-daily-index-test-${randomUUID()}`;
const serve = process.argv.includes('--serve');
const shutdown = new AbortController();
const collection = path.resolve(__dirname, '../tests/bruno-daily-index-sync');
const logFile = path.resolve(__dirname, '../bruno-api-tests/reports/daily-index-fixture.log');
const cik = '0000000001';
const first = '0000000001-25-000001';
const second = '0000000001-25-000002';
const unrelated = '0000000001-25-000003';
const firstDate = '2025-01-03';
const secondDate = '2025-01-07';
const firstIndex = 'master.20250103.idx';
const secondIndex = 'master.20250107.idx';
const body = '<html>Fixture report</html>';

let app;
let fixtureDir;
let created = false;
let activeUrl;
let releaseFirstIndex;
let log = '';

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.once(signal, () => {
    shutdown.abort();
    releaseFirstIndex?.();
  });
}

function docker(args) {
  return execFileSync('docker', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
}

async function startPostgres() {
  docker(['run', '--rm', '-d', '--name', container, '-e', 'POSTGRES_PASSWORD=fixture',
    '-e', 'POSTGRES_DB=daily_index_test', '-p', '127.0.0.1::5432', 'postgres:16-alpine']);
  created = true;
  console.log(`Owned PostgreSQL container ${container}`);
  const port = docker(['port', container, '5432/tcp']).split(':').at(-1);
  const databaseUrl = `postgresql://postgres:fixture@127.0.0.1:${port}/daily_index_test`;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    shutdown.signal.throwIfAborted();
    const client = new Client({ connectionString: databaseUrl, connectionTimeoutMillis: 1000 });
    try {
      await client.connect();
      return databaseUrl;
    } catch {
      await delay(500, undefined, { signal: shutdown.signal });
    } finally {
      await client.end();
    }
  }
  throw new Error('Temporary PostgreSQL did not become ready');
}

async function startApp(databaseUrl) {
  fixtureDir = mkdtempSync(path.join(tmpdir(), 'sec-daily-index-fixture-'));
  Object.assign(process.env, {
    APP_ENV: 'local',
    NODE_ENV: 'test',
    DATABASE_URL: databaseUrl,
    SEC_DAILY_INDEX_START_DATE: firstDate,
    SEC_DAILY_INDEX_INTERVAL_MINUTES: '0',
    SEC_MODELING_WORKER_ENABLED: 'false',
    STATIC_CACHE_DIR: fixtureDir,
  });
  require('reflect-metadata');
  const { NestFactory } = require('@nestjs/core');
  const { DataSource } = require('typeorm');
  const { AppModule } = require('../dist/app.module');
  const { SecClientService } = require('../dist/lib/sec/sec.client');
  const { documentFromBytes } = require('../dist/lib/sec/sec.utils');
  const { Company } = require('../dist/us-corporate-filings/entity/company.entity');
  const { Filing } = require('../dist/us-corporate-filings/entity/filing.entity');

  app = await NestFactory.create(AppModule, { logger: ['error'], abortOnError: false });
  const sec = app.get(SecClientService);
  const gate = serve ? Promise.resolve() : new Promise(resolve => { releaseFirstIndex = resolve; });
  const indexReads = [];
  const downloads = [];
  sec.getJson = async url => {
    if (url.endsWith('/daily-index/2025/QTR1/index.json')) {
      return { directory: { item: [firstIndex, secondIndex].map(name => ({ name })) } };
    }
    if (/\/daily-index\/\d{4}\/QTR[1-4]\/index\.json$/.test(url)) {
      return { directory: { item: [] } };
    }
    if (url.endsWith(`/CIK${cik}.json`)) {
      return { filings: { recent: {
        accessionNumber: [first, unrelated],
        form: ['10-K', '10-K'],
        filingDate: [firstDate, secondDate],
        reportDate: ['2024-12-31', '2024-12-31'],
        primaryDocument: ['first.htm', 'unrelated.htm'],
      }, files: [] } };
    }
    throw new Error(`Unexpected SEC JSON fixture request: ${url}`);
  };
  sec.getText = async url => {
    const index = url.split('/').at(-1);
    indexReads.push(index);
    const header = 'CIK|Company Name|Form Type|Date Filed|File Name\n-----------------------------------------------------\n';
    if (index === firstIndex) {
      await gate;
      return header + `1|Fixture Company|10-K|${firstDate.replaceAll('-', '')}|edgar/data/1/${first}.txt\n`
        + `2|Former Registrant|10-K|${firstDate.replaceAll('-', '')}|edgar/data/2/0000000002-25-000001.txt\n`;
    }
    if (index === secondIndex) {
      return header + `1|Fixture Company|10-Q/A|${secondDate.replaceAll('-', '')}|edgar/data/1/${second}.txt\n`;
    }
    throw new Error(`Unexpected SEC index fixture request: ${url}`);
  };
  sec.downloadDocument = async url => {
    const document = url.split('/').at(-1);
    assert.ok(['first.htm', `${second}.txt`].includes(document), `Unexpected SEC document request: ${url}`);
    downloads.push(document);
    if (!serve && document === `${second}.txt` && downloads.filter(name => name === document).length === 1) {
      throw new Error('Fixture transient document failure');
    }
    return documentFromBytes(Buffer.from(body), 'text/html');
  };

  await app.init();
  await app.get(DataSource).getRepository(Company).save([
    { cik, ticker: 'AAA', name: 'Fixture Company' },
    { cik: '0000000002', ticker: null, name: 'Former Registrant' },
  ]);
  await app.get(DataSource).getRepository(Filing).save({
    cik, accessionNo: second, formType: '10-Q/A', filingDate: secondDate, reportDate: '2024-09-30',
    filingUrl: `https://www.sec.gov/Archives/edgar/data/1/${second.replaceAll('-', '')}/${second}.txt`,
  });
  await app.listen(0, '127.0.0.1');
  activeUrl = await app.getUrl();
  console.log(`Owned fixture API PID ${process.pid} at ${activeUrl}/api/sec`);
  return { indexReads, downloads };
}

async function bruno(baseUrl, ...requests) {
  const prefix = process.env.BRUNO_CLI
    ? [process.env.BRUNO_CLI] : ['dlx', '@usebruno/cli@4.1.0'];
  const command = process.env.BRUNO_CLI ? process.execPath : 'pnpm';
  const child = spawn(command, [...prefix, 'run', '--bail',
    ...requests.map(request => `${request}.bru`), '--env-var', `baseUrl=${baseUrl}`], {
    cwd: collection, detached: true, stdio: ['ignore', 'pipe', 'pipe'],
  });
  for (const stream of [child.stdout, child.stderr]) {
    stream.on('data', chunk => { process.stdout.write(chunk); log += chunk; });
  }
  const stopBruno = () => {
    if (!child.pid) return;
    try {
      process.kill(-child.pid, 'SIGTERM');
    } catch (error) {
      if (error.code !== 'ESRCH') throw error;
    }
  };
  shutdown.signal.addEventListener('abort', stopBruno, { once: true });
  try {
    await new Promise((resolve, reject) => {
      child.once('error', reject);
      child.once('close', (code, signal) => {
        if (code === 0) resolve();
        else reject(new Error(`Bruno failed (${code ?? signal})`));
      });
      if (shutdown.signal.aborted) stopBruno();
    });
  } finally {
    shutdown.signal.removeEventListener('abort', stopBruno);
  }
}

async function waitUntilIdle(baseUrl) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const response = await fetch(`${baseUrl}/daily-index-sync`, { signal: shutdown.signal });
    assert.equal(response.status, 200);
    if (!(await response.json()).running) return;
    await delay(100, undefined, { signal: shutdown.signal });
  }
  throw new Error('Fixture index sync did not become idle');
}

async function validate({ indexReads, downloads }) {
  const baseUrl = `${activeUrl}/api/sec`;
  await bruno(baseUrl, '01-initial', '02-trigger', '03-running', '04-duplicate');
  releaseFirstIndex();
  await waitUntilIdle(baseUrl);
  await bruno(baseUrl, '05-failed', '06-earlier-filing', '07-retry');
  await waitUntilIdle(baseUrl);
  await bruno(baseUrl, '08-recovered', '09-collected-filings');
  assert.deepEqual(indexReads, [firstIndex, secondIndex, secondIndex]);
  assert.deepEqual(downloads, ['first.htm', `${second}.txt`, `${second}.txt`]);
  console.log('PASS only indexed dates attempted and successful earlier date was preserved');
}

async function main() {
  try {
    const fixture = await startApp(await startPostgres());
    if (serve) {
      console.log('Waiting for fixture shutdown via SIGINT or SIGTERM.');
      if (!shutdown.signal.aborted) {
        await new Promise(resolve => shutdown.signal.addEventListener('abort', resolve, { once: true }));
      }
    } else {
      await validate(fixture);
    }
  } finally {
    releaseFirstIndex?.();
    try {
      if (app) await app.close();
      if (activeUrl) {
        await assert.rejects(new Promise((resolve, reject) => {
          const socket = createConnection({ host: '127.0.0.1', port: Number(new URL(activeUrl).port) });
          socket.once('error', reject);
          socket.once('connect', () => { socket.destroy(); resolve(); });
        }), { code: 'ECONNREFUSED' });
      }
    } finally {
      if (fixtureDir) rmSync(fixtureDir, { recursive: true, force: true });
      if (created) {
        docker(['rm', '-f', container]);
        assert.equal(docker(['ps', '-a', '--filter', `name=^/${container}$`, '--format', '{{.Names}}']), '');
      }
      if (log) {
        mkdirSync(path.dirname(logFile), { recursive: true });
        writeFileSync(logFile, log);
      }
      console.log('Fixture application listener, PostgreSQL container, and temporary directory removed.');
    }
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
