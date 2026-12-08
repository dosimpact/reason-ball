import { describe, expect, it } from "vitest";
import { pruneCanvasPublication } from "./canvas-publication";
import type { Snapshot } from "./research-canvas";

const program = [
  "root = Col([company])",
  'company = Card([ResearchCanvasData("sec", result)])',
  'result = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
  '$ticker = "MSFT"',
].join("\n");
const aapl = 'research_canvas_sec:{"ticker":"AAPL"}';
const nvda = 'research_canvas_sec:{"ticker":"NVDA"}';
const msft = 'research_canvas_sec:{"ticker":"MSFT"}';
const legacy: Snapshot = {
  ticker: "AAPL",
  blocks: [],
  program,
  queryData: { [aapl]: {}, [nvda]: {}, [msft]: {} },
};

describe("published canvas ticker", () => {
  it("keeps historical frozen Query data for the saved ticker when it conflicts with the header", () => {
    const frozen = pruneCanvasPublication({ ...legacy, state: { $ticker: "NVDA" } }, true);
    expect(frozen).not.toHaveProperty("ticker");
    expect(frozen.state?.$ticker).toBe("NVDA");
    expect(Object.keys(frozen.queryData ?? {})).toEqual([nvda]);
  });

  it("preserves the historical DSL default when no saved binding exists", () => {
    const frozen = pruneCanvasPublication(legacy, true);
    expect(frozen.state?.$ticker).toBe("MSFT");
    expect(Object.keys(frozen.queryData ?? {})).toEqual([msft]);
  });

  it("stores a ticker submitted by a legacy publication client in the canonical binding", () => {
    const publication = pruneCanvasPublication(legacy);
    expect(publication).not.toHaveProperty("ticker");
    expect(publication.state?.$ticker).toBe("AAPL");
    expect(Object.keys(publication.queryData ?? {})).toEqual([aapl]);
  });
});
