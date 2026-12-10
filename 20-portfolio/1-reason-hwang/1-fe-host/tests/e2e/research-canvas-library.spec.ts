import { expect, test } from "@playwright/test";

const listing = {
  id: "example",
  title: "공유 테스트 캔버스",
  topic: "시장 분석",
  listed: true,
  imports: 0,
  updatedAt: "2026-12-03T00:00:00Z",
};

test("library hides stale results and clears a search failure after recovery", async ({ page }) => {
  let releaseFailure!: () => void;
  const pendingFailure = new Promise<void>(resolve => { releaseFailure = resolve; });
  await page.route("**/api/research-canvas/shares?**", async route => {
    const query = new URL(route.request().url()).searchParams.get("q");
    if (query === "temporary failure") {
      await pendingFailure;
      return route.fulfill({ status: 503, json: {} });
    }
    return route.fulfill({ json: { items: query ? [] : [listing] } });
  });
  await page.goto("/research-canvas");
  await page.getByRole("navigation", { name: "리서치 캔버스 메뉴" }).getByRole("button", { name: "라이브러리" }).click();
  const library = page.getByRole("region", { name: "캔버스 라이브러리" });
  const result = library.getByRole("heading", { name: listing.title });
  const query = library.getByRole("textbox", { name: "제목 검색" });
  try {
    await expect(result).toBeVisible();
    await query.fill("temporary failure");
    await expect(library.getByRole("status")).toHaveText("캔버스를 찾고 있습니다…");
    await expect(result).toBeHidden();
    await expect(library.getByRole("button", { name: "내 캔버스로 가져오기" })).toBeHidden();
  } finally {
    releaseFailure();
  }
  await expect(library.getByRole("alert")).toContainText("503");
  await expect(result).toBeHidden();
  await expect(library.getByText("검색 조건에 맞는 캔버스가 없습니다.")).toBeHidden();

  await query.fill("no matches");
  await expect(library.getByText("검색 조건에 맞는 캔버스가 없습니다.")).toBeVisible();
  await expect(library.getByRole("alert")).toBeHidden();
  await query.clear();
  await expect(result).toBeVisible();
});

test("the share editor closes when leaving the owned library view", async ({ page }) => {
  await page.route("**/api/research-canvas/shares?**", route => route.fulfill({ json: { items: [] } }));
  await page.addInitScript(item => {
    localStorage.setItem("research-canvas-owners-v1", JSON.stringify([{ ...item, ownerToken: "test-token" }]));
  }, listing);
  await page.goto("/research-canvas");
  await page.getByRole("navigation", { name: "리서치 캔버스 메뉴" }).getByRole("button", { name: "라이브러리" }).click();
  const library = page.getByRole("region", { name: "캔버스 라이브러리" });
  const publicTab = library.getByRole("button", { name: "공개 캔버스" });
  await expect(publicTab).toHaveAttribute("aria-pressed", "true");
  await expect(library.getByRole("status")).toHaveText("아직 공개된 캔버스가 없습니다.");
  const ownedTab = library.getByRole("button", { name: "내가 공유한 캔버스" });
  await ownedTab.click();
  await expect(ownedTab).toHaveAttribute("aria-pressed", "true");
  await library.getByRole("button", { name: "관리" }).click();
  const editor = library.getByRole("heading", { name: "공유 설정" });
  await expect(editor).toBeVisible();
  await publicTab.click();
  await expect(editor).toBeHidden();
  await ownedTab.click();
  await expect(editor).toBeHidden();
  await expect(library.getByRole("button", { name: "관리" })).toBeVisible();
});

