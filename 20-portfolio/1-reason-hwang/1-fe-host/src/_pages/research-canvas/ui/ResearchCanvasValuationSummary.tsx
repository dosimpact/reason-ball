import type { currentValuations } from "../model/canvas-valuation-summary";

const number = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const rate = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

function deviation(gap: number) {
  if (Math.abs(gap) < 0.005) return "0.00% · 기준가와 같음";
  return gap > 0 ? `+${number.format(gap)}% · 기준가보다 높음` : `${number.format(gap)}% · 기준가보다 낮음`;
}

export function ResearchCanvasValuationSummary({ rows }: { rows: ReturnType<typeof currentValuations> }) {
  if (!rows.length) return null;
  return (
    <section className="research-canvas-valuation-summary" aria-label="현재 가치평가 비교">
      <header>
        <h3>현재 가치평가 비교</h3>
        <p>계산기의 현재 입력으로 검산한 결과입니다. 기준가는 모형에 저장된 비교 가격입니다.</p>
      </header>
      <ul aria-live="polite">
        {rows.map(row => (
          <li key={row.id}>
            <strong>{row.title}</strong>
            <span className="research-canvas-valuation-rates">
              {row.wacc !== undefined && `WACC ${rate.format(row.wacc)}%`}
              {row.wacc !== undefined && row.terminalGrowth !== undefined && " · "}
              {row.terminalGrowth !== undefined && `영구성장 ${rate.format(row.terminalGrowth)}%`}
            </span>
            {row.value === undefined ? (
              <span className="research-canvas-valuation-pending">
                {row.error ?? "현재 입력의 재계산을 기다리고 있습니다."}
              </span>
            ) : (
              <>
                <span><b>{number.format(row.value)} {row.currency}/주</b></span>
                <span>{row.price !== undefined ? `기준가 ${number.format(row.price)} ${row.currency}` : "기준가 미설정"}</span>
                <span>{row.gap !== undefined ? deviation(row.gap) : "가격 괴리 미산출"}</span>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
