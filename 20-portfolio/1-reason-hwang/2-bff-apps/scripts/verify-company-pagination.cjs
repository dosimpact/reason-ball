// Opt-in real HTTP/PostgreSQL test. Owns its container, fixture rows and API port.
const { execFileSync, spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { createServer } = require('node:http');
const { gzipSync } = require('node:zlib');
const routeSuite = process.argv.includes('--filing-routes');
let fixtureDir;
const { setTimeout: delay } = require('node:timers/promises');
const name = `sec-company-test-${randomUUID()}`;
let app;
let remote;
const originalFetch = globalThis.fetch;
let created = false;
async function cleanup() {
  globalThis.fetch = originalFetch;
  if (app) { const current = app; app = null; await current.close(); }
  if (remote) {
    remote.closeAllConnections();
    await new Promise(resolve => remote.close(resolve));
  }
  if (fixtureDir) fs.rmSync(fixtureDir, { recursive: true, force: true });
  if (created) { created = false; execFileSync('docker', ['rm', '-f', name], { stdio: 'ignore' }); }
}
async function main() {
  execFileSync('docker', ['run', '--rm', '-d', '--name', name, '-e', 'POSTGRES_PASSWORD=fixture', '-e', 'POSTGRES_DB=company_test', '-p', '127.0.0.1::5432', 'postgres:16-alpine'], { stdio: 'ignore' });
  created = true;
  const port = execFileSync('docker', ['port', name, '5432/tcp'], { encoding: 'utf8' }).trim().split(':').pop();
  let ready = false;
  for (let attempt = 0; attempt < 60; attempt++) {
    try { execFileSync('docker', ['exec', name, 'pg_isready', '-U', 'postgres'], { stdio: 'ignore' }); ready = true; break; }
    catch { await delay(500); }
  }
  if (!ready) throw new Error('Temporary PostgreSQL did not become ready');
  process.env.APP_ENV = 'local';
  process.env.NODE_ENV = 'test';
  process.env.SWAGGER_ENABLED = 'true';
  process.env.DATABASE_URL = `postgresql://postgres:fixture@127.0.0.1:${port}/company_test`;
  if (routeSuite) {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg"><title>Fixture</title></svg>';
    remote = createServer((request, response) => {
      if (request.url !== '/fixture.svg') return response.writeHead(404).end();
      response.writeHead(200, { 'Content-Type': 'image/svg+xml', 'Content-Encoding': 'gzip' });
      response.end(gzipSync(svg));
    });
    await new Promise(resolve => remote.listen(0, '127.0.0.1', resolve));
    process.env.REMOTE_TEMPLATE_URL = `http://127.0.0.1:${remote.address().port}`;
    process.env.REMOTES_SERVE_MODE = 'dev';
    process.env.API_K_DART = 'fixture-dart-key';
    globalThis.fetch = (input, init) => {
      const url = new URL(input);
      if (url.origin !== 'https://opendart.fss.or.kr') return originalFetch(input, init);
      if (url.searchParams.get('corp_code') === '00126380') {
        return Promise.resolve(Response.json({ status: '000', message: '정상', corp_name: 'Fixture Co' }));
      }
      return Promise.resolve(Response.json({ status: '000', corp_name: 'Fixture Co' }));
    };
    fixtureDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sec-route-fixture-'));
    process.env.STATIC_CACHE_DIR = fixtureDir;
    fs.mkdirSync(path.join(fixtureDir, 'sec-cache'));
    // Real ZIP reader, deterministic bulk company + historical document fixture.
    execFileSync('python3', ['-c', `import zipfile,json,sys
with zipfile.ZipFile(sys.argv[1],'w') as z:
 z.writestr('CIK0000000004.json',json.dumps({'name':'Bulk Company','tickers':['DDD'],'filings':{'recent':{'accessionNumber':['0000000004-24-000001'],'form':['10-K'],'filingDate':['2024-01-01'],'primaryDocument':['bulk.htm']}}}))
 z.writestr('CIK0000000004-submissions-001.json',json.dumps({'accessionNumber':['0000000004-20-000001'],'form':['10-K'],'filingDate':['2020-01-01'],'primaryDocument':['history.htm']}))
 z.writestr('CIK0000000012.json',json.dumps({'name':'No ticker','tickers':[],'filings':{'recent':{'accessionNumber':['0000000012-24-000001'],'form':['10-K'],'filingDate':['2024-01-01'],'primaryDocument':['bulk.htm']}}}))
 z.writestr('CIK0000000012-submissions-001.json',json.dumps({'accessionNumber':['0000000012-20-000001'],'form':['10-K'],'filingDate':['2020-01-01'],'primaryDocument':['history.htm']}))
`, path.join(fixtureDir, 'sec-cache/submissions.zip')]);
  }
  require('reflect-metadata');
  const { NestFactory } = require('@nestjs/core');
  const { DataSource } = require('typeorm');
  const { AppModule } = require('../dist/app.module');
  const { Company } = require('../dist/us-corporate-filings/entity/company.entity');
  app = await NestFactory.create(AppModule, { logger: ['error'] });
  const { configureAppHttp } = require('../dist/app-http');
  configureAppHttp(app);
  await app.init();
  await app.get(DataSource).getRepository(Company).save(Array.from({ length: 5 }, (_, i) => ({
    cik: String(i + 1).padStart(10, '0'), ticker: ['AAA', 'BBB', 'CCC', 'DDD', 'EEE'][i],
    name: i < 3 ? `Group ${i + 1}` : `Other ${i + 1}`, updatedAt: new Date('2026-01-01T00:00:00Z'),
  })));
  await app.get(DataSource).getRepository(Company).save([
    {cik:'0000000021',ticker:null,name:'Excluded null'},
    {cik:'0000000022',ticker:'',name:'Excluded empty'},
    {cik:'0000000023',ticker:'   ',name:'Excluded blank'},
  ]);
  if (routeSuite) {
    const { SecClientService } = require('../dist/lib/sec/sec.client');
    // Replace only the external SEC boundary; controller/service/database stay real.
    const { documentFromBytes } = require('../dist/lib/sec/sec.utils');
    const { Filing } = require('../dist/us-corporate-filings/entity/filing.entity');
    const amendmentFixtures = [
      ['6','base','10-K','2025-12-31','2026-02-01','Original financial statements'],
      ['6','partial','10-K/A','2025-12-31','2026-03-01','Part III only, no financial statements'],
      ['6','full','10-K/A','2025-12-31','2026-04-01','Full restatement retained independently'],
      ['6','quarter','10-Q','2025-12-31','2026-02-01','Quarterly original'],
      ['7','other','10-K','2025-12-31','2026-02-01','Different company'],
      ['8','orphan','10-K/A','2025-12-31','2026-03-01','No original'],
      ['9','ambiguous-1','8-K','2025-12-31','2026-02-01','First event'],
      ['9','ambiguous-2','8-K','2025-12-31','2026-02-02','Second event'],
      ['9','ambiguous-a','8-K/A','2025-12-31','2026-03-01','Unclear parent'],
      ['10','undated','10-K/A',null,'2026-03-01','Unknown period'],
    ];
    await app.get(DataSource).getRepository(Company).save([6,7,8,9,10].map(cik=>({cik:String(cik).padStart(10,'0'),ticker:`TEST${cik}`,name:`Amendment fixture ${cik}`})));
    await app.get(DataSource).getRepository(Filing).save(amendmentFixtures.map(([cik,accessionNo,formType,reportDate,filingDate,body])=>({
      cik:cik.padStart(10,'0'),accessionNo,formType,reportDate,filingDate,filingUrl:'https://example.invalid/fixture',
      status:'downloaded',documentDownloadedAt:new Date(),...documentFromBytes(Buffer.from(body),'text/plain'),
    })));
    await app.get(DataSource).getRepository(Company).save({ cik: '0000000011', name: 'Raw content fixture' });
    await app.get(DataSource).getRepository(Company).save({ cik: '0000000012', ticker: '   ', name: 'Blank ticker fixture' });
    const rawDocuments = [
      ['000001', 'text/html', '<html><body><h1>공시 원문 HTML</h1><script>document.body.textContent="UNSAFE SCRIPT"</script></body></html>'],
      ['000002', 'application/xml', '<?xml version="1.0" encoding="UTF-8"?><report>공시 XML</report>'],
      ['000003', 'text/plain', '공시 plain text'],
      ['000004', 'application/octet-stream', 'Unknown MIME stays plain text'],
      ['000005', 'application/xhtml+xml', '<html xmlns="http://www.w3.org/1999/xhtml"><body>XHTML report</body></html>'],
    ];
    await app.get(DataSource).getRepository(Filing).save(rawDocuments.map(([suffix,mime,body]) => ({
      cik: '0000000011', accessionNo: `0000000011-26-${suffix}`, formType: '10-K',
      filingUrl: 'https://example.invalid/raw', status: 'downloaded', documentDownloadedAt: new Date(),
      ...documentFromBytes(Buffer.from(body), mime),
    })));
    await app.get(DataSource).getRepository(Filing).save(['pending', 'failed'].map((status,index) => ({
      cik: '0000000011', accessionNo: `0000000011-26-00000${index + 6}`, formType: '10-K',
      filingUrl: 'https://example.invalid/raw', filingDate: '2026-01-01', status,
    })));
    const collectorOverviewFixtures = [
      ['2', '10-K', null],
      ['2', '10-Q/A', 'Stored document with pending status'],
      ['3', '8-K/A', ''],
      ['3', '20-F', 'Outside collection forms'],
      ['21', '10-K', 'Issuer ticker is null'],
      ['22', '10-Q', 'Issuer ticker is empty'],
      ['23', '8-K', 'Issuer ticker contains only spaces'],
      ['99', '10-Q', 'Issuer row is missing'],
    ];
    await app.get(DataSource).getRepository(Filing).save(collectorOverviewFixtures.map(([cik, formType, documentContent], index) => ({
      cik: cik.padStart(10, '0'),
      accessionNo: index === 1 ? '0000000002-26-000001' : `overview-${index}`,
      filingDate: index === 1 ? '2026-01-01' : null,
      formType,
      documentContent,
      filingUrl: 'https://example.invalid/overview',
    })));
    let failedOnce = false;
    app.get(SecClientService).downloadDocument = async url => {
      if (url.endsWith('/retry.htm') && !failedOnce) { failedOnce = true; throw new Error('Fixture transient document failure'); }
      if (!/\/(fixture|history|bulk|retry)\.htm$/.test(url)) throw new Error('Unexpected fixture document URL');
      return documentFromBytes(Buffer.from('<html>Fixture report</html>'), 'text/html');
    };
    const columns = (cik, year, doc) => ({ accessionNumber: [`${cik}-${year}-000001`], form: ['10-K'],
      filingDate: [`20${year}-01-01`], reportDate: [`20${year}-01-01`], primaryDocument: [doc] });
    app.get(SecClientService).getJson = async url => {
      if (url.endsWith('/company_tickers.json')) return {
        0: { cik_str: 1, ticker: 'AAA-B', title: 'Group 1' },
        3: { cik_str: 1, ticker: 'AAA', title: 'Group 1' },
        1: { cik_str: 91, ticker: 'NEW', title: 'New issuer' },
        2: { cik_str: 92, ticker: 'SKIP', title: 'Other issuer' },
      };
      if (url.endsWith('/CIK0000000005.json')) { await delay(300); return { filings: { recent: columns('0000000005','26','fixture.htm') } }; }
      if (url.endsWith('/CIK0000000002.json')) throw new Error('Fixture SEC unavailable');
      if (url.endsWith('/CIK0000000003.json')) return { filings: { recent: columns('0000000003','26','retry.htm') } };
      if (url.endsWith('/CIK0000000001-submissions-001.json')) return columns('0000000001','20','history.htm');
      if (url.endsWith('/CIK0000000001.json')) return { name: 'Group 1', tickers: ['AAA-B', 'AAA'], sic: 3571, filings: {
        recent: columns('0000000001','26','fixture.htm'),
        files: [{ name: 'CIK0000000001-submissions-001.json', filingTo: '2020-12-31' }],
      } };
      throw new Error(`Unexpected fixture SEC request: ${url}`);
    };
  }
  await app.listen(0, '127.0.0.1');
  const baseUrl = `${await app.getUrl()}/api/sec`;
  console.log(`Owned fixture API: ${baseUrl}`);
  const openapi = await (await fetch(`${await app.getUrl()}/docs/sec/openapi.json`)).json();
  const companySchema = openapi.components.schemas.CompaniesListResponseDto;
  if (Object.keys(companySchema.properties).sort().join(',') !== 'items,pagination') throw new Error('Company Swagger response must contain only items and pagination');
  console.log('PASS company Swagger response schema');
  const overview = await (await fetch(`${baseUrl}/overview`)).json();
  if (overview.companies !== (routeSuite ? 15 : 8) || overview.tickerCompanies !== (routeSuite ? 10 : 5)) throw new Error(`Unexpected overview company counts: ${JSON.stringify(overview)}`);
  if (routeSuite) {
    if (overview.totalFilings !== 25 || overview.contentFilings !== 21 || overview.forms.find(row => row.formType === '10-K/A')?.total !== 4) throw new Error(`Unexpected overview filing counts: ${JSON.stringify(overview)}`);
    const page = await (await fetch(`${baseUrl}/filings?cik=6&includeAmendments=false`)).json();
    if (!page.items.length || page.items.some(row => row.hasContent !== true || 'content' in row)) throw new Error('Filing presence metadata is incorrect');
  } else if (overview.collectorFilings.total !== 0 || overview.collectorFilings.content !== 0 || overview.collectorFilings.formTypes.length !== 6) {
    throw new Error(`Unexpected empty collector overview: ${JSON.stringify(overview.collectorFilings)}`);
  }
  console.log('PASS overview counts and content flags');
  if (process.argv.includes('--serve')) {
    console.log('Waiting for browser verification; stop with Ctrl-C.');
    await new Promise(resolve => process.once('SIGINT', resolve));
    return;
  }
  if (routeSuite) {
    const response = await fetch(`${baseUrl}/company-filing-sync-jobs`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ciks:['5'],downloadDocuments:false}) });
    if (!response.headers.get('content-type').startsWith('text/event-stream')) throw new Error('Expected SSE content type');
    const reader = response.body.getReader();
    const first = new TextDecoder().decode((await reader.read()).value);
    if (!first.includes('event: started') || first.includes('event: completed')) throw new Error('SSE must arrive before work finishes');
    let remaining = '';
    while (true) { const chunk = await reader.read(); if (chunk.done) break; remaining += new TextDecoder().decode(chunk.value); }
    if (!remaining.includes('event: completed') || !remaining.includes('"skipped":true')) throw new Error('Missing metadata-only completion');
    const state = await (await fetch(`${baseUrl}/filings?cik=5&includeContent=true`)).json();
    if (state.items[0].status !== 'pending' || state.items[0].content !== null) throw new Error('Metadata-only must not download documents');
    console.log('PASS live SSE arrives before completion; metadata-only leaves pending content');
  }
  // BRUNO_CLI optionally uses an installed CLI entry file; otherwise pinned pnpm dlx.
  const command = process.env.BRUNO_CLI ? process.execPath : 'pnpm';
  const prefix = process.env.BRUNO_CLI ? [process.env.BRUNO_CLI] : ['dlx', '@usebruno/cli@4.1.0'];
  const reportDir = path.resolve(__dirname, '../bruno-api-tests/reports');
  fs.mkdirSync(reportDir, { recursive: true });
  const log = fs.createWriteStream(path.join(reportDir, routeSuite ? 'filing-routes.log' : 'company-pagination.log'));
  const child = spawn(command, [...prefix, 'run', '--env-var', `baseUrl=${baseUrl}`, '--env-var', `appUrl=${await app.getUrl()}`], {
    cwd: path.resolve(__dirname, routeSuite ? '../tests/bruno-filing-routes' : '../tests/bruno-companies'), stdio: ['ignore', 'pipe', 'pipe'],
  });
  child.stdout.on('data', data => { process.stdout.write(data); log.write(data); });
  child.stderr.on('data', data => { process.stderr.write(data); log.write(data); });
  const code = await new Promise((resolve, reject) => { child.once('error', reject); child.once('exit', resolve); });
  await new Promise(resolve => log.end(resolve));
  if (routeSuite) {
    const result = await (await fetch(`${baseUrl}/filings?cik=4&includeContent=true`)).json();
    if (result.items.length !== 2 || result.items.some(item => item.content !== '<html>Fixture report</html>')) throw new Error('Bulk metadata/document round trip failed');
    const [{ count }] = await app.get(DataSource).query('SELECT count(*) FROM sec_backfill_runs');
    if (Number(count) !== 0) throw new Error('Backfill must not persist job entities');
    console.log('PASS bulk content round trip and zero persisted jobs');
    const { Filing } = require('../dist/us-corporate-filings/entity/filing.entity');
    const filings = app.get(DataSource).getRepository(Filing);
    const legacy = await filings.findOneByOrFail({cik:'0000000002',accessionNo:'0000000002-26-000001'});
    if (legacy.status !== 'pending' || legacy.retryCount !== 0) throw new Error('Backfill must skip legacy filings with a stored body');
    const metadata = await fetch(`${baseUrl}/company-filing-sync-jobs`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tickers: ['AAA'], downloadDocuments: false }),
    });
    if (!(await metadata.text()).includes('event: completed')) throw new Error('Share-class fixture metadata collection did not complete');
    const issuer = await app.get(DataSource).getRepository(Company).findOneByOrFail({ cik: '0000000001' });
    if (issuer.ticker !== 'AAA' || issuer.sic !== 3571) throw new Error('Submission metadata must update the issuer without replacing its selected ticker');
    console.log('PASS submission metadata preserves the registered share-class ticker');
    if (await filings.countBy({cik:'0000000012'}) !== 0) throw new Error('Blank ticker ZIP entries must be excluded');
    for (const [suffix,status] of [['000006','pending'],['000007','failed']]) {
      const row = await filings.findOneByOrFail({cik:'0000000011',accessionNo:`0000000011-26-${suffix}`});
      if (row.status !== status || row.retryCount !== 0) throw new Error('Non-ticker pending/failed must be untouched');
    }
    await app.get(DataSource).getRepository(Company).createQueryBuilder().update().set({ticker:null}).execute();
    const empty = await (await fetch(`${baseUrl}/all-company-filing-sync-jobs`, {method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})).text();
    if (!empty.includes('event: error') || !empty.includes('"statusCode":404') || empty.includes('"phase":"archive"')) throw new Error('Empty ticker scope must stop before archive');
    console.log('PASS ticker-only recent/history, excluded pending/failed, empty scope fails closed');

  }
  if (code !== 0) throw new Error(`Bruno failed: ${code}`);
}
main().catch(error => { console.error(error.message); process.exitCode = 1; }).finally(cleanup);
