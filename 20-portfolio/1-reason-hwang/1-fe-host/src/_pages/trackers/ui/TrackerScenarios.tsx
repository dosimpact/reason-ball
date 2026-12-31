"use client";

import { useMemo, useState } from "react";
import { formatSigned } from "../model/format";

type ScenarioRow = {
  id?: string;
  name?: string;
  probability?: number;
  returnLow?: number;
  returnHigh?: number;
  realYieldRange?: string;
  condition?: string;
  trigger?: string;
  color?: string;
};

type PerformanceRow = {
  period?: string;
  asset?: string;
  close?: string;
  iau?: number;
  goldSpot?: number;
  spy?: number;
  return1y?: number;
  return3y?: number;
  drawdownFrom1yHigh?: number;
  realYieldDiffPp?: number;
};

type DecisionVersion = {
  version?: string;
  label?: string;
  priceAsOf?: string;
  horizon?: string;
  ticker?: string;
  defaultInvestmentUsd?: number;
  summaryNote?: string;
  recommendedRangePct?: string;
  conservativeCapPct?: string;
  correctionNote?: string;
  performance?: PerformanceRow[];
  scenarios?: ScenarioRow[];
  allocations?: Array<{
    weightPct?: number;
    annualVolPct?: number;
    badMonthPct?: number;
    tailMonthPct?: number;
    worstMonthPct?: number;
    iauRiskSharePct?: number;
    riskSharePct?: number;
  }>;
  allocationNote?: string;
  decisionThresholds?: Array<{ metric?: string; baseline?: string; rule?: string }>;
  decisionTree?: Array<{ title?: string; subtitle?: string; points?: string[] }>;
  updateTriggers?: string[];
  assumptions?: string[];
  nextSteps?: string[];
};

function normalizeDecisions(raw: unknown): DecisionVersion[] {
  if (Array.isArray(raw)) return raw as DecisionVersion[];
  if (raw && typeof raw === "object" && Array.isArray((raw as { versions?: unknown }).versions)) {
    return (raw as { versions: DecisionVersion[] }).versions;
  }
  return [];
}

