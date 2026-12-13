import { Renderer } from "@openuidev/react-lang";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fireEvent, userEvent, waitFor, within } from "storybook/test";
import { library } from "../library";
import { FinancialChartPlotView } from "./financial/financial-chart-plot";
import { FinancialSeriesChartView } from "./financial/series-chart/financial-series-chart";
import { financialSeriesFixtures } from "./financial/series-chart/fixtures";

const charts = `root = Col([chart, waterfall, heatmap, treemap, sankey])
chart = Chart("bar", [{date:"A", a:1, b:2, c:3, d:4, e:5, f:6, g:7, h:8}], "date")
waterfall = WaterfallChart("Directional values", 10, [{label:"Gain",value:5},{label:"Loss",value:-2}])
heatmap = Heatmap("Period changes", ["Gain", "Loss", "Unchanged", "Missing"], [{label:"Q1",values:[5,-5,0,null]}], "%")
treemap = Treemap("Portfolio weights", [{label:"Growth",value:52},{label:"Value",value:48}], "%")
sankey = SankeyDiagram("Asset flows", [{source:"Source A",target:"Target A",value:10},{source:"Source B",target:"Target A",value:5}], "USD")`;

const bars = Array.from({ length: 12 }, (_, index) => {
  const time = `2026-01-${String(index + 1).padStart(2, "0")}`;
  const open = 12 + index;
  return { time, open, close: open + (index === 2 ? 0 : index % 2 ? -1 : 1), low: open - 2, high: open + 2, volume: 200 - index * 4 };
});

