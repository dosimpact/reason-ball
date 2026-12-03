import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { mockCanvasDrafts, reloadAndOpenSavedCanvas, type DraftRunInput } from "./fixtures/research-canvas-drafts";

const documentWithText = (text: string) => ({
  type: "doc" as const,
  content: [{ type: "paragraph" as const, content: [{ type: "text" as const, text }] }],
});

test("saves typing before an AI edit and publishes the saved document read-only", async ({ page }) => {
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
  const blockedWrite = new Promise<void>(resolve => { releaseWrite = resolve; });
  await page.route(`**/research-canvas/drafts/${threadId}`, async route => {
    if (route.request().method() === "PATCH") await blockedWrite;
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
  await expect(page.getByRole("button", { name: "인용하여 질문" })).toHaveCount(0);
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
  expect(reads).toEqual([{ revision: 3, document: documentWithText("첫 편집 다음 내용") }]);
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
