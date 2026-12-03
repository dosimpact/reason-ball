import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";
import { indexCanvasProgram } from "../model/canvas-program";
import type { Block } from "../model/research-canvas";
import { ResearchCanvasGrid } from "./ResearchCanvasGrid";
import "./research-canvas.css";

const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, [
  "root = Col([note, second])",
  'note = Card([Title("첫 번째 메모"), Text("첫 번째 분석 메모")])',
  'second = Card([Title("두 번째 메모"), Text("두 번째 분석 메모")])',
].join("\n"));
const [first, second] = snapshot.blocks;

const meta = {
  title: "Research Canvas/Block Controls",
  component: ResearchCanvasGrid,
  parameters: { layout: "fullscreen" },
  decorators: [Story => <div className="research-canvas-shell" style={{ padding: 48 }}><Story /></div>],
  args: { snapshot },
} satisfies Meta<typeof ResearchCanvasGrid>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Editable: Story = {
  args: {
    snapshot: { ...snapshot, blocks: [{ ...first, source: "SEC EDGAR", sourceUrl: "https://www.sec.gov/" }, second] },
    selected: [first.id], onSelect: fn(), onPatch: fn(), onRemove: fn(), onMove: fn(),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const [article] = canvas.getAllByRole("article");
    const block = within(article);
    const move = block.getByRole("button", { name: `${first.title} 이동` });
    const pin = block.getByRole("button", { name: "고정" });
    const remove = block.getByRole("button", { name: `${first.title} 삭제` });
    const title = block.getByRole("button", { name: new RegExp(`^${first.title}$`) });

    const toolbar = block.getByRole("group", { name: `${first.title} 블록 도구` });
    await expect(block.getByText("데이터 근거", { exact: true })).not.toBeVisible();
    await expect(block.getByRole("link", { name: "SEC EDGAR" })).toBeVisible();
    await expect(block.queryByRole("button", { name: /전체화면/ })).not.toBeInTheDocument();
    await expect(article).toHaveStyle({ borderTopWidth: "1px", borderTopStyle: "solid" });
    await expect(toolbar.getBoundingClientRect().left).toBeGreaterThanOrEqual(article.getBoundingClientRect().left);
    await expect(move.getBoundingClientRect().right).toBeLessThan(article.getBoundingClientRect().right);
    await expect(title).toHaveAttribute("aria-pressed", "true");
    await expect(pin).toHaveAttribute("aria-pressed", "false");
    for (const button of [move, pin, remove]) {
      await expect(button).toBeVisible();
    }

    move.focus();
    await userEvent.keyboard("{Alt>}{ArrowDown}{/Alt}");
    await expect(args.onMove).toHaveBeenCalledWith(first.id, second.id, "after");
    await userEvent.click(pin);
    await expect(args.onPatch).toHaveBeenCalledWith(first.id, { pinned: true }, true);
    await userEvent.click(remove);
    await expect(args.onRemove).toHaveBeenCalledWith(first.id);
    await expect(args.onSelect).not.toHaveBeenCalled();
    await userEvent.click(title);
    await expect(args.onSelect).toHaveBeenCalledWith(first.id, "single");
  },
};

export const ReadOnly: Story = {
  args: {
    frozen: true,
    snapshot: { ...snapshot, blocks: [{ ...first, source: "SEC EDGAR", asOf: "2026-06-27" }, second] },
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("article")).toHaveLength(2);
    await expect(canvas.getByText("첫 번째 분석 메모")).toBeVisible();
    await expect(canvas.getByText("SEC EDGAR · 기준일 2026-06-27")).toBeVisible();
    await expect(canvas.getByText("데이터 근거", { exact: true })).not.toBeVisible();
    await expect(canvas.queryByRole("button")).not.toBeInTheDocument();
    for (const article of canvas.getAllByRole("article")) {
      await expect(getComputedStyle(article).borderTopColor).not.toBe("rgb(37, 99, 235)");
    }
  },
};

const inheritedSource = { source: "Yahoo Finance", sourceUrl: "https://finance.yahoo.com/quote/AAPL/", analysisAt: "2026-11-25T00:00:00Z" };
const nested = indexCanvasProgram({ ticker: "", blocks: [] }, [
  "root = Col([panel])",
  'panel = Card([Title("AAPL RSI"), settings, method])',
  'settings = Col([Text("RSI 계산 기간"), plot])',
  'plot = Card([Text("14봉 기준 상대강도지수")])',
  'method = Disclosure("계산 기준", [Text("완료 봉을 기준으로 계산합니다.")])',
].join("\n"), new Map<string, Partial<Block>>([
  ["panel", inheritedSource],
  ["settings", { ...inheritedSource, title: "AAPL RSI" }],
  ["plot", { ...inheritedSource, title: "AAPL RSI", sourceUrl: "https://finance.yahoo.com/quote/AAPL/history/" }],
]));

