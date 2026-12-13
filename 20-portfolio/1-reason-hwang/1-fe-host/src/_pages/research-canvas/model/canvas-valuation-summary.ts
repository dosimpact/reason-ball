import { evaluateCanvasQueries } from "./canvas-query-context";

type Block = { declaration?: string; title: string };
type Evaluation = {
  status?: string;
  error?: string;
  summary?: string;
  rows?: Array<{ perShare?: number }>;
};

const methods = { fcff_dcf: "FCFF DCF", fcff_recovery: "회복 경로 DCF" };

function finiteAmount(value: unknown): number | undefined {
  if (typeof value !== "number" && (typeof value !== "string" || !value.trim())) return;
  const normalized = Number(value);
  return Number.isFinite(normalized) ? normalized : undefined;
}

export function currentValuations(
  program: string,
  state: Record<string, unknown>,
  results: Record<string, unknown>,
  blocks: readonly Block[],
  failed: ReadonlySet<string>,
) {
  const labels = new Map(blocks.map(({ declaration, title }) => [declaration, title]));
  return evaluateCanvasQueries(program, state, results).flatMap(query => {
    if (query?.tool !== "research_canvas_valuation") return [];
    const method = query.args.method;
    if (method !== "fcff_dcf" && method !== "fcff_recovery") return [];
    const root = query.statementId.replace(/_valuationData$/, "");
    const title = labels.get(root) || methods[method];
    const currency = typeof query.args.currency === "string" ? query.args.currency : "USD";
    const price = finiteAmount(query.args.price);
    const wacc = finiteAmount(query.args.discount_pct);
    const terminalGrowth = finiteAmount(query.args.terminal_growth_pct);
    const result = results[query.key] as Evaluation | undefined;
    const value = result?.status === "ready" ? finiteAmount(result.rows?.[0]?.perShare) : undefined;
    const error = failed.has(query.key)
      ? "계산 결과를 불러오지 못했습니다. 계산기에서 다시 시도하세요."
      : result?.status === "invalid" || result?.status === "no_solution" || result?.status === "error"
        ? result.error || result.summary || "현재 입력으로 계산할 수 없습니다."
        : undefined;
    const gap = value !== undefined && price !== undefined && price > 0
      ? finiteAmount((value - price) / price * 100) : undefined;
    return [{ id: query.statementId, title, currency, price, wacc, terminalGrowth, value, gap, error }];
  });
}
