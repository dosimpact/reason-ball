import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { indexCanvasProgram } from "../model/canvas-program";
import { ResearchCanvasGrid } from "./ResearchCanvasGrid";
import "./research-canvas.css";

const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, [
  "root = Col([note, second])",
  'note = Card([Title("첫 번째 메모"), Text("첫 번째 분석 메모")])',
  'second = Card([Title("두 번째 메모"), Text("두 번째 분석 메모")])',
].join("\n"));
const [first, second] = snapshot.blocks;

const meta = {
  title: "Research Canvas/Block Controls",
  component: ResearchCanvasGrid,
  parameters: { layout: "fullscreen" },
  decorators: [Story => <div className="research-canvas-shell" style={{ padding: 48 }}><Story /></div>],
  args: { snapshot },
} satisfies Meta<typeof ResearchCanvasGrid>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Editable: Story = {
  args: { selected: [first.id], onSelect: fn(), onPatch: fn(), onRemove: fn(), onMove: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const [article] = canvas.getAllByRole("article");
    const block = within(article);
    const move = block.getByRole("button", { name: `${first.title} 이동` });
    const pin = block.getByRole("button", { name: "고정" });
    const remove = block.getByRole("button", { name: `${first.title} 삭제` });
    const title = block.getByRole("button", { name: new RegExp(`^${first.title}$`) });

    const toolbar = block.getByRole("group", { name: `${first.title} 블록 도구` });
    await expect(article).toHaveStyle({ borderTopWidth: "0px" });
    await expect(toolbar.getBoundingClientRect().left).toBeLessThan(article.getBoundingClientRect().left);
    await expect(move.getBoundingClientRect().left).toBeLessThan(article.getBoundingClientRect().left);
    await expect(title).toHaveAttribute("aria-pressed", "true");
    await expect(pin).toHaveAttribute("aria-pressed", "false");
    for (const button of [move, pin, remove]) {
      await expect(button).toBeVisible();
    }

    move.focus();
    await userEvent.keyboard("{ArrowDown}");
    await expect(args.onMove).toHaveBeenCalledWith(first.id, second.id, "after");
    await userEvent.click(pin);
    await expect(args.onPatch).toHaveBeenCalledWith(first.id, { pinned: true }, true);
    await userEvent.click(remove);
    await expect(args.onRemove).toHaveBeenCalledWith(first.id);
    await expect(args.onSelect).not.toHaveBeenCalled();
    await userEvent.click(title);
    await expect(args.onSelect).toHaveBeenCalledWith(first.id, false);
  },
};

export const ReadOnly: Story = {
  args: { frozen: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("article")).toHaveLength(2);
    await expect(canvas.getByText("첫 번째 분석 메모")).toBeVisible();
    await expect(canvas.queryByRole("button")).not.toBeInTheDocument();
  },
};
