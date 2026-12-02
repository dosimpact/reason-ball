import { parseExpression, tokenize, walkAST } from "@openuidev/lang-core";
import type { FinancialSnapshot } from "@/shared/ui/intelligent-ui";
import { bindingValue } from "./canvas-query-context";
import { canvasStatements, declarationReferences, splitSource } from "./canvas-program";
import type { Snapshot } from "./research-canvas";

export const canvasPeriods = {
  "3m": { label: "약 3개월 · 일봉", count: 63, interval: "1d" },
  "1y": { label: "약 1년 · 주봉", count: 52, interval: "1wk" },
} as const;

export type CanvasPeriod = keyof typeof canvasPeriods;
type CanvasPeriodSettings = { period?: CanvasPeriod; compare: boolean };
const periodKey = "$researchCanvasPeriod";
const compareKey = "$researchCanvasComparePrevious";

export function canvasPeriodSettings(state: Snapshot["state"]): CanvasPeriodSettings {
  const value = bindingValue(state?.[periodKey]);
  const period = value === "3m" || value === "1y" ? value : undefined;
  return { period, compare: !!period && bindingValue(state?.[compareKey]) === true };
}

export function withCanvasPeriodSettings(state: Snapshot["state"], { period, compare }: CanvasPeriodSettings) {
  const next = { ...state };
  delete next[periodKey];
  delete next[compareKey];
  if (period) next[periodKey] = period;
  if (period && compare) next[compareKey] = true;
  return next;
}

export function sharedPanelPeriod(snapshot: Snapshot) {
  const value = bindingValue(snapshot.state?.$period);
  if (value !== undefined) return value;
  const source = canvasStatements(snapshot.program ?? "").get("$period");
  if (!source) return undefined;
  const defaultValue = parseExpression(tokenize(source));
  return defaultValue.k === "Num" || defaultValue.k === "Str" ? defaultValue.v : undefined;
}

function sharedPriceQuery(source: string) {
  const query = /^Query\s*\(([\s\S]*)\)$/.exec(source);
  if (!query) return undefined;
  const parts = splitSource(query[1], ",");
  const tool = parseExpression(tokenize(parts[0] ?? ""));
  const args = parseExpression(tokenize(parts[1] ?? ""));
  if (tool.k !== "Str" || tool.v !== "technical_analysis_chart" || args.k !== "Obj") return undefined;
  const entries = new Map(args.entries);
  const ticker = entries.get("ticker");
  const count = entries.get("count");
  const interval = entries.get("interval");
  if (ticker?.k !== "StateRef" || ticker.n !== "$ticker" || count?.k !== "StateRef" || count.n !== "$period"
    || interval?.k !== "Str" || (interval.v !== "1d" && interval.v !== "1wk")) return undefined;
  return { parts, fields: splitSource(parts[1].slice(1, -1), ",") };
}

function windowQuery(query: NonNullable<ReturnType<typeof sharedPriceQuery>>, period: CanvasPeriod, multiplier = 1) {
  const { count, interval } = canvasPeriods[period];
  const fields = query.fields.map(field => {
    const name = field.slice(0, field.indexOf(":")).trim().replace(/^["']|["']$/g, "");
    if (name === "count") return `count:${count * multiplier}`;
    if (name === "interval") return `interval:${JSON.stringify(interval)}`;
    return field;
  });
  // An additional comparison query uses the same prices without automatic refresh.
  const rest = multiplier === 1 ? query.parts.slice(2) : query.parts.slice(2, 3);
  return `Query(${[query.parts[0], `{${fields.join(",")}}`, ...rest].join(",")})`;
}

export function projectCanvasPeriod(snapshot: Snapshot) {
  const settings = canvasPeriodSettings(snapshot.state);
  const statements = canvasStatements(snapshot.program ?? "");
  const reachable = new Set<string>();
  function visit(name: string) {
    const source = statements.get(name);
    if (!source || reachable.has(name)) return;
    reachable.add(name);
    for (const reference of declarationReferences(source)) visit(reference);
  }
  visit("root");

  const queries = [...statements].flatMap(([id, source]) => {
    const query = reachable.has(id) ? sharedPriceQuery(source) : undefined;
    return query ? [{ id, query }] : [];
  });
  const primaryQuery = queries[0]?.id;
  if (!settings.period || !primaryQuery) return { snapshot, settings, primaryQuery };
  for (const { id, query } of queries) statements.set(id, windowQuery(query, settings.period));

  let comparisonQuery: string | undefined;
  if (settings.compare) {
    comparisonQuery = "_researchCanvasPreviousPeriod";
    while (statements.has(comparisonQuery)) comparisonQuery += "_";
    statements.set(comparisonQuery, windowQuery(queries[0].query, settings.period, 2));
  }
  return {
    snapshot: { ...snapshot, program: [...statements].map(([name, source]) => `${name} = ${source}`).join("\n") },
    settings, primaryQuery, comparisonQuery,
  };
}

export function matchingRsiPeriods(program: string, queryId: string, state: Record<string, unknown>) {
  const statements = canvasStatements(program);
  const periods = new Set<number>();
  for (const source of statements.values()) {
    if (!source.includes("ResearchCanvasRsi")) continue;
    walkAST(parseExpression(tokenize(source)), node => {
      if (node.k !== "Comp" || node.name !== "ResearchCanvasRsi") return;
      const [data, input] = node.args;
      if (data?.k !== "Ref" || data.n !== queryId) return;
      const value = input?.k === "StateRef"
        ? bindingValue(state[input.n] ?? Number(statements.get(input.n)))
        : input?.k === "Num" ? input.v : undefined;
      if (typeof value === "number" && Number.isInteger(value) && value >= 2 && value <= 50) periods.add(value);
    });
  }
  return [...periods];
}

type Bars = FinancialSnapshot["bars"];

export function comparablePriceWindows(current: FinancialSnapshot, history: FinancialSnapshot, count: number) {
  if (current.bars.length !== count || history.bars.length !== count * 2 || current.symbol !== history.symbol
    || current.interval !== history.interval || current.currency !== history.currency || current.auto_adjust !== history.auto_adjust) return undefined;
  const dates = history.bars.map(bar => bar.time);
  if (!dates.every((date, index) => /^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(Date.parse(date)) && (!index || dates[index - 1] < date))
    || !current.bars.every((bar, index) => bar.time === dates[index + count])) return undefined;
  return { current: current.bars, previous: history.bars.slice(0, count) };
}

export function summarizePriceWindow(bars: Bars) {
  const first = bars[0];
  const last = bars[bars.length - 1];
  return {
    first: first.time,
    last: last.time,
    percent: first.close > 0 ? (last.close / first.close - 1) * 100 : undefined,
    averageVolume: bars.reduce((sum, bar) => sum + bar.volume, 0) / bars.length,
  };
}
