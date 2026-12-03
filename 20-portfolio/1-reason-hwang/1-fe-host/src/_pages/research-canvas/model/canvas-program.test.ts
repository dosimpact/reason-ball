import { createParser } from "@openuidev/lang-core";
import { describe, expect, it } from "vitest";
import { OpenuiSystemPromptSpec, runtimeOpenuiSchema, savedOpenuiSchema } from "@/shared/config";
import {
  canvasInitialState, canvasGridBlocks, canvasStatements, extractBlockProgram, indexCanvasProgram, materializeCanvas,
  moveCanvasBlock, removeCanvasBlock, renderCanvasProgram, rewriteCanvasReferences,
} from "./canvas-program";
import type { Snapshot } from "./research-canvas";

const parser = createParser(runtimeOpenuiSchema, OpenuiSystemPromptSpec.root);
const program = [
  'root = Col([analysis, destination])',
  'analysis = Card([Title("분석"), chart, note])',
  'chart = FinancialChart(prices)',
  'note = Disclosure("설명", [Text("원래 문장")])',
  'destination = Card([Title("별도 카드")])',
  '$ticker = "NVDA"',
  '$period = 60',
  'prices = Query("technical_analysis_chart", {ticker:$ticker,count:$period,interval:"1d"}, {bars:[]})',
].join("\n");

describe("Research Canvas program and layout", () => {
  it("keeps the single query and state when moving a nested block to another card", () => {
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
    expect(Object.values(canvasInitialState(materialized, true))).toEqual(["MSFT"]);
    expect(Object.values(canvasInitialState(materialized, false))).toEqual(["MSFT"]);
    expect(parser.parse(renderCanvasProgram(materialized)).meta.errors).toEqual([]);
  });

  it("projects editable sibling grids without changing stored programs or duplicating shared queries", () => {
    const canvas = indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program);
    const projected = renderCanvasProgram(canvas);
    expect(canvas.blocks.map(block => block.layout.y)).toEqual([0, 0, 10, 10]);
    expect(canvas.program).not.toContain("CanvasGrid(");
    expect(projected).toContain("CanvasGrid(");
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
