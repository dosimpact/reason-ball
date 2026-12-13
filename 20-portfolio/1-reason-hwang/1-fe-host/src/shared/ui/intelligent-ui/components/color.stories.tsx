import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect } from "storybook/test";
import { OutputView } from "../OutputView";

const meta = { title: "Generative UI/Color", component: OutputView } satisfies Meta<typeof OutputView>;
export default meta;

export const Palette: StoryObj<typeof meta> = {
  args: {
    program: `root = Box([Title("Palette", "md", "info"), Pressable([Text("Action", "sm", "success"), Icon("star", "sm", "warning")], null, null, 2, "success"), Caption("Detail", "muted"), Svg([Circle(10, 10, 8, "#d9c9b0")], "0 0 20 20", 20, 20)], null, 2, 3, "surface")`,
  },
  play: async ({ canvasElement }) => {
    const style = (selector: string) => canvasElement.querySelector<HTMLElement>(selector)?.style;
    await expect(style(".iui-box")?.background).toBe("var(--iui-surface)");
    await expect(style(".iui-pressable")?.background).toBe("var(--iui-success-soft)");
    await expect(style(".iui-title")?.color).toBe("var(--iui-info)");
    await expect(style(".iui-text")?.color).toBe("var(--iui-success)");
    await expect(style(".iui-caption")?.color).toBe("var(--iui-muted)");
    await expect(style(".iui-icon")?.color).toBe("var(--iui-warning)");
    await expect(canvasElement.querySelector("circle[fill='#d9c9b0']")).toBeInTheDocument();
  },
};
