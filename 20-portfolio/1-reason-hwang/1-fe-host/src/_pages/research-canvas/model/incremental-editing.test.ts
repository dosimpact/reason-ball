import { describe, expect, it } from "vitest";
import { RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE } from "@/shared/lib/research-canvas-snapshot";
import { blockEvidence, blockQueryContext, currentCanvasQueryResults } from "./canvas-query-context";
import { canvasStatements, extractBlockProgram, renderCanvasProgram, validateCanvasBlockStructure, visibleCanvasSiblings } from "./canvas-program";
import { canvasQueryKey, researchCanvasSnapshot } from "./research-canvas";
import { indexInlineProgram, inlineProgramIncludesAnswer, mergeCanvasPatch, pinInlineBlock, validateCanvasProgram } from "./incremental-editing";

const baseProgram = [
  "root = Col([parent, sibling])",
  'parent = Col([Title("분석"), notice])',
  'notice = Card([Title("안내"), Text("오래된 문장")])',
  'sibling = Card([Text("유지할 설명")])',
].join("\n");

describe("Research Canvas incremental editing", () => {
  it.each([
    ['Row([first], 8, "start", "between", true)', 'Row([first, added], 8, "start", "between", true)'],
    ['Card([first])', 'Card([first, added])'],
    ['Card([Title("Reference"), first])', 'Card([Title("Reference"), first, added])'],
  ])("appends only within the existing child slot of %s", (before, after) => {
    const snapshot = indexInlineProgram(`root = ${before}\nfirst = Card([Text("first")])`);
    const patch = { type: "patch" as const, program: `root = ${after}\nadded = Card([Text("added")])` };
    expect(mergeCanvasPatch(snapshot, patch, []).blocks.map(block => block.declaration)).toEqual(["first", "added"]);
    expect(() => mergeCanvasPatch(snapshot, { ...patch, program: patch.program.replace("first, added", "added, first") }, []))
      .toThrow("기존 캔버스 구성을 유지");
  });

  it("rejects recovered object keys before a generated chart can lose data", () => {
    const invalid =
      'root = Col([Chart("bar", [{EPS:"3달러",주가:3*20,"?":0}], "EPS", ["주가"])])';
    const quoted = invalid.replace("주가:3*20", '"주가":3*20');

    expect(() => validateCanvasProgram(invalid)).toThrow("Quote object keys");
    expect(() => validateCanvasBlockStructure(invalid)).toThrow("Quote object keys");
    expect(() => validateCanvasBlockStructure(quoted)).not.toThrow();
    const { root } = validateCanvasProgram(quoted);
    expect(root).toMatchObject({
      props: {
        children: [{
          props: {
            data: [{ EPS: "3달러", "주가": { k: "BinOp", op: "*" }, "?": 0 }],
            series: ["주가"],
          },
        }],
      },
    });
  });

  it("merges up to 100 blocks and preserves the current snapshot when a patch would exceed the limit", () => {
    const names = Array.from({ length: 101 }, (_, index) => `panel_${index}`);
    const root = (count: number) => `root = Col([${names.slice(0, count).join(", ")}])`;
    const panel = (name: string) => `${name} = Card([Text("${"sample ".repeat(100)}")])`;
    const initial = indexInlineProgram([root(25), ...names.slice(0, 25).map(panel)].join("\n"));
    expect(initial.blocks).toHaveLength(25);
    const full = mergeCanvasPatch(initial, {
      type: "patch",
      program: [root(100), ...names.slice(25, 100).map(panel)].join("\n"),
    }, []);
    expect(full.blocks).toHaveLength(100);
    expect(full.program!.length).toBeGreaterThan(60_000);
    expect(full.blocks.slice(0, 25)).toEqual(initial.blocks);
    expect(researchCanvasSnapshot.safeParse(full).success).toBe(true);
    expect(() => mergeCanvasPatch(full, { type: "patch", program: `${root(101)}\n${panel(names[100])}` }, []))
      .toThrow(RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE);
    expect(full.blocks).toHaveLength(100);
  });

  it("changes the selected nested declaration and keeps its ID, parent, and sibling", () => {
    const base = indexInlineProgram(baseProgram);
    const [parent, notice, sibling] = base.blocks;
    const next = mergeCanvasPatch(base, {
      type: "patch",
      selectedIds: [notice.id],
      program: 'notice = Card([Title("안내"), Text("새 문장")])',
    }, [notice.id]);

    expect(next.blocks.map(block => block.id)).toEqual([parent.id, notice.id, sibling.id]);
    expect(next.blocks[1].parentId).toBe(parent.id);
    expect(next.blocks.every(block => !block.program)).toBe(true);
    expect(researchCanvasSnapshot.safeParse(next).success).toBe(true);
    expect(canvasStatements(next.program!).get("sibling")).toBe(canvasStatements(baseProgram).get("sibling"));
    expect(base.program).toBe(baseProgram);
  });

  it("rejects changes to another declaration, removed children, and unrelated references", () => {
    const base = indexInlineProgram(baseProgram);
    const [parent, notice] = base.blocks;
    for (const [id, program] of [
      [notice.id, 'notice = Card([Title("안내"), Text("새 문장")])\nsibling = Card([Text("수정")])'],
      [parent.id, 'parent = Card([Title("제목만")])'],
      [notice.id, 'notice = Card([Title("안내"), missing])'],
    ]) {
      expect(() => mergeCanvasPatch(base, { type: "patch", program }, [id])).toThrow();
    }
    expect(base.program).toBe(baseProgram);
  });

  it("indexes inline visuals introduced inside an explicit update target while preserving other blocks", () => {
    const base = indexInlineProgram(baseProgram);
    const [parent, notice, sibling] = base.blocks;
    const next = mergeCanvasPatch(base, {
      type: "patch", selectedIds: [parent.id],
      program: 'parent = Card([Title("분석"), notice, Table(["값"], [[10]]), Chart("bar", [{label:"A",value:10}], "label")])',
    }, [parent.id]);
    expect(next.blocks.filter(block => base.blocks.some(previous => previous.id === block.id))).toEqual(base.blocks);
    const added = next.blocks.filter(block => !base.blocks.some(previous => previous.id === block.id));
    expect(added).toHaveLength(2);
    expect(added.every(block => block.parentId === parent.id)).toBe(true);
    expect(next.blocks.find(block => block.id === notice.id)).toEqual(notice);
    expect(next.blocks.find(block => block.id === sibling.id)).toEqual(sibling);
    expect(() => mergeCanvasPatch(base, {
      type: "patch", selectedIds: [parent.id],
      program: 'parent = Card([notice])\nroot = Col([parent, sibling, Table(["値"], [[11]])])',
    }, [parent.id])).toThrow("수정 대상으로 지정하지 않은");
  });

  it("retains the earlier declarations across incremental creation patches", () => {
    const base = indexInlineProgram(baseProgram);
    const program = 'root = Col([parent, sibling, added])\nadded = Card([Text("새 블록")])';
    const next = mergeCanvasPatch(base, { type: "patch", program }, []);
    expect(next.blocks.slice(0, base.blocks.length).map(block => block.id)).toEqual(base.blocks.map(block => block.id));
    expect(next.blocks.at(-1)?.declaration).toBe("added");
    expect(() => mergeCanvasPatch(base, { type: "patch", program: program.replace("parent, sibling", "sibling, parent") }, [])).toThrow();
  });

  it.each([4, 10_000])("appends new blocks after the saved visible order at y=%i", y => {
    const indexed = indexInlineProgram('root = Row([first, second])\nfirst = Card([Text("첫째")])\nsecond = Card([Text("둘째")])');
    const [first, second] = indexed.blocks;
    const base = { ...indexed, blocks: [{ ...first, layout: { ...first.layout, x: 12, y } }, second] };
    const program = 'root = Row([first, second, added])\nadded = Card([Text("셋째")])';
    const inline = indexInlineProgram('root = Col([added])\nadded = Card([Text("셋째")])');
    const patched = mergeCanvasPatch(base, { type: "patch", program }, []);
    const pinned = pinInlineBlock(base, inline, inline.blocks[0].id, {});

    for (const result of [patched, pinned]) {
      const added = result.blocks.find(block => block.declaration === "added")!;
      expect(visibleCanvasSiblings(result, added.id)).toEqual([second.id, first.id, added.id]);
      expect(result.blocks.slice(0, 2)).toEqual(base.blocks);
    }
  });

  it("pins a dependency closure under the destination, shares ticker, and isolates same-name local state", () => {
    const base = indexInlineProgram(`${baseProgram}
$ticker = "NVDA"
$period = "60"
$threshold = 4`);
    const inline = indexInlineProgram([
      "root = Col([sibling, omitted])",
      'sibling = Card([Text($ticker), Text($period), Slider($threshold, 2, 50, 1, "계산 기간")])',
      'omitted = Card([Text("채팅에 유지")])',
      '$ticker = "AAPL"',
      '$period = "120"',
      "$threshold = 12",
    ].join("\n"));
    const result = pinInlineBlock({
      ...base, state: { $threshold: 7, $period: "60" }, ticker: "NVDA",
    }, inline, inline.blocks[0].id, { $ticker: "AAPL", $period: "200", $threshold: 14 }, base.blocks[0].id);

    const statements = canvasStatements(result.program!);
    const pinned = result.blocks.find(block => block.declaration === "sibling_2");
    expect(pinned?.parentId).toBe(base.blocks[0].id);
    expect(statements.get("sibling_2")).toContain("Slider($threshold_2");
    expect(statements.get("sibling_2")).toContain("Text($ticker)");
    expect(statements.get("sibling_2")).toContain("Text($period)");
    expect(statements.has("omitted")).toBe(false);
    expect(result.state).toEqual({ $threshold: 7, $period: "60", $ticker: "NVDA", $threshold_2: 14 });
    expect(result).not.toHaveProperty("ticker");
  });

  it("rejects an explicit Card destination for an inline import", () => {
    const base = indexInlineProgram(baseProgram);
    const inline = indexInlineProgram('root = Col([Card([Text("가져올 블록")])])');
    expect(() => pinInlineBlock(base, inline, inline.blocks[0].id, {}, base.blocks[1].id))
      .toThrow("이 블록은 다른 블록을 포함할 수 없습니다.");
    expect(base.program).toBe(baseProgram);
  });

  it("recognizes matching inline prose without suppressing unrelated response text", () => {
    const answer = "조회 결과의 **기준일**을 확인하세요.";
    const program = `root = Col([notice])\nnotice = Card([Markdown(${JSON.stringify(answer)})])`;
    expect(inlineProgramIncludesAnswer(program, answer)).toBe(true);
    expect(inlineProgramIncludesAnswer(program, "데이터를 가져왔습니다.")).toBe(false);
  });

  it("projects saved CanvasItem children and keeps their indexed IDs when pinning", () => {
    const inline = indexInlineProgram([
      "root = Col([guide])",
      'guide = CanvasItem("example:guide", "비교 기준", [Markdown("가상 수치를 비교합니다."), detail])',
      'detail = Card([Text("상세 기준")])',
    ].join("\n"));
    const [guide, detail] = inline.blocks;
    const rendered = canvasStatements(renderCanvasProgram(inline));

    expect(guide.title).toBe("비교 기준");
    expect(detail.parentId).toBe(guide.id);
    expect(rendered.get("guide")).toContain('Col([Markdown("가상 수치를 비교합니다."), _canvas_grid_guide_');
    expect([...rendered.values()]).toContain(`CanvasGrid(["${guide.id}"], [guide])`);
    expect([...rendered.values()]).toContain(`CanvasGrid(["${detail.id}"], [detail])`);
    expect(inline.program).toContain('CanvasItem("example:guide", "비교 기준"');

    const destination = indexInlineProgram(baseProgram);
    const pinned = pinInlineBlock(destination, inline, guide.id, {}, destination.blocks[0].id);
    const added = pinned.blocks.find(block => block.declaration === "guide");
    expect(added?.parentId).toBe(destination.blocks[0].id);
    expect(extractBlockProgram(pinned, added!.id)).toContain("가상 수치를 비교합니다.");
  });

  it("reads a selected child query using its own live ticker and period", () => {
    const canvas = indexInlineProgram([
      'root = Col([globalCard, localCard])',
      'globalCard = Card([ResearchCanvasData("sec", globalData)])',
      'localCard = Card([chart])',
      'chart = FinancialChart(localData)',
      'globalData = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
      'localData = Query("technical_analysis_chart", {ticker:$localTicker, count:$localPeriod, interval:"1d"}, {bars:[]})',
      '$ticker = "NVDA"',
      '$localTicker = "AAPL"',
      '$localPeriod = "60"',
    ].join("\n"));
    const chart = canvas.blocks.find(block => block.declaration === "chart")!;
    const resolved = blockQueryContext(chart, canvas, { $ticker: "NVDA", $localTicker: "MSFT", $localPeriod: { value: "120" } });
    expect(resolved?.query).toMatchObject({ type: "price", ticker: "MSFT", count: 120 });
  });

  it("uses the price connector default count when the current Query omits a saved count", () => {
    const canvas = indexInlineProgram([
      'root = Col([chart])',
      'chart = FinancialChart(localData)',
      'localData = Query("technical_analysis_chart", {interval:"1d",ticker:"AAPL"}, {bars:[]})',
    ].join("\n"));
    const chart = { ...canvas.blocks[0], query: { type: "price" as const, ticker: "AAPL", count: 60, interval: "1wk" as const, instances: "[]" } };
    expect(blockQueryContext(chart, canvas, {})?.query).toMatchObject({ ticker: "AAPL", count: 120, interval: "1d" });
  });

  it("freezes all current query keys and excludes historical private ticker data", () => {
    const source = [
      'root = Col([company, comparison])',
      'company = ResearchCanvasData("sec", financials)',
      'comparison = ResearchCanvasData("sec", peerFinancials)',
      'financials = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
      'peerFinancials = Query("research_canvas_sec", {ticker:$peer}, {rows:[]})',
      '$ticker = "NVDA"',
      '$peer = "AMD"',
    ].join("\n");
    const key = (ticker: string) => canvasQueryKey("research_canvas_sec", { ticker });
    const current = { $ticker: "NVDA", $peer: "AMD" };
    const results = { [key("PRIVATE")]: "historical", [key("NVDA")]: "company", [key("AMD")]: "peer" };
    expect(currentCanvasQueryResults(source, current, results)).toEqual({ [key("NVDA")]: "company", [key("AMD")]: "peer" });
    expect(currentCanvasQueryResults(source, current, { [key("NVDA")]: "company", [key("PRIVATE")]: "historical" })).toBeUndefined();
  });
});

