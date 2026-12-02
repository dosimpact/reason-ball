import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { LibStory } from "./catalog/lib-story";

const meta = { title: "Generative UI/Catalog", component: LibStory, args: { theme: "light" } } satisfies Meta<typeof LibStory>;
export default meta;
type Story = StoryObj<typeof meta>;

export const TradingViewChart: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-financialchartplot");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("searchbox", { name: "항목 검색" }), "TradingView");
    await expect(canvas.getByRole("link", { name: /^FinancialChartPlot\s+\d+$/ })).toHaveAttribute("href", "#components-financialchartplot");
    await expect(canvas.getByRole("heading", { name: "FinancialChartPlot" })).toBeVisible();
    await waitFor(() => expect(canvas.getAllByTestId("financial-chart-canvas")).toHaveLength(2));
    for (const chart of canvas.getAllByTestId("financial-chart-canvas")) {
      await waitFor(() => expect(chart.querySelectorAll("canvas").length).toBeGreaterThan(1));
    }
    await expect(canvas.getByText("표시할 가격 데이터가 없습니다.")).toBeVisible();
    const editor = canvas.getByRole("textbox", { name: "FinancialChartPlot 빈 데이터 안내 코드" });
    const panel = within(editor.closest("section")!);
    await userEvent.clear(editor);
    await userEvent.type(editor, 'root = Text("차트 예제 편집 확인");', { delay: 0 });
    await userEvent.click(panel.getByRole("button", { name: "코드 적용" }));
    await expect(panel.getByText("차트 예제 편집 확인", { exact: true })).toBeVisible();
    await userEvent.click(panel.getByRole("button", { name: "초기화" }));
    await expect(panel.getByText("표시할 가격 데이터가 없습니다.")).toBeVisible();
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};

