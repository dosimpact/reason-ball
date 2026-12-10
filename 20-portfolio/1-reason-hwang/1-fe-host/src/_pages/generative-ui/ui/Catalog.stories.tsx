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
    await expect(canvas.getByRole("link", { name: /^FinancialChartPlot 독립 드래그 / })).toHaveAttribute("href", "#components-financialchartplot");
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
    window.history.replaceState(null, "", "#components-financialserieschart");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "FinancialSeriesChart" })).toBeVisible();
    await expect(canvas.getByRole("button", { name: /^Canvas \d+$/ })).toHaveAttribute("aria-pressed", "true");
    const components = within(canvas.getByRole("region", { name: "Canvas 컴포넌트" }));
    await expect(components.getAllByRole("link").map(link => link.getAttribute("href"))).toEqual(expect.arrayContaining([
      "#components-disclosure", "#components-financialchartplot", "#components-financialserieschart", "#components-querypanel",
    ]));
    const navigation = within(canvas.getByRole("navigation", { name: "라이브러리 항목" }));
    await expect(navigation.queryByRole("region", { name: "금융 차트 쇼케이스" })).not.toBeInTheDocument();
    await expect(navigation.queryByRole("region", { name: "데이터 연결" })).not.toBeInTheDocument();
    for (const name of ["Candlestick", "Line", "Area", "Baseline", "Histogram", "Two price scales", "Series markers · Price lines", "지표 전용 · 가격 없음"]) {
      await expect(navigation.queryByRole("link", { name: new RegExp(`^${name} `) })).not.toBeInTheDocument();
      const example = within(canvas.getByRole("region", { name }));
      await waitFor(() => expect(example.getByTestId("financial-series-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(0));
    }
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
    window.history.replaceState(null, "", "#components-disclosure");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await expect(await canvas.findByRole("heading", { name: "Disclosure" })).toBeVisible();
    await userEvent.click(canvas.getByRole("button", { name: /^components / }));
    await expect(navigation.queryByRole("link", { name: /^Disclosure / })).not.toBeInTheDocument();
  },
};

export const DropContainers: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-col");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const nav = within(canvas.getByRole("navigation", { name: "라이브러리 항목" }));
    const badge = "드롭 컨테이너";
    for (const name of ["Box", "Card", "Col", "Form", "Grid", "Row"]) {
      await expect(within(nav.getByRole("link", { name: new RegExp(`^${name} `) })).getByRole("img", { name: badge })).toBeVisible();
    }
    await expect(nav.getAllByRole("img", { name: badge })).toHaveLength(6);
    await expect(nav.queryByText(badge, { ignore: "title" })).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: /^Canvas \d+$/ }));
    for (const name of ["Disclosure", "QueryPanel"]) {
      await expect(within(nav.getByRole("link", { name: new RegExp(`^${name} `) })).getByRole("img", { name: badge })).toBeVisible();
    }
    await expect(nav.getAllByRole("img", { name: badge })).toHaveLength(2);

    await userEvent.type(canvas.getByRole("searchbox", { name: "항목 검색" }), "Disclosure");
    await userEvent.click(nav.getByRole("link", { name: /^Disclosure / }));
    const main = within(canvas.getByRole("main"));
    await expect(await main.findByRole("heading", { name: "Disclosure", level: 2 })).toBeVisible();
    await expect(main.getByText(badge)).toBeVisible();

    const preview = within(main.getByRole("group", { name: "렌더링 결과" }));
    await expect(preview.getByText("최근 12개월")).not.toBeVisible();
    await userEvent.click(preview.getByText("비교 근거 펼치기"));
    await expect(preview.getByRole("cell", { name: "최근 12개월" })).toBeVisible();
    await expect(main.queryByRole("alert")).not.toBeInTheDocument();
  },
};

