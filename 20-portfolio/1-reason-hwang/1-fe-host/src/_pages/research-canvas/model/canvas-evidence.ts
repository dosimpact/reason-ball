import { webUrl } from "@/shared/lib/web-url";

const fieldsByTool = {
  research_canvas_commodity_prices: ["source", "sourceUrl", "asOf", "columns", "rows", "summary", "sourceLinks"],
  research_canvas_kospi_mdd: ["status", "source", "sourceUrl", "asOf", "firstDate", "fetchedAt", "observations", "missingDates", "unavailableYears", "rows", "top"],
  research_canvas_positions: ["source", "sourceUrl", "asOf", "rows", "changes"],
  research_canvas_volume_profile: ["source", "asOf", "currency", "rows"],
  research_canvas_sec: ["source", "sourceUrl", "asOf", "currency", "latestResults", "annualFinancials", "annualSegments"],
  research_canvas_valuation: ["status", "summary", "unit", "methodology", "rows", "sensitivity", "error"],
  research_canvas_fred: ["source", "sourceUrl", "asOf", "series", "unit", "frequency", "rows"],
  research_canvas_fred_monthly_comparison: ["status", "asOf", "unit", "fieldUnits", "scopeNote", "sources", "rows", "changes"],
  research_canvas_derived_series: ["status", "asOf", "firstDate", "unit", "fieldUnits", "scopeNote", "methodology", "sources", "rows"],
  technical_analysis_chart: ["source", "source_url", "as_of", "currency", "symbol", "interval", "bars"],
} as const;

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function text(...values: unknown[]): string | undefined {
  return values.find((value): value is string => typeof value === "string" && !!value);
}

export function queryResultMetadata(result: unknown) {
  const data = record(result);
  const chart = record(data.plain);
  const bars = Array.isArray(data.bars) ? data.bars : Array.isArray(chart.bars) ? chart.bars : [];
  const source = text(data.source, chart.source);
  const sourceUrl = webUrl(text(data.sourceUrl, data.source_url, chart.source_url)) ?? undefined;
  const sources = Array.isArray(data.sources) ? data.sources.flatMap(item => {
    const sourceRecord = record(item);
    const url = webUrl(sourceRecord.url);
    return url ? [{ name: text(sourceRecord.id) ?? url, url }] : [];
  }) : [];
  return {
    source, sourceUrl, sources,
    asOf: text(data.asOf, data.as_of, chart.as_of, record(bars.at(-1)).time),
    fetchedAt: text(data.fetchedAt, data.fetched_at, chart.fetched_at),
    receivedAt: text(data.receivedAt),
  };
}

export type CanvasQueryEvidence = {
  tool: keyof typeof fieldsByTool;
  data: Record<string, unknown>;
};

export function queryEvidence(tool: string, result: unknown): CanvasQueryEvidence | undefined {
  if (!Object.hasOwn(fieldsByTool, tool) || !result || typeof result !== "object" || Array.isArray(result)) return;
  const provider = tool as keyof typeof fieldsByTool;
  const source = result as Record<string, unknown>;
  const fields = fieldsByTool[provider];
  const data: Record<string, unknown> = {};
  for (const field of fields) {
    const value = source[field];
    if (value == null) continue;
    if (Array.isArray(value)) {
      if (provider === "research_canvas_fred" && field === "rows") {
        data.rowCount = value.length;
        data.rows = value.slice(-40);
      } else if (provider === "research_canvas_fred_monthly_comparison" && field === "rows") {
        data.rowCount = value.length;
        data.rows = value.slice(-24);
      } else if (provider === "research_canvas_derived_series" && field === "rows") {
        data.rowCount = value.length;
        data.rows = value.slice(-24);
      } else if (provider === "research_canvas_fred_monthly_comparison" && field === "changes") {
        data.changes = value.slice(-12);
      } else if (field === "bars") {
        data.barCount = value.length;
        data.firstBar = value[0];
        data.bars = value.slice(-12);
      } else {
        data[field] = value.slice(0, field === "rows" ? 45 : 24);
      }
    } else if (field === "fieldUnits" && typeof value === "object") {
      data.fieldUnits = value;
    } else if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
      data[field] = value;
    }
  }
  if (!Object.keys(data).length || JSON.stringify(data).length > 12_000) return;
  return { tool: provider, data };
}