const meta = {
  title: "OpenUI/ChartPalette",
  render: () => <div data-theme="light" data-testid="chart-theme"
    style={{ backgroundColor: "var(--chart-surface)", color: "var(--chart-text)" }}>
    <Renderer library={library} response={charts} />
    <FinancialSeriesChartView config={{
      series: [{
        ...financialSeriesFixtures.line.series[0],
        type: "histogram",
        color: "#9333ea",
        markers: [{ time: "2026-11-06", position: "aboveBar", shape: "circle", color: "chart-3", text: "Review" }],
        priceLines: [{ price: 45, color: "invalid color", title: "Reference" }],
      }],
    }} />
    <div data-testid="compact-legend-chart">
      <FinancialSeriesChartView config={{
        series: [
          { ...financialSeriesFixtures.line.series[0], id: "legacy", title: "Legacy", color: "#007568", priceLines: [] },
          { ...financialSeriesFixtures.line.series[0], id: "custom", title: "Custom", color: "chart7", priceLines: [] },
        ],
      }} />
    </div>
    <div data-testid="compact-reference-chart">
      <FinancialSeriesChartView config={{
        series: [{
          ...financialSeriesFixtures.line.series[0],
          color: "chart-7",
          data: financialSeriesFixtures.line.series[0].data.slice(0, 6),
          priceLines: [{ price: 40, color: "var(--chart-down)", title: "Threshold" }],
        }],
      }} />
    </div>
    <div data-testid="compact-volume-chart"><FinancialChartPlotView snapshot={{ bars: bars.slice(0, 3) }} /></div>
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
    const compactLegend = within(canvas.getByTestId("compact-legend-chart"));
    const compactReference = within(canvas.getByTestId("compact-reference-chart"));
    const compactVolume = within(canvas.getByTestId("compact-volume-chart"));
    const token = (name: string) => {
      const style = getComputedStyle(wrapper);
      return (style.getPropertyValue(`--iui-chart-${name}`) || style.getPropertyValue(`--chart-${name}`)).trim();
    };
    const fill = (element: Element) => channels(getComputedStyle(element).fill);
    const initialSeries = token("1");
    try {
      for (const theme of ["normal", "light", "dark"]) {
        if (theme === "normal") delete wrapper.dataset.theme;
        else wrapper.dataset.theme = theme;
        await waitFor(() => expect(canvas.getByRole("img", { name: "bar chart of a, b, c, d, e, f, g, h by 관측일" }).querySelectorAll("rect")).toHaveLength(8));
        await expect(channels(getComputedStyle(wrapper).backgroundColor)).toEqual(channels(token("surface")));
        const series = [...canvas.getByRole("img", { name: "bar chart of a, b, c, d, e, f, g, h by 관측일" }).querySelectorAll("rect")].map(fill);
        await expect(new Set(series.map(color => color.join(","))).size).toBe(8);
        for (let index = 0; index < series.length; index++) {
          const color = token(String(index + 1));
          await expect(series[index]).toEqual(channels(color));
          await expect(contrast(color, token("surface"))).toBeGreaterThanOrEqual(4.5);
        }
        for (const direction of ["up", "down", "neutral"]) {
          await expect(contrast(token(direction), token("surface"))).toBeGreaterThanOrEqual(4.5);
        }
        const compactPaths = compactLegend.getByRole("img", { name: /^line chart/ }).querySelectorAll("path");
        await expect([...compactPaths].map(path => channels(getComputedStyle(path).stroke))).toEqual(["2", "7"].map(name => channels(token(name))));
        const compactKeys = [...canvas.getByTestId("compact-legend-chart").querySelectorAll(".iui-chart-legend i")];
        await expect(compactKeys.map(key => channels(getComputedStyle(key).backgroundColor))).toEqual(["2", "7"].map(name => channels(token(name))));
        const referencePaths = compactReference.getByRole("img", { name: /^line chart/ }).querySelectorAll("path");
        await expect([...referencePaths].map(path => channels(getComputedStyle(path).stroke))).toEqual(["7", "down"].map(name => channels(token(name))));
        const volumeBars = compactVolume.getByRole("img", { name: "bar chart of 거래량 by 기간" }).querySelectorAll("rect");
        await expect([...volumeBars].map(fill)).toEqual(["up", "down", "neutral"].map(name => channels(token(name))));
        const waterfall = canvas.getByRole("img", { name: "Directional values" });
        await expect([...waterfall.querySelectorAll("rect")].map(fill)).toEqual(["1", "up", "down", "1"].map(name => channels(token(name))));
        await expect(contrast(token("axis"), token("surface"))).toBeGreaterThanOrEqual(4.5);

        const heatmap = within(canvas.getByRole("figure", { name: "Period changes" }));
        const cells = heatmap.getAllByRole("cell");
        const backgrounds = cells.map(cell => getComputedStyle(cell).backgroundColor);
        await expect(backgrounds.map(channels)).toEqual([
          `color-mix(in srgb, ${token("up")} 44%, ${token("surface")})`,
          `color-mix(in srgb, ${token("down")} 44%, ${token("surface")})`,
          `color-mix(in srgb, ${token("neutral")} 8%, ${token("surface")})`,
          token("surface"),
        ].map(channels));
        for (const [index, cell] of cells.entries()) {
          await expect(contrast(getComputedStyle(cell).color, backgrounds[index])).toBeGreaterThanOrEqual(4.5);
        }

        const treemap = canvas.getByRole("img", { name: "Portfolio weights" });
        const tiles = [...treemap.querySelectorAll("rect")];
        for (const [index, tile] of tiles.entries()) {
          const color = getComputedStyle(tile).fill;
          await expect(channels(color)).toEqual(channels(`color-mix(in srgb, ${token(String(index + 1))} 32%, ${token("surface")})`));
          for (const label of tile.parentElement!.querySelectorAll("text")) {
            await expect(contrast(getComputedStyle(label).fill, color)).toBeGreaterThanOrEqual(4.5);
          }
        }

        const sankey = canvas.getByRole("img", { name: "Asset flows" });
        await expect([...sankey.querySelectorAll("rect")].map(fill)).toEqual(["1", "3", "2"].map(name => channels(token(name))));
        await expect([...sankey.querySelectorAll("path")].map(path => channels(getComputedStyle(path).stroke))).toEqual(["1", "3"].map(name => channels(token(name))));
        await waitFor(() => {
          expect(canvasContains(financial, token("surface")), "financial surface").toBe(true);
          expect(canvasContains(financial, token("3")), "financial histogram").toBe(true);
          expect(canvasContains(financial, token("neutral")), "financial price line").toBe(true);
          expect(canvasContains(price, token("up")), "price up candle").toBe(true);
          expect(canvasContains(price, token("down")), "price down candle").toBe(true);
          expect(canvasContains(price, token("neutral")), "price neutral candle").toBe(true);
        });
        await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
      }
      await expect(token("1")).not.toBe(initialSeries);
    } finally {
      wrapper.dataset.theme = "light";
    }
  },
};


