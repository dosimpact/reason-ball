import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { representativeQuestions, researchCanvasStarterGroups, secPilotStarterQuestions } from "../model/starter-groups";
import { ResearchCanvasStarters } from "./ResearchCanvasStarters";
import "./research-canvas.css";

const meta = {
  title: "Research Canvas/Starter Questions",
  component: ResearchCanvasStarters,
  parameters: { layout: "fullscreen" },
  decorators: [Story => (
    <div className="research-canvas-shell">
      <main className="research-canvas-home"><Story /></main>
    </div>
  )],
  args: { disabled: false, onFillQuestion: fn() },
} satisfies Meta<typeof ResearchCanvasStarters>;

export default meta;
type Story = StoryObj<typeof meta>;

export const BrowseAndRun: Story = {
  args: { secPilotAvailable: true },
  play: async ({ canvasElement, args }) => {
    const starters = within(within(canvasElement).getByRole("region", { name: "시작 질문" }));
    const more = starters.getByText("시작 질문 더 보기", { selector: "summary" });
    await expect(more.closest("details")!.open).toBe(false);
    const representative = within(starters.getByRole("list", { name: "대표 질문" }));
    await expect(representative.getAllByRole("button")).toHaveLength(representativeQuestions.length);
    for (const question of representativeQuestions) {
      await expect(starters.getByRole("button", { name: `${question} 질문에 넣기` })).toBeVisible();
    }
    await userEvent.click(more);
    for (const group of researchCanvasStarterGroups) {
      const summary = starters.getByText(group.label, { selector: "summary", exact: true });
      const details = summary.closest("details")!;
      await expect(details.open).toBe(false);
      await userEvent.click(summary);
      for (const question of group.questions.filter(question => !representativeQuestions.includes(question))) {
        await expect(within(details).getByRole("button", { name: `${question} 질문에 넣기` })).toBeVisible();
      }
    }

    const lastGroup = researchCanvasStarterGroups[researchCanvasStarterGroups.length - 1];
    const summary = starters.getByText(lastGroup.label, { selector: "summary", exact: true });
    const details = summary.closest("details")!;
    await userEvent.click(summary);
    await expect(details.open).toBe(false);
    await userEvent.click(summary);
    await expect(details.open).toBe(true);

    const question = lastGroup.questions[lastGroup.questions.length - 1];
    await userEvent.click(within(details).getByRole("button", { name: `${question} 질문에 넣기` }));
    await expect(args.onFillQuestion).toHaveBeenCalledTimes(1);
    await expect(args.onFillQuestion).toHaveBeenCalledWith(question);
  },
};

export const Disabled: Story = {
  args: { disabled: true, onFillQuestion: fn() },
  play: async ({ canvasElement, args }) => {
    const starters = within(within(canvasElement).getByRole("region", { name: "시작 질문" }));
    await userEvent.click(starters.getByText("시작 질문 더 보기", { selector: "summary" }));
    const group = researchCanvasStarterGroups[1];
    const summary = starters.getByText(group.label, { selector: "summary", exact: true });
    await userEvent.click(summary);

    const groupQuestions = within(summary.closest("details")!);
    const buttons = groupQuestions.getAllByRole("button");
    for (const button of buttons) await expect(button).toBeDisabled();
    await userEvent.click(buttons[0]);
    await expect(args.onFillQuestion).not.toHaveBeenCalled();
  },
};


export const PilotUnavailable: Story = {
  play: async ({ canvasElement }) => {
    const starters = within(canvasElement);
    await userEvent.click(starters.getByText("시작 질문 더 보기", { selector: "summary" }));
    await userEvent.click(starters.getByText("SEC 그래프로 보는 기업 관계", { selector: "summary", exact: true }));
    for (const question of secPilotStarterQuestions) {
      await expect(starters.queryByRole("button", { name: `${question} 질문에 넣기` })).not.toBeInTheDocument();
    }
    const filingGroup = researchCanvasStarterGroups.find(group => group.id === "sec-graph")!;
    await expect(starters.getByRole("button", { name: `${filingGroup.questions[0]} 질문에 넣기` })).toBeVisible();
  },
};
