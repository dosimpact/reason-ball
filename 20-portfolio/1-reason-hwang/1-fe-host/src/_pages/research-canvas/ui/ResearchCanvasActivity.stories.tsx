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

const reasoningSummary = "### 공시 비교\n\n**비교할 지표**를 정리했습니다.";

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
      { type: "tool", id: "request-1", name: "read_company_filings", status: "running" },
    ],
  },
  play: async ({ canvas }) => {
    const toggle = canvas.getByRole("button", { name: "실행 활동" });
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(canvas.getByRole("status")).toHaveTextContent("할 일 1/3 완료");
    const checklist = within(canvas.getByRole("list", { name: "할 일 목록" }));
    const complete = checklist.getByText("공시 자료 확인").closest("li")!;
    const active = checklist.getByText("실적 비교").closest("li")!;
    const pending = checklist.getByText("결과 정리").closest("li")!;
    await expect(complete).toHaveTextContent("완료");
    await expect(active).toHaveTextContent("진행 중");
    await expect(pending).toHaveTextContent("대기 중");
    await expect(complete.querySelector(".lucide-circle-check[aria-hidden='true']")).toBeVisible();
    await expect(active.querySelector(".lucide-circle-dot[aria-hidden='true']")).toBeVisible();
    await expect(pending.querySelector(".lucide-circle[aria-hidden='true']")).toBeVisible();
    await expect(getComputedStyle(complete).color).not.toBe(getComputedStyle(pending).color);
    await expect(getComputedStyle(active).color).not.toBe(getComputedStyle(complete).color);
    const toolLog = canvas.getByText("도구 실행 기록");
    await expect(toolLog).toHaveTextContent("1건");
    await expect(canvas.getByText("기업 공시 조회")).not.toBeVisible();
    await userEvent.click(toolLog);
    const toolList = within(canvas.getByRole("list", { name: "도구 호출 목록" }));
    await expect(toolList.getByRole("listitem")).toHaveTextContent("기업 공시 조회 진행 중");
    const trace = within(canvas.getByRole("list", { name: "실행 단계" }));
    const status = trace.getByText("요청을 해석하고 있습니다.");
    await expect(status.querySelector("svg")).toBeNull();
    const heading = trace.getByRole("heading", { name: "공시 비교" });
    const reasoning = trace.getByRole("img", { name: "추론 요약" });
    await expect(reasoning.parentElement).toBe(heading.closest("li"));
    await expect(reasoning).toBeVisible();
    const summaryText = trace.getByText("비교할 지표", { exact: true });
    await expect(summaryText).toBeVisible();
    await expect(summaryText.tagName).toBe("STRONG");
    const fontSize = getComputedStyle(status).fontSize;
    await expect(heading).toHaveStyle({ fontSize });
    await expect(summaryText).toHaveStyle({ fontSize });
    await expect(trace.queryByText("추론 요약", { exact: true })).toBeNull();
    await userEvent.click(toggle);
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.getByRole("status")).toHaveTextContent("할 일 1/3 완료");
    await expect(canvas.getByText("현재 작업 · 실적 비교")).toBeVisible();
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
    await expect(canvas.getByText("할 일 1/1 완료")).toBeVisible();
    toggle.focus();
    await userEvent.keyboard("{Enter}");
    await expect(within(canvas.getByRole("list", { name: "할 일 목록" })).getByText("시장 자료 확인")).toBeVisible();
    const toolLog = canvas.getByText("도구 실행 기록");
    await expect(toolLog.closest("details")).not.toHaveAttribute("open");
    await userEvent.click(toolLog);
    await expect(toolLog.closest("details")).toHaveAttribute("open");
    const trace = within(canvas.getByRole("list", { name: "도구 호출 목록" }));
    const complete = trace.getByText("완료", { exact: true }).closest("li")!;
    const failed = trace.getByText("실패", { exact: true }).closest("li")!;
    const unconfirmed = trace.getByText("결과 미확인", { exact: true }).closest("li")!;
    await expect(complete.querySelector(".lucide-circle-check")).toBeVisible();
    await expect(failed.querySelector(".lucide-circle-x")).toBeVisible();
    await expect(unconfirmed.querySelector(".lucide-circle-minus")).toBeVisible();
    await expect(getComputedStyle(failed).color).not.toBe(getComputedStyle(unconfirmed).color);
    await userEvent.click(toolLog);
    await expect(toolLog.closest("details")).not.toHaveAttribute("open");
    await expect(canvas.getByText("결과 미확인", { exact: true })).not.toBeVisible();
  },
};

export const Narrow: Story = {
  args: {
    initialStatus: "실행을 준비하고 있습니다…",
    activities: [{
      type: "todos",
      todos: [{
        content: "공시의 매출 인식 기준과 회사가 사업 부문별로 제시한 전망을 최근 두 분기와 대조합니다.",
        status: "in_progress",
      }],
    }],
  },
  decorators: [(Story) => <div style={{ width: 280 }}><Story /></div>],
  play: async ({ canvas }) => {
    const toggle = canvas.getByRole("button", { name: "실행 활동" });
    const checklist = canvas.getByRole("list", { name: "할 일 목록" });
    await expect(checklist.scrollWidth).toBeLessThanOrEqual(checklist.clientWidth);
    await userEvent.click(toggle);
    const status = canvas.getByRole("status");
    await expect(status).toHaveTextContent("할 일 0/1 완료");
    await expect(status).toHaveTextContent("현재 작업 · 공시의 매출 인식 기준");
    await expect(status.scrollWidth).toBeLessThanOrEqual(status.clientWidth);
  },
};

export const RunningWithoutChecklist: Story = {
  args: {
    initialStatus: "실행을 준비하고 있습니다…",
    activities: [{ type: "tool", id: "request-1", name: "read_market_closes", status: "running" }],
  },
  play: async ({ canvas }) => {
    await expect(canvas.getByRole("status")).toHaveTextContent("현재 작업 · 시장 종가 조회");
    await userEvent.click(canvas.getByRole("button", { name: "실행 활동" }));
    await expect(canvas.getByRole("status")).toHaveTextContent("현재 작업 · 시장 종가 조회");
  },
};
