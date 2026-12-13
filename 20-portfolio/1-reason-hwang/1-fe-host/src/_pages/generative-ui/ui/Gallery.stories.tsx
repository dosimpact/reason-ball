import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { Gallery } from "./gallery/gallery";

const meta = { title: "Generative UI/Gallery", component: Gallery, args: { theme: "light" } } satisfies Meta<typeof Gallery>;
export default meta;
type Story = StoryObj<typeof meta>;

export const FinancialShowcases: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#financial-candles-volume");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const index = within(canvas.getByRole("navigation", { name: "Financial chart showcases" }));
    const showcases = [
      ["캔들 · 거래량", "candles-volume"],
      ["SMA(20) 오버레이", "sma"],
      ["RSI(14) 패널", "rsi"],
      ["MACD(12,26,9) 패널", "macd"],
      ["캔들 · 지표 통합", "combined"],
      ["FinancialChartPlot · SMA 다중 설정", "multi-instance", "SMA(10)"],
      ["FinancialChartPlot · BBANDS·PSAR", "bands-psar", "BBANDS(20)"],
      ["FinancialChartPlot · 준비 구간·부분 오류", "partial-error", "표시 확인용 계산 오류"],
    ];
    await expect(index.getAllByText(/.+/)).toHaveLength(showcases.length);
    await expect(canvas.queryByRole("navigation", { name: "Research Canvas" })).not.toBeInTheDocument();
    for (const [title, id, label] of showcases) {
      await userEvent.click(index.getByText(title, { exact: true }));
      await expect(window.location.hash).toBe(`#financial-${id}`);
      const showcase = within(canvas.getByRole("region", { name: title }));
      await waitFor(() => expect(showcase.getByTestId("financial-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(1));
      await expect(showcase.getByText(/화면 확인용 가상 데이터/)).toBeVisible();
      if (label) {
        await expect(showcase.getByText("지표 요약", { exact: true })).toBeVisible();
        await expect(showcase.getByRole("cell", { name: label })).toBeVisible();
      }
      if (id === "partial-error") {
        await expect(showcase.getByRole("cell", { name: "준비 구간 / 값 없음" })).toBeVisible();
      }
    }
    await userEvent.click(index.getByText("캔들 · 지표 통합", { exact: true }));
    const theme = within(canvas.getByRole("navigation", { name: "Theme" }));
    await expect(theme.getByRole("link", { name: "Light" })).toHaveAttribute("href", "?theme=light#financial-combined");
    await expect(theme.getByRole("link", { name: "Dark" })).toHaveAttribute("href", "?theme=dark#financial-combined");
    const combined = within(canvas.getByRole("region", { name: "캔들 · 지표 통합" }));
    await userEvent.click(combined.getByText("OpenUI Lang", { selector: "summary" }));
    await expect(combined.getByText(/FinancialChartPlot\(snapshot\)/)).toBeVisible();

    const groups = within(canvas.getByRole("navigation", { name: "Example groups" }));
    const research = groups.getByRole("button", { name: "Research Canvas" });
    await userEvent.click(research);
    await expect(research).toHaveAttribute("aria-pressed", "true");
    await expect(canvas.queryByRole("navigation", { name: "Financial chart showcases" })).not.toBeInTheDocument();
    const canvasIndex = within(canvas.getByRole("navigation", { name: "Research Canvas" }));
    await expect(canvasIndex.queryByText(/SEC 분기 재무|FRED 경제지표/)).not.toBeInTheDocument();
    await expect(canvasIndex.queryByText("접이식 섹션", { exact: true })).not.toBeInTheDocument();
    await expect(canvasIndex.getAllByRole("button")[0]).toHaveAttribute("aria-pressed", "true");
  },
};

export const SvgPalette: Story = {
  args: { theme: "dark" },
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#svg-series");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const legend = await canvas.findByRole("region", { name: "SVG 계열색 범례" });
    await expect(legend.querySelector("circle")).toHaveAttribute("fill", "var(--iui-chart-1)");
    await expect(legend.querySelector("rect")).toHaveAttribute("fill", "var(--iui-chart-2)");
    await userEvent.click(canvas.getByRole("button", { name: "SVG 상승·하락·보합" }));
    const direction = await canvas.findByRole("region", { name: "SVG 상승·하락·보합" });
    await expect(direction.querySelectorAll("line")).toHaveLength(3);
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};