export const NestedPanel: Story = {
  args: { snapshot: nested, onSelect: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText("AAPL RSI", { exact: true })).toHaveLength(1);
    await expect(canvas.getByRole("heading", { name: "AAPL RSI" })).toBeVisible();
    await expect(canvas.getAllByRole("link", { name: "Yahoo Finance" })).toHaveLength(2);
    await expect(canvas.getByText(`분석 시각 ${new Date(inheritedSource.analysisAt).toLocaleString("ko-KR")}`)).toBeVisible();
    await expect(canvas.getByText("계산 기준", { exact: true })).toBeVisible();

    const settings = canvas.getByRole("button", { name: /^AAPL RSI · 분석 그룹$/ });
    const settingsArticle = settings.closest("article")!;
    const plot = canvas.getByText("14봉 기준 상대강도지수").closest("article")!;
    const restingBorder = getComputedStyle(canvasElement).getPropertyValue("--border").trim();
    await expect(settingsArticle).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    await expect(plot).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    plot.focus();
    await expect(plot).toHaveStyle({ borderTopColor: "rgb(37, 99, 235)" });
    await expect(settingsArticle).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    await expect(canvas.getByRole("heading", { name: "AAPL RSI" }).closest("article")).toHaveStyle({ borderTopColor: restingBorder });
    settings.focus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onSelect).toHaveBeenCalledWith(nested.blocks[1].id, "toggle");
  },
};

export const NestedSelected: Story = {
  args: { snapshot: nested, selected: [nested.blocks[1].id], onSelect: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const settings = canvas.getByRole("button", { name: /^AAPL RSI · 분석 그룹$/ }).closest("article");
    await expect(settings).toHaveStyle({ borderTopColor: "rgb(37, 99, 235)", borderTopWidth: "1px" });
    await expect(canvas.getByText("14봉 기준 상대강도지수").closest("article")).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
  },
};

export const CompactAction: Story = {
  args: {
    snapshot: indexCanvasProgram({ ticker: "", blocks: [] }, [
      "root = Col([panel])",
      'panel = Card([Title("검토"), actions])',
      'actions = Col([IconButton("check", @Set($message, "갱신됨"), "표시 전환"), Text($message)])',
      '$message = "준비됨"',
    ].join("\n")),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const actions = within(canvas.getByRole("article", { name: /^분석 그룹$/ }));
    const toolbar = actions.getByRole("group", { name: "분석 그룹 블록 도구" });
    const control = actions.getByRole("button", { name: "표시 전환" });
    await userEvent.hover(control);
    await expect(toolbar.getBoundingClientRect().bottom).toBeLessThanOrEqual(control.getBoundingClientRect().top);
    await userEvent.click(control);
    await expect(actions.getByText("갱신됨")).toBeVisible();
  },
};

const naturalHeight = indexCanvasProgram({ ticker: "", blocks: [] }, [
  "root = Col([short, tall])",
  'short = Card([Title("요약"), Text("짧은 분석 메모")])',
  'tall = Card([Title("자세한 분석"), Text("가격 및 거래량"), Text("공시 자료"), Text("메모 마지막 줄")])',
].join("\n"));

export const NaturalHeight: Story = {
  args: { snapshot: { ...naturalHeight, state: { $researchCanvasColumns: 2 } } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const short = canvas.getByRole("article", { name: /^요약$/ });
    const tall = canvas.getByRole("article", { name: /^자세한 분석$/ });
    const lastLine = within(tall).getByText("메모 마지막 줄");
    await expect(lastLine).toBeVisible();
    await expect(canvas.queryByRole("combobox", { name: "그리드 템플릿" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /크기 조절/ })).not.toBeInTheDocument();
    for (const article of [short, tall]) {
      const framedCard = article.querySelector(":scope > .research-canvas-block-content > [data-slot=card]");
      await expect(article).toHaveStyle({ borderTopWidth: "1px", borderBottomWidth: "1px", borderTopStyle: "solid" });
      await expect(framedCard).toHaveStyle({ borderTopWidth: "0px", borderRadius: "0px", boxShadow: "none" });
      const toolbar = within(article).getByRole("group", { name: /블록 도구/ });
      await expect(toolbar.getBoundingClientRect().top).toBeGreaterThan(article.getBoundingClientRect().top);
      await expect(toolbar.getBoundingClientRect().bottom).toBeLessThanOrEqual(framedCard!.getBoundingClientRect().top);
    }

    await waitFor(async () => {
      const compact = short.getBoundingClientRect();
      const expanded = tall.getBoundingClientRect();
      await expect(expanded.height).toBeGreaterThan(compact.height);
      await expect(Math.abs(expanded.top - compact.bottom - 12)).toBeLessThanOrEqual(1);
      await expect(lastLine.getBoundingClientRect().bottom).toBeLessThanOrEqual(expanded.bottom);
    });
  },
};

