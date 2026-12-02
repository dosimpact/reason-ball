import { afterEach, describe, expect, it, vi } from "vitest";
import { blockEvidence, currentCanvasQueryResults } from "./canvas-query-context";
import { createCanvasTools } from "./canvas-tools";
import { type Snapshot } from "./research-canvas";

vi.mock("@/shared/ui/intelligent-ui", async () => {
  const [basePath, queryTools] = await Promise.all([
    import("@/shared/ui/intelligent-ui/base-path"),
    import("@/shared/ui/intelligent-ui/query-tools"),
  ]);
  return { ...basePath, ...queryTools, library: { toJSONSchema: () => ({ functions: {} }) } };
});

afterEach(() => vi.unstubAllGlobals());

describe("monthly comparison canvas query", () => {
  it("deduplicates pending reads, refetches reopened drafts and reads published data locally", async () => {
    const tool = "research_canvas_fred_monthly_comparison";
    const args = { series_ids: ["DGS10", "FEDFUNDS"], months: 6, aggregation: "last", transform: "levels" };
    const program = [
      "root = Col([monthly])",
      'monthly = QueryPanel([Caption(data.asOf)],Action([@Run(data)]))',
      "data = Query(" + JSON.stringify(tool) + "," + JSON.stringify(args) + ",{rows:[]})",
    ].join("\n");
    const published = {
      status: "ready",
      asOf: "2025-02",
      fieldUnits: { DGS10: "Percent", FEDFUNDS: "Percent" },
      sources: [
        { id: "DGS10", url: "https://fred.stlouisfed.org/series/DGS10" },
        { id: "FEDFUNDS", url: "https://fred.stlouisfed.org/series/FEDFUNDS" },
      ],
      rows: [{ date: "2025-02", DGS10: 4.15, FEDFUNDS: 4.33 }],
    };
    const newer = { ...published, asOf: "2025-03", rows: [{ date: "2025-03", DGS10: 4.21, FEDFUNDS: 4.33 }] };
    const fetchMock = vi.fn()
      .mockImplementationOnce(async () => Response.json(published))
      .mockImplementationOnce(async () => Response.json(newer));
    vi.stubGlobal("fetch", fetchMock);

    const readyResults: Record<string, unknown> = {};
    const draft: Snapshot = { ticker: "", blocks: [], program };
    const tools = createCanvasTools(() => draft, (key, data, ready) => {
      if (ready) readyResults[key] = data;
    });
    await Promise.all([tools[tool](args), tools[tool](args)]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const url = new URL(fetchMock.mock.calls[0][0], "http://localhost");
    expect(url.pathname).toBe("/api/fastapi-langgraph/research-canvas/data/fred-monthly-comparison");
    expect(url.searchParams.getAll("series_ids")).toEqual(args.series_ids);
    expect(url.searchParams.get("aggregation")).toBe("last");
    expect(url.searchParams.get("transform")).toBe("levels");

    const queryData = currentCanvasQueryResults(program, {}, readyResults);
    expect(queryData).toBeDefined();
    expect(blockEvidence(program, {}, readyResults)).toMatchObject([{
      tool, data: { ...published, rowCount: 1 },
    }]);
    const reopened = createCanvasTools(() => ({ ...draft, queryData }));
    expect(await reopened[tool](args)).toMatchObject(newer);
    const frozen = createCanvasTools(() => ({ ...draft, queryData }), undefined, undefined, true);
    expect(await frozen[tool](args)).toMatchObject(published);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
