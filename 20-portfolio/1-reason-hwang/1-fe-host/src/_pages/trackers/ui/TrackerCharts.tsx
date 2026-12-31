"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { createChart, LineSeries, LineStyle, type IChartApi, type Time } from "lightweight-charts";
import type {
  TrackerCorrelationPair,
  TrackerSeriesItem,
  TrackerVariantStats,
} from "../api/contracts";
import { formatPValue, stripMidnight } from "../model/format";
import { chartMinBarSpacing, selectSeriesRange, type SeriesRange } from "../model/series";
import styles from "./trackers.module.css";

function readChartPalette() {
  if (typeof document === "undefined") {
    return { bg: "#ffffff", text: "#475569", grid: "#e2e8f0", border: "#cbd5e1", accent: "#d97706", secondary: "#0284c7" };
  }
  const dark =
    document.documentElement.classList.contains("dark") ||
    document.documentElement.dataset.theme === "dark";
  return dark
    ? { bg: "#18181b", text: "#a1a1aa", grid: "#27272a", border: "#3f3f46", accent: "#f2c879", secondary: "#79bedf" }
    : { bg: "#ffffff", text: "#475569", grid: "#e2e8f0", border: "#cbd5e1", accent: "#b45309", secondary: "#0369a1" };
}

function useDarkMode(): boolean {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const sync = () => {
      setDark(
        document.documentElement.classList.contains("dark") ||
          document.documentElement.dataset.theme === "dark",
      );
    };
    sync();
    const obs = new MutationObserver(sync);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-theme"] });
    return () => obs.disconnect();
  }, []);
  return dark;
}

export interface LineSeriesInput {
  label: string;
  color?: string;
  dashed?: boolean;
  lineWidth?: 1 | 2 | 3 | 4;
  priceScaleId?: "right" | "left";
  points: Array<{ time: string; value: number }>;
}

export function TrackerLineChart({
  title,
  seriesList,
  height = 300,
  ariaLabel,
}: {
  title?: string;
  seriesList: LineSeriesInput[];
  height?: number;
  ariaLabel: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const dark = useDarkMode();

  useEffect(() => {
    const container = ref.current;
    if (!container) return;
    const validSeries = seriesList.filter(item => item.points.length > 0);
    if (!validSeries.length) return;

    const palette = readChartPalette();
    const fontFamily = getComputedStyle(container).fontFamily || "sans-serif";
    const maxCount = Math.max(...validSeries.map(item => item.points.length), 1);
    const hasLeft = validSeries.some(item => item.priceScaleId === "left");
    const chart = createChart(container, {
      width: Math.max(container.clientWidth, 240),
      height,
      layout: {
        background: { color: palette.bg },
        textColor: palette.text,
        fontFamily,
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: palette.grid },
        horzLines: { color: palette.grid },
      },
      rightPriceScale: { borderColor: palette.border },
      leftPriceScale: { visible: hasLeft, borderColor: palette.border },
      timeScale: {
        borderColor: palette.border,
        minBarSpacing: chartMinBarSpacing(Math.max(container.clientWidth, 240), maxCount),
      },
    });

    const fallbackColors = [palette.accent, palette.secondary, "#10b981", "#8b5cf6", "#f43f5e"];
    validSeries.forEach((item, idx) => {
      const deduped = new Map<string, number>();
      for (const p of item.points) {
        if (Number.isFinite(p.value)) deduped.set(p.time, p.value);
      }
      const ordered = [...deduped.entries()]
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([time, value]) => ({ time: time as Time, value }));
      if (!ordered.length) return;
      const line = chart.addSeries(LineSeries, {
        color: item.color ?? fallbackColors[idx % fallbackColors.length],
        lineWidth: item.lineWidth ?? 2,
        lineStyle: item.dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceScaleId: item.priceScaleId ?? "right",
        title: item.label,
      });
      line.setData(ordered);
    });

    chartRef.current = chart;
    chart.timeScale().fitContent();
    const observer = new ResizeObserver(() => {
      if (container.clientWidth > 0) {
        chart.applyOptions({
          width: container.clientWidth,
          timeScale: { minBarSpacing: chartMinBarSpacing(container.clientWidth, maxCount) },
        });
        chart.timeScale().fitContent();
      }
    });
    observer.observe(container);
    return () => {
      observer.disconnect();
      chartRef.current = null;
      chart.remove();
    };
  }, [seriesList, height, dark]);

  const hasData = seriesList.some(item => item.points.length > 0);
  if (!hasData) {
    return (
      <div className="flex h-[200px] items-center justify-center rounded-md border border-dashed border-border text-sm text-muted-foreground">
        표시할 시계열 데이터가 없습니다.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {title && (
        <div className="flex items-center justify-between gap-2">
          <h4 className="text-sm font-semibold">{title}</h4>
          <button
            type="button"
            onClick={() => chartRef.current?.timeScale().fitContent()}
            className="rounded-md border border-border px-2 py-0.5 text-xs text-muted-foreground hover:bg-muted"
          >
            전체 보기
          </button>
        </div>
      )}
      <div ref={ref} className={styles.chartBox} style={{ height }} role="img" aria-label={ariaLabel} />
    </div>
  );
}

