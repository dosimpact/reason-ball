import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { mockCanvasDrafts, reloadAndOpenSavedCanvas, type DraftRunInput } from "./fixtures/research-canvas-drafts";

const documentWithText = (text: string) => ({
  type: "doc" as const,
  content: [{ type: "paragraph" as const, content: [{ type: "text" as const, text }] }],
});

test("renders legacy Markdown rows as a table and saves a keyboard-created H1", async ({ page }) => {
  const threadId = randomUUID();
  const initial = {
    type: "doc",
    content: [
      { type: "heading", attrs: { level: 3 }, content: [{ type: "text", text: "실적 요약" }] },
      { type: "paragraph", content: [{ type: "text", text: "매출", marks: [{ type: "bold" }] }] },
      ...["| 회계연도 | 실적 |", "| --- | ---: |", "| 2026 | 215.94 |"]
        .map(row => documentWithText(row).content[0]),
      { type: "paragraph", content: [{ type: "text", text: "검토 메모" }] },
    ],
  };
  const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, `root = Col([memo])
$memo = ${JSON.stringify(initial)}
memo = RichTextEditor($memo, "분석 메모")`);
  const fixture = await mockCanvasDrafts(page, { initial: {
    ...snapshot, id: "heading-shortcut", threadId, title: "문서 검증", conversation: [],
  } });
  await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.goto(`/research-canvas?thread=${threadId}`);

  const editor = page.getByRole("textbox", { name: "분석 메모", exact: true });
  await expect(editor).toBeEditable();
  await expect(editor.getByRole("heading", { level: 3, name: "실적 요약" })).toBeVisible();
  await expect(editor.locator("strong")).toHaveText("매출");
  const table = editor.getByRole("table");
  await expect(table.getByRole("columnheader", { name: "회계연도" })).toBeVisible();
  await expect(table.getByRole("cell", { name: "215.94" })).toBeVisible();
  await expect(page.getByRole("group", { name: "문서 서식" })).toHaveCount(0);

  await editor.getByText("검토 메모", { exact: true }).click();
  await editor.press("End");
  await editor.press("Enter");
  await editor.pressSequentially("# 새 제목");
  const heading = editor.getByRole("heading", { level: 1, name: "새 제목" });
  await expect(heading).toBeVisible();
  await expect.poll(() => fixture.drafts.get(threadId)?.document.state?.$memo).toEqual({
    type: "doc",
    content: [
      ...initial.content.slice(0, 2),
      { type: "table", content: [
        { type: "tableRow", content: ["회계연도", "실적"]
          .map(cell => ({ type: "tableHeader", content: documentWithText(cell).content })) },
        { type: "tableRow", content: ["2026", "215.94"]
          .map(cell => ({ type: "tableCell", content: documentWithText(cell).content })) },
      ] },
      initial.content.at(-1),
      { type: "heading", attrs: { level: 1 }, content: [{ type: "text", text: "새 제목" }] },
    ],
  });
  await reloadAndOpenSavedCanvas(page);
  await expect(heading).toBeVisible();
  await expect(table.getByRole("cell", { name: "215.94" })).toBeVisible();
  await expect(editor.locator("strong")).toHaveText("매출");

  await heading.click();
  await editor.press("End");
  for (const [shortcut, level, title] of [["##", 2, "두 번째 제목"], ["###", 3, "세 번째 제목"]] as const) {
    await editor.press("Enter");
    await editor.pressSequentially(`${shortcut} ${title}`);
    await expect(editor.getByRole("heading", { level, name: title })).toBeVisible();
  }
  await editor.press("Enter");
  await editor.pressSequentially("**굵게**");
  const bold = editor.locator("strong").filter({ hasText: "굵게" });
  await expect(bold).toBeVisible();
  await editor.press("ControlOrMeta+z");
  await expect(bold).toHaveCount(0);
});

