import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { researchCanvasStarterGroups } from "../model/starter-groups";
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
  args: { disabled: false, onRun: fn() },
} satisfies Meta<typeof ResearchCanvasStarters>;

export default meta;
type Story = StoryObj<typeof meta>;

export const BrowseAndRun: Story = {
  play: async ({ canvasElement, args }) => {
    const starters = within(within(canvasElement).getByRole("region", { name: "시작 질문" }));
    for (const [index, group] of researchCanvasStarterGroups.entries()) {
      const summary = starters.getByText(group.label, { selector: "summary", exact: true });
      const details = summary.closest("details")!;
      await expect(details.open).toBe(index === 0);
      if (index > 0) await userEvent.click(summary);
      for (const question of group.questions) {
        await expect(within(details).getByRole("button", { name: question })).toBeVisible();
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
    await userEvent.click(within(details).getByRole("button", { name: question }));
    await expect(args.onRun).toHaveBeenCalledTimes(1);
    await expect(args.onRun).toHaveBeenCalledWith(question);
  },
};

export const Disabled: Story = {
  args: { disabled: true, onRun: fn() },
  play: async ({ canvasElement, args }) => {
    const starters = within(within(canvasElement).getByRole("region", { name: "시작 질문" }));
    const group = researchCanvasStarterGroups[1];
    const summary = starters.getByText(group.label, { selector: "summary", exact: true });
    await userEvent.click(summary);

    const groupQuestions = within(summary.closest("details")!);
    const buttons = groupQuestions.getAllByRole("button");
    for (const button of buttons) await expect(button).toBeDisabled();
    await userEvent.click(buttons[0]);
    await expect(args.onRun).not.toHaveBeenCalled();
  },
};
