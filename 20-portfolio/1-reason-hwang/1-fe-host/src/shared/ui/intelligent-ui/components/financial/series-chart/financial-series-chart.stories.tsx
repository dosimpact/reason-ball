import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, waitFor, within } from "storybook/test";
import { FinancialSeriesChartView } from "./financial-series-chart";
import { financialSeriesFixtures as fixtures } from "./fixtures";

const meta = { title: "OpenUI/FinancialSeriesChart", component: FinancialSeriesChartView, args: { config: fixtures.line }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await waitFor(() => expect(canvas.getByTestId("financial-series-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(0));
  await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
} } satisfies Meta<typeof FinancialSeriesChartView>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Candlestick: Story = { args: { config: fixtures.candlestick } };
export const Line: Story = { args: { config: fixtures.line } };
export const Area: Story = { args: { config: fixtures.area } };
export const Baseline: Story = { args: { config: fixtures.baseline } };
export const Histogram: Story = { args: { config: fixtures.histogram } };
export const TwoScales: Story = { args: { config: fixtures.twoScales } };
export const MarkersAndPriceLines: Story = { args: { config: fixtures.annotations } };
export const IndicatorOnly: Story = { args: { config: fixtures.indicatorOnly } };
export const Empty: Story = { args: { config: fixtures.empty }, play: async ({ canvasElement }) => { await expect(within(canvasElement).getByRole("status")).toHaveTextContent("No series data"); } };
export const Invalid: Story = { args: { config: fixtures.invalid }, play: async ({ canvasElement }) => { await expect(within(canvasElement).getByRole("alert")).toHaveTextContent("sorted and unique"); } };
export const InvalidShape: Story = { args: { config: { series: [{ id: "bad", type: "candlestick", data: [{ time: "2026-11-01", value: 2 }] }] } }, play: async ({ canvasElement }) => { await expect(within(canvasElement).getByRole("alert")).toHaveTextContent("Data must match candlestick"); } };
export const InvalidNumber: Story = { args: { config: { series: [{ id: "bad", type: "line", data: [{ time: "2026-11-01", value: Infinity }] }] } }, play: async ({ canvasElement }) => { await expect(within(canvasElement).getByRole("alert")).toHaveTextContent("Invalid series chart"); } };

export const CandleAnnotations: Story = { args: { config: { ...fixtures.candlestick, series: fixtures.candlestick.series.map(series => ({ ...series, markers: fixtures.annotations.series[0].markers, priceLines: fixtures.annotations.series[0].priceLines })) } } };
export const HistogramAnnotations: Story = { args: { config: { ...fixtures.histogram, series: fixtures.histogram.series.map(series => ({ ...series, markers: fixtures.annotations.series[0].markers, priceLines: fixtures.annotations.series[0].priceLines })) } } };
export const DarkTheme: Story = { decorators: [Story => <div data-openui-theme="dark"><Story /></div>] };

export const ShortSeriesUseOrdinaryChart: Story = {
  args: { config: { ...fixtures.twoScales, series: fixtures.twoScales.series.map(series => ({
    ...series, data: series.data.slice(0, 12).map((point, index) => index >= 9 ? { time: point.time } : point),
  })) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /Temperature °C, Demand kWh/ })).toBeVisible();
    await expect(canvas.queryByTestId("financial-series-chart-canvas")).not.toBeInTheDocument();
  },
};

export const ShortCandlestickWithGapAndReference: Story = {
  args: { config: { series: [{ id: "price", type: "candlestick", data: [
    { time: "2026-11-01", open: 10, high: 14, low: 9, close: 13 },
    { time: "2026-11-02" },
    { time: "2026-11-03", open: 20, high: 24, low: 19, close: 23 },
  ], priceLines: [{ price: 17, title: "Pivot reference", color: "chart-neutral" }] }] } },
  play: async ({ canvasElement, userEvent }) => {
    const canvas = within(canvasElement);
    const chart = await canvas.findByRole("img", { name: /line chart/ });
    await expect(within(chart).getByText("2026-11-02")).toBeVisible();
    await expect(chart.querySelectorAll("path")).toHaveLength(1);
    await expect(chart.querySelectorAll("circle")).toHaveLength(8);
    chart.focus();
    await userEvent.keyboard("{ArrowRight}");
    const tooltip = within(await canvas.findByRole("tooltip"));
    await expect(tooltip.getByText("2026-11-02")).toBeVisible();
    await expect(tooltip.getAllByText("—")).toHaveLength(4);
    await expect(tooltip.getByText("17")).toBeVisible();
  },
};

export const ShortSeriesWithIdenticallyTitledReferences: Story = {
  args: { config: { series: [{ id: "price", type: "line", data: [
    { time: "2026-11-01", value: 13 },
    { time: "2026-11-03", value: 23 },
  ], priceLines: [
    { price: 17, title: "Support", color: "chart-neutral" },
    { price: 19, title: "Support", color: "chart-up" },
  ] }] } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const chart = await canvas.findByRole("img", { name: /line chart/ });
    const paths = Array.from(chart.querySelectorAll("path"), path => path.getAttribute("d"));
    await expect(paths).toHaveLength(3);
    await expect(new Set(paths).size).toBe(3);
    chart.focus();
    const tooltip = within(await canvas.findByRole("tooltip"));
    await expect(tooltip.getAllByText(/Support/)).toHaveLength(2);
    await expect(tooltip.getByText("17")).toBeVisible();
    await expect(tooltip.getByText("19")).toBeVisible();
  },
};

export const TenComplexObservationsUseTradingView: Story = {
  args: { config: { ...fixtures.candlestick, series: fixtures.candlestick.series.map(series => ({ ...series, data: series.data.slice(0, 10) })) } },
};

export const SimpleLongSeriesUseOrdinaryChart: Story = {
  args: { config: { ...fixtures.line, series: fixtures.line.series.map(series => ({ ...series, priceLines: [] })) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /line chart .*Sample units/ })).toBeVisible();
    await expect(canvas.queryByTestId("financial-series-chart-canvas")).not.toBeInTheDocument();
  },
};
