const SERIES_TOKENS = [
  "chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "chart-6", "chart-7", "chart-8",
] as const;
const DIRECTION_TOKENS = ["chart-up", "chart-down", "chart-neutral"] as const;

export const CHART_COLOR_TOKENS = [...SERIES_TOKENS, ...DIRECTION_TOKENS] as const;
export const CHART_COLOR_NAMES = SERIES_TOKENS.map(token => token.replace("-", ""));
export type ChartColorToken = typeof CHART_COLOR_TOKENS[number];

export function parseChartColorToken(value: string): ChartColorToken | undefined {
  const token = value.trim().toLowerCase()
    .replace(/^var\(\s*--(?:iui-)?(chart-[\w-]+)\s*\)$/, "$1")
    .replace(/^chart([1-8])$/, "chart-$1");
  return CHART_COLOR_TOKENS.find(allowed => allowed === token);
}

export const chartSeriesToken = (index: number) => SERIES_TOKENS[index % SERIES_TOKENS.length];
export const chartColor = (token: ChartColorToken) => `var(--iui-${token})`;
export const chartDirectionToken = (change: number) => change > 0 ? "chart-up" : change < 0 ? "chart-down" : "chart-neutral";
