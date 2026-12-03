import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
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
  args: { selected: [first.id], onSelect: fn(), onPatch: fn(), onRemove: fn(), onMove: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const [article] = canvas.getAllByRole("article");
    const block = within(article);
    const move = block.getByRole("button", { name: `${first.title} 이동` });
    const pin = block.getByRole("button", { name: "고정" });
    const remove = block.getByRole("button", { name: `${first.title} 삭제` });
    const title = block.getByRole("button", { name: new RegExp(`^${first.title}$`) });

    const toolbar = block.getByRole("group", { name: `${first.title} 블록 도구` });
    await expect(article).toHaveStyle({ borderTopWidth: "0px" });
    await expect(toolbar.getBoundingClientRect().left).toBeLessThan(article.getBoundingClientRect().left);
    await expect(move.getBoundingClientRect().left).toBeLessThan(article.getBoundingClientRect().left);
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
    await expect(canvas.queryByRole("button")).not.toBeInTheDocument();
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
    settings.focus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onSelect).toHaveBeenCalledWith(nested.blocks[1].id, "toggle");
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
