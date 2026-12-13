import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";
import { CanvasBoundaryContext, OutputView } from "@/shared/ui/intelligent-ui";

const program = 'root = CanvasItem("demo:chart", "저장된 차트", [Text("차트 설명")])';

const meta = {
  title: "Generative UI/Canvas Boundary",
  component: OutputView,
  args: { program },
} satisfies Meta<typeof OutputView>;

export default meta;
type Story = StoryObj<typeof meta>;

export const LegacyInlineItem: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const region = await canvas.findByRole("region", { name: "저장된 차트" });
    await expect(region).toHaveAttribute("data-openui-component", "CanvasItem");
    await expect(within(region).getByText("차트 설명")).toHaveAttribute("data-openui-component", "Text");
    await expect(canvas.queryByRole("button", { name: "Canvas에 추가" })).not.toBeInTheDocument();
  },
};

export const CustomBoundary: Story = {
  render: args => (
    <CanvasBoundaryContext.Provider value={(id, title, children) => (
      <section aria-label={title} data-block-id={id}>{children}</section>
    )}>
      <OutputView {...args} />
    </CanvasBoundaryContext.Provider>
  ),
  play: async ({ canvasElement }) => {
    const region = await within(canvasElement).findByRole("region", { name: "저장된 차트" });
    await expect(region).toHaveAttribute("data-openui-component", "CanvasItem");
    await expect(region).toHaveAttribute("data-block-id", "demo:chart");
    await expect(within(region).getByText("차트 설명")).toBeVisible();
  },
};