export function SeriesViewerModal({
  title,
  item,
  note,
  onClose,
}: {
  title: string;
  item: TrackerSeriesItem;
  note?: string;
  onClose: () => void;
}) {
  const [range, setRange] = useState<SeriesRange>(
    item.frequency === "연간" || item.frequency === "분기" ? "all" : "3y",
  );
  const visible = useMemo(() => selectSeriesRange(item.points, range), [item.points, range]);
  const latest = visible.at(-1);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className={styles.modalBackdrop}
      onMouseDown={event => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className={styles.modalDialog}
        role="dialog"
        aria-modal="true"
        aria-label={`${title} 시계열`}
      >
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            <p className="text-xs text-muted-foreground">
              {item.source ?? "출처 미상"} · {item.frequency} · {item.unit}
              {item.stale ? " · 이전값 유지(stale)" : ""}
            </p>
            <h3 className="text-lg font-semibold">{title}</h3>
          </div>
          <div className="flex items-center gap-1">
            {(["1y", "3y", "all"] as const).map(opt => (
              <button
                key={opt}
                type="button"
                onClick={() => setRange(opt)}
                aria-pressed={range === opt}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  range === opt
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border hover:bg-muted"
                }`}
              >
                {opt === "all" ? "전체" : opt === "1y" ? "1년" : "3년"}
              </button>
            ))}
            <button
              type="button"
              onClick={onClose}
              aria-label="차트 닫기"
              className="ml-2 rounded-md border border-border px-2.5 py-1 text-xs hover:bg-muted"
            >
              닫기 ×
            </button>
          </div>
        </div>
        <TrackerLineChart
          seriesList={[{ label: `${title} (${item.unit})`, points: visible }]}
          height={320}
          ariaLabel={`${title} 시계열 차트`}
        />
        <div className="mt-2 flex flex-wrap justify-between gap-2 text-xs text-muted-foreground">
          <span>
            표시 구간 {stripMidnight(visible[0]?.time)} ~ {stripMidnight(latest?.time)} (
            {visible.length.toLocaleString("ko-KR")}개 관측)
          </span>
          <strong className="text-foreground tabular-nums">
            {latest
              ? `${latest.value.toLocaleString("ko-KR", { maximumFractionDigits: 3 })} ${item.unit}`
              : "—"}
          </strong>
        </div>
        {note && <p className="mt-3 rounded-md bg-muted/50 p-3 text-xs text-muted-foreground">{note}</p>}
      </section>
    </div>
  );
}

export function PairScatterPlot({
  pair,
  nameByKey,
}: {
  pair: TrackerCorrelationPair;
  nameByKey?: Record<string, string>;
}) {
  const variants = pair.target_variants ?? pair.gold_variants;
  const variantKeys = variants ? Object.keys(variants) : [];
  const [variantKey, setVariantKey] = useState<string>("log_change");

  useEffect(() => {
    if (variants && !variants[variantKey]) {
      setVariantKey(Object.keys(variants)[0] ?? "log_change");
    }
  }, [variants, variantKey]);

  const active: TrackerVariantStats | TrackerCorrelationPair =
    variants?.[variantKey] ?? pair;
  const obs = active.observations ?? [];
  const srcLabel = nameByKey?.[pair.source] ?? pair.source;
  const tgtLabel = nameByKey?.[pair.target] ?? pair.target;

  return (
    <div className="flex flex-col gap-3">
      {variantKeys.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="기준 변환 선택">
          {variantKeys.map(key => {
            const v = variants![key];
            return (
              <button
                key={key}
                type="button"
                aria-pressed={variantKey === key}
                onClick={() => setVariantKey(key)}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  variantKey === key
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-background hover:bg-muted"
                }`}
              >
                {v.label}
              </button>
            );
          })}
        </div>
      )}

      <div className="grid gap-2 sm:grid-cols-4">
        <div className="rounded-md border border-border bg-background px-3 py-2 text-xs">
          <span className="text-muted-foreground">피어슨 상관계수</span>
          <div className="mt-0.5 text-lg font-bold tabular-nums">
            {active.correlation !== null && active.correlation !== undefined
              ? active.correlation.toFixed(3)
              : "—"}
          </div>
        </div>
        <div className="rounded-md border border-border bg-background px-3 py-2 text-xs">
          <span className="text-muted-foreground">양측 p값</span>
          <div className="mt-0.5 text-lg font-bold tabular-nums">
            {formatPValue(active.p_value)}
          </div>
        </div>
        <div className="rounded-md border border-border bg-background px-3 py-2 text-xs">
          <span className="text-muted-foreground">유효 표본</span>
          <div className="mt-0.5 text-lg font-bold tabular-nums">
            {pair.frequency ? `${pair.frequency} · ` : ""}
            {active.n}개
          </div>
        </div>
        <div className="rounded-md border border-border bg-background px-3 py-2 text-xs">
          <span className="text-muted-foreground">분석 기간</span>
          <div className="mt-0.5 text-sm font-semibold tabular-nums">
            {stripMidnight(active.start)} ~ {stripMidnight(active.end)}
          </div>
        </div>
      </div>

      {!obs.length ? (
        <div className="flex h-[200px] items-center justify-center rounded-md border border-dashed border-border text-sm text-muted-foreground">
          {active.error ?? "산점도 원자료가 없습니다."}
        </div>
      ) : (
        <ScatterSvg
          obs={obs}
          xLabel={`${srcLabel} (${active.source_transform ?? pair.source_transform ?? ""})`}
          yLabel={`${tgtLabel} (${active.target_transform ?? pair.target_transform ?? ""})`}
        />
      )}
    </div>
  );
}

