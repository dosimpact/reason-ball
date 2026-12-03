import { Renderer, type OpenUIError } from "@openuidev/react-lang";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { useState } from "react";
import { library, ResearchCanvasSourceContext } from "@/shared/ui/intelligent-ui";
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
    const canvas = within(canvasElement);
    const chart = await canvas.findByRole("img", { name: "bar chart of 매출 (십억 USD), 영업이익률 by 기간" });
    await waitFor(() => expect(chart.querySelectorAll("rect")).toHaveLength(3));
    await expect(chart.querySelectorAll("path")).toHaveLength(1);
    await expect(within(chart).getAllByText(/%$/).length).toBeGreaterThan(1);
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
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
    await expect(canvas.getByRole("table")).toHaveAttribute("data-slot", "table");
    await expect(canvas.getByRole("columnheader", { name: "공시 값 (USD)" })).toBeVisible();
    await expect(canvas.getByRole("cell", { name: "120" })).toBeVisible();
    await expect(canvas.getByText(/기준일 2025-04-25/)).toBeVisible();
  },
};
export const Fred: Story = {
  args: { id: "research-canvas-fred" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("columnheader", { name: "값 (%)" })).toBeVisible();
    await expect(canvas.getByRole("cell", { name: "4.32" })).toBeVisible();
    await expect(canvas.getByText("2025-03-01")).toBeVisible();
    await expect(canvas.getByRole("link", { name: "FRED · 예제" })).toHaveAttribute("href", "https://fred.stlouisfed.org/series/DGS10");
  },
};

export const ScrollableFred: Story = {
  args: { id: "research-canvas-fred" },
  render: () => {
    const sourceUrl = "https://fred.stlouisfed.org/series/DGS10";
    const rows = Array.from({ length: 28 }, (_, index) => ({
      date: `2025-02-${String(index + 1).padStart(2, "0")}`,
      value: 4.32,
    }));
    const result = JSON.stringify({ source: "FRED", sourceUrl, unit: "%", asOf: "2025-02-28", rows });
    return <ResearchCanvasSourceContext.Provider value={[sourceUrl]}>
      <a href={sourceUrl}>FRED</a>
      <Renderer library={library} response={`root = ResearchCanvasData("fred", ${result})`} />
    </ResearchCanvasSourceContext.Provider>;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const scrollRegion = canvas.getByRole("region", { name: "FRED 관측값 표" });
    const table = within(scrollRegion);
    const heading = table.getByRole("columnheader", { name: "관측일" });
    await expect(canvas.getAllByRole("link", { name: "FRED" })).toHaveLength(1);
    await expect(canvas.getByText("기준일 2025-02-28")).toBeVisible();
    await expect(table.getAllByRole("row")).toHaveLength(29);
    await expect(scrollRegion).toHaveAttribute("tabindex", "0");
    await expect(scrollRegion.scrollHeight).toBeGreaterThan(scrollRegion.clientHeight);
    const headingTop = heading.getBoundingClientRect().top;
    scrollRegion.scrollTop = scrollRegion.scrollHeight;
    await expect(heading.getBoundingClientRect().top).toBeCloseTo(headingTop, 0);
    await expect(table.getByRole("cell", { name: "2025-02-28" })).toBeVisible();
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