test("retries the latest typing before an AI edit and publishes the saved document read-only", async ({ page }) => {
  const threadId = randomUUID();
  const label = "분석 메모";
  const editorDeclaration = `memo = RichTextEditor($memo, "${label}")`;
  const program = `root = Col([memo, other])
$memo = ${JSON.stringify(documentWithText("초기 메모"))}
$other = "유지할 값"
${editorDeclaration}
other = Card([Text($other)])`;
  const snapshot = indexCanvasProgram({ ticker: "", blocks: [], state: { $other: "유지할 값" } }, program);
  const id = snapshot.blocks.find(block => block.declaration === "memo")!.id;
  const fixture = await mockCanvasDrafts(page, { initial: {
    ...snapshot, id: "rich-text-document", threadId, title: "문서 검증 캔버스", conversation: [],
  } });

  let releaseWrite!: () => void;
  let firstAttempt = true;
  const blockedWrite = new Promise<void>(resolve => { releaseWrite = resolve; });
  await page.route(`**/research-canvas/drafts/${threadId}`, async route => {
    if (route.request().method() === "PATCH" && firstAttempt) {
      firstAttempt = false;
      await blockedWrite;
      return route.fulfill({ status: 503, json: { detail: "temporary save failure" } });
    }
    await route.fallback();
  });
  await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  const reads: { revision: number; document: unknown }[] = [];
  await page.route(`**/threads/${threadId}/runs/stream`, async route => {
    const { input } = route.request().postDataJSON() as { input: DraftRunInput };
    reads.push({ revision: input.expectedRevision, document: fixture.drafts.get(threadId)?.document.state?.$memo });
    const patch = { type: "patch" as const, selectedIds: [id], program: editorDeclaration, state: { $memo: documentWithText("AI 수정") } };
    fixture.commit(threadId, input, "메모를 수정했습니다.", { patches: [patch] });
    const events = [
      ["metadata", { run_id: randomUUID() }],
      ["custom", patch],
      ["custom", { type: "done", answer: "메모를 수정했습니다." }],
    ];
    await route.fulfill({
      contentType: "text/event-stream",
      body: events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(""),
    });
  });

  await page.goto(`/research-canvas?thread=${threadId}`);
  const editor = page.getByRole("textbox", { name: label, exact: true });
  await expect(editor).toBeEditable();
  await expect(editor).toHaveText("초기 메모");
  await expect(page.getByRole("button", { name: "캔버스 작업", exact: true })).toBeEnabled();
  await editor.click();
  await editor.press("Shift+End");
  await expect(page.getByRole("button", { name: "질문에 인용 추가" })).toHaveCount(0);
  await expect(page.getByRole("list", { name: "참조 블록" })).toHaveCount(0);

  const firstWrite = page.waitForRequest(request => request.method() === "PATCH" && request.url().endsWith(`/drafts/${threadId}`));
  try {
    await page.getByRole("button", { name: label, exact: true }).click();
    await editor.fill("첫 편집");
    await firstWrite;
    await expect(editor).toBeFocused();
    await editor.press("End");
    await editor.pressSequentially(" 다음 내용");
    await expect(editor).toHaveText("첫 편집 다음 내용");
    await page.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill("선택한 메모를 정리해 줘");
    await page.getByRole("button", { name: "보내기" }).click();
    expect(reads).toHaveLength(0);
  } finally {
    releaseWrite();
  }

  await expect(editor).toHaveText("AI 수정");
  expect(reads).toEqual([{ revision: 2, document: documentWithText("첫 편집 다음 내용") }]);
  expect(fixture.writes.map(write => write.expectedRevision)).toEqual([1]);
  expect(fixture.drafts.get(threadId)?.document.state?.$other).toBe("유지할 값");
  expect(fixture.drafts.get(threadId)?.document.blocks.some(block => block.id === id)).toBeTruthy();
  await reloadAndOpenSavedCanvas(page);
  await expect(editor).toHaveText("AI 수정");

  await page.getByRole("button", { name: "캔버스 작업", exact: true }).click();
  await page.getByRole("menuitem", { name: "공유", exact: true }).click();
  await page.getByRole("button", { name: "발행", exact: true }).click();
  const shareLink = page.getByRole("textbox", { name: "공유 링크" });
  await expect(shareLink).toBeVisible();
  await page.goto(await shareLink.inputValue());
  await expect(editor).toHaveText("AI 수정");
  await expect(editor).toHaveAttribute("contenteditable", "false");
  await expect(page.getByRole("group", { name: "문서 서식" })).toHaveCount(0);
});

