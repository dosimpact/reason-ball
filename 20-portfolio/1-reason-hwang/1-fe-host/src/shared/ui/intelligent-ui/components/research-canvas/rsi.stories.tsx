import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect } from "storybook/test";
import { ResearchCanvasRsiView } from "./rsi";

const meta = {
  title: "Research Canvas/RSI",
  component: ResearchCanvasRsiView,
} satisfies Meta<typeof ResearchCanvasRsiView>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Warmup: Story = {
  args: {
    period: 3,
    snapshot: {
      symbol: "NVDA",
      bars: [12, 13, 11, 16, 15].map((close, i) => ({
        time: `2026-11-${i + 10}`,
        open: close,
        high: close,
        low: close,
        close,
        volume: 100,
      })),
    },
  },
  play: async ({ canvas }) => {
    await expect(canvas.getByText(/처음 3개 완료 봉은 계산 준비 구간/)).toBeVisible();
    await expect(canvas.getByText("NVDA RSI (3봉)")).toBeVisible();
  },
};

export const PriorHistory: Story = {
  args: {
    period: 3,
    snapshot: {
      schemaVersion: 2, catalogVersion: "test", indicators: [],
      symbol: "XYZ", auto_adjust: true,
      origin: { date: "2026-11-03", availableHistory: 7, policy: "warmup-history-v1", rsiWarmupCloses: [12, 13, 11, 16, 15] },
      bars: [12, 13].map((close, i) => ({
        time: `2026-11-${i + 10}`, open: close, high: close, low: close, close, volume: 100,
      })),
    },
  },
  play: async ({ canvas }) => {
    await expect(canvas.getByText("2026-11-11 · RSI(3) 47.77")).toBeVisible();
    await expect(canvas.getByText(/선행 완료 봉 5개 사용/)).toBeVisible();
    await expect(canvas.getByText("XYZ RSI (3봉)")).toBeVisible();
  },
};
