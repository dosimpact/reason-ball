import assert from "node:assert/strict";
import test from "node:test";
import { require as load } from "tsx/cjs/api";

const {
  parseDailyCSV,
  selectSeriesRange,
  chartMinBarSpacing,
  getPressure,
  referenceSeries,
  buildChartLineSeries,
} = load("../../src/_pages/trackers/model/series.ts", import.meta.url);
const { simulate } = load("../../src/_pages/trackers/model/simulator.ts", import.meta.url);

const header =
  "date,gold_price,gold_20d_pct,real_yield_10y,real_yield_20d_change_bp,dollar_index,dollar_20d_pct,vix,vix_20d_pct,real_yield_z,dollar_z,vix_z,gold_macro_score";

// 1. dailyCsv
test("blank indicators remain missing while genuine zero remains zero", () => {
  const [row] = parseDailyCSV(`${header}\n2026-11-02,3900,,2.6,0,120,0,19,0,,,,`);
  assert.ok(Number.isNaN(row.gold_macro_score));
  assert.ok(Number.isNaN(row.real_yield_z));
  assert.ok(Number.isNaN(row.gold_20d_pct));
  assert.equal(row.real_yield_20d_change_bp, 0);
});

test("required CSV columns are validated and missing prices excluded", () => {
  assert.throws(() => parseDailyCSV("date,gold_price\n2026-11-02,3900"), /필수 컬럼/);
  assert.equal(parseDailyCSV(`${header}\n2026-11-02,,,,,,,,,,,,`).length, 0);
});

// 2. pressure
test("pressure direction uses model signal and keeps missing scores unavailable", () => {
  const composite = {
    score: 0.2,
    signal: "neutral",
    missing: [],
    axis_contributions: { real_yield: -0.1, dollar: -0.1, etf_confirmation: 0.2, structural_risk: 0.1 },
  };
  assert.equal(getPressure(composite).kind, "mixed");
  assert.equal(getPressure({ ...composite, score: 0.4, signal: "bullish" }).kind, "up");
  assert.equal(getPressure({ ...composite, score: -0.4, signal: "bearish" }).kind, "down");
  assert.equal(
    getPressure({
      ...composite,
      axis_contributions: Object.fromEntries(Object.keys(composite.axis_contributions).map(k => [k, 0])),
    }).kind,
    "neutral",
  );
  assert.equal(getPressure({ ...composite, score: null }).kind, "unavailable");
  assert.equal(getPressure({ ...composite, axis_contributions: {} }).kind, "unavailable");
  assert.equal(getPressure({ ...composite, missing: ["vix"] }).kind, "unavailable");
});

// 3. scoreSeries
test("reference scores preserve zero and emit missing dates without joining gaps", () => {
  const result = referenceSeries([
    { as_of: "2026-01-03", score: 0.5 },
    { as_of: "2026-01-01", score: 0 },
    { as_of: "2026-01-02", score: null },
  ]);
  assert.deepEqual(result.points, [
    { time: "2026-01-01", value: 0 },
    { time: "2026-01-03", value: 0.5 },
  ]);
  assert.deepEqual(result.gaps, ["2026-01-02"]);
  const entries = [
    [100, { recorded_at: "2026-01-01T00:00:00Z", axis_contributions: { real_yield: 0 } }],
    [200, { recorded_at: "2026-01-02T00:00:00Z", axis_contributions: {} }],
    [300, { recorded_at: "2026-01-03T00:00:00Z", axis_contributions: { real_yield: Number.NaN } }],
    [400, { recorded_at: "2026-01-04T00:00:00Z", axis_contributions: { real_yield: -0.15 } }],
  ];
  assert.deepEqual(buildChartLineSeries(entries, point => point.axis_contributions?.real_yield), [
    { time: 100, value: 0 },
    { time: 200 },
    { time: 300 },
    { time: 400, value: -0.15 },
  ]);
});

// 4. seriesRange
test("selectSeriesRange anchors 1y/3y to latest date and fits wide series", () => {
  const points = [
    { time: "1900-01-01", value: 1 },
    { time: "2023-01-01", value: 2 },
    { time: "2025-01-01", value: 3 },
    { time: "2026-01-01", value: 4 },
  ];
  assert.deepEqual(selectSeriesRange(points, "all"), points);
  assert.deepEqual(selectSeriesRange(points, "3y").map(p => p.time), ["2023-01-01", "2025-01-01", "2026-01-01"]);
  assert.deepEqual(selectSeriesRange(points, "1y").map(p => p.time), ["2025-01-01", "2026-01-01"]);
  for (const width of [300, 700]) assert.ok(chartMinBarSpacing(width, 4497) * 4497 < width);
  assert.equal(chartMinBarSpacing(700, 50), 0.5);
});

// 5. simulator
test("simulator normalizes enabled weights and refuses missing inputs or zero total", () => {
  const variables = [
    { key: "a", label: "A", sign: -1, initialWeight: 30 },
    { key: "b", label: "B", sign: 1, initialWeight: 10 },
  ];
  const result = simulate(variables, { a: true, b: true }, { a: 30, b: 10 }, { a: 1, b: 1 });
  assert.equal(result.score, -1);
  assert.equal(result.total, 40);
  assert.equal(simulate(variables, { a: false, b: true }, { a: 30, b: 10 }, { b: 1 }).score, 2);
  assert.deepEqual(simulate(variables, { a: true, b: true }, { a: 30, b: 10 }, { a: 0 }).missing, ["B"]);
  assert.equal(simulate(variables, { a: false, b: false }, { a: 30, b: 10 }, {}).score, null);
  assert.equal(simulate(variables, { a: true }, { a: 0 }, { a: 1 }).score, null);
});
