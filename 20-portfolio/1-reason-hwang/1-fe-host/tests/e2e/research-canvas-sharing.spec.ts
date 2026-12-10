import { expect, test } from "@playwright/test";
import { openSavedCanvas, reloadAndOpenSavedCanvas, mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

test.afterEach(async ({ page }) => {
  if (page.url() === "about:blank") return;
  const owned = await page.evaluate(() => Object.keys(localStorage)
    .filter(key => key.startsWith("research-canvas-owner-v2:"))
    .flatMap(key => {
      const owner = JSON.parse(localStorage.getItem(key) ?? "null");
      return owner ? [owner as { id: string; ownerToken: string }] : [];
    }));
  for (const { id, ownerToken } of owned) {
    const removal = await page.request.delete(`/api/research-canvas/shares/${id}`, {
      headers: { Authorization: `Bearer ${ownerToken}` },
    });
    expect([200, 404]).toContain(removal.status());
  }
});

test("prints and reopens valid saved canvases through the document header", async ({ page }) => {
  await mockCanvasDrafts(page);
  await page.addInitScript(() => {
    window.print = () => { document.documentElement.dataset.printRequested = "true"; };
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
  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  await actions.click();
  await expect(page.getByRole("menuitem", { name: "되돌리기", exact: true })).toBeDisabled();
  await expect(page.getByRole("menuitem", { name: "다시 실행", exact: true })).toBeDisabled();
  await page.getByRole("menuitem", { name: "PDF / 인쇄", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-print-requested", "true");
  await expect(actions).toBeFocused();
  await page.emulateMedia({ media: "print" });
  await expect(actions).toBeHidden();
  await expect(page.getByRole("heading", { name: "Panels 25", exact: true })).toBeVisible();
  await page.emulateMedia({ media: "screen" });

  const saved = page.getByRole("button", { name: "저장된 캔버스", exact: true });
  await saved.press("Enter");
  const menu = page.getByRole("menu", { name: "저장된 캔버스" });
  await expect(menu.getByRole("menuitemradio", { name: "Panels 25", exact: true })).toBeChecked();
  await expect(menu.getByRole("menuitemradio", { name: "Panels 101", exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(saved).toBeFocused();
  await saved.click();
  await menu.getByRole("menuitemradio", { name: "Panels 100", exact: true }).click();
  await expect(page).toHaveURL(/id=cap-100&thread=/);
  await expect(blocks).toHaveCount(100);
  await reloadAndOpenSavedCanvas(page);
  await expect(blocks).toHaveCount(100);
  await saved.click();
  await menu.getByRole("menuitem", { name: "캔버스 홈으로", exact: true }).click();
  await expect(page.getByRole("heading", { name: "분석을 한 캔버스에서." })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "저장된 캔버스" })).toBeFocused();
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
  await mockCanvasDrafts(page);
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
  await openSavedCanvas(page, "publisher");
  await page.getByRole("button", { name: "캔버스 작업", exact: true }).click();
  await page.getByRole("menuitem", { name: "공유", exact: true }).click();
  await expect(page.getByRole("heading", { name: "캔버스 공유", exact: true })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "제목", exact: true })).toBeFocused();
  await page.getByRole("button", { name: "취소", exact: true }).click();
  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(actions).toBeFocused();
  await actions.press("Enter");
  await page.getByRole("menuitem", { name: "공유", exact: true }).press("Enter");
  await page.getByRole("button", { name: "발행", exact: true }).click();
  const link = page.getByRole("textbox", { name: "공유 링크" });
  await expect(link).toBeVisible();
  const url = await link.inputValue();
  const visitor = await browser.newContext({ baseURL });
  try {
    const copy = await visitor.newPage();
    // Private drafts are stubbed; the public share API and both browsers are real.
    await mockCanvasDrafts(copy);
    await copy.goto(url);
    await expect(
      copy.getByText("발행 시점 실적", { exact: true }),
    ).toBeVisible();
    await copy.reload();
    await expect(copy).toHaveURL(url);
    await expect(copy.getByText("발행 시점 실적", { exact: true })).toBeVisible();
    await copy.getByRole("button", { name: "내 캔버스로 가져오기" }).click();
    await copy.getByRole("button", { name: "캔버스 작업", exact: true }).click();
    await expect(copy.getByRole("menuitem", { name: "공유", exact: true })).toBeEnabled();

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
    await reloadAndOpenSavedCanvas(copy);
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
  await mockCanvasDrafts(page);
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
  let finishQuery!: () => void;
  const waitingForQuery = new Promise<void>(resolve => { finishQuery = resolve; });
  await page.route("**/api/fastapi-langgraph/research-canvas/data/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/symbols")) return route.fulfill({ json: [] });
    const ticker = url.searchParams.get("ticker") ?? "";
    requests.push(ticker);
    if (ticker === "BASE") await waitingForQuery;
    return route.fulfill({ json: {
      source: ticker, rows: [{
        metric: "revenue", label: "검증 매출", value: 12, unit: "USD", periodEnd: "2025-06-30",
        form: "10-Q", filed: "2025-07-25", accession: "fixture",
      }],
    } });
  });
  await page.goto("/research-canvas");
  await openSavedCanvas(page, "share-queries");
  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  const menu = page.getByRole("menu", { name: "캔버스 작업", exact: true });
  const share = menu.getByRole("menuitem", { name: "공유", exact: true });
  try {
    await expect.poll(() => requests.includes("BASE")).toBe(true);
    await expect(actions).toBeEnabled();
    await actions.press("Enter");
    await expect(share).toBeDisabled();
    await expect(menu.getByRole("menuitem", { name: "PDF / 인쇄", exact: true })).toBeDisabled();
    await page.keyboard.press("Escape");
    await expect(menu).toBeHidden();
  } finally {
    finishQuery();
  }
  const company = page.getByRole("article", { name: "company", exact: true });
  await expect(company.locator(".research-canvas-source").filter({ hasText: /^BASE$/ })).toBeVisible();
  await expect(company.getByText("BASE", { exact: true })).toHaveCount(1);
  await expect(company.getByRole("row", { name: /검증 매출/ })).toContainText("12");
  await actions.press("Enter");
  await expect(share).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(actions).toBeFocused();

  for (const symbol of ["PRIVATE1", "NVDA"]) {
    const trigger = page.getByRole("button", { name: /^연결 종목(?: |$)/ });
    await expect(trigger).toBeEnabled();
    await trigger.press("Enter");
    const input = page.getByRole("dialog", { name: "연결 종목 설정" }).getByLabel("연결 종목", { exact: true });
    await expect(input).toBeFocused();
    await input.fill(symbol);
    await input.press("Enter");
    await expect(trigger).toHaveAccessibleName(`연결 종목 ${symbol}`);
    await expect(company.locator(".research-canvas-source").filter({ hasText: symbol })).toBeVisible();
    await expect(company.getByText(symbol, { exact: true })).toHaveCount(1);
  }
  await actions.click();
  await share.click();
  await page.getByRole("button", { name: "발행", exact: true }).click();
  const link = page.getByRole("textbox", { name: "공유 링크" });
  await expect(link).toBeVisible();
  const id = new URL(await link.inputValue()).searchParams.get("share");
  const response = await page.request.get(`/api/research-canvas/shares/${id}`);
  expect(response.ok()).toBe(true);
  const { snapshot } = await response.json();
  expect(snapshot).not.toHaveProperty("ticker");
  expect(snapshot.state.$ticker).toBe("NVDA");
  expect(Object.keys(snapshot.queryData).sort()).toEqual([
    'research_canvas_sec:{"ticker":"AMD"}',
    'research_canvas_sec:{"ticker":"NVDA"}',
  ]);
  expect(JSON.stringify(snapshot)).not.toContain("PRIVATE1");
  expect(snapshot.blocks.every((block: { program?: string }) => block.program === undefined)).toBe(true);

  await page.goto(`/research-canvas?share=${id}`);
  await expect(company.locator(".research-canvas-source").filter({ hasText: /^NVDA$/ })).toBeVisible();
  await expect(company.getByText("NVDA", { exact: true })).toHaveCount(1);
  await expect(company.getByRole("row", { name: /검증 매출/ })).toContainText("12");
  await expect(page.getByText("PRIVATE1", { exact: true })).toHaveCount(0);
});
