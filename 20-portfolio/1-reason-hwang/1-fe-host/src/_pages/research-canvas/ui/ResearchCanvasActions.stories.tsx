import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { ResearchCanvasActions } from "./ResearchCanvasActions";
import "./research-canvas.css";

const meta = {
  title: "Research Canvas/Actions",
  component: ResearchCanvasActions,
  args: {
    busy: false, canUndo: true, canRedo: false, canPrint: false, canLogout: true,
    onHistory: fn(), onLogout: fn(),
    program: 'root = Col([first, second])\nfirst = Text("첫 블록")\nsecond = Text("두 번째 블록")',
  },
} satisfies Meta<typeof ResearchCanvasActions>;
export default meta;

export const CopyProgram: StoryObj<typeof meta> = {
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "캔버스 작업" }));
    const item = await within(canvasElement.ownerDocument.body).findByRole("menuitem", { name: "전체 OpenUI Lang 복사" });
    await expect(item.getAttribute("aria-disabled") === "true").toBe(!args.program);
    await userEvent.keyboard("{Escape}");
  },
};

export const Empty: StoryObj<typeof meta> = { ...CopyProgram, args: { program: undefined } };
