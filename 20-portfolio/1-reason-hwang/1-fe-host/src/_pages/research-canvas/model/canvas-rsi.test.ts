import { describe, expect, it } from "vitest";
import { rsiReadings, wilderRsi } from "@/shared/lib/canvas-rsi";
import { blockEvidence, evaluateCanvasQueries } from "./canvas-query-context";

const bars = [{ time: "2026-11-10", close: 12 }, { time: "2026-11-11", close: 13 }];
const prior = [12, 13, 11, 16, 15];
const snapshot = { bars, origin: { rsiWarmupCloses: prior } };

describe("canvas RSI", () => {
  it("matches the TA-Lib result without displaying seed bars", () => {
    const points = wilderRsi(bars, 3, prior);
    expect(points.map(point => point.time)).toEqual(bars.map(bar => bar.time));
    expect(points[1].value.toFixed(2)).toBe("47.77");
    expect(rsiReadings({ bars }, [3])[0].value).toBeNull();
    expect(wilderRsi(bars, 2, [12, 12, 12])[0].value).toBe(0);
  });

  it("reports only the selected period and source to the agent", () => {
    const program = [
      "root = Col([rs])",
      "rs = ResearchCanvasRsi(prices,$rsiPeriod)",
      '$rsiPeriod = 14',
      'prices = Query("technical_analysis_chart",{ticker:"XYZ",count:2,interval:"1d",schema_version:2,instances:"[]"}, {bars:[]})',
    ].join("\n");
    const [query] = evaluateCanvasQueries(program, {}, {});
    const results = { [query!.key]: snapshot };
    const [evidence] = blockEvidence(program, { $rsiPeriod: { value: 3 } }, results);
    expect(evidence.data.rsi).toEqual([{ period: 3, asOf: "2026-11-11", value: 47.77, priorBars: 5 }]);
    expect(evidence.data).not.toHaveProperty("origin");
    expect(blockEvidence(program, {}, results)[0].data.rsi).toMatchObject([{ period: 14, value: null }]);
  });
});