test("undo and redo preserve saved typing and the publication omits the deleted memo", async ({ page }) => {
  const threadId = randomUUID();
  const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, `root = Col([memo, privateMemo, card])
$memo = ${JSON.stringify(documentWithText("초기 메모"))}
$private = ${JSON.stringify(documentWithText("삭제할 비공개 초안"))}
$shared = "함께 쓰는 값"
memo = RichTextEditor($memo, "편집 메모")
privateMemo = Card([RichTextEditor($private, "비공개 초안"), Text($shared)])
card = Card([Title("고정 카드"), Text($shared)])`);
  const fixture = await mockCanvasDrafts(page, { initial: {
    ...snapshot, id: "rich-text-history", threadId, title: "메모 이력", conversation: [],
  } });
  await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.goto(`/research-canvas?thread=${threadId}`);

  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  const editor = page.getByRole("textbox", { name: "편집 메모", exact: true });
  const card = page.getByRole("article", { name: "고정 카드", exact: true });
  const handle = card.getByRole("button", { name: "고정 카드 이동", exact: true });
  await expect(actions).toBeEnabled();
  await card.hover();
  await card.getByRole("button", { name: "고정", exact: true }).click();
  await expect(handle).toBeDisabled();
  await expect(editor).toBeEditable();

  for (const [command, memo, pinned] of [
    ["되돌리기", "고정 이후에 쓴 메모", false],
    ["다시 실행", "되돌리기 이후에 쓴 메모", true],
  ] as const) {
    await editor.fill(memo);
    await expect.poll(() => fixture.drafts.get(threadId)?.document.state?.$memo).toEqual(documentWithText(memo));
    await expect(actions).toBeEnabled();
    await actions.click();
    await page.getByRole("menuitem", { name: command, exact: true }).click();
    if (pinned) await expect(handle).toBeDisabled();
    else await expect(handle).toBeEnabled();
    await expect(editor).toHaveText(memo);
    expect(fixture.drafts.get(threadId)?.document.state?.$memo).toEqual(documentWithText(memo));
  }

  const privateEditor = page.getByRole("textbox", { name: "비공개 초안", exact: true });
  await privateEditor.fill("삭제할 비공개 편집 내용");
  await expect(actions).toBeEnabled();
  const privateCard = page.getByRole("article", { name: "분석 카드", exact: true });
  await privateCard.hover();
  await privateCard.getByRole("group", { name: "분석 카드 블록 도구", exact: true }).getByRole("button", { name: "분석 카드 삭제", exact: true }).click();
  await expect(privateEditor).toHaveCount(0);
  await expect(actions).toBeEnabled();
  await actions.click();
  await page.getByRole("menuitem", { name: "공유", exact: true }).click();
  await page.getByRole("button", { name: "발행", exact: true }).click();
  const shareLink = page.getByRole("textbox", { name: "공유 링크" });
  await expect(shareLink).toBeVisible();
  const shareUrl = await shareLink.inputValue();
  const shareId = new URL(shareUrl).searchParams.get("share");
  const response = await page.request.get(`/api/research-canvas/shares/${shareId}`);
  const published = (await response.json()).snapshot;
  expect(JSON.stringify(published)).not.toMatch(/privateMemo|\$private|삭제할 비공개/);
  expect(published.program).toContain('$shared = "함께 쓰는 값"');
  expect(published.state.$memo).toEqual(documentWithText("되돌리기 이후에 쓴 메모"));
  await page.goto(shareUrl);
  await expect(editor).toHaveText("되돌리기 이후에 쓴 메모");
  await expect(editor).toHaveAttribute("contenteditable", "false");
  await expect(privateEditor).toHaveCount(0);
});

