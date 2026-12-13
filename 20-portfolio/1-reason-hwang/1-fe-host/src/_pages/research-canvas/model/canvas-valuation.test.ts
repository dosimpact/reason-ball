import { afterEach, expect, it, vi } from "vitest";
import { queryEvidence } from "./canvas-evidence";
import { createCanvasTools } from "./canvas-tools";

afterEach(() => vi.unstubAllGlobals());

it("recalculates edited assumptions and exposes current sensitivity to follow-ups", async () => {
  const tool = "research_canvas_valuation";
  const execute = createCanvasTools(() => ({ ticker: "", blocks: [] }))[tool];
  const fetcher = vi.fn(async (url: string) => {
    const rate = Number(new URL(url, "http://localhost").searchParams.get("discount_pct"));
    return Response.json({ status: "ready", rows: [{ value: 100 / rate }], sensitivity: [["base", "10"]] });
  });
  vi.stubGlobal("fetch", fetcher);
  const args = { method: "ddm", discount_pct: 10, terminal_growth_pct: 0, dividend_per_share: 1, growth_pct: 0 };
  const [first, same] = await Promise.all([execute(args), execute(args)]);
  expect(first).toEqual(same);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0][0]).toContain("/research-canvas/data/valuation?");
  expect(queryEvidence(tool, await execute({ ...args, discount_pct: "5" }))).toMatchObject({
    data: { rows: [{ value: 20 }], sensitivity: [["base", "10"]] },
  });
  expect(await execute({ ...args, discount_pct: "" })).toMatchObject({ status: "error", rows: [] });
  expect(fetcher).toHaveBeenCalledTimes(2);
});