test("long library titles wrap without widening a mobile page", async ({ page }) => {
  const title = "W".repeat(120);
  await page.setViewportSize({ width: 320, height: 720 });
  await page.route("**/api/research-canvas/shares?**", route => route.fulfill({ json: { items: [{ ...listing, title }] } }));
  await page.goto("/research-canvas");
  await page.getByRole("navigation", { name: "리서치 캔버스 메뉴" }).getByRole("button", { name: "라이브러리" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await expect(page.getByRole("button", { name: "미리 보기" })).toBeInViewport();
});

test("returning to the workspace cancels a pending library preview", async ({ page }) => {
  const { promise: pending, resolve: release } = Promise.withResolvers<void>();
  const { promise: replied, resolve: finish } = Promise.withResolvers<void>();
  await page.route("**/api/research-canvas/shares?**", route => route.fulfill({ json: { items: [listing] } }));
  await page.route(`**/api/research-canvas/shares/${listing.id}`, async route => {
    await pending;
    try { await route.fulfill({ json: { ...listing, snapshot: { ticker: "", blocks: [] } } }); }
    finally { finish(); }
  });
  await page.goto("/research-canvas");
  const nav = page.getByRole("navigation", { name: "리서치 캔버스 메뉴" });
  await nav.getByRole("button", { name: "라이브러리" }).click();
  const request = page.waitForRequest(req => new URL(req.url()).pathname.endsWith(`/shares/${listing.id}`));
  const cancelled = page.waitForEvent("requestfailed", {
    predicate: req => new URL(req.url()).pathname.endsWith(`/shares/${listing.id}`), timeout: 5000,
  });
  try {
    await page.getByRole("button", { name: "미리 보기" }).click();
    await request;
    await nav.getByRole("button", { name: "내 캔버스" }).click();
    await cancelled;
  } finally {
    release();
  }
  await replied;
  await expect(page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" })).toBeVisible();
  await expect(page).not.toHaveURL(/share=/);
});

test("returning from a preview restores the library filters, scroll, and focus", async ({ page }) => {
  const items = Array.from({ length: 30 }, (_, index) => ({
    ...listing, id: `example-${index}`, title: `${listing.title} ${index}`,
  }));
  const target = items[23];
  await page.route("**/api/research-canvas/shares?**", route => route.fulfill({ json: { items } }));
  await page.route(`**/api/research-canvas/shares/${target.id}`, route => route.fulfill({
    json: { ...target, snapshot: { ticker: "", blocks: [] } },
  }));
  await page.goto("/research-canvas");
  await page.getByRole("navigation", { name: "리서치 캔버스 메뉴" }).getByRole("button", { name: "라이브러리" }).click();
  const library = page.getByRole("region", { name: "캔버스 라이브러리" });
  const search = library.getByRole("textbox", { name: "제목 검색" });
  const topic = library.getByRole("textbox", { name: "주제" });
  const kind = library.getByRole("combobox", { name: "종류" });
  const sort = library.getByRole("combobox", { name: "정렬" });
  await search.fill("공유 테스트");
  await topic.fill("시장 분석");
  await kind.selectOption("price");
  await sort.selectOption("popular");
  const result = library.getByRole("article").filter({ has: page.getByRole("heading", { name: target.title, exact: true }) });
  const preview = result.getByRole("button", { name: "미리 보기" });
  await preview.scrollIntoViewIfNeeded();
  const scrollY = await page.evaluate(() => window.scrollY);
  expect(scrollY).toBeGreaterThan(0);

  await preview.click();
  await expect(page).toHaveURL(new RegExp(`share=${target.id}`));
  await expect(page.getByRole("heading", { name: target.title, exact: true })).toBeFocused();
  await page.goBack();
  await expect(search).toHaveValue("공유 테스트");
  await expect(topic).toHaveValue("시장 분석");
  await expect(kind).toHaveValue("price");
  await expect(sort).toHaveValue("popular");
  await expect(preview).toBeFocused();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(scrollY);

  await page.goForward();
  await expect(page.getByRole("button", { name: "라이브러리로 돌아가기" })).toBeVisible();
  await page.getByRole("button", { name: "라이브러리로 돌아가기" }).click();
  await expect(preview).toBeFocused();
});