for (const disposition of ["lost response", "concurrent change"] as const) {
  test(`maintains the latest local memo after a CAS conflict caused by a ${disposition}`, async ({ page }) => {
    const threadId = randomUUID();
    const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, `root = Col([memo])
$memo = ${JSON.stringify(documentWithText("원래 메모"))}
memo = RichTextEditor($memo, "편집 메모")`);
    const fixture = await mockCanvasDrafts(page, { initial: {
      ...snapshot, id: "rich-text-cas", threadId, title: "메모 충돌", conversation: [],
    } });
    await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
    let releaseWrite!: () => void;
    const blockedWrite = new Promise<void>(resolve => { releaseWrite = resolve; });
    let interceptFirst = true;
    await page.route(`**/research-canvas/drafts/${threadId}`, async route => {
      if (route.request().method() !== "PATCH" || !interceptFirst) return route.fallback();
      interceptFirst = false;
      const current = fixture.drafts.get(threadId)!;
      const attempted = route.request().postDataJSON().changes.state;
      fixture.drafts.set(threadId, {
        revision: current.revision + 1,
        document: {
          ...current.document,
          state: disposition === "lost response" ? attempted : { $memo: documentWithText("다른 탭의 메모") },
        },
      });
      await blockedWrite;
      return route.abort("connectionreset");
    });
    await page.goto(`/research-canvas?thread=${threadId}`);
    const editor = page.getByRole("textbox", { name: "편집 메모", exact: true });
    await expect(editor).toBeEditable();
    const firstWrite = page.waitForRequest(request => request.method() === "PATCH" && request.url().endsWith(`/drafts/${threadId}`));
    try {
      await editor.fill("첫 편집");
      await firstWrite;
      await editor.fill("로컬의 최신 메모");
      expect(await page.evaluate(() => window.dispatchEvent(new Event("beforeunload", { cancelable: true })))).toBe(false);
    } finally {
      releaseWrite();
    }
    const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
    if (disposition === "lost response") {
      await expect(actions).toBeEnabled();
      expect(fixture.writes.map(write => write.expectedRevision)).toEqual([1, 2]);
      expect(fixture.drafts.get(threadId)?.document.state?.$memo).toEqual(documentWithText("로컬의 최신 메모"));
      await expect(editor).toHaveText("로컬의 최신 메모");
      expect(await page.evaluate(() => window.dispatchEvent(new Event("beforeunload", { cancelable: true })))).toBe(true);
    } else {
      const discard = page.getByRole("button", { name: "편집을 버리고 서버 작업본 불러오기" });
      await expect(discard).toBeVisible();
      const conflict = page.getByRole("region", { name: "작업본 저장 충돌" });
      await expect(conflict.getByText("내가 바꾼 블록 · 편집 메모")).toBeVisible();
      await expect(conflict.getByText("서버에서 바뀐 블록 · 편집 메모")).toBeVisible();
      await page.evaluate(() => {
        Object.defineProperty(navigator.clipboard, "writeText", {
          value: (text: string) => Promise.resolve(sessionStorage.setItem("copied-local-edit", text)),
          configurable: true,
        });
      });
      await conflict.getByRole("button", { name: "내 편집 복사" }).click();
      await expect(conflict.getByRole("status")).toHaveText("내 편집 내용을 복사했습니다.");
      const copied = await page.evaluate(() => sessionStorage.getItem("copied-local-edit"));
      expect(copied).toContain("편집 메모\n로컬의 최신 메모");
      expect(JSON.parse(copied!.split("편집 데이터 (JSON)\n")[1]).state.$memo).toEqual(documentWithText("로컬의 최신 메모"));
      await expect(page.getByRole("button", { name: "라이브러리", exact: true })).toBeDisabled();
      await expect(page.getByRole("button", { name: "새 캔버스", exact: true })).toBeDisabled();
      expect(await page.evaluate(() => window.dispatchEvent(new Event("beforeunload", { cancelable: true })))).toBe(false);
      await expect(editor).toHaveText("로컬의 최신 메모");
      const runs: string[] = [];
      await page.route(`**/threads/${threadId}/runs/stream`, route => {
        runs.push(route.request().url());
        return route.abort();
      });
      await page.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill("이 메모를 요약해 줘");
      await expect(page.getByRole("button", { name: "보내기" })).toBeDisabled();
      await page.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).press("Enter");
      expect(runs).toHaveLength(0);
      expect(fixture.writes.map(write => write.expectedRevision)).toEqual([1]);
      await discard.click();
      await expect(editor).toHaveText("다른 탭의 메모");
      await expect(actions).toBeEnabled();
    }
  });
}

test("keeps pending edits and disables sending until a failed save is retried", async ({ page }) => {
  const threadId = randomUUID();
  const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, `root = Col([memo])
$memo = ${JSON.stringify(documentWithText("원래 메모"))}
memo = RichTextEditor($memo, "편집 메모")`);
  const fixture = await mockCanvasDrafts(page, { initial: {
    ...snapshot, id: "rich-text-retry", threadId, title: "메모 저장 재시도", conversation: [],
  } });
  await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  let fail = true;
  await page.route(`**/research-canvas/drafts/${threadId}`, route =>
    fail && route.request().method() === "PATCH"
      ? route.fulfill({ status: 503, json: { detail: "temporary save failure" } })
      : route.fallback());
  await page.goto(`/research-canvas?thread=${threadId}`);

  const editor = page.getByRole("textbox", { name: "편집 메모", exact: true });
  await editor.fill("아직 저장되지 않은 메모");
  const retry = page.getByRole("button", { name: "저장 다시 시도" });
  await expect(retry).toBeVisible();
  await expect(editor).toHaveText("아직 저장되지 않은 메모");
  await page.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill("이 메모를 요약해 줘");
  const send = page.getByRole("button", { name: "보내기" });
  await expect(send).toBeDisabled();
  await expect(page.getByRole("button", { name: "라이브러리", exact: true })).toBeDisabled();

  fail = false;
  await retry.click();
  await expect(send).toBeEnabled();
  expect(fixture.drafts.get(threadId)?.document.state?.$memo).toEqual(documentWithText("아직 저장되지 않은 메모"));
});
