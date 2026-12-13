import { createParser } from "@openuidev/lang-core";
import { describe, expect, it } from "vitest";
import { OpenuiSystemPromptSpec, runtimeOpenuiSchema, savedOpenuiSchema } from "@/shared/config";
import { MAX_RESEARCH_CANVAS_PROGRAM_LENGTH } from "@/shared/lib/research-canvas-snapshot";
import {
  canNestCanvasBlock, canonicalCanvasSnapshot, canvasInitialState, canvasGridBlocks, canvasStateForSave, canvasStatements, childSlots, extractBlockProgram, indexCanvasProgram, materializeCanvas,
  moveCanvasBlock, normalizeCanvasProgram, removeCanvasBlock, renderCanvasProgram, rewriteCanvasReferences,
} from "./canvas-program";
import { processResearchCanvasDraft } from "./draft-validation";
import type { Snapshot } from "./research-canvas";

const parser = createParser(runtimeOpenuiSchema, OpenuiSystemPromptSpec.root);
const program = [
  'root = Col([analysis, destination])',
  'analysis = Card([Title("분석"), chart, note])',
  'chart = FinancialChart(prices)',
  'note = Card([Title("설명"), Text("원래 문장")])',
  'destination = Col([Title("별도 카드")])',
  '$ticker = "NVDA"',
  '$period = 60',
  'prices = Query("technical_analysis_chart", {ticker:$ticker,count:$period,interval:"1d"}, {bars:[]})',
].join("\n");

