import type { TrackerComposite, TrackerReferencePoint, TrackerRow, TrackerSeriesPoint } from "../api/contracts";

const DAILY_FIELDS: Array<keyof TrackerRow> = [
  "date",
  "gold_price",
  "gold_20d_pct",
  "real_yield_10y",
  "real_yield_20d_change_bp",
  "dollar_index",
  "dollar_20d_pct",
  "vix",
  "vix_20d_pct",
  "real_yield_z",
  "dollar_z",
  "vix_z",
  "gold_macro_score",
];

export function parseDailyCSV(csv: string): TrackerRow[] {
  const lines = csv.trim().split(/\r?\n/);
  const header = lines.shift()?.split(",") ?? [];
  if (DAILY_FIELDS.some(field => !header.includes(field))) {
    throw new Error("CSV 필수 컬럼이 없습니다.");
  }
  return lines
    .map(line => {
      const cells = line.split(",");
      return Object.fromEntries(
        header.map((key, index) => [
          key,
          key === "date" ? cells[index] : cells[index]?.trim() ? Number(cells[index]) : NaN,
        ]),
      ) as unknown as TrackerRow;
    })
    .filter(row => row.date && Number.isFinite(row.gold_price));
}

export type SeriesRange = "1y" | "3y" | "all";

export function selectSeriesRange(points: TrackerSeriesPoint[], range: SeriesRange): TrackerSeriesPoint[] {
  const latest = points.at(-1);
  if (!latest || range === "all") return points;
  const cutoff = new Date(`${latest.time}T00:00:00Z`);
  cutoff.setUTCFullYear(cutoff.getUTCFullYear() - (range === "1y" ? 1 : 3));
  return points.filter(point => new Date(`${point.time}T00:00:00Z`) >= cutoff);
}

export function chartMinBarSpacing(width: number, count: number): number {
  return Math.min(0.5, Math.max(0.000001, width / Math.max(count, 1) / 4));
}

export const pressureAxes = [
  ["real_yield", "실질금리"],
  ["dollar", "달러"],
  ["etf_confirmation", "ETF 수급"],
  ["structural_risk", "구조적·위험회피"],
] as const;

export function getPressure(composite?: TrackerComposite | null) {
  const values = pressureAxes.map(([key]) => composite?.axis_contributions?.[key]);
  if (
    !composite ||
    composite.score == null ||
    !Number.isFinite(composite.score) ||
    composite.missing?.length ||
    values.some(value => typeof value !== "number" || !Number.isFinite(value))
  ) {
    return { kind: "unavailable", label: "자료 부족" } as const;
  }
  if (composite.signal === "bullish" || composite.signal === "strong_bullish") {
    return { kind: "up", label: "상승 압력" } as const;
  }
  if (composite.signal === "bearish" || composite.signal === "strong_bearish") {
    return { kind: "down", label: "하락 압력" } as const;
  }
  if (composite.signal !== "neutral") {
    return { kind: "unavailable", label: "자료 부족" } as const;
  }
  const positive = values.some(value => value! > 0);
  const negative = values.some(value => value! < 0);
  return positive && negative
    ? ({ kind: "mixed", label: "상충" } as const)
    : ({ kind: "neutral", label: "중립" } as const);
}

export function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function buildChartLineSeries<T extends { recorded_at: string }>(
  entries: Array<[number, T]>,
  getValue: (point: T) => unknown,
): Array<{ time: number; value?: number }> {
  return entries.map(([time, point]) => {
    const value = finiteNumber(getValue(point));
    return value === null ? { time } : { time, value };
  });
}

export function referenceSeries(points: TrackerReferencePoint[] = []) {
  const byDate = new Map<string, number | null>();
  for (const point of points) {
    if (/^\d{4}-\d{2}-\d{2}$/.test(point.as_of)) {
      byDate.set(
        point.as_of,
        typeof point.score === "number" && Number.isFinite(point.score) ? point.score : null,
      );
    }
  }
  const sorted = [...byDate].sort(([a], [b]) => a.localeCompare(b));
  return {
    points: sorted.flatMap(([time, value]) => (value === null ? [] : [{ time, value }])),
    gaps: sorted.flatMap(([time, value]) => (value === null ? [time] : [])),
  };
}
