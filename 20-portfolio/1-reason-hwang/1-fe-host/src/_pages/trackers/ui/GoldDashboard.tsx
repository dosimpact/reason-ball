"use client";

import { useEffect, useMemo, useState } from "react";
import { fetchCorrelationPair, fetchRegression } from "../api/client";
import type {
  TrackerCorrelationPair,
  TrackerCorrelationsResponse,
  TrackerProjectDetail,
  TrackerRegressionResponse,
  TrackerRow,
  TrackerScoreHistoryResponse,
  TrackerSeriesResponse,
} from "../api/contracts";
import { formatPValue, formatPrice, formatSigned, signalBadgeLabel, stripMidnight } from "../model/format";
import { getPressure } from "../model/series";
import { simulate, type SimulationVariable } from "../model/simulator";
import { TrackerCausalMap } from "./TrackerCausalMap";
import { CorrelationTable, PairScatterPlot, TrackerLineChart } from "./TrackerCharts";

const GOLD_SIM_VARS: SimulationVariable[] = [
  { key: "real_yield_10y", label: "10년 실질금리", sign: -1, initialWeight: 30 },
  { key: "dollar_index", label: "광의 달러", sign: -1, initialWeight: 20 },
  { key: "etf_flow_usd_mn", label: "ETF 수급", sign: 1, initialWeight: 15 },
  { key: "central_bank_net_tonnes", label: "중앙은행 순매수", sign: 1, initialWeight: 12 },
  { key: "vix", label: "VIX", sign: 1, initialWeight: 8 },
];

const GOLD_AXES = [
  { key: "real_yield", label: "실질금리", color: "#aa91e2", weight: "35.3%" },
  { key: "dollar", label: "달러", color: "#81b9ce", weight: "23.5%" },
  { key: "etf_confirmation", label: "ETF 수급 확인", color: "#80cba8", weight: "17.6%" },
  { key: "structural_risk", label: "구조적·위험회피", color: "#a3c784", weight: "23.5%" },
] as const;

type ScoreRangeKey = 7 | 30 | 60 | 252 | "all";