describe("Research Canvas selected-block evidence", () => {
  it("uses only recognized queries reachable from the selected block and their current keys", () => {
    const canvas = indexInlineProgram([
      "root = Col([positions, privatePanel])",
      'positions = Card([Title("금속"),Chart("bar",cot.rows),Caption(other.text)])',
      "privatePanel = Card([Caption(privateQuery.text)])",
      'cot = Query("research_canvas_positions",{metal:$metal},{rows:[]})',
      'other = Query("custom_tool",{},{})',
      'privateQuery = Query("research_canvas_kospi_mdd",{},{})',
      '$metal = "gold"',
    ].join("\n"));
    const id = canvas.blocks.find(block => block.declaration === "positions")!.id;
    const result = {
      [canvasQueryKey("research_canvas_positions", { metal: "silver" })]: {
        asOf: "2026-11-17", rows: [{ "Managed Money": 39 }], hiddenPayload: "private",
      },
      [canvasQueryKey("research_canvas_positions", { metal: "gold" })]: { rows: [{ "Managed Money": 99 }] },
      [canvasQueryKey("research_canvas_kospi_mdd", {})]: { asOf: "2026-11-24" },
      [canvasQueryKey("custom_tool", {})]: { text: "unknown" },
    };
    const program = extractBlockProgram(canvas, id);
    expect(blockEvidence(program, { $metal: { value: "silver" } }, result)).toEqual([{
      tool: "research_canvas_positions", data: { asOf: "2026-11-17", rows: [{ "Managed Money": 39 }] },
    }]);
    expect(blockEvidence(program, { $metal: "copper" }, result)).toEqual([]);
  });
});
