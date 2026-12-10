import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, within } from "storybook/test";

import { Button } from "@/shared/ui/button";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { Textarea } from "@/shared/ui/textarea";
import { ResearchCanvasHome } from "./ResearchCanvasHome";
import "./research-canvas.css";

const meta = {
  title: "Research Canvas/Home",
  component: ResearchCanvasHome,
  parameters: { layout: "fullscreen" },
  decorators: [Story => (
    <div className="research-canvas-shell research-canvas-shell-landing"><Story /></div>
  )],
  args: {
    disabled: false,
    onFillQuestion: fn(),
    composer: (
      <form className="research-canvas-composer" onSubmit={event => event.preventDefault()}>
        <label htmlFor="research-canvas-question">어떤 분석을 시작할까요?</label>
        <Textarea id="research-canvas-question" />
        <div className="research-canvas-composer-footer"><Button type="submit">캔버스 만들기</Button></div>
      </form>
    ),
  },
} satisfies Meta<typeof ResearchCanvasHome>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Workspace: Story = {
  play: async ({ canvasElement, args, userEvent }) => {
    const canvas = within(canvasElement);
    const home = canvas.getByRole("region", { name: "분석을 한 캔버스에서." });
    const title = canvas.getByRole("heading", { name: "분석을 한 캔버스에서." });
    const compact = home.clientWidth <= 43 * 16;
    await expect(title).toHaveStyle({ fontSize: compact ? "26px" : "32px" });
    await expect(canvas.getByRole("textbox", { name: "어떤 분석을 시작할까요?" })).toBeVisible();
    const starters = within(canvas.getByRole("region", { name: "시작 질문" }));
    const representative = within(starters.getByRole("list", { name: "대표 질문" }));
    await expect(representative.getAllByRole("button")).toHaveLength(3);
    const topicSection = canvas.getByRole("region", { name: "주제별 캔버스" });
    await expect(topicSection).not.toBeVisible();
    const moreQuestions = starters.getByText("시작 질문 더 보기", { selector: "summary" });
    const topicToggle = starters.getByText("주제별 캔버스", { selector: "summary" });
    topicToggle.focus();
    await userEvent.keyboard("{Enter}");
    await expect(moreQuestions.closest("details")!.open).toBe(false);
    const topics = within(topicSection);
    await expect(topics.getAllByRole("button")).toHaveLength(7);
    await userEvent.click(topics.getByRole("button", { name: /^글로벌 유동성 대시보드 예제.*질문에 넣기$/ }));
    await expect(args.onFillQuestion).toHaveBeenCalledWith(expect.stringContaining("최근 13주의 연준 순유동성"));
  },
};

export const MobileDark: Story = {
  decorators: [Story => <div className="dark" style={{ width: "min(100%, 390px)" }}><Story /></div>],
  args: {
    savedPicker: (
      <div className="research-canvas-saved">
        <label htmlFor="research-canvas-saved">저장된 캔버스</label>
        <NativeSelect id="research-canvas-saved" defaultValue="">
          <NativeSelectOption value="">선택</NativeSelectOption>
          <NativeSelectOption value="one">최근 실적을 비교하는 아주 긴 저장된 리서치 캔버스 제목</NativeSelectOption>
        </NativeSelect>
      </div>
    ),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const home = canvas.getByRole("region", { name: "분석을 한 캔버스에서." });
    await expect(home.scrollWidth).toBeLessThanOrEqual(home.clientWidth);
    await expect(canvas.getByRole("combobox", { name: "저장된 캔버스" })).toBeVisible();
    await expect(canvas.getByText("시작 질문 더 보기", { selector: "summary" })).toBeVisible();
    await expect(canvas.getByText("주제별 캔버스", { selector: "summary" })).toBeVisible();
    await expect(canvas.getByRole("heading", { name: "분석을 한 캔버스에서." })).toHaveStyle({ fontSize: "26px" });
  },
};
