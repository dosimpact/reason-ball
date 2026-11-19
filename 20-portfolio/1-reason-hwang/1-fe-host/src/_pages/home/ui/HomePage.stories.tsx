import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";
import HomePage from "./page";

const meta = {
  title: "Host/Home",
  component: HomePage,
  parameters: { nextjs: { appDirectory: true } },
} satisfies Meta<typeof HomePage>;
export default meta;
type Story = StoryObj<typeof meta>;

export const AvailabilityUnchecked: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText("Not checked", { exact: true })).toHaveLength(2);
    await expect(canvas.queryByText("Ready", { exact: true })).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Open Template" })).toHaveAttribute("href", "/remotes/template");
    await expect(canvas.getByRole("link", { name: "Open Todo" })).toHaveAttribute("href", "/remotes/todo");
  },
};
