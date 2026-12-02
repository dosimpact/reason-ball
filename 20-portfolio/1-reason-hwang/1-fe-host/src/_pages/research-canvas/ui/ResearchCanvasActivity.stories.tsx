import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, within } from "storybook/test";
import { ResearchCanvasActivity } from "./ResearchCanvasActivity";
import "./research-canvas.css";

const meta = {
  title: "Research Canvas/Run Activity",
  component: ResearchCanvasActivity,
} satisfies Meta<typeof ResearchCanvasActivity>;

export default meta;
type Story = StoryObj<typeof meta>;

const reasoningSummary = "공시의 비교 기간을 확인했습니다.\n**비교할 지표**를 정리했습니다.";

export const Running: Story = {
  args: {
    initialStatus: "실행을 준비하고 있습니다…",
    activities: [
      { type: "status", message: "요청을 해석하고 있습니다." },
      { type: "todos", todos: [
        { content: "공시 자료 확인", status: "completed" },
        { content: "실적 비교", status: "in_progress" },
        { content: "결과 정리", status: "pending" },
      ] },
      { type: "reasoning_summary", id: "reasoning-1", summary: reasoningSummary },
      { type: "tool", id: "request-1", name: "SEC 공시 조회", status: "running" },
    ],
  },
  play: async ({ canvas }) => {
    const toggle = canvas.getByRole("button", { name: "실행 활동" });
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(toggle.querySelector(".openui-behind-the-scenes__toggle-label--shimmer")).toBeVisible();
    await expect(canvas.getByRole("status")).toHaveTextContent("할 일 1/3 완료");
    await expect(canvas.getByRole("status").querySelector(".lucide-list-todo")).toBeVisible();
    const checklist = within(canvas.getByRole("list", { name: "할 일 목록" }));
    await expect(checklist.getByText("공시 자료 확인")).toHaveTextContent("완료");
    await expect(checklist.getByText("실적 비교")).toHaveTextContent("진행 중");
    await expect(checklist.getByText("결과 정리")).toHaveTextContent("대기 중");
    for (const row of checklist.getAllByRole("listitem")) {
      await expect(row.querySelector(".lucide-list-todo[aria-hidden='true']")).toBeVisible();
    }
    const trace = within(canvas.getByRole("list", { name: "실행 단계" }));
    await expect(trace.getByText("실행 중", { exact: true })).toBeVisible();
    await expect(trace.getByText("SEC 공시 조회").closest("li")?.querySelector(".lucide-wrench[aria-hidden='true']")).toBeVisible();
    await expect(trace.getByText("요청을 해석하고 있습니다.").querySelector("svg")).toBeNull();
    const reasoning = trace.getByText("추론 요약", { exact: true });
    await expect(reasoning.closest("li")?.querySelector(".lucide-brain[aria-hidden='true']")).toBeVisible();
    const summaryText = trace.getByText(/공시의 비교 기간을 확인했습니다/);
    await expect(summaryText).toBeVisible();
    await expect(summaryText).toHaveTextContent(reasoningSummary, { normalizeWhitespace: false });
    await expect(summaryText).toHaveStyle({ whiteSpace: "pre-wrap" });
    await expect(trace.queryByRole("button", { name: "추론 요약" })).toBeNull();
    await userEvent.click(toggle);
    await expect(canvas.getByRole("button", { name: "SEC 공시 조회 · 실행 중" })).toHaveAttribute("aria-expanded", "false");
    await expect(toggle.querySelector(".lucide-wrench")).toBeVisible();
    await expect(canvas.getByText("할 일 1/3 완료")).toBeVisible();
    await expect(canvas.queryByRole("list", { name: "할 일 목록" })).toBeNull();
    await expect(summaryText).not.toBeVisible();
  },
};

export const Settled: Story = {
  args: {
    activities: [
      { type: "todos", todos: [{ content: "시장 자료 확인", status: "completed" }] },
      { type: "tool", id: "request-1", name: "SEC 공시 조회", status: "success" },
      { type: "tool", id: "request-2", name: "FRED 데이터 조회", status: "error" },
      { type: "tool", id: "request-3", name: "가격 조회", status: "running" },
    ],
  },
  play: async ({ canvas }) => {
    const toggle = canvas.getByRole("button", { name: "실행 활동" });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(toggle.querySelector(".openui-behind-the-scenes__toggle-label--shimmer")).toBeNull();
    await expect(canvas.getByText("할 일 1/1 완료")).toBeVisible();
    await userEvent.click(toggle);
    await expect(within(canvas.getByRole("list", { name: "할 일 목록" })).getByText("시장 자료 확인")).toBeVisible();
    const trace = within(canvas.getByRole("list", { name: "실행 단계" }));
    for (const row of trace.getAllByRole("listitem")) {
      await expect(row.querySelector(".lucide-wrench")).toBeVisible();
    }
    await expect(trace.getByText("완료", { exact: true })).toBeVisible();
    await expect(trace.getByText("실패", { exact: true })).toBeVisible();
    await expect(trace.getByText("완료 확인 안 됨", { exact: true })).toBeVisible();
  },
};