export const FinancialShowcases: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#financial-combined");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: /^financial · 금융 \d+$/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(canvas.getByRole("button", { name: /^components / }));
    await expect(canvas.queryByRole("link", { name: /FinancialChartPlot|FinancialSeriesChart/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /^financial · 금융 \d+$/ }));
    const components = within(canvas.getByRole("region", { name: "금융 컴포넌트" }));
    await expect(components.getAllByRole("link").map(link => link.getAttribute("href")).sort()).toEqual([
      "#components-financialchartplot", "#components-financialserieschart", "#components-querypanel",
    ]);
    const group = canvas.getByRole("region", { name: "금융 차트 쇼케이스" });
    for (const name of ["캔들 · 거래량", "SMA(20) 오버레이", "RSI(14) 패널", "MACD(12,26,9) 패널", "캔들 · 지표 통합"]) {
      await expect(within(group).getByRole("link", { name: new RegExp(name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) })).toBeVisible();
    }
    await waitFor(() => expect(canvas.getByTestId("financial-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(1));
    await expect(canvas.getByText(/화면 확인용 가상 데이터/)).toBeVisible();
  },
};

export const FinancialV2Showcases: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#financial-multi-instance");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("searchbox", { name: "항목 검색" }), "financial");
    for (const [id, label] of [
      ["financial-multi-instance", "SMA(10)"],
      ["financial-bands-psar", "BBANDS(20)"],
      ["financial-partial-error", "표시 확인용 계산 오류"],
    ]) {
      const link = canvasElement.querySelector<HTMLAnchorElement>(`a[href="#${id}"]`)!;
      await expect(link).toBeVisible();
      window.history.replaceState(null, "", `#${id}`);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
      await waitFor(() => expect(canvasElement.querySelector("main")).toHaveAttribute("id", id));
      await waitFor(() => expect(canvas.getByTestId("financial-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(1));
      await userEvent.click(canvas.getByText("지표 요약", { selector: "summary" }));
      await expect(canvas.getByRole("cell", { name: label })).toBeVisible();
      if (id === "financial-partial-error") {
        await expect(canvas.getByRole("cell", { name: "준비 구간 / 값 없음" })).toBeVisible();
      }
      await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
    }
  },
};

export const FinancialQuerySettings: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-querypanel");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "QueryPanel" })).toBeVisible();
    const preview = within(canvas.getByRole("group", { name: "렌더링 결과" }));
    await waitFor(() => expect(preview.getByTestId("financial-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(1));
    const calls = await preview.findByText(/^조회 횟수: [1-9]\d*$/);
    const initial = Number(calls.textContent?.split(": ")[1]);
    await expect(preview.getByRole("button", { name: "지표 추가", hidden: true })).not.toBeVisible();
    await userEvent.click(preview.getByText("조회 조건"));
    const settings = within(preview.getByRole("region", { name: "지표 설정" }));
    await userEvent.click(settings.getByRole("button", { name: "지표 추가" }));
    await expect(settings.getByRole("status")).toHaveTextContent("적용하지 않은 초안");
    await expect(preview.getByText(`조회 횟수: ${initial}`)).toBeVisible();
    await userEvent.click(settings.getByRole("button", { name: "지표 설정 적용 · 차트 조회" }));
    await expect(settings.getByRole("status")).toHaveTextContent("적용된 설정");
    await expect(await preview.findByText(`조회 횟수: ${initial + 1}`)).toBeVisible();
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};

export const GeneralFinancialTypes: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#financial-series-line");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const types = within(canvas.getByRole("region", { name: "기본 차트 유형" }));
    for (const name of ["Candlestick", "Line", "Area", "Baseline", "Histogram"]) {
      await expect(types.getByRole("link", { name: new RegExp(`^${name}`) })).toBeVisible();
    }
    await expect(canvas.getByRole("region", { name: "축·마커·기준선" })).toBeVisible();
    for (const id of ["candlestick", "line", "area", "baseline", "histogram", "twoscales", "annotations", "indicatoronly"]) {
      window.history.replaceState(null, "", `#financial-series-${id}`);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
      await waitFor(() => expect(canvasElement.querySelector("main")).toHaveAttribute("id", `financial-series-${id}`));
      await waitFor(() => expect(canvas.getByTestId("financial-series-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(0));
      await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
    }
  },
};

export const EmptySearchRecovery: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const input = canvas.getByRole("searchbox", { name: "항목 검색" });
    await userEvent.type(input, "no-such-example");
    await expect(canvas.getByRole("status")).toHaveTextContent("일치하는 항목이 없습니다");
    await userEvent.click(canvas.getByRole("button", { name: "검색어 지우기" }));
    await expect(input).toHaveFocus();
    await expect(input).toHaveValue("");
    await expect(canvas.getByRole("navigation", { name: "라이브러리 항목" }).querySelector("a")).toBeVisible();
  },
};

export const ResearchCanvas: Story = {
  args: { theme: "dark" },
  render: args => <div className="w-full max-w-[390px]"><LibStory {...args} /></div>,
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#research-canvas-sec");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: /^리서치 캔버스 17$/ })).toHaveAttribute("aria-pressed", "true");
    const connectors = canvas.getByRole("region", { name: "데이터 연결" });
    await expect(within(connectors).getByRole("link", { name: /SEC 분기 재무/ })).toHaveAttribute("href", "#research-canvas-sec");
    await expect(canvas.getByRole("heading", { name: /^SEC 분기 재무$/, level: 2 })).toBeVisible();
    const editor = canvas.getByRole("textbox", { name: "SEC 분기 재무 SEC 분기 재무 코드" }) as HTMLTextAreaElement;
    await expect(editor.value).toContain("ResearchCanvasData");
    const preview = canvas.getByRole("group", { name: "렌더링 결과" });
    await expect(within(preview).getByRole("cell", { name: /^120$/ })).toBeVisible();
    await expect(editor.getBoundingClientRect().top).toBeGreaterThan(preview.getBoundingClientRect().bottom);
    await expect(getComputedStyle(preview).backgroundColor).toBe(getComputedStyle(preview.closest(".lib-story")!).backgroundColor);
    await expect(preview.scrollWidth).toBeLessThanOrEqual(preview.clientWidth);
  },
};

export const SignedStackedChart: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-chart");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const chart = await canvas.findByRole("img", { name: "bar chart of Fed, TGA, RRP, 순변화 by day" });
    const bars = [...chart.querySelectorAll("rect")];
    await expect(bars).toHaveLength(6);
    await expect(bars.every(bar => Number(bar.getAttribute("height")) > 0)).toBe(true);
    const [fed, treasury, reverseRepo] = bars;
    const bottom = (bar: Element) => Number(bar.getAttribute("y")) + Number(bar.getAttribute("height"));
    await expect(Number(treasury.getAttribute("y"))).toBeCloseTo(bottom(fed));
    await expect(Number(reverseRepo.getAttribute("y"))).toBeCloseTo(bottom(treasury));
    await expect(chart.querySelectorAll("path")).toHaveLength(1);
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};