describe("Research Canvas program and layout", () => {
  it("indexes and moves nested blocks around OpenUI comments without changing quoted text", () => {
    const first = 'Card([Text("https://example.test/#intro; note")])';
    const source = [
      '# Workspace',
      'root = Col([group]) # Root comment (',
      'group = Col([',
      '  // Keep both editable cards ; [',
      '  first, second',
      '])',
      `first = ${first} // Trailing comment [`,
      "second = Card([Text('Literal // and # markers')])",
    ].join("\n");
    expect(parser.parse(source).meta).toMatchObject({ errors: [], unresolved: [] });
    const normalized = normalizeCanvasProgram(source);
    expect(normalized).not.toContain("Root comment");
    expect(normalizeCanvasProgram(normalized)).toBe(normalized);

    const canvas = indexCanvasProgram({ blocks: [] }, source);
    const [group, firstCard, secondCard] = canvas.blocks;
    expect(canvas.blocks.map(block => block.declaration)).toEqual(["group", "first", "second"]);
    expect([firstCard.parentId, secondCard.parentId]).toEqual([group.id, group.id]);
    expect(canvasStatements(canvas.program!).get("first")).toBe(first);
    expect(canvasStatements(canvas.program!).get("second")).toContain("'Literal // and # markers'");

    const moved = moveCanvasBlock(canvas, secondCard.id, firstCard.id, "before");
    expect(moved.blocks.map(block => block.id)).toEqual([group.id, secondCard.id, firstCard.id]);
    expect(parser.parse(moved.program!).meta).toMatchObject({ errors: [], unresolved: [] });
  });

  it("indexes inline tables and charts through inline containers without copying their shared query", () => {
    const source = [
      'root = Col([panel])',
      'panel = Card([Title("분석"), Box([Table(["값"], [[data.value]]), Chart("bar", data.rows, "label")])])',
      'data = Query("research_canvas_sec", {ticker:$ticker}, {value:10, rows:[]})',
      '$ticker = "NVDA"',
      '_canvas_inline_1 = Text("reserved name; Table() is prose")',
    ].join("\n");
    const parent = { id: "existing-parent", title: "분석", declaration: "panel", pinned: true, layout: { x: 0, y: 8, w: 24, h: 10 } };
    const canvas = indexCanvasProgram({ ticker: "NVDA", blocks: [parent] }, source);
    const [panel, box, table, chart] = canvas.blocks;
    expect(panel).toMatchObject(parent);
    expect(box.declaration).toBe("_canvas_inline_2");
    expect([box.parentId, table.parentId, chart.parentId]).toEqual([panel.id, box.id, box.id]);
    expect(canvasStatements(canvas.program!).get(table.declaration!)).toBe('Table(["값"], [[data.value]])');
    const normalized = normalizeCanvasProgram(source);
    expect(normalizeCanvasProgram(normalized)).toBe(normalized);
    expect(indexCanvasProgram(canvas, normalized).blocks).toEqual(canvas.blocks);
    expect(normalized).toContain('_canvas_inline_1 = Text("reserved name; Table() is prose")');
    expect(parser.parse(renderCanvasProgram(canvas)).queryStatements.map(query => query.statementId)).toEqual(["data"]);
    expect(parser.parse(renderCanvasProgram(canvas)).meta.errors).toEqual([]);
    const moved = moveCanvasBlock(canvas, chart.id, table.id, "before");
    expect(moved.blocks.map(block => block.id)).toEqual([panel.id, box.id, chart.id, table.id]);
    expect(parser.parse(renderCanvasProgram(moved)).queryStatements).toHaveLength(1);
  });

  it("retains readable inline content when existing boundaries reach the block limit", () => {
    const names = Array.from({ length: 100 }, (_, index) => `panel_${index}`);
    const source = [`root = Col([${names.join(", ")}])`, ...names.map(name =>
      `${name} = Card([Table(["값"], [[10]])])`,
    )].join("\n");
    expect(normalizeCanvasProgram(source)).toBe(source);
    const canvas = indexCanvasProgram({ ticker: "", blocks: [] }, source);
    expect(canvas.blocks).toHaveLength(100);
    expect(canvas.program!.match(/Table\(/g)).toHaveLength(100);
    expect(parser.parse(renderCanvasProgram(canvas)).meta.errors).toEqual([]);
    expect(() => normalizeCanvasProgram('root = Col([panel, panel])\npanel = Card([])')).toThrow("한 번만");
  });

  it("keeps a valid saved program readable when added declarations would exceed its length limit", () => {
    const start = 'root = Col([panel])\npanel = Card([Text("';
    const end = '"), Table(["값"], [[10]])])';
    const source = start + "x".repeat(MAX_RESEARCH_CANVAS_PROGRAM_LENGTH - 5 - start.length - end.length) + end;
    expect(normalizeCanvasProgram(source)).toBe(source);
    expect(indexCanvasProgram({ ticker: "", blocks: [] }, source).blocks).toHaveLength(1);
  });

  it("keeps old inline ancestors readable when hoisting would expose duplicate or excess named children", () => {
    const shared = [
      'root = Col([left, right])',
      'left = Card([Col([chart])])',
      'right = Card([chart])',
      'chart = Chart("bar", [{label:"A", value:10}], "label")',
    ].join("\n");
    expect(normalizeCanvasProgram(shared)).toBe(shared);
    expect(indexCanvasProgram({ ticker: "", blocks: [] }, shared).blocks).toHaveLength(3);
    const names = Array.from({ length: 99 }, (_, index) => `panel_${index}`);
    const full = [`root = Col([${names.join(", ")}])`, ...names.map((name, index) =>
      `${name} = Card([${index === 0 ? "Col([hidden])" : 'Text("메모")'}])`,
    ), 'hidden = Card([Text("추가 내용")])'].join("\n");
    expect(normalizeCanvasProgram(full)).toBe(full);
    expect(indexCanvasProgram({ ticker: "", blocks: [] }, full).blocks).toHaveLength(99);
  });

  it("keeps the single query and state when moving a nested block to a layout container", () => {
    const canvas = indexCanvasProgram({ ticker: "NVDA", state: { $period: 30 }, blocks: [] }, program);
    const [analysis, chart, note, destination] = canvas.blocks;
    expect(chart.parentId).toBe(analysis.id);

    const moved = moveCanvasBlock(canvas, chart.id, destination.id, "inside");
    expect(moved.blocks.map(({ id, parentId }) => [id, parentId])).toEqual([
      [analysis.id, undefined], [note.id, analysis.id], [destination.id, undefined], [chart.id, destination.id],
    ]);
    expect(moved.state).toEqual({ $period: 30 });
    expect(parser.parse(renderCanvasProgram(moved)).meta.errors).toEqual([]);
    expect(parser.parse(renderCanvasProgram(moved)).queryStatements.map(query => query.statementId)).toEqual(["prices"]);
    expect(canvasStatements(extractBlockProgram(moved, chart.id)).has("$period")).toBe(true);

    const promoted = moveCanvasBlock(moved, destination.id, analysis.id, "before");
    expect(promoted.blocks.map(block => block.id)).toEqual([destination.id, chart.id, analysis.id, note.id]);
    expect(promoted.blocks.filter(block => !block.parentId).map(block => block.layout)).toEqual([
      { x: 0, y: 0, w: 24, h: 4 }, { x: 0, y: 4, w: 24, h: 4 },
    ]);
    expect(promoted.blocks.find(block => block.id === chart.id)?.layout).toEqual(
      moved.blocks.find(block => block.id === chart.id)?.layout,
    );
    expect(moveCanvasBlock(promoted, destination.id, chart.id, "inside")).toBe(promoted);
    expect(removeCanvasBlock(promoted, destination.id).blocks.map(block => block.id)).toEqual([analysis.id, note.id]);
  });

  it.each([
    { target: "c", position: "before", destination: 'Col([d, moving, c, Text("구분"), e, f])' },
    { target: "c", position: "after", destination: 'Col([d, c, moving, Text("구분"), e, f])' },
    { target: "destination", position: "inside", destination: 'Col([c, d, Text("구분"), f, e, moving])' },
  ] as const)("keeps visible run order on a cross-parent $position drop", ({ target, position, destination }) => {
    const source = [
      'root = Col([source, destination])',
      'source = Card([a, b, moving, Text("유지"), extraFirst, extraLast])',
      'destination = Col([c, d, Text("구분"), e, f])',
      'moving = Card([detail])',
      ...["a", "b", "c", "d", "e", "f", "extraFirst", "extraLast", "detail"]
        .map(name => `${name} = Card([Text("${name}")])`),
    ].join("\n");
    const canvas = indexCanvasProgram({ ticker: "", blocks: [] }, source);
    const visualOrder: Record<string, number> = { a: 8, b: 0, moving: 4, c: 4, d: 0, e: 4, f: 0, extraFirst: 4, extraLast: 0 };
    canvas.blocks = canvas.blocks.map(block => {
      const y = visualOrder[block.declaration ?? ""];
      return y === undefined ? block : { ...block, layout: { ...block.layout, y } };
    });
    const byName = new Map(canvas.blocks.map(block => [block.declaration, block]));
    const moving = byName.get("moving")!;
    const next = moveCanvasBlock(canvas, moving.id, byName.get(target)!.id, position);
    const declarations = canvasStatements(next.program!);
    expect(declarations.get("source")).toBe('Card([b, a, Text("유지"), extraFirst, extraLast])');
    expect(declarations.get("destination")).toBe(destination);
    expect(declarations.get("moving")).toBe('Card([detail])');
    expect(new Set(next.blocks.map(block => block.id))).toEqual(new Set(canvas.blocks.map(block => block.id)));
    expect(next.blocks.find(block => block.id === moving.id)?.parentId).toBe(byName.get("destination")!.id);
    expect(next.blocks.find(block => block.declaration === "detail")).toEqual(byName.get("detail"));
    for (const name of ["extraFirst", "extraLast", ...(position === "inside" ? ["c", "d"] : ["e", "f"])]) {
      expect(next.blocks.find(block => block.declaration === name)).toEqual(byName.get(name));
    }
    expect(next.blocks.filter(block => ["b", "a"].includes(block.declaration ?? "")).map(block => block.layout.y))
      .toEqual([0, 4]);
  });

  it.each(["Col", "Row", "Grid"])("accepts an inside move into an empty %s", component => {
    const canvas = indexCanvasProgram({ blocks: [] }, [
      "root = Col([moving, container])",
      'moving = Card([Text("이동")])',
      `container = ${component}([])`,
    ].join("\n"));
    const [moving, container] = canvas.blocks;
    expect(canNestCanvasBlock(canvas, container.id)).toBe(true);
    const next = moveCanvasBlock(canvas, moving.id, container.id, "inside");
    expect(next.blocks.find(block => block.id === moving.id)?.parentId).toBe(container.id);
  });

  it.each(["Card", "Box", "Form"])("preserves %s child slots while rejecting inside placement", component => {
    const canvas = indexCanvasProgram({ blocks: [] }, [
      "root = Col([moving, container])",
      'moving = Card([Text("이동")])',
      `container = ${component}([child])`,
      'child = Card([Text("기존 자식")])',
    ].join("\n"));
    const [moving, container, child] = canvas.blocks;
    expect(child.parentId).toBe(container.id);
    expect(canNestCanvasBlock(canvas, container.id)).toBe(false);
    expect(moveCanvasBlock(canvas, moving.id, container.id, "inside")).toBe(canvas);
    const next = moveCanvasBlock(canvas, moving.id, child.id, "before");
    expect(canvasStatements(next.program!).get("container")).toBe(`${component}([moving, child])`);
  });

  it("appends to the last movable root slot while keeping a pin at the bottom", () => {
    const canvas = indexCanvasProgram({ ticker: "", blocks: [] }, [
      "root = Col([a, b, pin])",
      ...["a", "b", "pin"].map(name => `${name} = Card([Title("${name}")])`),
    ].join("\n"));
    const [a, b, pin] = canvas.blocks;
    pin.layout = { x: 0, y: 8, w: 24, h: 4 };
    pin.pinned = true;
    b.layout.y = 4;
    const next = moveCanvasBlock(canvas, a.id, undefined, "inside");
    expect(canvasStatements(next.program!).get("root")).toBe("Col([b, a, pin])");
    expect(next.blocks.map(block => block.id)).toEqual([b.id, a.id, pin.id]);
    expect(next.blocks[2]).toEqual(pin);
  });

  it("promotes a child beside its parent in the visible root order", () => {
    const canvas = indexCanvasProgram({ ticker: "", blocks: [] }, [
      'root = Col([parent, first, second])',
      'parent = Card([moving, Title("그룹")])',
      'moving = Card([Text("자식")])',
      'first = Card([Text("첫째")])',
      'second = Card([Text("둘째")])',
    ].join("\n"));
    const [parent, moving, first, second] = canvas.blocks;
    parent.layout.y = 8;
    first.layout.y = 4;
    second.layout.y = 0;

    const next = moveCanvasBlock(canvas, moving.id, parent.id, "before");
    expect(canvasStatements(next.program!).get("root")).toBe("Col([second, first, moving, parent])");
    expect(next.blocks.map(block => block.id)).toEqual([second.id, first.id, moving.id, parent.id]);
    expect(next.blocks.find(block => block.id === moving.id)?.parentId).toBeUndefined();
  });

  it("migrates old block state, query tools and layout into a single program", () => {
    const snapshot: Snapshot = {
      ticker: "MSFT",
      blocks: [{
        id: "saved-query", title: "공시", pinned: true, linked: true,
        layout: { x: 12, y: 3, w: 12, h: 8 },
        query: { type: "sec", ticker: "NVDA" },
        program: '$ticker = "NVDA"\ndata = Query("desk_sec", {ticker:$ticker}, {rows:[]})\nroot = Col([DeskData("sec", data)])',
        state: { $ticker: "AMD" }, data: { rows: [{ value: 5 }] },
      }],
    };
    const materialized = materializeCanvas(snapshot);
    expect(materialized.blocks[0]).toMatchObject({
      id: "saved-query", layout: snapshot.blocks[0].layout, data: snapshot.blocks[0].data,
    });
    expect(materialized.blocks[0]).not.toHaveProperty("program");
    expect(materialized.program).toContain('Query("canvas_legacy_saved-query"');
    const [alias] = [...canvasStatements(materialized.program!).keys()].filter(name => name.startsWith("$saved_"));
    expect(canvasInitialState(materialized, true)).toEqual({ $ticker: "MSFT", [alias]: "MSFT" });
    expect(canvasInitialState(materialized, false)).toEqual({ $ticker: "MSFT", [alias]: "MSFT" });
    expect(canvasStateForSave(materialized, canvasInitialState(materialized, false))).toEqual({ $ticker: "MSFT" });
    expect(parser.parse(renderCanvasProgram(materialized)).meta.errors).toEqual([]);
  });

  it("uses the historical draft and frozen ticker precedence and preserves independent state", () => {
    const snapshot = indexCanvasProgram({ ticker: "MSFT", blocks: [], state: { $ticker: "TSLA", $peer: "AMD" } }, program);
    expect(canvasInitialState(snapshot, false)).toEqual({ $ticker: "MSFT", $peer: "AMD" });
    expect(canvasInitialState(snapshot, true)).toEqual({ $ticker: "TSLA", $peer: "AMD" });
    const canonical = canonicalCanvasSnapshot(snapshot);
    expect(canonical.state).toEqual({ $ticker: "MSFT", $peer: "AMD" });
    expect(canonical).not.toHaveProperty("ticker");
    expect(canonicalCanvasSnapshot({ blocks: [], program })).toMatchObject({ state: { $ticker: "NVDA" } });
    expect(canonicalCanvasSnapshot({ blocks: [], program: program.replace('"NVDA"', "'NVDA'") })).toMatchObject({ state: { $ticker: "NVDA" } });
    expect(canonicalCanvasSnapshot({ blocks: [], program: 'root = Col([Text("설명")])' })).not.toHaveProperty("state");
  });

  it("projects editable sibling grids without changing stored programs or duplicating shared queries", () => {
    const canvas = indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program);
    const projected = renderCanvasProgram(canvas);
    expect(canvas.blocks.map(block => block.layout.y)).toEqual([0, 0, 10, 10]);
    expect(canvas.program).not.toContain("CanvasGrid(");
    expect(projected).toContain("CanvasGrid(");
    expect(projected).not.toContain("CanvasItem(");
    expect(projected).not.toContain("_canvas_view_");
    const rendered = parser.parse(projected);
    expect(rendered.meta.errors).toEqual([]);
    expect(rendered.queryStatements).toHaveLength(1);
    expect(new Set(canvas.blocks.map(block => block.id)).size).toBe(4);
    const storedParser = createParser(savedOpenuiSchema, OpenuiSystemPromptSpec.root);
    expect(storedParser.parse(canvas.program!).meta.errors).toEqual([]);
    expect(storedParser.parse(projected).meta.errors.some(error => error.component === "CanvasGrid")).toBe(true);
    expect(extractBlockProgram(canvas, canvas.blocks[1].id)).not.toContain("CanvasGrid(");
  });

  it("assigns separate runs independent coordinates and preserves horizontal layout defaults", () => {
    const split = indexCanvasProgram({ ticker: "", blocks: [] }, [
      'root = Col([first, Text("구분"), second])',
      'first = Card([Text("A")])', 'second = Card([Text("B")])',
    ].join("\n"));
    expect(split.blocks.map(block => block.layout.y)).toEqual([0, 0]);
    expect(new Set(canvasGridBlocks(split).map(block => block.parentId)).size).toBe(2);
    const row = indexCanvasProgram({ ticker: "", blocks: [] }, split.program!.replace('Col([first, Text("구분"), second])', 'Row([first, second])'));
    expect(row.blocks.map(block => block.layout)).toEqual([
      { x: 0, y: 0, w: 12, h: 10 }, { x: 12, y: 0, w: 12, h: 10 },
    ]);
    expect(new Set(canvasGridBlocks(row).map(block => block.parentId)).size).toBe(1);
  });

  it("renames references without changing object keys, member names or string literals", () => {
    const renamed = rewriteCanvasReferences('{data: value ? data : other, label: "data", member: value.data}', new Map([["data", "data_2"]]));
    expect(renamed).toBe('{data: value ? data_2 : other, label: "data", member: value.data}');
  });
});

