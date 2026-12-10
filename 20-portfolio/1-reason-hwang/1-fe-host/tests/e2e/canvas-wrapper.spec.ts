import { test, expect, type Page } from '@playwright/test';
async function install(page: Page) {
  const reportId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  const program = 'price = Text("AAPL 가격 근거")\nrsi = Text("RSI 55 — 중립 구간")\nroot = Col([price, rsi])';
  const canvasItems = [
    { id: "price", title: "가격 차트", declaration: "price" },
    { id: "rsi", title: "RSI 차트", declaration: "rsi" },
  ];
  const calls: {path: string; body: Record<string, unknown>}[] = [];
  const metadata = {source:'host-chat', graph_id:'technical_analysis_canvas_agent',runtime:'fastapi',title:'Canvas 검증 대화'};
  let created = false;
  const values = {messages:[{id:'question',type:'human',content:'AAPL 분석'},{id:'answer',type:'ai',content:'설명은 채팅에 유지됩니다.'}],presentation:{id:reportId,program,canvasItems}};
  await page.route('**/api/fastapi-langgraph/**', async route => {
    const path = new URL(route.request().url()).pathname;
    const body = route.request().method()==='POST' ? route.request().postDataJSON()??{} : {};
    calls.push({path,body});
    if(path.endsWith('/assistants/search')) return route.fulfill({json:[{assistant_id:'unified_chat_agent',graph_id:'unified_chat_agent'}]});
    if(path.endsWith('/schemas')) return route.fulfill({json:{input_schema:{type:'object',properties:{messages:{type:'array'}}}}});
    if(path.endsWith('/threads/search')) return route.fulfill({json:created && (body.metadata as {graph_id?: string})?.graph_id === metadata.graph_id ? [{thread_id:'canvas-fixture',metadata,updated_at:'2026-11-17T00:00:00Z',status:'idle'}]:[]});
    if(path.endsWith('/threads')) {created=true;return route.fulfill({json:{thread_id:'canvas-fixture',metadata}});}
    if(path.endsWith('/state')) return route.fulfill({json:{values}});
    if(path.endsWith('/runs')) return route.fulfill({json:[{run_id:'fixture-run',status:'success'}]});
    if(path.endsWith('/runs/fixture-run')) return route.fulfill({json:{run_id:'fixture-run',status:'success'}});
    if(path.endsWith('/runs/stream')) {
      const explaining = Boolean((body.input as Record<string, unknown> | undefined)?.canvas_context && ((body.input as Record<string, unknown>).canvas_context as Record<string, unknown>).quote);
      const response = explaining ? {messages:[...values.messages,{id:'quote-answer',type:'ai',content:'원래 RSI 근거에 대한 설명입니다.'}],presentation:null} : values;
      const events=[['metadata',{run_id:'fixture-run'}],['values',response]];
      return route.fulfill({contentType:'text/event-stream',body:events.map(([event,data])=>`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')});
    }
    return route.fulfill({status:404,json:{detail:path}});
  });
  return {calls,reportId};
}


test('TA-CANVAS-004: repeated panels, grid restore, source quote and removal', async ({ page }, testInfo) => {
  const { calls, reportId } = await install(page);
  await page.setViewportSize({width:1920,height:1080});
  await page.goto('/deep-agent-chat');
  await page.getByRole('button', {name:'AAPL 일봉 분석', exact:true}).click();
  const add = page.getByRole('button', {name:'Canvas에 추가', exact:true});
  await expect(add).toHaveCount(2);
  const panel = page.getByRole('region', {name:'기술적 분석 Canvas', exact:true});
  await expect(panel).toHaveCount(0);
  await add.first().click();
  await add.first().click();
  await add.first().click();
  await expect(panel.locator('article')).toHaveCount(3);
  expect(new Set(await panel.locator('article').evaluateAll(nodes=>nodes.map(node=>node.getAttribute('data-canvas-id')))).size).toBe(3);
  await add.last().click();
  await panel.getByRole('button', {name:'RSI 차트 이동', exact:true}).press('ArrowUp');
  await panel.getByRole('button', {name:'RSI 차트 크기 조절', exact:true}).press('ArrowRight');
  await expect(panel.locator('.react-grid-layout')).toBeVisible();
  const saved = await page.evaluate(()=>JSON.parse(localStorage.getItem('ta-canvas-items-v1:fastapi:canvas-fixture')!));
  expect(saved.version).toBe(2);
  expect(saved.items.find((item: {sourceElementId:string})=>item.sourceElementId==='rsi').layout.w).toBe(13);
  await page.reload();
  const navigation = page.getByRole('navigation', {name:'대화 탐색'});
  const savedThread = navigation.getByRole('button', {name:/Canvas 검증 대화/});
  await expect(savedThread).toBeVisible();
  await navigation.getByRole('button', {name:'대화 기록 접기', exact:true}).click();
  await expect(savedThread).toBeHidden();
  await expect(navigation.getByRole('button', {name:'새 대화', exact:true})).toBeVisible();
  await navigation.getByRole('button', {name:'대화 기록 펼치기', exact:true}).click();
  await savedThread.click();
  await expect(savedThread).toHaveAttribute('aria-current', 'true');
  await expect(panel.locator('article')).toHaveCount(4);
  await expect(add).toHaveCount(2);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('ta-canvas-items-v1:fastapi:canvas-fixture')!))).toEqual(saved);
  const quote = panel.getByText('RSI 55 — 중립 구간', {exact:true});
  await quote.evaluate(element => {
    const range = document.createRange(); range.selectNodeContents(element);
    const selection = window.getSelection(); selection?.removeAllRanges(); selection?.addRange(range);
  });
  await quote.dispatchEvent('mouseup');
  await panel.getByRole('button', {name:'채팅에 물어보기', exact:true}).click();
  await expect.poll(() => calls.filter(call => call.path.endsWith('/runs/stream')).length).toBe(2);
  const input = calls.filter(call => call.path.endsWith('/runs/stream')).at(-1)?.body.input as Record<string,unknown>;
  expect(input.canvas_context).toMatchObject({reportId, elementId:'rsi',quote:'RSI 55 — 중립 구간'});
  await expect(panel.locator('article')).toHaveCount(4);
  await page.screenshot({path:testInfo.outputPath('canvas-wrapper-pinned.png'),fullPage:true});
  await page.emulateMedia({media:'print'});
  await page.screenshot({path:testInfo.outputPath('canvas-wrapper-print.png'),fullPage:true});
  await page.emulateMedia({media:'screen'});
  await panel.getByRole('button', {name:'가격 차트 제거', exact:true}).first().click();
  await expect(panel.locator('article')).toHaveCount(3);
  await expect(page.getByRole('button', {name:'Canvas에 추가',exact:true})).toHaveCount(2);
  const splitter = page.getByRole('separator', {name:'채팅과 Canvas 크기 조절'});
  await expect(splitter).toHaveAttribute('aria-orientation', 'vertical');
  await page.setViewportSize({width:1100,height:900});
  await expect(splitter).toHaveAttribute('aria-orientation', 'horizontal');
  await expect(panel.locator('article')).toHaveCount(3);
});
