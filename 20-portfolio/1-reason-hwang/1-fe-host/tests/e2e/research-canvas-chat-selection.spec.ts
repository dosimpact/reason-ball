import { expect, test } from "@playwright/test";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import type { ResearchCanvas } from "../../src/_pages/research-canvas/model/research-canvas";

test("removing the active chat reference sends inline additions to the canvas root", async ({ page }) => {
  const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  const parentTitle = "시장 분석";
  const inlineTitle = "추가 해석";
  const canvasProgram = [
    "root = Col([analysis])",
    `analysis = Card([Title("${parentTitle}"), Text("기존 분석")])`,
  ].join("\n");
  const inlineChatProgram = [
    "root = Col([note])",
    `note = Card([Title("${inlineTitle}"), Text("인라인 분석")])`,
  ].join("\n");
  const indexed = indexCanvasProgram({ ticker: "", blocks: [] }, canvasProgram);
  const [parent] = indexed.blocks;
  const initial: ResearchCanvas = {
    ...indexed, id: "chat-selection", threadId, title: "분석 초안",
    conversation: [{
      id: "existing-turn",
      question: "분석을 더 설명해 줘",
      answer: "추가 분석입니다.",
      inlineChatProgram,
      selectedBlocks: [{ id: parent.id, title: parentTitle }],
    }],
  };
  let draft = { document: initial, revision: 1 };
  await page.route(`**/api/fastapi-langgraph/research-canvas/drafts/${threadId}`, route => {
    if (route.request().method() === "PATCH") {
      const { changes } = route.request().postDataJSON() as { changes: Partial<ResearchCanvas> };
      draft = { document: { ...draft.document, ...changes }, revision: draft.revision + 1 };
    }
    return route.fulfill({ json: draft });
  });
  await page.addInitScript(document => {
    localStorage.setItem("research-canvas-v1", JSON.stringify([document]));
  }, initial);
  await page.goto(`/research-canvas?id=${initial.id}`);

  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const log = chat.getByRole("log", { name: "질문 및 답변" });
  const historyReference = log.getByRole("list", { name: "참조 블록" }).getByRole("listitem");
  const block = canvas.getByRole("button", { name: parentTitle, exact: true });
  const composer = chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  const removeReference = chat.getByRole("button", { name: `${parentTitle} 선택 해제`, exact: true });

  await block.click();
  await expect(block).toHaveAttribute("aria-pressed", "true");
  await expect(chat.getByText(`추가 위치 · ${parentTitle}`, { exact: true })).toBeVisible();
  await composer.fill("작성 중인 질문");
  await removeReference.press("Enter");

  await expect(removeReference).toHaveCount(0);
  await expect(block).toHaveAttribute("aria-pressed", "false");
  await expect(composer).toBeFocused();
  await expect(composer).toHaveValue("작성 중인 질문");
  await expect(chat.getByText("전체 캔버스", { exact: true })).toBeVisible();
  await expect(historyReference).toHaveText(parentTitle);
  await expect(chat.getByText("추가 위치 · 캔버스 최상위", { exact: true })).toBeVisible();

  const inline = chat.getByRole("region", { name: inlineTitle, exact: true });
  await inline.getByRole("button", { name: "캔버스에 추가", exact: true }).click();
  const added = canvas.getByRole("article", { name: inlineTitle, exact: true });
  await expect(added).toBeVisible();
  await expect(added).not.toHaveAttribute("data-parent-id");
});
