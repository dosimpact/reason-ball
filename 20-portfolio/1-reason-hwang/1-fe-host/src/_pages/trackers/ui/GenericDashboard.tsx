"use client";

import { useEffect, useMemo, useState } from "react";
import { fetchCorrelationPair, fetchRegression } from "../api/client";
import type {
  TrackerCorrelationPair,
  TrackerCorrelationsResponse,
  TrackerModelComparisonResponse,
  TrackerProjectDetail,
  TrackerRegressionResponse,
  TrackerScoreHistoryResponse,
  TrackerSeriesResponse,
} from "../api/contracts";
import { formatPValue, formatPrice, formatSigned, signalBadgeLabel, stripMidnight } from "../model/format";
import { TrackerCausalMap } from "./TrackerCausalMap";
import { CorrelationTable, PairScatterPlot, TrackerLineChart } from "./TrackerCharts";

type ScoreRange = 30 | 60 | 252 | "all";
const AXIS_COLORS = ["#aa91e2", "#81b9ce", "#80cba8", "#a3c784", "#f59e0b"];

export function GenericDashboard({
  section,
  detail,
  series,
  scoreHistory,
  correlations,
  modelComparison,
  onSelectSeries,
}: {
  section: "flow" | "daily";
  detail: TrackerProjectDetail;
  series: TrackerSeriesResponse | null;
  scoreHistory: TrackerScoreHistoryResponse | null;
  correlations: TrackerCorrelationsResponse | null;
  modelComparison: TrackerModelComparisonResponse | null;
  onSelectSeries: (key: string) => void;
}) {
  const proxyScore = detail.status.scores?.proxy;
  const proxyValue = proxyScore?.score ?? proxyScore?.latest?.score ?? null;
  const proxyAxisContribs = proxyScore?.axis_contributions ?? proxyScore?.latest?.axis_contributions;
  const compositeScore = detail.status.scores?.composite;
  const compositeValue = compositeScore?.score ?? compositeScore?.latest?.score ?? null;
  const hasCompositePoints = Boolean(scoreHistory?.composite_reference?.points?.length);
  const [tierMode, setTierMode] = useState<"composite" | "proxy">(
    hasCompositePoints ? "composite" : "proxy",
  );
  const [scoreRange, setScoreRange] = useState<ScoreRange>(252);
  const [showPriceOverlay, setShowPriceOverlay] = useState(true);
  const [visibleAxes, setVisibleAxes] = useState<Record<string, boolean>>({});
  const [showFlowReg, setShowFlowReg] = useState(false);

  const [regYears, setRegYears] = useState<1 | 3 | 5 | 10>(3);
  const [regLag, setRegLag] = useState<0 | 1>(0);
  const [regression, setRegression] = useState<TrackerRegressionResponse | null>(null);
  const [regError, setRegError] = useState<string | null>(null);
  const [selectedPairId, setSelectedPairId] = useState("");
  const [pairDetail, setPairDetail] = useState<TrackerCorrelationPair | null>(null);

  useEffect(() => {
    setTierMode(scoreHistory?.composite_reference?.points?.length ? "composite" : "proxy");
  }, [detail.id, scoreHistory]);

  const signalLabels = detail.meta.scoring?.signalLabels;
  const nameByKey = useMemo(() => {
    const map: Record<string, string> = {};
    for (const item of detail.sources?.indicators ?? []) map[item.key] = item.name;
    return map;
  }, [detail.sources]);

  const shouldLoadReg = section === "daily" || (section === "flow" && showFlowReg);
  useEffect(() => {
    if (!shouldLoadReg) return;
    const controller = new AbortController();
    setRegError(null);
    fetchRegression(
      detail.id,
      detail.snapshotId,
      { model: "project", years: regYears, lag: regLag },
      controller.signal,
    )
      .then(data => {
        if (!controller.signal.aborted) setRegression(data);
      })
      .catch(err => {
        if (!controller.signal.aborted) setRegError(err instanceof Error ? err.message : "회귀 조회 실패");
      });
    return () => controller.abort();
  }, [shouldLoadReg, detail.id, detail.snapshotId, regYears, regLag]);

  useEffect(() => {
    if (section !== "daily") return;
    const pairs = correlations?.pairs ?? [];
    const defaultPair =
      pairs.find(p => p.id === "sp500-btc")?.id ??
      pairs.find(p => p.target_variants)?.id ??
      pairs[0]?.id;
    const targetId = selectedPairId || defaultPair;
    if (!targetId) return;
    const controller = new AbortController();
    fetchCorrelationPair(detail.id, detail.snapshotId, targetId, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setPairDetail(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setPairDetail(null);
      });
    return () => controller.abort();
  }, [section, detail.id, detail.snapshotId, correlations, selectedPairId]);

  const activeTier = tierMode === "composite" ? compositeScore : proxyScore;
  const activePoints = useMemo(() => {
    const pts =
      tierMode === "composite"
        ? scoreHistory?.composite_reference?.points ?? []
        : scoreHistory?.proxy_reference?.points ?? [];
    if (scoreRange === "all") return pts;
    return pts.slice(-scoreRange);
  }, [tierMode, scoreHistory, scoreRange]);

  const primarySeriesKey = useMemo(() => {
    const s = series?.series ?? {};
    return ["btc_fred", "copper_hg", "cper_close", "usd_broad"].find(k => s[k]?.points?.length);
  }, [series]);

  const primaryLast = primarySeriesKey ? series?.series?.[primarySeriesKey]?.points?.at(-1) : undefined;
  const decisionVer = useMemo(() => {
    const raw = detail.decisions;
    if (raw && typeof raw === "object" && Array.isArray((raw as { versions?: unknown[] }).versions)) {
      return (raw as { versions: Array<Record<string, unknown>> }).versions[0];
    }
    return undefined;
  }, [detail.decisions]);

  const scoreChartSeries = useMemo(() => {
    const list = [
      {
        label: activeTier?.label ?? (tierMode === "composite" ? "통합 점수" : "보조 점수"),
        color: "#79bedf",
        points: activePoints.flatMap(p =>
          p.score !== null && Number.isFinite(p.score) ? [{ time: p.as_of, value: p.score }] : [],
        ),
      },
    ];
    const axisLabels = activeTier?.axisLabels ?? {};
    Object.entries(axisLabels).forEach(([key, label], idx) => {
      if (!visibleAxes[key]) return;
      list.push({
        label,
        color: AXIS_COLORS[idx % AXIS_COLORS.length],
        points: activePoints.flatMap(p => {
          const val = p.axis_contributions?.[key];
          return typeof val === "number" && Number.isFinite(val) ? [{ time: p.as_of, value: val }] : [];
        }),
      });
    });
    if (showPriceOverlay && primarySeriesKey) {
      const rawPts = series?.series?.[primarySeriesKey]?.points ?? [];
      const firstDate = activePoints[0]?.as_of;
      const sliced = firstDate ? rawPts.filter(p => p.time >= firstDate) : rawPts;
      list.push({
        label: `${nameByKey[primarySeriesKey] ?? primarySeriesKey} (왼쪽 축)`,
        color: "#f2c879",
        priceScaleId: "left",
        points: sliced,
      } as (typeof list)[number]);
    }
    return list;
  }, [activeTier, tierMode, activePoints, visibleAxes, showPriceOverlay, primarySeriesKey, series, nameByKey]);

  const renderRegression = () => (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          기간(1/3/5/10Y)과 시차(lag 0/1) 조합을 스냅샷에서 조회합니다.
        </p>
        <div className="flex flex-wrap items-center gap-1.5">
          {([1, 3, 5, 10] as const).map(yr => (
            <button
              key={yr}
              type="button"
              aria-pressed={regYears === yr}
              onClick={() => setRegYears(yr)}
              className={`rounded-md border px-2 py-1 text-xs ${
                regYears === yr
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border hover:bg-muted"
              }`}
            >
              {yr}Y
            </button>
          ))}
          {([0, 1] as const).map(lag => (
            <button
              key={lag}
              type="button"
              aria-pressed={regLag === lag}
              onClick={() => setRegLag(lag)}
              className={`rounded-md border px-2 py-1 text-xs ${
                regLag === lag
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border hover:bg-muted"
              }`}
            >
              lag={lag}
            </button>
          ))}
        </div>
      </div>
      {regError ? (
        <p className="text-sm text-destructive">{regError}</p>
      ) : !regression ? (
        <p className="text-sm text-muted-foreground">회귀 보고서를 불러오는 중…</p>
      ) : regression.status !== "ready" ? (
        <p className="text-sm text-muted-foreground">{regression.error ?? "표본 부족"}</p>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="grid gap-2 text-xs sm:grid-cols-4">
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">타깃</div>
              <div className="font-semibold">{regression.target_label ?? regression.target}</div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">유효 표본</div>
              <div className="font-semibold tabular-nums">n={regression.n} (lag={regression.lag})</div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">설명력 (R²)</div>
              <div className="font-semibold tabular-nums">R²={regression.r2?.toFixed(3)}</div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">표본 기간</div>
              <div className="font-semibold tabular-nums">
                {regression.start} ~ {regression.end}
              </div>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[460px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="py-1.5 pr-3">설명 변수</th>
                  <th className="py-1.5 pr-3">계수</th>
                  <th className="py-1.5 pr-3">표준화</th>
                  <th className="py-1.5">p-value</th>
                </tr>
              </thead>
              <tbody>
                {(regression.coefficients ?? []).map(c => (
                  <tr key={c.key} className="border-b border-border/60 tabular-nums">
                    <td className="py-1.5 pr-3">{c.label}</td>
                    <td className="py-1.5 pr-3">{c.coefficient?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5 pr-3">{c.standardized?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5">{formatPValue(c.p_value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {regression.observations?.length ? (
            <TrackerLineChart
              seriesList={[
                { label: "실제(%)", points: regression.observations.map(o => ({ time: `${o.month}-01`, value: o.actual })) },
                { label: "적합(%)", points: regression.observations.map(o => ({ time: `${o.month}-01`, value: o.fitted })), dashed: true },
              ]}
              height={220}
              ariaLabel={`${detail.id} 회귀 실제 대 적합 수익률`}
            />
          ) : null}
        </div>
      )}
    </div>
  );

  if (section === "flow") {
    const refClose = typeof decisionVer?.tickerClose === "number" ? decisionVer.tickerClose : undefined;
    const refDrawdown = typeof decisionVer?.tickerHighDrawdownPct === "number" ? decisionVer.tickerHighDrawdownPct : undefined;
    const refDate = typeof decisionVer?.priceAsOf === "string" ? decisionVer.priceAsOf : detail.status.price_as_of;
    const spyCorr = typeof decisionVer?.monthlyCorr3y === "number" ? decisionVer.monthlyCorr3y : undefined;

    return (
      <div className="flex flex-col gap-4">
        <div className="grid gap-3 md:grid-cols-4" data-testid="kpi-grid">
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">
              {detail.meta.ticker ?? detail.id.toUpperCase()} REFERENCE · {refDate ?? "—"}
            </p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{formatPrice(refClose)}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {refDrawdown !== undefined ? `1년 고점 대비 ${refDrawdown}%` : "현물 보수 해당 없음/미확인"}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">
              {primarySeriesKey ? nameByKey[primarySeriesKey] ?? primarySeriesKey : "대표 시계열"} · {primaryLast?.time ?? "—"}
            </p>
            <p className="mt-1 text-2xl font-bold tabular-nums">
              {formatPrice(primaryLast?.value, "$", 1)}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {spyCorr !== undefined ? `SPY 3년 월간 상관 ${spyCorr} · ` : ""}
              시계열 {Object.keys(series?.series ?? {}).length}종
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">
              {compositeScore?.score !== null && compositeScore?.score !== undefined
                ? "확장 4축 통합 점수 · S_extended"
                : "보조 점수 · 4축 통합"}
            </p>
            <p className="mt-1 text-2xl font-bold tabular-nums">
              {compositeValue !== null
                ? formatSigned(compositeValue, 2)
                : formatSigned(proxyValue, 2)}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {compositeValue !== null
                ? `${signalBadgeLabel(compositeScore?.signal, signalLabels)} · 단순 일간 ${formatSigned(proxyValue, 2)}`
                : "4축 통합: 자료 대기 (null)"}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">핵심 축 구성</p>
            <div className="mt-2 flex flex-wrap gap-1">
              {(detail.meta.axes ?? []).map(axis => (
                <span key={axis.name} className="rounded bg-muted px-2 py-0.5 text-xs">
                  {axis.name}
                </span>
              ))}
            </div>
          </div>
        </div>

        <section className="rounded-lg border border-border bg-card p-4" data-testid="dual-score-section">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold">
                {activeTier?.label ?? "거시 점수 시계열"}
              </h3>
              <p className="text-xs text-muted-foreground">
                {activeTier?.description ?? "과거 입력 기준 참고 재계산 시계열이며 예측 신호가 아닙니다."}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {hasCompositePoints && (
                <div className="mr-2 flex gap-1" role="group" aria-label="점수 모델 전환">
                  <button
                    type="button"
                    aria-pressed={tierMode === "composite"}
                    onClick={() => setTierMode("composite")}
                    className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                      tierMode === "composite"
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border hover:bg-muted"
                    }`}
                  >
                    확장 4축
                  </button>
                  <button
                    type="button"
                    aria-pressed={tierMode === "proxy"}
                    onClick={() => setTierMode("proxy")}
                    className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                      tierMode === "proxy"
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border hover:bg-muted"
                    }`}
                  >
                    단순 일간
                  </button>
                </div>
              )}
              {([30, 60, 252, "all"] as const).map(opt => (
                <button
                  key={String(opt)}
                  type="button"
                  aria-pressed={scoreRange === opt}
                  onClick={() => setScoreRange(opt)}
                  className={`rounded-md border px-2 py-1 text-xs ${
                    scoreRange === opt
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border hover:bg-muted"
                  }`}
                >
                  {opt === "all" ? "전체" : opt === 252 ? "1년" : `${opt}일`}
                </button>
              ))}
            </div>
          </div>

          <div className="mb-2 flex flex-wrap items-center gap-3 text-xs">
            {Object.entries(activeTier?.axisLabels ?? {}).map(([key, label]) => (
              <label key={key} className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={Boolean(visibleAxes[key])}
                  onChange={e => setVisibleAxes(prev => ({ ...prev, [key]: e.target.checked }))}
                />
                <span>
                  {label} {formatSigned(
                    (tierMode === "composite" ? activeTier?.axis_contributions : proxyAxisContribs)?.[key],
                    2,
                  )}
                </span>
              </label>
            ))}
            {primarySeriesKey && (
              <label className="ml-auto inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={showPriceOverlay}
                  onChange={e => setShowPriceOverlay(e.target.checked)}
                />
                <span>{nameByKey[primarySeriesKey] ?? primarySeriesKey} 겹쳐 보기</span>
              </label>
            )}
          </div>
          <TrackerLineChart
            seriesList={scoreChartSeries}
            height={300}
            ariaLabel={`${detail.id} 점수 추이`}
          />
          {compositeScore?.score === null && compositeScore?.missing?.length ? (
            <p className="mt-2 text-xs text-muted-foreground">
              4축 통합 점수 상태: 자료 대기 (null) — 미확보 시계열: {compositeScore.missing.join(", ")}. 결측 축을 0으로 채우지 않습니다.
            </p>
          ) : null}
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <h3 className="mb-2 text-base font-semibold">{detail.meta.name ?? detail.id} 인과 경로 맵</h3>
          <TrackerCausalMap
            causal={detail.causal}
            seriesMap={series?.series}
            trends={detail.status.trends}
            correlations={correlations?.pairs ?? []}
            onSelectSeries={onSelectSeries}
            onSelectEdge={edgeId => setSelectedPairId(edgeId)}
          />
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <button
            type="button"
            aria-expanded={showFlowReg}
            onClick={() => setShowFlowReg(v => !v)}
            className="flex w-full items-center justify-between text-left text-sm font-semibold"
          >
            <span>월별 OLS 회귀 분석</span>
            <span className="text-xs text-muted-foreground">{showFlowReg ? "접기" : "펼치기"}</span>
          </button>
          {showFlowReg && <div className="mt-3">{renderRegression()}</div>}
        </section>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <section id="pair-analysis" className="rounded-lg border border-border bg-card p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-semibold">두 지표 상관 분석 및 산점도</h3>
            <p className="text-xs text-muted-foreground">
              타깃 변환 기준(로그 변화율 / 가격 변화량 / 종가·수준)을 전환해 비교합니다.
            </p>
          </div>
          {(correlations?.pairs ?? []).length > 0 && (
            <select
              aria-label="상관 경로 선택"
              value={selectedPairId || pairDetail?.id || ""}
              onChange={event => setSelectedPairId(event.target.value)}
              className="rounded-md border border-border bg-background px-2.5 py-1 text-xs"
            >
              {(correlations?.pairs ?? []).map(p => (
                <option key={p.id} value={p.id}>
                  {(nameByKey[p.source] ?? p.source)} ↔ {(nameByKey[p.target] ?? p.target)} (r={p.correlation?.toFixed(3) ?? "—"})
                </option>
              ))}
            </select>
          )}
        </div>
        {pairDetail ? (
          <PairScatterPlot pair={pairDetail} nameByKey={nameByKey} />
        ) : (
          <p className="text-sm text-muted-foreground">표시할 상관 경로가 없습니다.</p>
        )}
      </section>

      <section id="regression" className="rounded-lg border border-border bg-card p-4">
        <h3 className="mb-3 text-base font-semibold">월별 OLS 회귀 (사전 계산 보고서)</h3>
        {renderRegression()}
      </section>

      {(correlations?.pairs ?? []).length > 0 && (
        <section className="rounded-lg border border-border bg-card p-4">
          <h3 className="mb-3 text-base font-semibold">상관 분석 요약</h3>
          <CorrelationTable
            pairs={correlations?.pairs ?? []}
            nameByKey={nameByKey}
            defaultSort="abs"
            onSelectPair={id => setSelectedPairId(id)}
          />
        </section>
      )}

      {detail.id === "btc" && modelComparison && (
        <section className="rounded-lg border border-border bg-card p-4" aria-label="BTC 모델 비교">
          <div className="mb-3">
            <h3 className="text-base font-semibold">BTC 거시환경 모델 비교 (A/B/C/D 진단)</h3>
            <p className="text-xs text-muted-foreground">
              {modelComparison.primary_target ?? "동일 표본 사후 진단"} · 공통 표본 n=
              {modelComparison.sample_audit?.common_dates_n ?? "—"} (
              {stripMidnight(modelComparison.sample_audit?.common_start)} ~{" "}
              {stripMidnight(modelComparison.sample_audit?.common_end)})
            </p>
          </div>
          {modelComparison.models_common_sample && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] border-collapse text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="py-1.5 pr-3">모델</th>
                    <th className="py-1.5 pr-3">과거 20d r (R²)</th>
                    <th className="py-1.5 pr-3">향후 20d r (HAC p)</th>
                    <th className="py-1.5 pr-3">OOS RMSE (모델 / 0 / 평균)</th>
                    <th className="py-1.5">OOS R² vs 평균</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(modelComparison.models_common_sample).map(([key, row]) => (
                    <tr key={key} className="border-b border-border/60 tabular-nums">
                      <td className="py-1.5 pr-3 font-medium">{row.label}</td>
                      <td className="py-1.5 pr-3">
                        {row.back_20d?.r?.toFixed(3) ?? "—"} ({row.back_20d?.r2?.toFixed(3) ?? "—"})
                      </td>
                      <td className="py-1.5 pr-3">
                        {row.fwd_20d?.r?.toFixed(3) ?? "—"} ({formatPValue(row.fwd_20d?.p_hac)})
                      </td>
                      <td className="py-1.5 pr-3">
                        {row.expanding_oos_fwd20?.model?.rmse?.toFixed(2) ?? "—"} /{" "}
                        {row.expanding_oos_fwd20?.baseline_zero?.rmse?.toFixed(2) ?? "—"} /{" "}
                        {row.expanding_oos_fwd20?.baseline_expanding_mean?.rmse?.toFixed(2) ?? "—"}
                      </td>
                      <td className="py-1.5">
                        {row.expanding_oos_fwd20?.oos_r2_vs_mean?.toFixed(3) ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(modelComparison.caveats ?? []).length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-muted-foreground">
              {modelComparison.caveats?.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
