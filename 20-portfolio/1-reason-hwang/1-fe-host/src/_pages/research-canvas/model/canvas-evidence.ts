const fieldsByTool = {
  research_canvas_kospi_mdd: ["status", "source", "sourceUrl", "asOf", "firstDate", "fetchedAt", "observations", "missingDates", "unavailableYears", "rows", "top"],
  research_canvas_positions: ["source", "sourceUrl", "asOf", "rows", "changes"],
  research_canvas_volume_profile: ["source", "asOf", "currency", "rows"],
  research_canvas_sec: ["source", "sourceUrl", "asOf", "annualFinancials", "annualSegments"],
  research_canvas_fred: ["source", "sourceUrl", "asOf", "series", "unit", "rows"],
  technical_analysis_chart: ["source", "source_url", "as_of", "currency", "symbol", "interval", "bars"],
} as const;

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
      } else if (field === "bars") {
        data.barCount = value.length;
        data.firstBar = value[0];
        data.bars = value.slice(-12);
      } else {
        data[field] = value.slice(0, field === "rows" ? 45 : 24);
      }
    } else if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
      data[field] = value;
    }
  }
  if (!Object.keys(data).length || JSON.stringify(data).length > 12_000) return;
  return { tool: provider, data };
}
