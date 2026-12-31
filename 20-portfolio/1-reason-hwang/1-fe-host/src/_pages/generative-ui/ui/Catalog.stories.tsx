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
    await expect(canvas.queryByText("사용법")).not.toBeInTheDocument();
    await expect(canvas.getByText(/^TradingView Lightweight Charts 기반/)).toBeVisible();
    await expect(canvas.getByText(/^FinancialChartPlot\(snapshot:/)).toBeVisible();
    await expect(canvas.getByText(/^서버·모델 호출 없이 가상 스냅샷/)).toBeVisible();
    await waitFor(() => expect(canvas.getAllByTestId("financial-chart-canvas")).toHaveLength(2));
    for (const chart of canvas.getAllByTestId("financial-chart-canvas")) {
      await waitFor(() => expect(chart.querySelectorAll("canvas").length).toBeGreaterThan(1));
    }
    await expect(canvas.getByText("표시할 가격 데이터가 없습니다.")).toBeVisible();
    const example = within(canvas.getByRole("region", { name: "캔들·거래량·SMA·RSI·MACD" }));
    await expect(example.queryByText("캔들·거래량·SMA·RSI·MACD")).not.toBeInTheDocument();
    await expect(example.queryByText("렌더링 결과")).not.toBeInTheDocument();
    const emptyExample = within(canvas.getByRole("region", { name: "빈 데이터 안내" }));
    await expect(emptyExample.getByText("OpenUI Lang 코드").closest("details")).not.toHaveAttribute("open");
    await userEvent.click(emptyExample.getByText("OpenUI Lang 코드"));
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
    window.history.replaceState(null, "", "#components-indicatorcontrols");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "IndicatorControls" })).toBeVisible();
    const preview = within(canvas.getByRole("group", { name: "렌더링 결과" }));
    await waitFor(() => expect(preview.getByTestId("financial-chart-canvas").querySelectorAll("canvas").length).toBeGreaterThan(1));
    const calls = await preview.findByText(/^조회 횟수: [1-9]\d*$/);
    const initial = Number(calls.textContent?.split(": ")[1]);
    const settings = within(preview.getByRole("region", { name: "지표 설정" }));
    await userEvent.click(settings.getByRole("button", { name: "지표 추가" }));
    await expect(settings.getByRole("status")).toHaveTextContent("적용하지 않은 초안");
    await expect(preview.getByText(`조회 횟수: ${initial}`)).toBeVisible();
    await userEvent.click(settings.getByRole("button", { name: "지표 설정 적용 · 차트 조회" }));
    await expect(settings.getByRole("status")).toHaveTextContent("적용된 설정");
    await expect(await preview.findByText(`조회 횟수: ${initial + 1}`)).toBeVisible();
    await userEvent.click(preview.getByRole("button", { name: "데이터 새로고침" }));
    await expect(await preview.findByText(`조회 횟수: ${initial + 2}`)).toBeVisible();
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
      "#components-financialchartplot", "#components-financialserieschart", "#components-indicatorcontrols",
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
    for (const [label, names] of Object.entries({
      "레이아웃": ["Col", "Row", "Grid"],
      "박스·카드": ["Box", "Card"],
      "캐러셀·팝오버": ["Carousel", "Popover"],
      "구분선·여백": ["Divider", "Spacer"],
    })) {
      const group = within(nav.getByRole("region", { name: label }));
      const links = group.getAllByRole("link");
      await expect(links).toHaveLength(names.length);
      for (const name of names) {
        await expect(group.getByRole("link", { name: new RegExp(`^${name} `) })).toBeVisible();
      }
    }
    const badge = "드롭 컨테이너";
    for (const name of ["Col", "Grid", "Row"]) {
      await expect(within(nav.getByRole("link", { name: new RegExp(`^${name} `) })).getByRole("img", { name: badge })).toBeVisible();
    }
    await expect(nav.getAllByRole("img", { name: badge })).toHaveLength(3);
    for (const name of ["Box", "Card", "Form"]) {
      const link = within(nav.getByRole("link", { name: new RegExp(`^${name} `) }));
      await expect(link.getByRole("img", { name: "독립 드래그" })).toBeVisible();
      await expect(link.queryByRole("img", { name: badge })).not.toBeInTheDocument();
    }
    await expect(nav.queryByText(badge, { ignore: "title" })).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: /^Canvas \d+$/ }));
    await expect(await canvas.findByRole("heading", { name: "FinancialChartPlot" })).toBeVisible();
    await expect(nav.queryAllByRole("img", { name: badge })).toHaveLength(0);
    for (const name of ["Disclosure", "QueryPanel"]) {
      const search = canvas.getByRole("searchbox", { name: "항목 검색" });
      await userEvent.type(search, name);
      await expect(canvas.getByText("선택한 종류에 일치하는 항목이 없습니다.")).toBeVisible();
      await userEvent.clear(search);
    }

    await userEvent.click(canvas.getByRole("button", { name: /^components / }));
    await userEvent.click(nav.getByRole("link", { name: /^Card / }));
    const main = within(canvas.getByRole("main"));
    await expect(await main.findByRole("heading", { name: "Card", level: 2 })).toBeVisible();
    await expect(main.queryByText(badge, { exact: true })).not.toBeInTheDocument();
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

    await checkDraggableLinks(["Box", "Card", "Carousel", "Chart", "Col", "Form", "Grid", "Map", "RichTextEditor", "Row", "Table"]);
    await expect(nav.queryByText(independent, { ignore: "title" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /^Canvas \d+$/ }));
    await checkDraggableLinks([
      "DeskData", "FinancialChart", "FinancialChartPlot", "FinancialChartSummary", "FinancialSeriesChart",
      "FlowGraph", "Heatmap", "RadarChart", "ResearchCanvasData", "ResearchCanvasRsi", "SankeyDiagram", "Treemap", "WaterfallChart",
    ]);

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
    const nav = within(canvas.getByRole("navigation", { name: "라이브러리 항목" }));
    await userEvent.click(canvas.getByRole("button", { name: /^components / }));
    await userEvent.type(input, "RichTextEditor");
    await expect(nav.getByRole("link", { name: /^RichTextEditor / })).toBeVisible();
    await userEvent.clear(input);
    await userEvent.type(input, "no-such-example");
    await expect(canvas.getByText("선택한 종류에 일치하는 항목이 없습니다.")).toBeVisible();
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
    await userEvent.click(canvas.getByText("OpenUI Lang 코드"));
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