export const DraggableBlocks: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-table");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const nav = within(canvas.getByRole("navigation", { name: "라이브러리 항목" }));
    const main = within(canvas.getByRole("main"));
    const independent = "독립 드래그";
    await expect(await main.findByRole("heading", { name: "Table", level: 2 })).toBeVisible();
    await expect(main.getByText(independent, { exact: true })).toBeVisible();
    await expect(main.queryByText("드롭 컨테이너", { exact: true })).not.toBeInTheDocument();

    async function checkDraggableLinks(names: string[]) {
      const links = nav.getAllByRole("link").filter(link => within(link).queryByRole("img", { name: independent }));
      await expect(links.map(link => link.getAttribute("href")).sort()).toEqual(names.map(name => `#components-${name.toLowerCase()}`).sort());
    }

    await checkDraggableLinks(["Box", "Card", "Carousel", "Chart", "Col", "Form", "Grid", "HtmlView", "Map", "RichTextEditor", "Row", "Table"]);
    await expect(nav.queryByText(independent, { ignore: "title" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /^Canvas \d+$/ }));
    await checkDraggableLinks([
      "DeskData", "Disclosure", "FinancialChart", "FinancialChartPlot", "FinancialChartSummary", "FinancialSeriesChart",
      "Heatmap", "QueryPanel", "RadarChart", "ResearchCanvasData", "ResearchCanvasRsi", "SankeyDiagram", "Treemap", "WaterfallChart",
    ]);

    await userEvent.click(nav.getByRole("link", { name: /^Disclosure / }));
    await expect(await main.findByRole("heading", { name: "Disclosure", level: 2 })).toBeVisible();
    await expect(main.getByText(independent, { exact: true })).toBeVisible();
    await expect(main.getByText("드롭 컨테이너", { exact: true })).toBeVisible();

    const legacy = within(canvas.getByRole("region", { name: "기존 저장본 호환" }));
    await userEvent.click(legacy.getByRole("link", { name: /^DeskData / }));
    await expect(await main.findByRole("cell", { name: "2026-01-02" })).toBeVisible();
    await userEvent.click(legacy.getByRole("link", { name: /^FinancialChart / }));
    await expect(await main.findByTestId("financial-chart-canvas")).toBeVisible();
    await userEvent.click(legacy.getByRole("link", { name: /^FinancialChartSummary / }));
    await userEvent.click(await main.findByText("지표 요약 · 1개", { exact: true }));
    await expect(main.getByText(/^SMA\(20\)/)).toBeVisible();
    await expect(main.queryByRole("alert")).not.toBeInTheDocument();
  },
};

export const EmptySearchRecovery: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const input = canvas.getByRole("searchbox", { name: "항목 검색" });
    const group = canvas.getByRole("combobox", { name: "컴포넌트 그룹" });
    const nav = within(canvas.getByRole("navigation", { name: "라이브러리 항목" }));
    await expect(canvas.getByRole("option", { name: "전체", selected: true })).toBeInTheDocument();
    await userEvent.selectOptions(group, "레이아웃");
    await expect(nav.getByRole("region", { name: "레이아웃" })).toBeVisible();
    await expect(nav.queryByRole("region", { name: "입력·폼" })).not.toBeInTheDocument();
    await userEvent.type(input, "RichTextEditor");
    await expect(canvas.getByRole("status")).toHaveTextContent("일치하는 항목이 없습니다");
    await userEvent.selectOptions(group, "");
    await expect(nav.getByRole("link", { name: /^RichTextEditor / })).toBeVisible();
    await userEvent.clear(input);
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
    window.history.replaceState(null, "", "#research-canvas-table");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "표", level: 2 })).toBeVisible();
    await expect(canvas.getByRole("button", { name: /^Canvas \d+$/ })).toHaveAttribute("aria-pressed", "true");
    const blocks = within(canvas.getByRole("region", { name: "리서치 캔버스 블록" }));
    await expect(blocks.getByRole("link", { name: /^표 / })).toHaveAttribute("href", "#research-canvas-table");
    const editor = canvas.getByRole("textbox", { name: "표 표 코드" }) as HTMLTextAreaElement;
    await expect(editor.value).toContain("Table");
    const preview = canvas.getByRole("group", { name: "렌더링 결과" });
    await expect(within(preview).getByRole("cell", { name: "기업 A" })).toBeVisible();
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

export const RichTextDocument: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-richtexteditor");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "RichTextEditor" })).toBeVisible();
    await expect(canvas.getByRole("link", { name: /^RichTextEditor 독립 드래그 / })).toHaveAttribute("href", "#components-richtexteditor");
    const report = await canvas.findByRole("textbox", { name: "보고서 본문" });
    await expect(within(report).getByRole("heading", { level: 3 })).toHaveTextContent("실적 요약");
    const empty = await canvas.findByRole("textbox", { name: "새 문서" });
    await expect(empty).toHaveAttribute("contenteditable", "true");
    await expect(canvas.queryByRole("alert")).not.toBeInTheDocument();
  },
};
