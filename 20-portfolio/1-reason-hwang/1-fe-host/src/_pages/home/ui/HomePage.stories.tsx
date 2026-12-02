import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";
import HomePage from "./page";

const meta = {
  title: "Host/Home",
  component: HomePage,
  parameters: { layout: "fullscreen", nextjs: { appDirectory: true } },
} satisfies Meta<typeof HomePage>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Workspace: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { level: 1, name: /Research\s*Workspace/ })).toBeVisible();
    for (const [name, href] of [
      ["리서치 캔버스 열기", "/research-canvas"],
      ["도구 둘러보기", "#research-tools"],
      ["기술적 분석", "/technical-analysis/canvas"],
      ["SEC 리서치", "/sec-chat"],
      ["OpenUI Gallery", "/open-ui/gallery"],
      ["Template", "/remotes/template"],
      ["Todo", "/remotes/todo"],
    ]) {
      await expect(canvas.getByRole("link", { name })).toHaveAttribute("href", href);
    }
    await expect(canvas.getByRole("region", { name: "Remote Apps" })).toHaveTextContent(/BFF와 Vite Remote/);
  },
};

export const MobileDark: Story = {
  decorators: [(Story) => <div className="dark" style={{ width: "min(100%, 390px)" }}><Story /></div>],
  play: async ({ canvasElement, userEvent }) => {
    const canvas = within(canvasElement);
    const hero = canvas.getByRole("region", { name: /Research\s*Workspace/ });
    await expect(hero.scrollWidth).toBeLessThanOrEqual(hero.clientWidth);
    await userEvent.tab();
    await expect(canvas.getByRole("link", { name: "리서치 캔버스 열기" })).toHaveFocus();
    await userEvent.tab();
    await expect(canvas.getByRole("link", { name: "도구 둘러보기" })).toHaveFocus();
  },
};
