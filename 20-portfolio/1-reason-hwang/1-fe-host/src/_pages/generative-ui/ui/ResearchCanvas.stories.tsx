import { Renderer, type OpenUIError } from "@openuidev/react-lang";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { useState } from "react";
import { library } from "@/shared/ui/intelligent-ui";
import { researchCanvasExamples } from "@/shared/ui/intelligent-ui-data";

function ResearchCanvasPreview({ id }: { id: string }) {
  const [errors, setErrors] = useState<OpenUIError[]>([]);
  const example = researchCanvasExamples.find(item => item.id === id)!;
  return <section className="lib-story" aria-label={example.title} data-theme="light" data-openui-theme="light">
    <Renderer response={example.code} library={library} isStreaming={false} onError={setErrors} />
    {errors.length > 0 && <ul role="alert">{errors.map((error, index) => <li key={index}>{error.message}</li>)}</ul>}
  </section>;
}

const meta = {
  title: "OpenUI/Research Canvas",
  component: ResearchCanvasPreview,
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const example = researchCanvasExamples.find(item => item.id === args.id)!;
    await expect(canvas.getByRole("region", { name: example.title })).toBeVisible();
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
} satisfies Meta<typeof ResearchCanvasPreview>;
export default meta;
type Story = StoryObj<typeof meta>;

export const TextCard: Story = { args: { id: "research-canvas-text-card" } };
export const Markdown: Story = { args: { id: "research-canvas-markdown" } };
export const Disclosure: Story = {
  args: { id: "research-canvas-disclosure" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const content = canvas.getByText(/예시 발췌/);
    await expect(content).not.toBeVisible();
    await userEvent.click(canvas.getByText("공시 근거 펼치기"));
    await expect(content).toBeVisible();
  },
};
export const Stat: Story = { args: { id: "research-canvas-stat" } };
export const Table: Story = { args: { id: "research-canvas-table" } };
export const LineAndBar: Story = {
  args: { id: "research-canvas-line-bar" },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("canvas").length).toBeGreaterThan(1));
    await expect(within(canvasElement).queryByRole("alert")).not.toBeInTheDocument();
  },
};
export const Pie: Story = { args: { id: "research-canvas-pie" } };
export const Radar: Story = { args: { id: "research-canvas-radar" } };
export const Waterfall: Story = {
  args: { id: "research-canvas-waterfall" },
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
export const Sankey: Story = { args: { id: "research-canvas-sankey" } };
export const Heatmap: Story = { args: { id: "research-canvas-heatmap" } };
export const Treemap: Story = { args: { id: "research-canvas-treemap" } };
export const Scatter: Story = { args: { id: "research-canvas-scatter" } };
export const SymbolSearch: Story = {
  args: { id: "research-canvas-symbol" },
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
  args: { id: "research-canvas-sec" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("120 USD")).toBeVisible();
    await expect(canvas.getByText(/기준일 2025-04-25/)).toBeVisible();
  },
};
export const Fred: Story = {
  args: { id: "research-canvas-fred" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("4.32")).toBeVisible();
    await expect(canvas.getByText(/기준일 2025-03-01/)).toBeVisible();
  },
};

export const Rsi: Story = {
  args: { id: "research-canvas-rsi" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { name: "샘플 RSI (3봉)" })).toBeVisible();
    canvas.getByRole("slider", { name: "RSI 계산 기간" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByRole("heading", { name: "샘플 RSI (4봉)" })).toBeVisible();
  },
};
