import { expect, test } from "@playwright/test";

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
