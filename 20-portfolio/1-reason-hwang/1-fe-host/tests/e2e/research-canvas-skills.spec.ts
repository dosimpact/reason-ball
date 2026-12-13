import { expect, test } from "./fixtures/canvas-session";
import { mockCanvasDrafts, type DraftRunInput } from "./fixtures/research-canvas-drafts";

test("composes one question with selected skills and clears them after the run", async ({ page }) => {
  const draft = await mockCanvasDrafts(page);
  await page.route("**/research-canvas/data/skills", route => route.fulfill({ json: [
    { id: "evidence-brief", label: "근거 브리핑", description: "결론과 출처를 연결합니다." },
    { id: "compare-scenarios", label: "시나리오 비교", description: "공통 기준으로 비교합니다." },
  ] }));
  await page.route("**/api/fastapi-langgraph/**/runs/stream", async route => {
    const thread = new URL(route.request().url()).pathname.split("/").at(-3)!;
    const { input } = route.request().postDataJSON() as { input: DraftRunInput & { skillIds?: string[] } };
    const answer = input.skillIds?.join(", ") ?? "선택한 스킬 없음";
    draft.commit(thread, input, answer);
    await route.fulfill({
      contentType: "text/event-stream",
      body: `event: custom\ndata: ${JSON.stringify({ type: "done", answer })}\n\n`,
    });
  });

  await page.goto("/research-canvas");
  const input = page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" });
  const openSkills = page.getByRole("button", { name: "스킬", exact: true });
  const picker = page.getByRole("dialog", { name: "리서치 스킬" });
  const tags = page.getByRole("list", { name: "선택한 스킬" });
  await input.fill("두 시나리오를 비교해 줘. ");
  await input.press("End");
  await input.press("/");
  await expect(picker.getByRole("button")).toHaveCount(2);
  await expect(picker.getByText("/evidence-brief", { exact: true })).toBeVisible();
  await expect(picker.getByText("결론과 출처를 연결합니다.", { exact: true })).toBeVisible();
  await expect(picker.getByRole("button", { name: "근거 브리핑" })).toHaveAccessibleDescription("결론과 출처를 연결합니다. /evidence-brief");
  await expect.poll(async () => {
    const menuBox = await picker.boundingBox();
    const inputBox = await input.boundingBox();
    return !!menuBox && !!inputBox && menuBox.y + menuBox.height <= inputBox.y;
  }).toBe(true);
  await expect(input).toBeFocused();
  await input.pressSequentially("BRI");
  await expect(picker.getByRole("button")).toHaveCount(1);
  await expect(picker.getByRole("button", { name: /근거 브리핑/ })).toBeVisible();
  await input.press("Enter");
  await expect(picker).toBeHidden();
  await expect(input).toBeFocused();
  await expect(input).toHaveValue("두 시나리오를 비교해 줘. ");
  await input.pressSequentially("Include costs.");
  await openSkills.click();
  await picker.getByRole("button", { name: /시나리오 비교/ }).click();
  await tags.getByRole("button", { name: "근거 브리핑 스킬 제거" }).click();
  await expect(tags.getByRole("button", { name: "시나리오 비교 스킬 제거" })).toBeVisible();
  await expect(input).toHaveValue("두 시나리오를 비교해 줘. Include costs.");
  await input.press("Enter");

  const chat = page.getByRole("log", { name: "질문 및 답변" });
  await expect(chat.getByText("compare-scenarios", { exact: true })).toBeVisible();
  await expect(tags).toHaveCount(0);
  const followUp = page.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  await followUp.fill("한 줄로 정리해 줘. /없는스킬");
  await expect(picker.getByText("검색 결과가 없습니다.")).toBeVisible();
  await followUp.press("Escape");
  await expect(picker).toBeHidden();
  await expect(followUp).toHaveValue("한 줄로 정리해 줘. /없는스킬");
  await followUp.fill("한 줄로 정리해 줘.");
  await followUp.press("Enter");
  await expect(chat.getByText("선택한 스킬 없음", { exact: true })).toBeVisible();
});