describe("directional canvas layout", () => {
  function draft(root = "Col([a, b, c])") {
    return indexCanvasProgram({ blocks: [], state: { $value: "A" } }, [
      `root = ${root}`,
      'a = Card([Text($value)])',
      'b = Card([Text("B")])',
      'c = Card([Text("C")])',
      '$value = "A"',
    ].join("\n"));
  }

  it.each(["left", "right"] as const)("creates a responsive Row to the %s and preserves the saved draft", position => {
    const current = draft();
    const [a, b, c] = current.blocks;
    const next = moveCanvasBlock(current, c.id, a.id, position);
    const [row, first, second, last] = next.blocks;
    const expected = position === "left" ? [c, a] : [a, c];
    expect([first.id, second.id, last.id]).toEqual([...expected.map(block => block.id), b.id]);
    expect([first.parentId, second.parentId]).toEqual([row.id, row.id]);
    expect(canvasStatements(next.program!).get(row.declaration!))
      .toBe(`Row([${expected.map(block => block.declaration).join(", ")}], 4, "start", "start", true)`);
    expect(parser.parse(renderCanvasProgram(next)).meta).toMatchObject({ errors: [], unresolved: [] });
    const document = { ...next, id: "draft", title: "분석", conversation: [] };
    const saved = processResearchCanvasDraft({ mode: "validate", document });
    expect(saved.blocks).toEqual(next.blocks);
    expect(saved.state).toEqual(current.state);
    expect(moveCanvasBlock(next, row.id, first.id, "right")).toBe(next);
    expect(moveCanvasBlock(next, b.id, second.id, "left").blocks.map(block => block.id))
      .toEqual([row.id, first.id, b.id, second.id]);
  });

  it("projects independent horizontal children respecting layout-only moves and fixed content", () => {
    const current = draft('Row([a, b, Text("separator"), c])');
    current.blocks[0].layout.y = 12;
    const projected = canvasStatements(renderCanvasProgram(current));
    const children = childSlots(projected.get("root")!)[0].items;
    expect(children.map(item => projected.get(item) ?? item)).toEqual([
      expect.stringContaining("[b])"), expect.stringContaining("[a])"), 'Text("separator")', expect.stringContaining("[c])"),
    ]);
  });

  it.each(["above", "below"] as const)("stacks %s in a Row and collapses auto groups after moving and deleting", position => {
    const current = draft();
    const [a, b, c] = current.blocks;
    const horizontal = moveCanvasBlock(current, b.id, a.id, "right");
    const row = horizontal.blocks[0];
    const stacked = moveCanvasBlock(horizontal, c.id, b.id, position);
    const col = stacked.blocks[2];
    expect(col.parentId).toBe(row.id);
    expect(canvasStatements(stacked.program!).get(col.declaration!))
      .toBe(position === "above" ? "Col([c, b])" : "Col([b, c])");
    const moved = moveCanvasBlock(stacked, c.id, row.id, "after");
    expect(moved.blocks.map(block => block.id)).toEqual([row.id, a.id, b.id, c.id]);
    expect(moved.blocks[2].parentId).toBe(row.id);
    expect(moved.program).not.toContain(col.declaration);
    const deleted = removeCanvasBlock(moved, a.id);
    expect(deleted.blocks.map(block => block.id)).toEqual([b.id, c.id]);
    expect(deleted.blocks[0].parentId).toBeUndefined();
    expect(deleted.program).not.toContain(row.declaration);
  });

  it("changes the axis of a pair without leaving either kind of redundant wrapper", () => {
    const current = draft();
    const [a, b, c] = current.blocks;
    const row = moveCanvasBlock(current, b.id, a.id, "right");
    row.blocks[0].layout.y = 24;
    const col = moveCanvasBlock(row, b.id, a.id, "above");
    expect(col.blocks[0].layout.y).toBe(24);
    expect(col.program).not.toContain("_canvas_auto_row_");
    expect(col.blocks.map(block => block.id)).toEqual([col.blocks[0].id, b.id, a.id, c.id]);
    expect(col.blocks[0].declaration).toMatch(/^_canvas_auto_col_/);
    const restored = moveCanvasBlock(col, b.id, a.id, "right");
    expect(restored.program).toEqual(row.program);
    expect(restored.blocks[0].layout.y).toBe(24);
    expect(restored.blocks.slice(1).map(block => block.id)).toEqual([a.id, b.id, c.id]);
  });

  it("retains authored, pinned and customized containers and rejects wrapping a pin", () => {
    const current = draft();
    const [a, b] = current.blocks;
    a.pinned = true;
    expect(moveCanvasBlock(current, b.id, a.id, "right")).toBe(current);
    a.pinned = false;
    const grouped = moveCanvasBlock(current, b.id, a.id, "right");
    const row = grouped.blocks[0];
    const customized = { ...grouped, program: grouped.program!.replace(", 4,", ", 6,") };
    expect(removeCanvasBlock(customized, b.id).blocks[0].id).toBe(row.id);
    row.pinned = true;
    expect(removeCanvasBlock(grouped, b.id).blocks[0].id).toBe(row.id);
    const explicit = draft("Col([Row([a, b]), c])");
    expect(removeCanvasBlock(explicit, explicit.blocks[1].id).blocks[0].id).toBe(explicit.blocks[0].id);
  });

  it("keeps a pinned survivor in place and cleans up the empty group after its last child moves", () => {
    const current = draft();
    const [a, b, c] = current.blocks;
    const grouped = moveCanvasBlock(current, b.id, a.id, "right");
    grouped.blocks[1].pinned = true;
    const single = removeCanvasBlock(grouped, b.id);
    expect(single.blocks[1].parentId).toBe(grouped.blocks[0].id);
    single.blocks[1].pinned = false;
    const moved = moveCanvasBlock(single, a.id, c.id, "after");
    expect(moved.program).not.toContain("_canvas_auto_");
    expect(moved.blocks.map(block => block.id)).toEqual([c.id, a.id]);
  });

  it("does not exceed the block limit by wrapping siblings", () => {
    const names = Array.from({ length: 100 }, (_, index) => `panel_${index}`);
    const current = indexCanvasProgram({ blocks: [] }, [
      `root = Col([${names.join(", ")}])`, ...names.map(name => `${name} = Card([])`),
    ].join("\n"));
    expect(moveCanvasBlock(current, current.blocks[0].id, current.blocks[1].id, "left")).toBe(current);
  });
});