export const Colors: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#colors");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Colors" })).toBeVisible();
    await expect(canvas.getByRole("button", { name: "Colors" })).toHaveAttribute("aria-pressed", "true");
    await expect(canvas.queryByRole("region", { name: "상태·장식" })).not.toBeInTheDocument();
    const backgrounds = within(canvas.getByRole("region", { name: "상태 배경" }));
    await expect(backgrounds.getAllByRole("listitem")).toHaveLength(6);
    await expect(backgrounds.getByRole("button", { name: "success 이름 복사" })).toBeVisible();
    if (args.theme === "light") {
      await waitFor(() => expect(backgrounds.getAllByRole("button", { name: /HEX 복사$/ }).map(el => el.textContent))
        .toEqual(["#E3EDF5", "#ECF0E8", "#F6E4D2", "#F8E7E3", "#EEE8F5", "#E5DFE1"]));
    }
    const base = within(canvas.getByRole("region", { name: "기준색" }));
    await expect(base.getAllByRole("listitem")).toHaveLength(5);
    await waitFor(() => expect(base.getByRole("button", { name: "--iui-steel-blue HEX 복사" })).toHaveTextContent(/^#[A-F0-9]{6}$/));
    const palette = canvas.getByRole("region", { name: "Chart Color Palette" });
    await userEvent.click(canvas.getByRole("button", { name: /Chart Color Palette.*16/ }));
    const chart = within(palette);
    await expect(chart.getAllByRole("listitem")).toHaveLength(16);
    for (const [name, count] of [["차트 계열", 8], ["상승·하락·보합", 3], ["차트 배경·축", 5]] as const) {
      await expect(within(chart.getByRole("list", { name })).getAllByRole("listitem")).toHaveLength(count);
    }
    await expect(palette.scrollWidth).toBeLessThanOrEqual(palette.clientWidth);
    if (args.theme === "light") {
      await waitFor(() => expect(chart.getAllByRole("button", { name: /HEX 복사$/ }).slice(0, 11).map(el => el.textContent))
        .toEqual(["#006FEC", "#008564", "#843AFF", "#C45100", "#D00082", "#007BA0", "#707C00", "#E01440", "#008703", "#D64100", "#6A7278"]));
    }
    const search = canvas.getByRole("searchbox", { name: "항목 검색" });
    await userEvent.type(search, "chart3");
    await expect(canvas.getByRole("button", { name: "chart3 이름 복사" })).toBeVisible();
    await expect(chart.getAllByRole("listitem")).toHaveLength(1);
    await expect(canvas.getByRole("button", { name: /Chart Color Palette.*1$/ })).toBeVisible();
    await expect(canvas.queryByRole("region", { name: "기준색" })).not.toBeInTheDocument();
    await userEvent.clear(search);
    await waitFor(() => expect(canvas.getAllByRole("button", { name: /HEX 복사$/ }).every(button => /^#[A-F0-9]{6,8}$/.test(button.textContent ?? ""))).toBe(true));
  },
};

export const DarkColors: Story = {
  ...Colors,
  args: { theme: "dark" },
  render: args => <div className="w-full max-w-[390px]"><LibStory {...args} /></div>,
};

export const SvgPalette: Story = {
  beforeEach: () => {
    const previous = window.location.href;
    window.history.replaceState(null, "", "#components-svg");
    return () => { window.history.replaceState(null, "", previous); };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const drawing = within(await canvas.findByRole("region", { name: "도형" }));
    await expect(drawing.getAllByRole("link")).toHaveLength(10);
    await expect(canvas.queryByRole("link", { name: /^HtmlView/ })).not.toBeInTheDocument();
    const main = canvas.getByRole("main");
    await expect(await within(main).findByRole("heading", { name: "Svg" })).toBeVisible();
    await expect(main.querySelector("circle")).toHaveAttribute("fill", "var(--iui-chart-1)");
    await expect(main.querySelector("rect")).toHaveAttribute("fill", "var(--iui-chart-2)");
    await expect(Array.from(main.querySelectorAll("line"), line => line.getAttribute("stroke")))
      .toEqual(["var(--iui-chart-up)", "var(--iui-chart-down)", "var(--iui-chart-neutral)"]);
    await expect(within(main).queryByRole("alert")).not.toBeInTheDocument();
  },
};
