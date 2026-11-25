import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent } from "storybook/test";
import { ResearchCanvasActivity } from "./ResearchCanvasActivity";
import "./research-canvas.css";

const meta = {
  title: "Research Canvas/Run Activity",
  component: ResearchCanvasActivity,
} satisfies Meta<typeof ResearchCanvasActivity>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Running: Story = {
  args: {
    initialStatus: "실행을 준비하고 있습니다…",
    activities: [
      { type: "status", message: "요청을 해석하고 있습니다." },
      { type: "tool", id: "request-1", name: "SEC 공시 조회", status: "running" },
    ],
  },
  play: async ({ canvas }) => {
    const toggle = canvas.getByRole("button", { name: "실행 활동" });
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(toggle.querySelector(".openui-behind-the-scenes__toggle-label--shimmer")).toBeVisible();
    await expect(canvas.getByText("실행 중", { exact: true })).toBeVisible();
    await userEvent.click(toggle);
    await expect(canvas.getByRole("button", { name: "SEC 공시 조회 · 실행 중" })).toHaveAttribute("aria-expanded", "false");
  },
};

export const Settled: Story = {
  args: {
    activities: [
      { type: "tool", id: "request-1", name: "SEC 공시 조회", status: "success" },
      { type: "tool", id: "request-2", name: "FRED 데이터 조회", status: "error" },
      { type: "tool", id: "request-3", name: "가격 조회", status: "running" },
    ],
  },
  play: async ({ canvas }) => {
    const toggle = canvas.getByRole("button", { name: "실행 활동" });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(toggle.querySelector(".openui-behind-the-scenes__toggle-label--shimmer")).toBeNull();
    await userEvent.click(toggle);
    await expect(canvas.getByText("완료", { exact: true })).toBeVisible();
    await expect(canvas.getByText("실패", { exact: true })).toBeVisible();
    await expect(canvas.getByText("완료 확인 안 됨", { exact: true })).toBeVisible();
  },
};
