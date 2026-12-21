import { afterEach, describe, expect, it, vi } from "vitest";
import { blockEvidence, currentCanvasQueryResults } from "./canvas-query-context";
import { createCanvasTools } from "./canvas-tools";
import { type Snapshot } from "./research-canvas";

afterEach(() => vi.unstubAllGlobals());

describe("derived series canvas query", () => {
  it("fetches standardized series via query params and records bounded evidence", async () => {
    const tool = "research_canvas_derived_series";
    const args = {
      numerator_provider: "fred",
      numerator_id: "BOGZ1LM883164105Q",
      denominator_provider: "fred",
      denominator_id: "GDP",
      operation: "percent_ratio",
      frequency: "quarterly",
      lookback_years: 25,
      standardization: "full_sample_zscore",
    };
    const program = [
      "root = Col([panel])",
      'panel = Card([Caption(data.asOf), Action([@Run(data)])])',
      "data = Query(" + JSON.stringify(tool) + "," + JSON.stringify(args) + ",{rows:[]})",
    ].join("\n");
    const responseBody = {
      status: "ready",
      asOf: "2026-07-01",
      firstDate: "2001-10-01",
      unit: "%",
      fieldUnits: { value: "%", zScore: "σ" },
      sources: [
        { id: "BOGZ1LM883164105Q", url: "https://fred.stlouisfed.org/series/BOGZ1LM883164105Q" },
        { id: "GDP", url: "https://fred.stlouisfed.org/series/GDP" },
      ],
      rows: [{ date: "2026-07-01", period: "2026-Q3", value: 334.48, zScore: 2.15 }],
    };
    const fetchMock = vi.fn().mockResolvedValueOnce(Response.json(responseBody));
    vi.stubGlobal("fetch", fetchMock);

    const readyResults: Record<string, unknown> = {};
    const draft: Snapshot = { ticker: "", blocks: [], program };
    const tools = createCanvasTools(() => draft, (key, data, ready) => {
      if (ready) readyResults[key] = data;
    });
    const result = await tools[tool](args);
    expect(result).toMatchObject(responseBody);
    const url = new URL(fetchMock.mock.calls[0][0], "http://localhost");
    expect(url.pathname).toBe("/api/fastapi-langgraph/research-canvas/data/derived-series");
    expect(url.searchParams.get("numerator_id")).toBe("BOGZ1LM883164105Q");
    expect(url.searchParams.get("denominator_id")).toBe("GDP");
    expect(url.searchParams.get("standardization")).toBe("full_sample_zscore");
    expect(url.searchParams.get("allow_index_proxy")).toBe("false");

    const queryData = currentCanvasQueryResults(program, {}, readyResults);
    expect(queryData).toBeDefined();
    expect(blockEvidence(program, {}, readyResults)).toMatchObject([{
      tool, data: { ...responseBody, rowCount: 1 },
    }]);
  });
});
