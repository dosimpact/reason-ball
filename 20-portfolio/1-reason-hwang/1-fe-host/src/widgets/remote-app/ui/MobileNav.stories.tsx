import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";
import { MobileNav } from "./mobile-nav";

const meta = {
  title: "Host/RemoteMobileNavigation",
  component: MobileNav,
  parameters: {
    viewport: { defaultViewport: "mobile1" },
    nextjs: { appDirectory: true, navigation: { pathname: "/remotes/todo" } },
  },
} satisfies Meta<typeof MobileNav>;
export default meta;
type Story = StoryObj<typeof meta>;

export const TodoActive: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("navigation", { name: "Remote apps" })).toBeVisible();
    await expect(canvas.getByRole("link", { name: "Todo" })).toHaveAttribute("aria-current", "page");
    await expect(canvas.getByRole("link", { name: "Template" })).not.toHaveAttribute("aria-current");
  },
};
