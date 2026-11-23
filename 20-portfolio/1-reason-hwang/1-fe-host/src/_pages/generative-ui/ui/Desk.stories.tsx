import { Renderer, type OpenUIError } from "@openuidev/react-lang";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { useState } from "react";
import { library } from "@/shared/ui/intelligent-ui";
import { deskExamples } from "@/shared/ui/intelligent-ui-data";

function DeskPreview({ id }: { id: string }) {
  const [errors, setErrors] = useState<OpenUIError[]>([]);
  const example = deskExamples.find(item => item.id === id)!;
  return <section className="lib-story" data-theme="light" data-openui-theme="light">
    <Renderer response={example.code} library={library} isStreaming={false} onError={setErrors} />
    {errors.length > 0 && <ul role="alert">{errors.map((error, index) => <li key={index}>{error.message}</li>)}</ul>}
  </section>;
}

const meta = {
  title: "OpenUI/Desk",
  component: DeskPreview,
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const example = deskExamples.find(item => item.id === args.id)!;
    await expect(canvas.getByRole("region", { name: example.title })).toBeVisible();
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
} satisfies Meta<typeof DeskPreview>;
export default meta;
type Story = StoryObj<typeof meta>;

export const TextCard: Story = { args: { id: "desk-text-card" } };
export const Markdown: Story = { args: { id: "desk-markdown" } };
export const Disclosure: Story = {
  args: { id: "desk-disclosure" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const content = canvas.getByText(/예시 발췌/);
    await expect(content).not.toBeVisible();
    await userEvent.click(canvas.getByText("공시 근거 펼치기"));
    await expect(content).toBeVisible();
  },
};
export const Stat: Story = { args: { id: "desk-stat" } };
export const Table: Story = { args: { id: "desk-table" } };
export const LineAndBar: Story = {
  args: { id: "desk-line-bar" },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("canvas").length).toBeGreaterThan(1));
    await expect(within(canvasElement).queryByRole("alert")).not.toBeInTheDocument();
  },
};
export const Pie: Story = { args: { id: "desk-pie" } };
export const Radar: Story = { args: { id: "desk-radar" } };
export const Waterfall: Story = {
  args: { id: "desk-waterfall" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/장부가치 100 USD\/주와 자기자본비용 10%/)).toBeVisible();
    await expect(canvas.getByText("104.9737 USD", { selector: "output" })).toBeVisible();
    const slider = canvas.getByRole("slider", { name: "자기자본이익률 가정" });
    slider.focus();
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByText("107.4606 USD", { selector: "output" })).toBeVisible();
    const duration = canvas.getByRole("slider", { name: "ROE 유지 기간" });
    duration.focus();
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByText("109.5096 USD", { selector: "output" })).toBeVisible();
    await expect(canvas.getByText("4년 차", { selector: "svg text" })).toBeVisible();
  },
};
export const Sankey: Story = { args: { id: "desk-sankey" } };
export const Heatmap: Story = { args: { id: "desk-heatmap" } };
export const Treemap: Story = { args: { id: "desk-treemap" } };
export const Scatter: Story = { args: { id: "desk-scatter" } };
export const SymbolSearch: Story = {
  args: { id: "desk-symbol" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = within(canvas.getByRole("table"));
    await expect(table.getByText("73")).toBeVisible();
    await userEvent.type(canvas.getByRole("textbox", { name: "종목 검색" }), "Nvidia");
    await userEvent.click(canvas.getByRole("button", { name: /NVDA/ }));
    await expect(table.getByText("NVDA")).toBeVisible();
    await expect(table.getByText("115")).toBeVisible();
    await waitFor(() => expect(canvas.getByRole("img", { name: "line chart of value by period" })).toBeVisible());
  },
};
export const Sec: Story = {
  args: { id: "desk-sec" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("120 USD")).toBeVisible();
    await expect(canvas.getByText(/기준일 2025-04-25/)).toBeVisible();
  },
};
export const Fred: Story = {
  args: { id: "desk-fred" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("4.32")).toBeVisible();
    await expect(canvas.getByText(/기준일 2025-03-01/)).toBeVisible();
  },
};
