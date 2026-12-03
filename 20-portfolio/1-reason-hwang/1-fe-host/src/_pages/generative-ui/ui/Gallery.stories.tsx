import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { Gallery } from "./gallery/gallery";

const meta = { title: "Generative UI/Gallery", component: Gallery, args: { theme: "light" } } satisfies Meta<typeof Gallery>;
export default meta;
type Story = StoryObj<typeof meta>;

export const FinancialShowcases: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const index = within(canvas.getByRole("navigation", { name: "Financial chart showcases" }));
    const links = index.getAllByRole("link");
    await expect(links.map(link => link.getAttribute("href"))).toEqual([
      "#financial-candles-volume", "#financial-sma", "#financial-rsi", "#financial-macd", "#financial-combined",
      "#financial-multi-instance", "#financial-bands-psar", "#financial-partial-error",
    ]);
    const canvasIndex = within(canvas.getByRole("navigation", { name: "Research Canvas" }));
    await expect(canvasIndex.queryByRole("link", { name: /SEC 분기 재무|FRED 경제지표/ })).not.toBeInTheDocument();
    for (const link of links) {
      const showcase = within(canvas.getByRole("region", { name: link.textContent ?? "" }));
      await waitFor(() => expect(showcase.getByTestId("financial-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(1));
      await expect(showcase.getByText(/화면 확인용 가상 데이터/)).toBeVisible();
    }
    for (const [id, label] of [
      ["financial-multi-instance", "SMA(10)"],
      ["financial-bands-psar", "BBANDS(20)"],
      ["financial-partial-error", "표시 확인용 계산 오류"],
    ]) {
      const showcase = within(canvasElement.querySelector(`#${id}`)!);
      await userEvent.click(showcase.getByText("지표 요약", { selector: "summary" }));
      await expect(showcase.getByRole("cell", { name: label })).toBeVisible();
      if (id === "financial-partial-error") {
        await expect(showcase.getByRole("cell", { name: "준비 구간 / 값 없음" })).toBeVisible();
      }
    }
    const combined = within(canvas.getByRole("region", { name: "캔들 · 지표 통합" }));
    await userEvent.click(combined.getByText("OpenUI Lang", { selector: "summary" }));
    await expect(combined.getByText(/FinancialChartPlot\(snapshot\)/)).toBeVisible();
  },
};