function ScatterSvg({
  obs,
  xLabel,
  yLabel,
}: {
  obs: Array<{ period: string; x: number; y: number }>;
  xLabel: string;
  yLabel: string;
}) {
  const width = 620;
  const height = 260;
  const pad = 42;
  const xs = obs.map(d => d.x);
  const ys = obs.map(d => d.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const spanX = maxX - minX || 1;
  const spanY = maxY - minY || 1;
  const px = (v: number) => pad + ((v - minX) / spanX) * (width - pad * 2);
  const py = (v: number) => height - pad - ((v - minY) / spanY) * (height - pad * 2);

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className={styles.scatterSvg} role="img" aria-label={`${xLabel} 대 ${yLabel} 산점도`}>
      <line x1={pad} y1={height - pad} x2={width - pad} y2={height - pad} stroke="var(--border)" />
      <line x1={pad} y1={pad} x2={pad} y2={height - pad} stroke="var(--border)" />
      {obs.map((pt, i) => (
        <circle key={`${pt.period}-${i}`} cx={px(pt.x)} cy={py(pt.y)} r={3.1} fill="var(--primary)" fillOpacity={0.72}>
          <title>{`${stripMidnight(pt.period)}: x=${pt.x.toFixed(3)}, y=${pt.y.toFixed(3)}`}</title>
        </circle>
      ))}
      <text x={width / 2} y={height - 10} textAnchor="middle" fill="var(--muted-foreground)" fontSize={11}>
        {xLabel}
      </text>
      <text
        x={14}
        y={height / 2}
        textAnchor="middle"
        fill="var(--muted-foreground)"
        fontSize={11}
        transform={`rotate(-90 14 ${height / 2})`}
      >
        {yLabel}
      </text>
    </svg>
  );
}