export function GoldDashboard({
  section,
  detail,
  series,
  scoreHistory,
  correlations,
  goldRows,
  onSelectSeries,
}: {
  section: "flow" | "daily";
  detail: TrackerProjectDetail;
  series: TrackerSeriesResponse | null;
  scoreHistory: TrackerScoreHistoryResponse | null;
  correlations: TrackerCorrelationsResponse | null;
  goldRows: TrackerRow[];
  onSelectSeries: (key: string) => void;
}) {
  const composite = detail.status.context?.composite;
  const pressure = getPressure(composite);
  const spot = detail.status.spot;
  const latestClose = goldRows.at(-1)?.gold_price;

  const [scoreRange, setScoreRange] = useState<ScoreRangeKey>(252);
  const [showGoldOverlay, setShowGoldOverlay] = useState(true);
  const [visibleAxes, setVisibleAxes] = useState<Record<string, boolean>>({});
  const [showFormula, setShowFormula] = useState(true);
  const [showFlowReg, setShowFlowReg] = useState(false);

  const [simEnabled, setSimEnabled] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(GOLD_SIM_VARS.map(v => [v.key, true])),
  );
  const [simWeights, setSimWeights] = useState<Record<string, number>>(() =>
    Object.fromEntries(GOLD_SIM_VARS.map(v => [v.key, v.initialWeight])),
  );
  const simResult = useMemo(
    () => simulate(GOLD_SIM_VARS, simEnabled, simWeights, composite?.inputs ?? {}),
    [simEnabled, simWeights, composite?.inputs],
  );

  const [regModel, setRegModel] = useState<"four-axis" | "legacy">("four-axis");
  const [regYears, setRegYears] = useState<1 | 3 | 5 | 10>(1);
  const [regression, setRegression] = useState<TrackerRegressionResponse | null>(null);
  const [regError, setRegError] = useState<string | null>(null);

  const [selectedPairId, setSelectedPairId] = useState<string>("");
  const [pairDetail, setPairDetail] = useState<TrackerCorrelationPair | null>(null);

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
    const useModel = section === "flow" ? "four-axis" : regModel;
    fetchRegression(
      detail.id,
      detail.snapshotId,
      useModel === "legacy" ? { model: "legacy" } : { model: "four-axis", years: regYears, lag: 0 },
      controller.signal,
    )
      .then(data => {
        if (!controller.signal.aborted) setRegression(data);
      })
      .catch(err => {
        if (!controller.signal.aborted) setRegError(err instanceof Error ? err.message : "회귀 조회 실패");
      });
    return () => controller.abort();
  }, [shouldLoadReg, section, detail.id, detail.snapshotId, regModel, regYears]);

  useEffect(() => {
    const pairs = correlations?.pairs ?? [];
    const defaultPair = pairs.find(p => p.id === "real-gold")?.id ?? pairs[0]?.id;
    const targetId = selectedPairId || defaultPair;
    if (!targetId || section !== "daily") return;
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

  const rawRefPoints = useMemo(() => scoreHistory?.current_reference?.points ?? [], [scoreHistory]);
  const slicedRef = useMemo(() => {
    if (scoreRange === "all") return rawRefPoints;
    return rawRefPoints.slice(-scoreRange);
  }, [rawRefPoints, scoreRange]);

  const scoreChartSeries = useMemo(() => {
    const list = [
      {
        label: "현재 4축 통합 점수",
        color: "#f2c879",
        points: slicedRef.flatMap(p =>
          p.score !== null && Number.isFinite(p.score) ? [{ time: p.as_of, value: p.score }] : [],
        ),
      },
    ];
    for (const axis of GOLD_AXES) {
      if (!visibleAxes[axis.key]) continue;
      list.push({
        label: axis.label,
        color: axis.color,
        points: slicedRef.flatMap(p => {
          const val = p.axis_contributions?.[axis.key];
          return typeof val === "number" && Number.isFinite(val) ? [{ time: p.as_of, value: val }] : [];
        }),
      });
    }
    if (showGoldOverlay) {
      const validGold = goldRows.slice(-(scoreRange === "all" ? goldRows.length : scoreRange));
      list.push({
        label: "금 종가",
        color: "#f43f5e",
        priceScaleId: "left",
        points: validGold.map(r => ({ time: r.date, value: r.gold_price })),
      } as (typeof list)[number]);
    }
    return list;
  }, [slicedRef, visibleAxes, showGoldOverlay, goldRows, scoreRange]);

  const formulaCausal = useMemo<TrackerProjectDetail["causal"]>(() => {
    const contribs = composite?.axis_contributions ?? {};
    return {
      nodes: [
        ...GOLD_AXES.map(axis => ({
          id: `axis-${axis.key}`,
          title: `${axis.label} · ${axis.weight}`,
          kind: "axis",
          tone: axis.color,
          detail: contribs[axis.key] !== undefined ? `기여 ${formatSigned(contribs[axis.key], 3)}` : "결측",
        })),
        {
          id: "axis-total",
          title: "Gold Macro Score",
          kind: "score",
          tone: "#efc575",
          detail: composite?.score !== null && composite?.score !== undefined ? `${formatSigned(composite.score, 2)} · ${pressure.label}` : "자료 부족",
        },
      ],
      edges: GOLD_AXES.map(axis => ({
        id: `f-${axis.key}`,
        source: `axis-${axis.key}`,
        target: "axis-total",
        label: `가중치 ${axis.weight}`,
        tone: axis.color,
      })),
    };
  }, [composite, pressure.label]);

  const renderRegressionCard = (compact: boolean) => (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {!compact &&
            (["four-axis", "legacy"] as const).map(model => (
              <button
                key={model}
                type="button"
                aria-pressed={regModel === model}
                onClick={() => setRegModel(model)}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  regModel === model
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border hover:bg-muted"
                }`}
              >
                {model === "four-axis" ? "4축 회귀" : "Legacy (HAC)"}
              </button>
            ))}
          {(compact || regModel === "four-axis") &&
            ([1, 3, 5, 10] as const).map(yr => (
              <button
                key={yr}
                type="button"
                aria-pressed={regYears === yr}
                onClick={() => setRegYears(yr)}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  regYears === yr
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border hover:bg-muted"
                }`}
              >
                {yr}년
              </button>
            ))}
        </div>
      </div>

      {regError ? (
        <p className="text-sm text-destructive">{regError}</p>
      ) : !regression ? (
        <p className="text-sm text-muted-foreground">회귀 보고서를 불러오는 중…</p>
      ) : regression.status !== "ready" ? (
        <p className="text-sm text-muted-foreground">
          {regression.error ?? "표본이 부족해 회귀 결과를 표시할 수 없습니다."}
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="grid gap-2 text-xs sm:grid-cols-5">
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">요청 기간</div>
              <div className="font-semibold tabular-nums">
                {regression.requested_start ?? "—"} ~ {regression.requested_end ?? "—"}
              </div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">유효 표본</div>
              <div className="font-semibold tabular-nums">{regression.n ?? "—"}개월</div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">실제 표본 기간</div>
              <div className="font-semibold tabular-nums">
                {regression.start ?? "—"} ~ {regression.end ?? "—"}
              </div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">설명력 (R²)</div>
              <div className="font-semibold tabular-nums">{regression.r2?.toFixed(3) ?? "—"}</div>
            </div>
            <div className="rounded-md border border-border bg-background p-2.5">
              <div className="text-muted-foreground">절편 (α)</div>
              <div className="font-semibold tabular-nums">{regression.intercept?.toFixed(2) ?? "—"}</div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[460px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-foreground">
                  <th className="py-1.5 pr-3">변수</th>
                  <th className="py-1.5 pr-3">계수</th>
                  <th className="py-1.5 pr-3">표준화 계수</th>
                  <th className="py-1.5">p-value</th>
                </tr>
              </thead>
              <tbody>
                {(regression.coefficients ?? []).map(c => (
                  <tr key={c.key} className="border-b border-border/60 tabular-nums">
                    <td className="py-1.5 pr-3">{c.label}</td>
                    <td className="py-1.5 pr-3">{(c.coefficient ?? c.raw)?.toFixed(4) ?? "—"}</td>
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
                { label: "실제 수익률(%)", points: regression.observations.map(o => ({ time: `${o.month}-01`, value: o.actual })) },
                { label: "적합값(%)", points: regression.observations.map(o => ({ time: `${o.month}-01`, value: o.fitted })), dashed: true },
              ]}
              height={220}
              ariaLabel="금 회귀 실제 대 적합 수익률"
            />
          ) : null}
        </div>
      )}
    </div>
  );

  if (section === "flow") {
    return (
      <div className="flex flex-col gap-4">
        <div className="grid gap-3 md:grid-cols-4" data-testid="kpi-grid">
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">LIVE GOLD SPOT · XAUS</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">
              {spot?.price !== undefined ? formatPrice(spot.price) : "미수집"}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              수집 시각 {stripMidnight(spot?.fetched_at)}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">DAILY GOLD CLOSE · XAU/USD</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{formatPrice(latestClose)}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              기준일 {goldRows.at(-1)?.date ?? "—"}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">MACRO SCORE · 4축 통합</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">
              {composite?.score !== null && composite?.score !== undefined
                ? formatSigned(composite.score, 2)
                : "자료 부족"}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {pressure.label} · {signalBadgeLabel(composite?.signal)}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-4" data-testid="kpi-card">
            <p className="text-xs font-medium text-muted-foreground">MARKET DRIVERS · 3개 지표</p>
            <div className="mt-2 flex flex-wrap gap-1">
              {["실질금리", "달러", "VIX"].map(label => (
                <span key={label} className="rounded bg-muted px-2 py-0.5 text-xs">
                  {label}
                </span>
              ))}
            </div>
            <p className="mt-1.5 text-xs text-muted-foreground">
              수집 시계열 {Object.keys(series?.series ?? {}).length}종
            </p>
          </div>
        </div>

        <section className="rounded-lg border border-border bg-card p-4">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold">현재 4축 통합 점수 추적 (참고 재계산)</h3>
              <p className="text-xs text-muted-foreground">
                실제 수집 기록({scoreHistory?.snapshots?.length ?? 0}개)과 구분되는 과거 입력 재계산 시계열({rawRefPoints.length}개)입니다.
              </p>
            </div>
            <div className="flex flex-wrap gap-1">
              {([7, 30, 60, 252, "all"] as const).map(opt => (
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
                  {opt === "all" ? "전체" : opt === 252 ? "1년" : `${opt}거래일`}
                </button>
              ))}
            </div>
          </div>
          <div className="mb-2 flex flex-wrap items-center gap-3 text-xs">
            {GOLD_AXES.map(axis => (
              <label key={axis.key} className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={Boolean(visibleAxes[axis.key])}
                  onChange={e => setVisibleAxes(prev => ({ ...prev, [axis.key]: e.target.checked }))}
                />
                <span>
                  {axis.label} {formatSigned(composite?.axis_contributions?.[axis.key], 2)}
                </span>
              </label>
            ))}
            <label className="ml-auto inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={showGoldOverlay}
                onChange={e => setShowGoldOverlay(e.target.checked)}
              />
              <span>금 일간 종가 겹쳐 보기</span>
            </label>
          </div>
          <TrackerLineChart seriesList={scoreChartSeries} height={310} ariaLabel="금 4축 점수 및 종가 추이" />
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <h3 className="mb-2 text-base font-semibold">금 가격 인과 경로 맵</h3>
          <TrackerCausalMap
            causal={detail.causal}
            seriesMap={series?.series}
            trends={detail.status.context?.trends}
            correlations={correlations?.pairs ?? []}
            onSelectSeries={onSelectSeries}
            onSelectEdge={edgeId => setSelectedPairId(edgeId)}
          />
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <button
            type="button"
            aria-expanded={showFormula}
            onClick={() => setShowFormula(v => !v)}
            className="flex w-full items-center justify-between text-left text-sm font-semibold"
          >
            <span>현재 4축 점수 공식</span>
            <span className="text-xs text-muted-foreground">{showFormula ? "접기" : "펼치기"}</span>
          </button>
          {showFormula && (
            <div className="mt-3">
              <TrackerCausalMap
                causal={formulaCausal}
                correlations={[]}
                formulaMode
              />
            </div>
          )}
        </section>

        <section className="rounded-lg border border-border bg-card p-4" data-testid="four-axis-regression-toggle">
          <button
            type="button"
            aria-expanded={showFlowReg}
            onClick={() => setShowFlowReg(v => !v)}
            className="flex w-full items-center justify-between text-left text-sm font-semibold"
          >
            <span>4축 월별 회귀 분석</span>
            <span className="text-xs text-muted-foreground">{showFlowReg ? "접기" : "펼치기"}</span>
          </button>
          {showFlowReg && <div className="mt-3">{renderRegressionCard(true)}</div>}
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold">가중치 시뮬레이터</h3>
              <p className="text-xs text-muted-foreground">
                원본 점수식을 브라우저에서 재계산한 가상 시뮬레이션입니다.
              </p>
            </div>
            <strong className="text-lg tabular-nums">
              {simResult.score !== null ? simResult.score.toFixed(3) : "자료 부족"}
            </strong>
          </div>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-5">
            {GOLD_SIM_VARS.map(variable => (
              <label key={variable.key} className="rounded-md border border-border bg-background p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{variable.label}</span>
                  <input
                    type="checkbox"
                    checked={Boolean(simEnabled[variable.key])}
                    onChange={event =>
                      setSimEnabled(prev => ({ ...prev, [variable.key]: event.target.checked }))
                    }
                  />
                </div>
                <input
                  type="range"
                  min={0}
                  max={50}
                  value={simWeights[variable.key] ?? 0}
                  onChange={event =>
                    setSimWeights(prev => ({ ...prev, [variable.key]: Number(event.target.value) }))
                  }
                  className="mt-2 w-full"
                />
                <div className="mt-1 flex justify-between text-muted-foreground tabular-nums">
                  <span>비중 {simWeights[variable.key]}</span>
                  <span>기여 {simResult.contributions[variable.key]?.toFixed(3) ?? "—"}</span>
                </div>
              </label>
            ))}
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <section className="rounded-lg border border-border bg-card p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-semibold">금 가격 압력 · 최신 4축 모델</h3>
            <p className="text-xs text-muted-foreground">
              통합 점수 {formatSigned(composite?.score, 3)} · 실제 기록({scoreHistory?.snapshots?.length ?? 0}건) vs 과거 참고({rawRefPoints.length}건)
            </p>
          </div>
          <span className="rounded-md bg-primary/15 px-2.5 py-1 text-xs font-semibold text-primary">
            {pressure.label}
          </span>
        </div>
        <TrackerLineChart
          seriesList={[
            { label: "과거 참고 재계산", points: rawRefPoints.flatMap(p => p.score !== null ? [{ time: p.as_of, value: p.score }] : []), dashed: true, color: "#79bedf" },
            { label: "실제 수집 기록", points: (scoreHistory?.snapshots ?? []).flatMap(s => s.score !== null && s.as_of ? [{ time: s.as_of, value: s.score }] : []), color: "#f2c879" },
            { label: "금 일간 종가", points: goldRows.map(r => ({ time: r.date, value: r.gold_price })), priceScaleId: "left", color: "#f43f5e" },
          ]}
          ariaLabel="금 점수 및 종가 추이"
        />
      </section>

      <section id="pair-analysis" className="rounded-lg border border-border bg-card p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-semibold">두 지표 상관 분석 및 산점도</h3>
            <p className="text-xs text-muted-foreground">
              경로를 선택하고 금 가격 기준(로그 변화율 / 변화량 / 종가)을 전환해 비교합니다.
            </p>
          </div>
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
        </div>
        {pairDetail ? (
          <PairScatterPlot pair={pairDetail} nameByKey={nameByKey} />
        ) : (
          <p className="text-sm text-muted-foreground">표시할 상관 경로가 없습니다.</p>
        )}
      </section>

      <section id="regression" className="rounded-lg border border-border bg-card p-4">
        <h3 className="mb-3 text-base font-semibold">회귀 분석 (사전 계산 보고서)</h3>
        {renderRegressionCard(false)}
      </section>

      <section className="rounded-lg border border-border bg-card p-4">
        <h3 className="mb-3 text-base font-semibold">인과 경로별 상관 분석</h3>
        <CorrelationTable
          pairs={correlations?.pairs ?? []}
          nameByKey={nameByKey}
          defaultSort="default"
          onSelectPair={id => setSelectedPairId(id)}
        />
      </section>
    </div>
  );
}
