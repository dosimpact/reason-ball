import { expect, test } from "@playwright/test";

test("reopens a full Research Canvas and excludes an oversized saved snapshot", async ({ page }) => {
  await page.addInitScript(() => {
    if (localStorage.getItem("research-canvas-v1")) return;
    const canvases = [25, 100, 101].map(count => {
      const names = Array.from({ length: count }, (_, index) => `panel_${index}`);
      const program = [
        `root = Col([${names.join(", ")}])`,
        ...names.map(name => `${name} = Card([Text("${name} ${"sample ".repeat(100)}")])`),
      ].join("\n");
      return {
        id: `cap-${count}`, title: `Panels ${count}`, ticker: "", program, conversation: [],
        blocks: names.map((declaration, index) => ({
          id: declaration, title: declaration, declaration, pinned: false,
          layout: { x: 0, y: index * 10, w: 24, h: 10 },
        })),
      };
    });
    localStorage.setItem("research-canvas-v1", JSON.stringify(canvases));
  });

  await page.goto("/research-canvas?id=cap-25");
  const blocks = page.locator("[data-canvas-block]");
  await expect(blocks).toHaveCount(25);
  const saved = page.getByLabel("저장된 캔버스");
  await expect(saved.getByRole("option", { name: "Panels 101", exact: true })).toHaveCount(0);
  await saved.selectOption("cap-100");
  await expect(blocks).toHaveCount(100);
  await page.reload();
  await expect(blocks).toHaveCount(100);
});

test("anonymous Research Canvas publishing, independent import and revocation", async ({
  page,
  browser,
  baseURL,
}) => {
  const title = "공유 검증 캔버스";
  const block = {
    id: "revenue",
    title: "공시 실적",
    program: 'root = Col([Text("발행 시점 실적")])',
    pinned: false,
    layout: { x: 0, y: 0, w: 12, h: 8 },
  };
  await page.addInitScript(
    ({ title, block }) => {
      localStorage.setItem(
        "analysis-desk-v1",
        JSON.stringify([
          {
            id: "publisher",
            title,
            ticker: "",
            blocks: [block],
            conversation: [],
          },
        ]),
      );
    },
    { title, block },
  );
  await page.goto("/research-canvas");
  await page.getByRole("button", { name: "공유", exact: true }).click();
  await page.getByRole("button", { name: "발행", exact: true }).click();
  const link = page.getByRole("textbox", { name: "공유 링크" });
  await expect(link).toBeVisible();
  const url = await link.inputValue();
  const visitor = await browser.newContext({ baseURL });
  try {
    const copy = await visitor.newPage();
    // Only thread allocation is stubbed. The share API and both browsers' storage are real.
    await copy.route("**/api/fastapi-langgraph/threads", (route) =>
      route.fulfill({
        json: { thread_id: "c1e498ab-3a17-45f0-bd63-a755e1629703" },
      }),
    );
    await copy.goto(url);
    await expect(
      copy.getByText("발행 시점 실적", { exact: true }),
    ).toBeVisible();
    await copy.getByRole("button", { name: "내 캔버스로 가져오기" }).click();
    await expect(
      copy.getByRole("button", { name: "공유", exact: true }),
    ).toBeVisible();

    await page
      .getByRole("navigation", { name: "리서치 캔버스 메뉴" })
      .getByRole("button", { name: "라이브러리" })
      .click();
    await page.getByRole("button", { name: "공유중", exact: true }).click();
    await page.getByRole("button", { name: "관리", exact: true }).click();
    await page.getByLabel("라이브러리에 공개").uncheck();
    await page.getByRole("button", { name: "저장", exact: true }).click();
    const shareId = new URL(url).searchParams.get("share");
    await expect
      .poll(async () =>
        (await (await page.request.get("/api/research-canvas/shares")).json()).items.some(
          (item: { id: string }) => item.id === shareId,
        ),
      )
      .toBe(false);
    expect(
      (await copy.request.get("/api/research-canvas/shares/" + shareId)).status(),
    ).toBe(200);

    await page.getByRole("button", { name: "관리", exact: true }).click();
    page.once("dialog", (dialog) => dialog.accept());
    await page.getByRole("button", { name: "공유 중지", exact: true }).click();
    await expect
      .poll(async () =>
        (await copy.request.get("/api/research-canvas/shares/" + shareId)).status(),
      )
      .toBe(404);
    await copy.reload();
    await expect(
      copy.getByText("발행 시점 실적", { exact: true }),
    ).toBeVisible();
  } finally {
    await visitor.close();
  }
});

test("published data includes current Queries and leaves a prior private ticker out", async ({ page }) => {
  const program = [
    "root = Col([company, peer])",
    'company = Card([ResearchCanvasData("sec", current)])',
    'peer = Card([ResearchCanvasData("sec", comparison)])',
    'current = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
    'comparison = Query("research_canvas_sec", {ticker:"AMD"}, {rows:[]})',
    '$ticker = "BASE"',
  ].join("\n");
  await page.addInitScript(program => {
    const blocks = ["company", "peer"].map((declaration, index) => ({
      id: declaration, title: declaration, declaration, pinned: false,
      layout: { x: 0, y: index * 10, w: 24, h: 10 },
    }));
    localStorage.setItem("research-canvas-v1", JSON.stringify([{
      id: "share-queries", title: "발행 조회", ticker: "BASE", program, blocks, conversation: [],
    }]));
  }, program);
  const requests: string[] = [];
  await page.route("**/api/fastapi-langgraph/research-canvas/data/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/symbols")) return route.fulfill({ json: [] });
    const ticker = url.searchParams.get("ticker") ?? "";
    requests.push(ticker);
    return route.fulfill({ json: {
      source: ticker, rows: [{ label: ticker, value: 12, unit: "USD", periodEnd: "2025-06-30" }],
    } });
  });
  await page.goto("/research-canvas");
  const publish = page.getByRole("button", { name: "공유", exact: true });
  for (const symbol of ["PRIVATE1", "NVDA"]) {
    await page.getByLabel("연결 종목").fill(symbol);
    await page.getByRole("button", { name: "종목 적용", exact: true }).click();
    await expect.poll(() => requests.includes(symbol)).toBe(true);
    await expect(publish).toBeEnabled();
  }
  await publish.click();
  await page.getByRole("button", { name: "발행", exact: true }).click();
  const link = page.getByRole("textbox", { name: "공유 링크" });
  await expect(link).toBeVisible();
  const id = new URL(await link.inputValue()).searchParams.get("share");
  const response = await page.request.get(`/api/research-canvas/shares/${id}`);
  expect(response.ok()).toBe(true);
  const { snapshot } = await response.json();
  expect(Object.keys(snapshot.queryData).sort()).toEqual([
    'research_canvas_sec:{"ticker":"AMD"}',
    'research_canvas_sec:{"ticker":"NVDA"}',
  ]);
  expect(JSON.stringify(snapshot)).not.toContain("PRIVATE1");
  expect(snapshot.blocks.every((block: { program?: string }) => block.program === undefined)).toBe(true);
});
