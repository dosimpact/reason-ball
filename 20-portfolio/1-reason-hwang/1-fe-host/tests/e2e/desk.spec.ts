import { expect, test, type Page } from "@playwright/test";

const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const question = "AAPL 분기 매출을 비교해 줘";
const editQuestion = "선택한 표 두 개에 비교 기준을 표시해 줘";
const titles = ["분기 매출", "공시 비교"];
const secBlock = (id: string, title: string, edited = false) => ({
  id,
  title,
  program: [
    '$ticker = "AAPL"',
    'report = Query("desk_sec", {ticker:$ticker}, {rows:[]})',
    `root = Col([DeskData("sec",report)${edited ? ', Text("수정된 비교 기준")' : ""}])`,
  ].join("\n"),
  query: { type: "sec", ticker: "AAPL" },
});
const searchBlock = {
  id: "symbol-control",
  title: "분석 대상",
  program: '$ticker = "AAPL"\nroot = Col([SymbolSearch($ticker, [])])',
};

function installFixture(page: Page) {
  let threadCreations = 0;
  const tickerRequests: string[] = [];
  const runs: { input: { question: string; blocks: { id: string; title: string }[] | null }; assistant_id: string }[] = [];
  let finishEdit!: () => void;
  const waitingForEdit = new Promise<void>(resolve => { finishEdit = resolve; });

  const ready = page.route("**/api/fastapi-langgraph/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/threads")) {
      threadCreations++;
      return route.fulfill({ json: { thread_id: threadId } });
    }
    if (url.pathname.endsWith("/runs/stream")) {
      const request = route.request().postDataJSON() as (typeof runs)[number];
      runs.push(request);
      const editing = request.input.blocks !== null;
      if (editing) await waitingForEdit;
      const blocks = request.input.blocks
        ? request.input.blocks.map(block => secBlock(block.id, block.title, true))
        : [...titles.map((title, index) => secBlock(`sec-${index}`, title)), searchBlock];
      const events: [string, unknown][] = [
        ["metadata", { run_id: `desk-fixture-${runs.length}` }],
        ["custom", { type: "status", message: "공시를 확인했습니다." }],
        ...blocks.map((block): [string, unknown] => ["custom", { type: "block", block }]),
        ["custom", { type: "done", answer: editing ? "두 표를 수정했습니다." : "공시 표 두 개를 준비했습니다." }],
      ];
      return route.fulfill({
        contentType: "text/event-stream",
        body: events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(""),
      });
    }
    if (url.pathname.endsWith("/desk/data/symbols")) {
      const match = url.searchParams.get("q")?.toLowerCase();
      return route.fulfill({ json: match === "nvidia" ? [{ ticker: "NVDA", name: "NVIDIA" }] : [] });
    }
    if (url.pathname.endsWith("/desk/data/sec")) {
      const ticker = url.searchParams.get("ticker") ?? "";
      tickerRequests.push(ticker);
      return route.fulfill({ json: {
        source: "SEC EDGAR",
        asOf: "2026-02-21",
        rows: [{
          metric: "revenue", label: `${ticker} 매출`, periodEnd: "2026-01-31", filed: "2026-02-21",
          value: ticker === "NVDA" ? 211 : 120, unit: "USD", form: "10-Q", accession: "fixture",
        }],
      } });
    }
    return route.fulfill({ status: 404, json: { detail: url.pathname } });
  });

  return { ready, finishEdit, runs, tickerRequests, threadCreations: () => threadCreations };
}

test("Desk creates, edits two selected blocks atomically, switches ticker and refreshes on reopen", async ({ page }) => {
  const fixture = installFixture(page);
  await fixture.ready;
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto("/desk");
  await expect(page.getByRole("heading", { name: "분석을 한 Desk에서." })).toBeVisible();
  await page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" }).fill(question);
  await page.getByRole("button", { name: "Desk 만들기" }).click();
  await expect(page.getByRole("heading", { name: question })).toBeVisible();
  await expect(page.getByText("AAPL 매출", { exact: true })).toHaveCount(2);
  await expect(page.getByText("SEC EDGAR · 기준일 2026-02-21", { exact: true })).toHaveCount(2);

  const first = page.getByRole("button", { name: titles[0], exact: true });
  const second = page.getByRole("button", { name: titles[1], exact: true });
  const pin = page.getByRole("article").filter({ has: first }).getByRole("button", { name: "고정", exact: true });
  await pin.click();
  await first.click();
  await second.click({ modifiers: ["Shift"] });
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(second).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("textbox", { name: "선택한 블록 2개 수정" }).fill(editQuestion);
  await page.getByRole("button", { name: "선택 블록 수정" }).click();
  try {
    await expect(page.getByText("선택한 블록을 편집하고 있습니다…")).toBeVisible();
    await expect(first).toBeDisabled();
    await expect(page.getByRole("button", { name: "되돌리기", exact: true })).toBeDisabled();
    await expect(page.getByLabel("연결 종목")).toBeDisabled();
    await expect.poll(() => fixture.runs.length).toBe(2);
    const submitted = fixture.runs[1].input;
    expect(submitted.question).toBe(editQuestion);
    expect(submitted.blocks?.map(block => block.title)).toEqual(titles);
    expect(new Set(submitted.blocks?.map(block => block.id)).size).toBe(2);
    expect(submitted.blocks?.map(block => block.id)).not.toContain("sec-0");
  } finally {
    fixture.finishEdit();
  }

  const edited = page.getByText("수정된 비교 기준", { exact: true });
  await expect(edited).toHaveCount(2);
  await expect(page.getByRole("button", { name: "고정 해제", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "되돌리기", exact: true }).click();
  await expect(edited).toHaveCount(0);
  await expect(page.getByText("AAPL 매출", { exact: true })).toHaveCount(2);
  await page.getByRole("button", { name: "다시 실행", exact: true }).click();
  await expect(edited).toHaveCount(2);

  await page.getByRole("textbox", { name: "종목 검색", exact: true }).fill("Nvidia");
  await page.getByRole("button", { name: "NVDA · NVIDIA" }).click();
  await expect(page.getByText("현재 NVDA", { exact: true })).toBeVisible();
  await expect(page.getByText("NVDA 매출", { exact: true })).toHaveCount(2);
  const fetched = fixture.tickerRequests.filter(ticker => ticker === "NVDA").length;
  expect(fetched).toBeGreaterThanOrEqual(2);

  const deskUrl = page.url();
  await page.getByRole("button", { name: "새 Desk" }).click();
  await expect(page.getByRole("heading", { name: "분석을 한 Desk에서." })).toBeVisible();
  await page.getByRole("combobox", { name: "저장된 Desk" }).selectOption({ label: question });
  await expect(page).toHaveURL(deskUrl);
  await expect(edited).toHaveCount(2);
  await expect(page.getByText("현재 NVDA", { exact: true })).toBeVisible();
  await expect(page.getByText("NVDA 매출", { exact: true })).toHaveCount(2);
  await expect.poll(() => fixture.tickerRequests.filter(ticker => ticker === "NVDA").length).toBeGreaterThanOrEqual(fetched + 2);
  expect(fixture.threadCreations()).toBe(1);

  await page.reload();
  await expect(page.getByRole("heading", { name: question })).toBeVisible();
  await expect(page.getByText("NVDA 매출", { exact: true })).toHaveCount(2);
  await expect(edited).toHaveCount(2);
});