type SortMode = "default" | "desc" | "asc" | "abs";

export function CorrelationTable({
  pairs,
  nameByKey,
  defaultSort = "default",
  onSelectPair,
}: {
  pairs: TrackerCorrelationPair[];
  nameByKey?: Record<string, string>;
  defaultSort?: SortMode;
  onSelectPair?: (id: string) => void;
}) {
  const [sortMode, setSortMode] = useState<SortMode>(defaultSort);
  const sorted = useMemo(() => {
    const copy = [...pairs];
    if (sortMode === "desc") {
      copy.sort((a, b) => (b.correlation ?? -Infinity) - (a.correlation ?? -Infinity));
    } else if (sortMode === "asc") {
      copy.sort((a, b) => (a.correlation ?? Infinity) - (b.correlation ?? Infinity));
    } else if (sortMode === "abs") {
      copy.sort((a, b) => Math.abs(b.correlation ?? -1) - Math.abs(a.correlation ?? -1));
    }
    return copy;
  }, [pairs, sortMode]);

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="상관계수 정렬">
        {(
          [
            ["default", "기본 순서"],
            ["desc", "높은 순"],
            ["asc", "낮은 순"],
            ["abs", "절댓값 큰 순"],
          ] as const
        ).map(([mode, label]) => (
          <button
            key={mode}
            type="button"
            aria-pressed={sortMode === mode}
            onClick={() => setSortMode(mode)}
            className={`rounded-md border px-2.5 py-1 text-xs ${
              sortMode === mode
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-background hover:bg-muted"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[700px] border-collapse text-sm" data-testid="correlation-table">
          <thead>
            <tr className="border-b border-border text-left text-xs text-muted-foreground">
              <th className="py-2 pr-3">가설 경로</th>
              <th className="py-2 pr-3">상관계수</th>
              <th className="py-2 pr-3">양측 p값</th>
              <th className="py-2 pr-3">주기 / 비교 값</th>
              <th className="py-2 pr-3">유효 표본</th>
              <th className="py-2 pr-3">분석 기간</th>
              <th className="py-2">상태</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map(row => {
              const src = nameByKey?.[row.source] ?? row.source;
              const tgt = nameByKey?.[row.target] ?? row.target;
              const ok = row.correlation !== null && row.correlation !== undefined;
              return (
                <tr
                  key={row.id}
                  onClick={() => onSelectPair?.(row.id)}
                  className="cursor-pointer border-b border-border/60 hover:bg-muted/40"
                >
                  <td className="py-2 pr-3 font-medium">
                    {src} ↔ {tgt}
                  </td>
                  <td className="py-2 pr-3 tabular-nums font-semibold">
                    {ok ? row.correlation!.toFixed(3) : "—"}
                  </td>
                  <td className="py-2 pr-3 tabular-nums">{formatPValue(row.p_value)}</td>
                  <td className="py-2 pr-3 text-xs text-muted-foreground">
                    <div>{row.frequency ?? "—"}</div>
                    <div>
                      {row.source_transform ?? "—"} / {row.target_transform ?? "—"}
                    </div>
                  </td>
                  <td className="py-2 pr-3 tabular-nums">{row.n}개</td>
                  <td className="py-2 pr-3 text-xs tabular-nums text-muted-foreground">
                    {stripMidnight(row.start)} ~ {stripMidnight(row.end)}
                  </td>
                  <td className="py-2">
                    {ok ? (
                      <span className="rounded bg-primary/15 px-1.5 py-0.5 text-xs text-primary">
                        계산됨
                      </span>
                    ) : (
                      <span
                        className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground"
                        title={row.error}
                      >
                        계산 불가
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
