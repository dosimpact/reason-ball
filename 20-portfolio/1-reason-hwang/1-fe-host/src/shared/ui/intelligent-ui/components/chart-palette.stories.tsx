import { Renderer } from "@openuidev/react-lang";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, waitFor, within } from "storybook/test";
import { library } from "../library";
import { FinancialChartPlotView } from "./financial/financial-chart-plot";
import { FinancialSeriesChartView } from "./financial/series-chart/financial-series-chart";
import { financialSeriesFixtures } from "./financial/series-chart/fixtures";

const charts = `root = Col([chart, waterfall])
chart = Chart("bar", [{date:"A", a:1, b:2, c:3, d:4, e:5, f:6, g:7, h:8}], "date")
waterfall = WaterfallChart("Directional values", 10, [{label:"Gain",value:5},{label:"Loss",value:-2}])`;

const bars = [
  { time: "2026-01-01", open: 10, close: 12, low: 9, high: 13, volume: 200 },
  { time: "2026-01-02", open: 13, close: 10, low: 9, high: 14, volume: 150 },
  { time: "2026-01-03", open: 11, close: 11, low: 10, high: 12, volume: 175 },
];

const meta = {
  title: "OpenUI/ChartPalette",
  render: () => <div data-theme="light" data-testid="chart-theme">
    <Renderer library={library} response={charts} />
    <FinancialSeriesChartView config={{
      series: [{
        ...financialSeriesFixtures.line.series[0],
        type: "histogram",
        color: "#9333ea",
        priceLines: [{ price: 45, color: "invalid color", title: "Reference" }],
      }],
    }} />
    <FinancialChartPlotView snapshot={{ bars }} />
  </div>,
} satisfies Meta;
export default meta;

function channels(color: string) {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d")!;
  context.fillStyle = color;
  context.fillRect(0, 0, 1, 1);
  return Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3));
}

function luminance(color: string) {
  const linear = (channel: number) => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  const [red, green, blue] = channels(color).map(linear);
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrast(first: string, second: string) {
  const values = [luminance(first), luminance(second)];
  return (Math.max(...values) + 0.05) / (Math.min(...values) + 0.05);
}

function canvasContains(element: HTMLElement, color: string) {
  const [red, green, blue] = channels(color);
  return [...element.querySelectorAll("canvas")].some(canvas => {
    if (!canvas.width || !canvas.height) return false;
    const pixels = canvas.getContext("2d")?.getImageData(0, 0, canvas.width, canvas.height).data;
    if (!pixels) return false;
    for (let index = 0; index < pixels.length; index += 4) {
      if (pixels[index] === red && pixels[index + 1] === green && pixels[index + 2] === blue && pixels[index + 3] === 255) return true;
    }
    return false;
  });
}

export const ThemedSeries: StoryObj<typeof meta> = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const wrapper = canvas.getByTestId("chart-theme");
    const financial = canvas.getByTestId("financial-series-chart-canvas");
    const price = canvas.getByTestId("financial-chart-canvas");
    const token = (name: string) => getComputedStyle(wrapper).getPropertyValue(`--chart-${name}`).trim();
    const fill = (element: Element) => channels(getComputedStyle(element).fill);
    const initialSeries = token("1");
    try {
      for (const theme of ["light", "dark"]) {
        wrapper.dataset.theme = theme;
        await waitFor(() => expect(canvas.getByRole("img", { name: /^bar chart/ }).querySelectorAll("rect")).toHaveLength(8));
        const series = [...canvas.getByRole("img", { name: /^bar chart/ }).querySelectorAll("rect")].map(fill);
        await expect(new Set(series.map(color => color.join(","))).size).toBe(8);
        for (let index = 0; index < series.length; index++) {
          const color = token(String(index + 1));
          await expect(series[index]).toEqual(channels(color));
          await expect(contrast(color, token("surface"))).toBeGreaterThanOrEqual(4.5);
        }
        const waterfall = canvas.getByRole("img", { name: "Directional values" });
        await expect([...waterfall.querySelectorAll("rect")].map(fill)).toEqual(["1", "up", "down", "1"].map(name => channels(token(name))));
        await expect(contrast(token("axis"), token("surface"))).toBeGreaterThanOrEqual(4.5);
        await waitFor(() => {
          expect(canvasContains(financial, token("surface"))).toBe(true);
          expect(canvasContains(financial, token("3"))).toBe(true);
          expect(canvasContains(financial, token("neutral"))).toBe(true);
          expect(canvasContains(price, token("up"))).toBe(true);
          expect(canvasContains(price, token("down"))).toBe(true);
          expect(canvasContains(price, token("neutral"))).toBe(true);
        });
        await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
      }
      await expect(token("1")).not.toBe(initialSeries);
    } finally {
      wrapper.dataset.theme = "light";
    }
  },
};