const tooltips = `root = Col([bar, mixed, gaps])
bar = Chart("bar", [{period:"Q1", Revenue:1200000}], "period", ["Revenue"], "currency", "USD")
mixed = Chart("bar", [{period:"2025", Revenue:500000000, Margin:20}, {period:"2026", Revenue:700000000, Margin:36}], "period", ["Revenue", "Margin"], "currency", "USD", false, 240, ["Margin"], false, {series:["Margin"], format:"percent"})
gaps = Chart("line", [{period:"1", Rate:10}, {period:"2", Rate:null}, {period:"3", Rate:12}], "period", ["Rate"])`;

export const CartesianTooltips: StoryObj<typeof meta> = {
  render: () => <><button>Start chart navigation</button><Renderer library={library} response={tooltips} /></>,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("img", { name: "bar chart of Revenue by period" })).toBeVisible());
    const bar = canvas.getByRole("img", { name: "bar chart of Revenue by period" });
    const bounds = bar.querySelector("rect")!.getBoundingClientRect();
    const point = { clientX: bounds.left + bounds.width / 2, clientY: bounds.top + bounds.height / 2 };
    await fireEvent.pointerMove(bar, point);
    await expect(canvas.getByRole("tooltip")).toHaveTextContent(/Q1.*Revenue.*\$1\.2M/);
    await fireEvent.pointerMove(bar, { ...point, clientX: bar.getBoundingClientRect().left + 1 });
    await waitFor(() => expect(canvas.queryByRole("tooltip"), "pointer moves into axis gutter").not.toBeInTheDocument());
    await fireEvent.pointerDown(bar, { ...point, pointerType: "touch" });
    await expect(canvas.getByRole("tooltip")).toHaveTextContent("$1.2M");
    await fireEvent.pointerCancel(bar);
    await waitFor(() => expect(canvas.queryByRole("tooltip"), "touch cancels").not.toBeInTheDocument());

    canvas.getByRole("button", { name: "Start chart navigation" }).focus();
    await userEvent.tab();
    await expect(bar).toHaveFocus();
    await expect(canvas.getByRole("tooltip")).toHaveTextContent("$1.2M");
    await userEvent.tab();
    const mixed = canvas.getByRole("img", { name: "bar chart of Revenue, Margin by period" });
    await expect(mixed).toHaveFocus();
    await expect(canvas.getByRole("tooltip")).toHaveTextContent(/2025.*\$500M.*20%/);
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByRole("tooltip")).toHaveTextContent(/2026.*\$700M.*36%/);
    const margin = mixed.getElementsByTagName("circle")[1];
    const revenue = [...mixed.getElementsByTagName("rect")].at(-1)!;
    await expect(Number(margin.getAttribute("cy"))).toBeLessThan(50);
    await expect(Number(revenue.getAttribute("height"))).toBeGreaterThan(160);
    await expect([...mixed.querySelectorAll(".iui-chart-tick")].some(tick => tick.textContent === "40%")).toBe(true);
    await userEvent.tab();
    const gaps = canvas.getByRole("img", { name: "line chart of Rate by period" });
    await expect(gaps).toHaveFocus();
    await expect(gaps.querySelectorAll("circle")).toHaveLength(2);
    await expect(gaps.querySelectorAll("path")).toHaveLength(0);
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByRole("tooltip")).toHaveTextContent(/2.*Rate.*—/);
  },
};

export const WaterfallPendingValues: StoryObj = {
  render: () => <Renderer library={library} initialState={{ $base: undefined }} response={[
    'root = Col([Button("계산 값 복원", @Set($base, 100)), chart])',
    'chart = WaterfallChart("복원 중인 계산", $base, [{label:"증가",value:5}], "USD")',
    '$base = 100',
  ].join("\n")} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("status")).toHaveTextContent("계산에 필요한 값을 기다리고 있습니다.");
    await userEvent.click(canvas.getByRole("button", { name: "계산 값 복원" }));
    await expect(canvas.getByRole("img", { name: "복원 중인 계산" })).toBeVisible();
    await expect(canvas.getByText("105 USD", { selector: "output" })).toBeVisible();
    await expect(canvas.queryByText("계산에 필요한 값을 기다리고 있습니다.")).not.toBeInTheDocument();
  },
};
