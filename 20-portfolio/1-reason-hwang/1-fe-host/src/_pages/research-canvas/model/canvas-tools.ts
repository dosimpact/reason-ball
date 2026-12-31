import { fetchIndicatorCatalog, fetchTechnicalAnalysisChart } from "@/shared/ui/intelligent-ui";
import {
  fetchCanvasValuation, fetchCommodityPrices, fetchDerivedSeries, fetchFredMonthlyComparison, fetchKospiMdd, fetchMetalPositions, fetchResearchCanvasData, researchCanvasCatalogEndpoint, researchCanvasChartEndpoint,
} from "../api/research-canvas";
import { volumeProfile } from "./volume-profile";
import { isLegacyCanvasBlock, legacyToolPrefix } from "./canvas-program";
import { canvasQueryKey, researchCanvasQuery, type Snapshot } from "./research-canvas";

type ErrorResult = (message: string) => Record<string, unknown>;
const connectorError: ErrorResult = error => ({ status: "error", error, rows: [], annualFinancials: [], annualSegments: [] });
const chartError: ErrorResult = error => ({ status: "error", error, bars: [] });

type Report = (key: string, value: unknown, ready: boolean, failed?: boolean) => void;

export function createCanvasTools(readSnapshot: () => Snapshot, report?: Report, onLegacyData?: Report, frozen = false) {
  const inFlight = new Map<string, Promise<unknown>>();
  const latestLegacyKey = new Map<string, string>();
  async function run(tool: string, args: Record<string, unknown>, fetchData: () => Promise<unknown>, legacyId?: string, toErrorResult?: ErrorResult) {
    const key = canvasQueryKey(tool, args);
    const snapshot = readSnapshot();
    if (frozen) {
      const saved = snapshot.queryData?.[key];
      if (saved !== undefined) return saved;
      const legacy = snapshot.blocks.find(block => block.id === legacyId)?.data;
      if (legacy !== undefined) return legacy;
      throw new Error("발행 시 저장된 데이터가 없습니다.");
    }
    if (legacyId) latestLegacyKey.set(legacyId, key);
    const pending = inFlight.get(key);
    if (pending) return pending;
    report?.(key, undefined, false);
    if (legacyId) onLegacyData?.(legacyId, undefined, false);
    const request = Promise.resolve().then(fetchData).then(result => {
      const value = result && typeof result === "object" && !Array.isArray(result)
        ? { ...result, receivedAt: new Date().toISOString() }
        : result;
      report?.(key, value, true);
      if (legacyId && latestLegacyKey.get(legacyId) === key) onLegacyData?.(legacyId, value, true);
      return value;
    }).catch(error => {
      report?.(key, undefined, false, true);
      if (!toErrorResult) throw error;
      const message = error instanceof Error && error.message ? error.message : "데이터 조회에 실패했습니다.";
      // An expected source failure belongs to its dependent panel, not the shared Renderer.
      return toErrorResult(message.slice(0, 300));
    }).finally(() => inFlight.delete(key));
    inFlight.set(key, request);
    return request;
  }

  function connector(tool: string, type: "sec" | "fred", args: Record<string, unknown>) {
    return run(tool, args, () => fetchResearchCanvasData(researchCanvasQuery.parse({ ...args, type })), undefined, connectorError);
  }

  function comparisonError(error: unknown) {
    const message = error instanceof Error ? error.message : "자료를 조회할 수 없습니다.";
    return { status: "error", error: message.slice(0, 300), rows: [], changes: [], table: [], columns: [], top: [], levels: [] };
  }

  const tools: Record<string, (args: Record<string, unknown>) => Promise<unknown>> = {
    technical_analysis_chart: args => run("technical_analysis_chart", args, async () => {
      const result = await fetchTechnicalAnalysisChart(args, undefined, researchCanvasChartEndpoint);
      if (result.error || !result.bars.length) throw new Error(result.error ?? "표시할 가격 데이터가 없습니다.");
      return result;
    }, undefined, chartError),
    research_canvas_commodity_prices: args => run("research_canvas_commodity_prices", args, () => fetchCommodityPrices(args), undefined, connectorError),
    research_canvas_positions: args => run("research_canvas_positions", args, () => fetchMetalPositions(args.metal)).catch(comparisonError),
    research_canvas_volume_profile: args => run("research_canvas_volume_profile", args, async () =>
      volumeProfile(await fetchTechnicalAnalysisChart(args, undefined, researchCanvasChartEndpoint))).catch(comparisonError),
    technical_analysis_catalog: args => run("technical_analysis_catalog", args, () => fetchIndicatorCatalog(researchCanvasCatalogEndpoint)),
    research_canvas_sec: args => connector("research_canvas_sec", "sec", args),
    research_canvas_kospi_mdd: args => run("research_canvas_kospi_mdd", args, fetchKospiMdd).catch(comparisonError),
    research_canvas_valuation: args => run("research_canvas_valuation", args, () => fetchCanvasValuation(args),
      undefined, error => ({ status: "error", error, rows: [], table: [], sensitivity: [] })),
    research_canvas_fred: args => connector("research_canvas_fred", "fred", args),
    research_canvas_fred_monthly_comparison: args => run("research_canvas_fred_monthly_comparison", args, () => fetchFredMonthlyComparison(args)).catch(comparisonError),
    research_canvas_derived_series: args => run("research_canvas_derived_series", args, () => fetchDerivedSeries(args)).catch(comparisonError),
    desk_sec: args => connector("desk_sec", "sec", args),
    desk_fred: args => connector("desk_fred", "fred", args),
  };

  for (const block of readSnapshot().blocks) {
    if (!block.query || !isLegacyCanvasBlock(block)) continue;
    const tool = legacyToolPrefix + block.id;
    const fallback = block.query.type === "price" ? chartError : connectorError;
    tools[tool] = args => run(tool, args, () => {
      const query = readSnapshot().blocks.find(item => item.id === block.id)?.query;
      if (!query) throw new Error("이 블록의 조회 설정이 유효하지 않습니다.");
      const parsed = researchCanvasQuery.safeParse({ ...query, ...args, type: query.type });
      return fetchResearchCanvasData(parsed.success ? parsed.data : query);
    }, block.id, fallback);
  }
  return tools;
}