function fmtUsd(value: number): string {
  const sign = value >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(Math.round(value)).toLocaleString("en-US")}`;
}

function DecisionCard({ version }: { version: DecisionVersion }) {
  const [investmentUsd, setInvestmentUsd] = useState<number>(
    version.defaultInvestmentUsd ?? 10000,
  );

  const expectedReturnPct = useMemo(() => {
    const scenarios = version.scenarios ?? [];
    const totalProb = scenarios.reduce((sum, sc) => sum + (sc.probability ?? 0), 0);
    if (!totalProb) return null;
    return scenarios.reduce((sum, sc) => {
      const mid = ((sc.returnLow ?? 0) + (sc.returnHigh ?? 0)) / 2;
      return sum + ((sc.probability ?? 0) / 100) * mid;
    }, 0);
  }, [version.scenarios]);

  const expectedPnlUsd =
    expectedReturnPct !== null ? investmentUsd * (expectedReturnPct / 100) : null;

  return (
    <section className="flex flex-col gap-4 rounded-lg border border-border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold">{version.label ?? version.version ?? "시나리오"}</h3>
          <p className="text-xs text-muted-foreground">
            기준일: {version.priceAsOf ?? "—"} · 기간: {version.horizon ?? "—"}
            {version.recommendedRangePct ? ` · 참고 비중: ${version.recommendedRangePct}` : ""}
            {version.conservativeCapPct ? ` · 보수 상한: ${version.conservativeCapPct}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 rounded-md border border-border bg-background px-3 py-2 text-xs">
          <label className="flex items-center gap-2">
            <span className="text-muted-foreground">가정 투자금(USD)</span>
            <input
              type="number"
              aria-label="가정 투자금 USD"
              min={0}
              step={1000}
              value={investmentUsd}
              onChange={event => {
                const next = Number(event.target.value);
                setInvestmentUsd(Number.isFinite(next) && next >= 0 ? next : 0);
              }}
              className="w-28 rounded border border-border bg-card px-2 py-1 text-right font-semibold tabular-nums"
            />
          </label>
          {expectedPnlUsd !== null && (
            <div className="border-l border-border pl-3" data-testid="expected-pnl">
              <div className="text-muted-foreground">기대 손익 ({formatSigned(expectedReturnPct, 2)}%)</div>
              <div className="text-sm font-bold tabular-nums">{fmtUsd(expectedPnlUsd)}</div>
            </div>
          )}
        </div>
      </div>

      {version.summaryNote && <p className="text-sm text-muted-foreground">{version.summaryNote}</p>}
      {version.correctionNote && (
        <p className="rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
          {version.correctionNote}
        </p>
      )}

      {version.scenarios?.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px] border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="py-1.5 pr-3">시나리오</th>
                <th className="py-1.5 pr-3">확률</th>
                <th className="py-1.5 pr-3">수익률 범위</th>
                <th className="py-1.5 pr-3">예상 손익 범위</th>
                <th className="py-1.5">조건 / 범위</th>
              </tr>
            </thead>
            <tbody>
              {version.scenarios.map((sc, sIdx) => {
                const lowPnl = investmentUsd * ((sc.returnLow ?? 0) / 100);
                const highPnl = investmentUsd * ((sc.returnHigh ?? 0) / 100);
                return (
                  <tr key={sc.id ?? sc.name ?? sIdx} className="border-b border-border/60">
                    <td className="py-2 pr-3 font-medium">{sc.name ?? "—"}</td>
                    <td className="py-2 pr-3 tabular-nums">
                      {sc.probability !== undefined ? `${sc.probability}%` : "—"}
                    </td>
                    <td className="py-2 pr-3 tabular-nums">
                      {sc.returnLow !== undefined && sc.returnHigh !== undefined
                        ? `${sc.returnLow}% ~ ${sc.returnHigh}%`
                        : "—"}
                    </td>
                    <td className="py-2 pr-3 tabular-nums">
                      {sc.returnLow !== undefined && sc.returnHigh !== undefined
                        ? `${fmtUsd(lowPnl)} ~ ${fmtUsd(highPnl)}`
                        : "—"}
                    </td>
                    <td className="py-2 text-xs text-muted-foreground">
                      {sc.condition ?? sc.realYieldRange ?? sc.trigger ?? "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      {version.performance?.length ? (
        <div className="overflow-x-auto">
          <h4 className="mb-1.5 text-xs font-semibold text-muted-foreground">과거 성과 비교</h4>
          <table className="w-full min-w-[480px] border-collapse text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-1.5 pr-3">구분</th>
                <th className="py-1.5 pr-3">수익률 / 종가</th>
                <th className="py-1.5 pr-3">비교 (SPY / 3년)</th>
                <th className="py-1.5">고점 대비 / 금리차</th>
              </tr>
            </thead>
            <tbody>
              {version.performance.map((row, idx) => (
                <tr key={idx} className="border-b border-border/50 tabular-nums">
                  <td className="py-1.5 pr-3 font-medium">{row.period ?? row.asset ?? "—"}</td>
                  <td className="py-1.5 pr-3">
                    {row.close ?? (row.iau !== undefined ? `${row.iau}%` : row.return1y !== undefined ? `1Y ${row.return1y}%` : "—")}
                  </td>
                  <td className="py-1.5 pr-3">
                    {row.spy !== undefined ? `SPY ${row.spy}%` : row.return3y !== undefined ? `3Y ${row.return3y}%` : "—"}
                  </td>
                  <td className="py-1.5">
                    {row.drawdownFrom1yHigh !== undefined
                      ? `${row.drawdownFrom1yHigh}%`
                      : row.realYieldDiffPp !== undefined
                        ? `${formatSigned(row.realYieldDiffPp, 3)}%p`
                        : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {version.allocations?.length ? (
        <div className="overflow-x-auto">
          <h4 className="mb-1.5 text-xs font-semibold text-muted-foreground">비중별 위험 기여도</h4>
          <table className="w-full min-w-[480px] border-collapse text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-1.5 pr-3">비중(%)</th>
                <th className="py-1.5 pr-3">연 변동성(%)</th>
                <th className="py-1.5 pr-3">하위 5% 월 수익률(%)</th>
                <th className="py-1.5">위험 기여도(%)</th>
              </tr>
            </thead>
            <tbody>
              {version.allocations.map((row, rIdx) => (
                <tr key={rIdx} className="border-b border-border/50 tabular-nums">
                  <td className="py-1.5 pr-3">{row.weightPct ?? "—"}</td>
                  <td className="py-1.5 pr-3">{row.annualVolPct ?? "—"}</td>
                  <td className="py-1.5 pr-3">{row.badMonthPct ?? row.tailMonthPct ?? "—"}</td>
                  <td className="py-1.5">{row.iauRiskSharePct ?? row.riskSharePct ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {version.allocationNote && (
            <p className="mt-1 text-[11px] text-muted-foreground">{version.allocationNote}</p>
          )}
        </div>
      ) : null}

      {version.decisionTree?.length ? (
        <div className="grid gap-3 md:grid-cols-3">
          {version.decisionTree.map(node => (
            <div key={node.title} className="rounded-md border border-border bg-background p-3 text-xs">
              <div className="font-semibold">{node.title}</div>
              {node.subtitle && <div className="mt-0.5 text-muted-foreground">{node.subtitle}</div>}
              <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
                {(node.points ?? []).map((pt, i) => (
                  <li key={i}>{pt}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}

export function TrackerScenarios({ decisions }: { decisions: unknown }) {
  const versions = normalizeDecisions(decisions);
  if (!versions.length) {
    return (
      <section className="rounded-lg border border-dashed border-border bg-card p-6 text-sm text-muted-foreground">
        게시된 시나리오 버전이 없습니다. 승인된 스냅샷에 시나리오 자료를 포함하면 날짜별 버전 비교가 표시됩니다.
      </section>
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="scenarios-section">
      {versions.map((ver, index) => (
        <DecisionCard key={ver.version ?? ver.label ?? index} version={ver} />
      ))}
    </div>
  );
}
