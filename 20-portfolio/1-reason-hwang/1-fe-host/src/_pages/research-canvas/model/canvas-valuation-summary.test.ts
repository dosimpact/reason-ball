import { describe, expect, it } from "vitest";
import { currentValuations } from "./canvas-valuation-summary";
import { canvasQueryKey } from "./research-canvas";

const program = [
  '$rate = 10',
  'model_valuationData = Query("research_canvas_valuation",{method:"fcff_dcf",currency:"USD",discount_pct:$rate,terminal_growth_pct:2,price:17.34},{status:"loading"})',
  'model = Card([Title("기준 · FCFF 대용"),Text(model_valuationData.summary)])',
  'root = Col([model])',
].join("\n");
const blocks = [{ declaration: "model", title: "기준 · FCFF 대용" }];
const none = new Set<string>();
const key = (discount_pct: number) => canvasQueryKey("research_canvas_valuation", {
  method: "fcff_dcf", currency: "USD", discount_pct, terminal_growth_pct: 2, price: 17.34,
});
const result = (perShare: number) => ({ status: "ready", rows: [{ perShare }] });

describe("current valuation summary", () => {
  it("matches exact current inputs and reports the benchmark direction", () => {
    const cached = { [key(10)]: result(12.24), [key(7)]: result(18.45) };
    const [initial] = currentValuations(program, {}, cached, blocks, none);
    const [edited] = currentValuations(program, { $rate: 7 }, cached, blocks, none);
    expect(initial.title).toBe("기준 · FCFF 대용");
    expect(initial.value).toBe(12.24);
    expect(initial.gap).toBeLessThan(0);
    expect(edited.value).toBe(18.45);
    expect(edited.gap).toBeGreaterThan(0);
  });

  it("does not fall back to a previous answer while rechecking or after failure", () => {
    const history = { [key(10)]: result(12.24) };
    const [pending] = currentValuations(program, { $rate: 7 }, history, blocks, none);
    const [invalid] = currentValuations(program, { $rate: 2 }, {
      ...history, [key(2)]: { status: "invalid", error: "요구수익률 검증 실패", rows: [{ perShare: 12.24 }] },
    }, blocks, none);
    const [failed] = currentValuations(program, { $rate: 7 }, history, blocks, new Set([key(7)]));
    expect(pending.value).toBeUndefined();
    expect(invalid.value).toBeUndefined();
    expect(invalid.error).toBe("요구수익률 검증 실패");
    expect(failed.error).toMatch(/불러오지 못했습니다/);
  });

  it("leaves unrelated canvases and divergent non-DCF models alone", () => {
    expect(currentValuations(program.replace("fcff_dcf", "ddm"), {}, {}, blocks, none)).toEqual([]);
    expect(currentValuations('root = Text("memo")', {}, {}, [], none)).toEqual([]);
  });
});
