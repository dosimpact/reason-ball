const test = require('node:test');
const assert = require('node:assert/strict');
const { SecModelingService, modelingFilters, pageLimit } = require('../dist/us-corporate-filings/service/sec-modeling.service');
const { SecModelingClient } = require('../dist/lib/sec-modeling/sec-modeling.client');
const { SecModelingStore } = require('../dist/us-corporate-filings/service/sec-modeling.store');
const { SecModelingController } = require('../dist/us-corporate-filings/sec-modeling.controller');

const A = { cik:'0000000001', accessionNo:'0000000001-26-000001', ticker:'FIXTURE', formType:'10-K', hasSource:true, sourceHash:'current' };
const B = { ...A, cik:'0000000002', accessionNo:'0000000002-26-000001', formType:'10-Q' };
function fixture(items, runs, publications) {
  const calls=[];
  const store={
    filings:async (...args)=>{calls.push(['filings',args]); return { items:items.map(x=>({...x})),total:99,limit:20,offset:0 };},
    latestRuns:async rows=>{calls.push(['latestRuns',rows]);return runs;},
  };
  const client=new SecModelingClient({});
  client.request=async (path,body)=>{calls.push(['published',path,body]);if(publications instanceof Error)throw publications;return {items:publications};};
  return {service:new SecModelingService(store,client),calls};
}

test('one page uses one latest-run batch and one publication batch; historical success is not readiness',async()=>{
  const {service,calls}=fixture([A,B],[{cik:B.cik,accessionNo:B.accessionNo,stage:3,status:'SUCCEEDED'}],[
    {...A,stages:{'1':{generationId:'g1',sourceHash:'current'},'2':{generationId:'g2',sourceHash:'old',inputGenerationId:'g1'}}},
    {...B,stages:{}},
  ]);
  const result=await service.filings(20,0);
  assert.equal(result.total,99);
  assert.equal(result.items[0].stages[1].status,'ready');
  assert.equal(result.items[0].stages[2].status,'stale');
  assert.equal(result.items[1].stages[1].status,'unprocessed');
  assert.equal(result.items[1].stages[3].status,'unprocessed');
  assert.equal(calls.filter(c=>c[0]==='latestRuns').length,1);
  assert.equal(calls.filter(c=>c[0]==='published').length,1);
  assert.equal(calls.find(c=>c[0]==='published')[2].filings.length,2);
});

test('service failure and incomplete batch never become ready or zero successful work',async()=>{
  for(const publication of [new Error('offline'),[]]){
    const {service}=fixture([A],[{cik:A.cik,accessionNo:A.accessionNo,stage:1,status:'SUCCEEDED'}],publication);
    const result=await service.filings(20,0);
    assert.equal(result.items.length,1);
    assert.equal(result.items[0].stages[1].status,'unavailable');
    assert.equal(result.items[0].stages[1].readiness,'unavailable');
    assert.equal(result.items[0].stages[1].latestRun.status,'SUCCEEDED');
  }
});

test('empty out-of-range page keeps total without any per-page upstream lookups',async()=>{
  const {service,calls}=fixture([],[],[]);
  const result=await service.filings(20,1000);
  assert.equal(result.total,99);assert.equal(result.items.length,0);
  assert.deepEqual(calls.map(c=>c[0]),['filings']);
});

test('model2 requires current source version and active job status stays visible',async()=>{
  const {service}=fixture([A],[{cik:A.cik,accessionNo:A.accessionNo,stage:2,status:'QUEUED'}],[{...A,stages:{'1':{generationId:'old',sourceHash:'different'}}}]);
  const result=await service.filings(20,0);
  assert.equal(result.items[0].stages[2].readiness,'input_required');
  assert.equal(result.items[0].stages[2].status,'QUEUED');
});

test('filters normalize CIK and preserve literal text; invalid values fail before SQL',()=>{
  assert.deepEqual(modelingFilters({cik:'1',q:' A%_ ',sourceStatus:'missing',formType:'10-Q'}),{cik:'0000000001',q:'A%_',sourceStatus:'missing',formType:'10-Q'});
  for(const value of [{cik:'oops'},{q:'x'.repeat(101)},{q:['a','b']},{formType:'20-F'},{sourceStatus:'downloaded'}])assert.throws(()=>modelingFilters(value));
  assert.throws(()=>pageLimit('0',20));assert.equal(pageLimit(undefined,20),20);
});

test('modeling pagination preserves large offsets and rejects unsafe or malformed values', () => {
  const controller = new SecModelingController({
    filings: (_limit, offset) => offset,
    store: { runs: (_limit, offset) => offset },
    client: { results: (_cik, _accessionNo, _stage, _limit, offset) => offset },
  });
  const endpoints = [
    offset => controller.filings({ offset }),
    offset => controller.runs(undefined, offset),
    offset => controller.results(A.cik, A.accessionNo, '1', undefined, offset),
  ];
  for (const read of endpoints) {
    assert.equal(read(undefined), 0);
    assert.equal(read('1057400'), 1057400);
    assert.equal(read(String(Number.MAX_SAFE_INTEGER)), Number.MAX_SAFE_INTEGER);
    for (const offset of ['-1', '1.5', '1e3', '', ['1'], '9007199254740992']) {
      assert.throws(() => read(offset), error => error.status === 400);
    }
  }
});