const nestedQuery = indexCanvasProgram({ ticker: "", blocks: [] }, [
  'root = Col([panel])',
  'panel = Card([Title("중첩 조회"), query])',
  'query = QueryPanel([contents], Action([]))',
  'contents = Col([Caption("실제 콘텐츠 높이"), plotPanel, tablePanel])',
  'plotPanel = Card([Title("조회 차트"), plot])',
  'tablePanel = Card([Title("조회 표"), table])',
  'plot = Chart("line", [{date:"2026-01",value:10},{date:"2026-02",value:12}], "date")',
  'table = Table(["월", "값"], [["2026-01",10],["2026-02",12]])',
].join("\n"));

export const NestedQueryNaturalHeight: Story = {
  args: { snapshot: nestedQuery },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "데이터 새로고침" })).toBeVisible();
    await waitFor(() => expect(canvasElement.querySelector("svg[role=img]")?.getBoundingClientRect().width ?? 0).toBeGreaterThan(200));
    for (const item of canvasElement.querySelectorAll<HTMLElement>(".react-grid-item.cssTransforms")) {
      await expect(getComputedStyle(item).transitionDuration).toBe("0s");
    }
    const data = canvas.getByRole("table");
    await expect(data).toHaveTextContent("2026-02");
    await expect(data.getBoundingClientRect().width).toBeGreaterThan(200);
    const plotPanel = canvas.getByRole("article", { name: "조회 차트" });
    const tablePanel = canvas.getByRole("article", { name: "조회 표" });
    await waitFor(async () => {
      const plot = plotPanel.getBoundingClientRect();
      const table = tablePanel.getBoundingClientRect();
      await expect(Math.abs(table.top - plot.bottom - 12)).toBeLessThanOrEqual(1);
      await expect(data.getBoundingClientRect().bottom).toBeLessThanOrEqual(table.bottom);
    });
  },
};

const inlineTableAndChart = [
  "root = Col([panel])",
  'panel = Card([Title("인라인 표와 차트"), Table(["월", "값"], [["1월",10],["2월",12]]), Chart("line", [{month:"1월",value:10},{month:"2월",value:12}], "month")])',
].join("\n");

export const InlineTableAndChart: Story = {
  args: {
    snapshot: indexCanvasProgram({ ticker: "", blocks: [] }, inlineTableAndChart),
    onLayouts: fn(),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const parent = canvas.getByRole("article", { name: "인라인 표와 차트" });
    const table = within(parent).getByRole("article", { name: /^표$/ });
    const chart = within(parent).getByRole("article", { name: /^차트$/ });
    const restingBorder = getComputedStyle(canvasElement).getPropertyValue("--border").trim();
    await expect(parent).toHaveStyle({ borderTopColor: restingBorder });
    for (const article of [parent, table, chart]) {
      await expect(article).toHaveStyle({ borderTopWidth: "1px", borderTopStyle: "solid" });
    }
    await expect(table).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    await expect(chart).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    const tableWidth = table.getBoundingClientRect().width;
    await userEvent.click(within(table).getByRole("table"));
    await expect(table).toHaveFocus();
    await expect(table).toHaveStyle({ borderTopColor: "rgb(37, 99, 235)" });
    await expect(table.getBoundingClientRect().width).toBe(tableWidth);
    await expect(parent).toHaveStyle({ borderTopColor: restingBorder });
    within(chart).getByRole("button", { name: "차트 이동" }).focus();
    await expect(chart).toHaveStyle({ borderTopColor: "rgb(37, 99, 235)" });
    await expect(table).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    await userEvent.click(canvasElement);
    await expect(parent).toHaveStyle({ borderTopColor: restingBorder });
    await expect(table).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    await expect(chart).toHaveStyle({ borderTopColor: "rgba(0, 0, 0, 0)" });
    await expect(within(table).getByRole("button", { name: "표 이동" })).toBeEnabled();
    await expect(within(chart).getByRole("button", { name: "차트 이동" })).toBeEnabled();
    await expect(within(table).getByRole("table")).toHaveTextContent("2월");
    await expect(within(chart).getByRole("img", { name: /line chart/ })).toBeVisible();
    await waitFor(() => {
      const gap = chart.getBoundingClientRect().top - table.getBoundingClientRect().bottom;
      return expect(Math.abs(gap - 12)).toBeLessThanOrEqual(1);
    });
  },
};