test('invalid action body never reaches source reads or job creation',async()=>{
  const service=new SecModelingService({filing(){throw new Error('must not read');}},{});
  for(const body of [null,[],{unknown:true},{extractionModel:null},{extractionModel:'invalid'}]){
    await assert.rejects(service.create(A.cik,A.accessionNo,1,body),error=>error.status===400);
  }
  await assert.rejects(service.create(A.cik,A.accessionNo,3,{extractionModel:'gpt-5.6-sol'}),error=>error.status===400);
});

test('all collected report forms admit each stage while stage 2 still needs a current stage 1', async () => {
  for (const formType of ['10-K', '10-K/A', '10-Q', '10-Q/A', '8-K', '8-K/A']) {
    let publication = {};
    const queued = [];
    const store = {
      filing: async () => ({ ...A, formType }),
      create: async (filing, stage, config, input) => {
        queued.push({ stage, input });
        return { id: String(stage), status: 'QUEUED' };
      },
    };
    const service = new SecModelingService(store, { status: async () => ({ stages: publication }) });
    await assert.rejects(service.create(A.cik, A.accessionNo, 2), error => error.status === 409);
    await service.create(A.cik, A.accessionNo, 1);
    publication = { '1': { generationId: 'g1', sourceHash: A.sourceHash } };
    await service.create(A.cik, A.accessionNo, 2);
    await service.create(A.cik, A.accessionNo, 3);
    assert.deepEqual(queued, [{ stage: 1, input: null }, { stage: 2, input: 'g1' }, { stage: 3, input: null }]);
  }
});

test('retry projects existing extraction config without sending historical metadata as public body',async()=>{
  for(const stage of [1,3]){
    const model=stage===3?'gpt-6-luna':'gpt-5.6-luna';
    let seen;
    const store={
      run:async()=>({id:'old-run',cik:A.cik,accessionNo:A.accessionNo,stage,status:'FAILED',config:{extractionModel:model,historicalMetadata:'preserved-on-old-run'}}),
      filing:async()=>A,
      create:async(...args)=>{seen=args;return{id:'new-run',status:'QUEUED'};},
    };
    const result=await new SecModelingService(store,{}).retry('old-run');
    assert.deepEqual(result,{runId:'new-run',status:'QUEUED'});
    assert.deepEqual(seen[2],{extractionModel:model});
    assert.equal(seen[4],'old-run');
  }
});


test('completion filter validates and normalizes stages; unavailable publication cannot appear as empty success',async()=>{
  assert.deepEqual(modelingFilters({completedStages:'3,1,3'}).completedStages,[1,3]);
  for(const completedStages of ['4','1,,2','1,', ['1','2']]) assert.throws(()=>modelingFilters({completedStages}));
  const service=new SecModelingService({}, {publications:async()=>{throw new Error('offline');}});
  await assert.rejects(service.filings(20,0,undefined,{completedStages:[1]}),error=>error.status===503);
  await assert.rejects(service.overview({completedStages:[2]}),error=>error.status===503);
});

test('completion filter rejects changed publication instead of returning nonmatching rows',async()=>{
  for(const stages of [{}, {'1':{generationId:'g1',sourceHash:'old'}}]){
    const store={filings:async()=>({items:[A],total:1}),latestRuns:async()=>[]};
    const client={
      publications:async()=>[{...A,stages:{'1':{generationId:'g1',sourceHash:'current'}}}],
      statuses:async()=>[{...A,stages}],
    };
    await assert.rejects(new SecModelingService(store,client).filings(20,0,undefined,{completedStages:[1]}),error=>error.status===503);
  }
});

test('completion reads disable parallel queries only inside their read-only transaction', async () => {
  const queries = [];
  const db = {
    query: async () => [{ totalFilings: '9', sourceCollected: '6', sourceMissing: '3' }],
    transaction: async read => read({
      query: async sql => {
        queries.push(sql);
        if (sql.startsWith('SELECT count(*)')) return [{ total: '2' }];
        if (sql.startsWith('WITH filtered')) return [{ totalFilings: '2', sourceCollected: '2', sourceMissing: '0' }];
        return [];
      },
    }),
  };
  const store = new SecModelingStore(db, {});
  const filters = { completedStages: [1], publications: [] };
  const settings = ['SET TRANSACTION READ ONLY', 'SET LOCAL max_parallel_workers_per_gather = 0'];
  assert.deepEqual(await store.filings(20, 100, undefined, filters), { items: [], total: 2, limit: 20, offset: 100 });
  assert.deepEqual(queries.slice(0, 2), settings);
  assert.match(queries[2], /^SELECT f\.cik/);
  assert.match(queries[3], /^SELECT count\(\*\)/);
  queries.length = 0;
  assert.equal((await store.overview(filters)).totalFilings, 2);
  assert.deepEqual(queries.slice(0, 2), settings);
  assert.match(queries[2], /^WITH filtered/);
  queries.length = 0;
  assert.equal((await store.overview({})).totalFilings, 9);
  assert.deepEqual(queries, []);
});
