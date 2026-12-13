"use client";

import { defineComponent } from "@openuidev/react-lang";
import { useId, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { z } from "zod/v4";
import { chartColor, chartSeriesToken } from "./chart-colors";
import { fieldLabel } from "./field-label";

type Row = Record<string, unknown>;
type Format = (value: number, compact?: boolean) => string;
type BarColor = (rowIndex: number, series: string) => string;
type ReferenceLine = { label: string; value: number; color: string; lineStyle?: "solid" | "dashed" | "dotted" };
type Spec = {
  type: "bar" | "line" | "area" | "pie" | "donut" | "scatter";
  rows: Row[];
  x: string;
  series: string[];
  seriesColors: string[];
  referenceLines: readonly ReferenceLine[];
  barColor?: BarColor;
  stacked: boolean;
  lineSeries: string[];
  focusAxis: boolean;
  height: number;
  format: Format;
  secondaryAxis?: { series: string[]; format: Format };
};

const seriesColor = (index: number) => chartColor(chartSeriesToken(index));
const num = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : Number(value) || 0);
const numericValue = (value: unknown) => value == null ? null : num(value);
const label = (row: Row, x: string) => String(row[x] ?? "");

function makeFormat(kind: string | undefined, currency: string | undefined): Format {
  const code = typeof currency === "string" && /^[A-Za-z]{3}$/.test(currency) ? currency.toUpperCase() : "USD";
  // Axis ticks are compact ("$2B"); tooltips keep two decimals ("$1.24B").
  return (value, compact) => {
    if (kind === "percent") return `${Number(value.toFixed(compact ? 1 : 2))}%`;
    const big = Math.abs(value) >= (compact ? 1000 : 1e6);
    const options: Intl.NumberFormatOptions = { minimumFractionDigits: 0, maximumFractionDigits: compact && big ? 1 : 2, ...(big ? { notation: "compact" } : {}) };
    return value.toLocaleString("en-US", kind === "currency" ? { ...options, style: "currency", currency: code } : options);
  };
}

function niceStep(span: number) {
  if (span <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(span));
  const n = span / power;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * power;
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setWidth(el.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

function Legend({ series, seriesColors, referenceLines }: Pick<Spec, "series" | "seriesColors" | "referenceLines">) {
  if (series.length + referenceLines.length < 2) return null;
  return (
    <div className="iui-chart-legend">
      {series.map((s, i) => (
        <span key={s}>
          <i style={{ background: seriesColors[i] }} />
          {fieldLabel(s)}
        </span>
      ))}
      {referenceLines.map((line, index) => (
        <span key={index}><i style={{ background: line.color }} />{line.label}</span>
      ))}
    </div>
  );
}

function Cartesian({ spec, width }: { spec: Spec; width: number }) {
  const gradient = useId().replace(/:/g, "");
  const [pointer, setPointer] = useState<number | null>(null);
  const [focused, setFocused] = useState<number | null>(null);
  const { rows, series, type, height, format, x, secondaryAxis, seriesColors, referenceLines } = spec;
  const hover = pointer !== null && pointer < rows.length ? pointer
    : focused !== null ? Math.min(focused, rows.length - 1) : null;
  const tooltipId = `${gradient}-tooltip`;
  const bars = type === "bar" ? series.filter((key) => !spec.lineSeries.includes(key)) : [];
  const lines = type === "bar" ? series.filter((key) => spec.lineSeries.includes(key)) : series;
  const stacked = spec.stacked && type !== "line";
  const isSecondary = (key: string) => secondaryAxis?.series.includes(key) === true;
  const barSegments = rows.map((row) => {
    const positive = { primary: 0, secondary: 0 };
    const negative = { primary: 0, secondary: 0 };
    return bars.map((key) => {
      const value = numericValue(row[key]);
      if (value === null) return null;
      if (!stacked) return { from: 0, to: value };
      const group = isSecondary(key) ? "secondary" : "primary";
      const totals = value >= 0 ? positive : negative;
      const from = totals[group];
      const to = from + value;
      totals[group] = to;
      return { from, to };
    });
  });
  const areaStack = type === "area" && stacked;
  const areaSegments = areaStack ? rows.map((row) => {
    const totals = { primary: 0, secondary: 0 };
    return lines.map((key) => {
      const value = numericValue(row[key]);
      if (value === null) return null;
      const group = isSecondary(key) ? "secondary" : "primary";
      const from = totals[group];
      const to = from + Math.max(0, value);
      totals[group] = to;
      return { from, to };
    });
  }) : [];
  const values = (secondary: boolean) => [
    ...barSegments.flatMap(segments => segments.map((segment, i) => isSecondary(bars[i]) === secondary ? segment?.to : null)),
    ...rows.flatMap((row, i) => lines.map((key, index) => isSecondary(key) === secondary
      ? areaStack ? areaSegments[i][index]?.to : numericValue(row[key])
      : null)),
  ].filter(value => value != null);
  const primaryValues = [...values(false), ...referenceLines.map(line => line.value)];
  const secondaryValues = secondaryAxis ? values(true) : [];
  const focusAxis = spec.focusAxis && type === "line";
  const primary = axis(primaryValues, !focusAxis);
  const secondary = secondaryAxis && axis(secondaryValues, !focusAxis);
  const tick = (value: number) => format(value, !focusAxis);
  const secondaryFormat = secondaryAxis?.format ?? format;
  const secondaryTick = (value: number) => secondaryFormat(value, !focusAxis);
  const left = Math.max(...primary.ticks.map((t) => tick(t).length)) * 6.4 + 12;
  const right = secondary ? Math.max(...secondary.ticks.map((t) => secondaryTick(t).length)) * 6.4 + 12 : 4;
  const pad = { top: 10, right, bottom: 26, left };
  const w = Math.max(10, width - pad.left - pad.right);
  const h = Math.max(10, height - pad.top - pad.bottom);
  const band = w / Math.max(1, rows.length);
  const xAt = (i: number) => pad.left + band * i + band / 2;
  const scale = (v: number, { lo, hi } = primary) => pad.top + h - ((v - lo) / (hi - lo)) * h;
  const y = (v: number, key: string) => scale(v, isSecondary(key) ? secondary : primary);
  const barGroups = [...new Set(bars.map(isSecondary))];
  // Label every nth category so the labels never overlap.
  const longest = Math.max(1, ...rows.map((r) => label(r, x).length));
  const every = Math.max(1, Math.ceil((longest * 6.6 + 10) / band));
  const shown = (i: number) => i % every === 0;
  const onMove = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const i = Math.floor((event.clientX - box.left - pad.left) / band);
    setPointer(i >= 0 && i < rows.length ? i : null);
  };
  const tip = hover === null ? null : rows[hover];
  return (
    <div className="iui-chart-plot" style={{ height }}>
      <svg width={width} height={height} role="img" aria-label={`${type} chart of ${series.map(fieldLabel).join(", ")} by ${fieldLabel(x)}`}
        aria-describedby={tip ? tooltipId : undefined} tabIndex={0}
        onPointerEnter={onMove} onPointerMove={onMove} onPointerDown={onMove}
        onPointerLeave={() => setPointer(null)}
        onPointerCancel={() => setPointer(null)}
        onFocus={() => setFocused(0)}
        onBlur={() => setFocused(null)}
        onKeyDown={(event) => {
          switch (event.key) {
            case "ArrowLeft":
            case "ArrowRight": {
              event.preventDefault();
              const direction = event.key === "ArrowLeft" ? -1 : 1;
              setPointer(null);
              setFocused(Math.max(0, Math.min(rows.length - 1, (hover ?? 0) + direction)));
              break;
            }
            case "Escape":
              setPointer(null);
              setFocused(null);
              break;
          }
        }}>
        <defs>
          {series.map((s, si) => (
            <linearGradient key={s} id={`${gradient}-${si}`} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor={seriesColors[si]} stopOpacity={stacked ? 0.5 : 0.24} />
              <stop offset="100%" stopColor={seriesColors[si]} stopOpacity={stacked ? 0.3 : 0.02} />
            </linearGradient>
          ))}
        </defs>
        {primary.ticks.map((t) => (
          <g key={t}>
            <line x1={pad.left} x2={pad.left + w} y1={scale(t)} y2={scale(t)} className="iui-chart-grid" strokeDasharray={t === 0 ? undefined : "3 4"} />
            <text x={pad.left - 10} y={scale(t) + 4} textAnchor="end" className="iui-chart-tick">
              {tick(t)}
            </text>
          </g>
        ))}
        {secondary?.ticks.map((t) => (
          <text key={t} x={pad.left + w + 10} y={scale(t, secondary) + 4} className="iui-chart-tick">{secondaryTick(t)}</text>
        ))}
        {rows.map((row, i) =>
          shown(i) ? (
            <text key={i} x={xAt(i)} y={height - 6} textAnchor="middle" className="iui-chart-category">
              {label(row, x)}
            </text>
          ) : null,
        )}
        {hover !== null && type === "bar" && <rect x={pad.left + band * hover} y={pad.top} width={band} height={h} className="iui-chart-hover" />}
        {type === "bar" &&
          barSegments.map((segments, i) => {
            const count = Math.max(1, stacked ? barGroups.length : bars.length);
            const inner = Math.min(band * 0.7, 72 * count);
            const each = inner / count;
            return segments.map((segment, index) => {
              if (!segment) return null;
              const { from, to } = segment;
              const key = bars[index];
              return <rect
                key={`${i}-${key}`}
                x={xAt(i) - inner / 2 + each * (stacked ? barGroups.indexOf(isSecondary(key)) : index) + (count > 1 ? 1 : 0)}
                y={Math.min(y(from, key), y(to, key))}
                width={stacked && count === 1 ? each : Math.max(1, each - 2)}
                height={Math.abs(y(from, key) - y(to, key))}
                fill={spec.barColor?.(i, key) ?? seriesColors[series.indexOf(key)]}
                rx={stacked ? 0 : 4}
              />;
            });
          })}
        {(type === "line" || type === "area" || type === "bar") &&
          lines.map((s, li) => {
            const si = series.indexOf(s);
            const runs: { i: number; x: number; y: number; base: number }[][] = [];
            let run: (typeof runs)[number] = [];
            rows.forEach((row, i) => {
              const value = numericValue(row[s]);
              if (value === null) {
                run = [];
                return;
              }
              if (!run.length) runs.push(run);
              const area = areaSegments[i]?.[li];
              run.push({ i, x: xAt(i), y: y(area?.to ?? value, s), base: y(area?.from ?? 0, s) });
            });
            return (
              <g key={s}>
                {runs.map(points => {
                  const path = `M${points.map(point => `${point.x},${point.y}`).join("L")}`;
                  const under = type === "area" && points.length > 1
                    ? points.slice().reverse().map(point => `${point.x},${point.base}`).join("L")
                    : null;
                  return <g key={points[0].i}>
                    {under && <path d={`${path}L${under}Z`} fill={`url(#${gradient}-${si})`} />}
                    {points.length > 1 && <path d={path} fill="none" stroke={seriesColors[si]} strokeWidth={2.2} strokeLinejoin="round" strokeLinecap="round" />}
                    {points.map(point => rows.length <= 16 || points.length === 1 || point.i === hover ? (
                      <circle key={point.i} cx={point.x} cy={point.y} r={point.i === hover ? 4.5 : 3}
                        fill={seriesColors[si]} stroke="var(--chart-surface)" strokeWidth={1.5} />
                    ) : null)}
                  </g>;
                })}
              </g>
            );
          })}
        {referenceLines.map((line, index) => (
          <path key={index} d={`M${pad.left},${scale(line.value)}H${pad.left + w}`} fill="none" stroke={line.color}
            strokeWidth={1.5} strokeDasharray={line.lineStyle === "solid" ? undefined : line.lineStyle === "dotted" ? "2 3" : "5 4"} />
        ))}
        {hover !== null && type !== "bar" && <line x1={xAt(hover)} x2={xAt(hover)} y1={pad.top} y2={pad.top + h} className="iui-chart-guide" />}
      </svg>
      {tip && (
        <div role="tooltip" id={tooltipId} className="iui-chart-tooltip iui-chart-category-tooltip"
          style={{ left: xAt(hover ?? 0) < width / 2 ? 4 : undefined, right: xAt(hover ?? 0) >= width / 2 ? 4 : undefined, top: pad.top }}>
          <strong>{label(tip, x)}</strong>
          {series.map((s, si) => (
            <span key={s}>
              <i style={{ background: hover !== null && bars.includes(s) ? spec.barColor?.(hover, s) ?? seriesColors[si] : seriesColors[si] }} />
              {fieldLabel(s)}
              <b>{tip[s] == null ? "—" : (isSecondary(s) ? secondaryFormat : format)(num(tip[s]))}</b>
            </span>
          ))}
          {referenceLines.map((line, index) => (
            <span key={index}><i style={{ background: line.color }} />{line.label}<b>{format(line.value)}</b></span>
          ))}
        </div>
      )}
    </div>
  );
}

function axis(values: number[], zero: boolean) {
  const includeZero = zero || values.length === 0;
  const min = Math.min(...values, ...(includeZero ? [0] : []));
  const max = Math.max(...values, ...(includeZero ? [0] : []));
  const step = niceStep((max - min || Math.abs(max) || 1) / 5);
  const lo = Math.floor(min / step) * step;
  const hi = Math.max(lo + step, Math.ceil(max / step) * step);
  return { lo, hi, ticks: Array.from({ length: Math.round((hi - lo) / step) + 1 }, (_, k) => lo + k * step) };
}

/** Points with a numeric x; each series is a color. The first text key names a point in its tooltip. */
function Scatter({ spec, width }: { spec: Spec; width: number }) {
  const [hover, setHover] = useState<{ i: number; si: number } | null>(null);
  const { rows, series, height, format, x, seriesColors } = spec;
  const name = rows[0] ? Object.keys(rows[0]).find((k) => k !== x && typeof rows[0][k] === "string") : undefined;
  const ya = axis(rows.flatMap(r => series.map(s => numericValue(r[s]))).filter(value => value !== null), false);
  const xa = axis(rows.map(r => numericValue(r[x])).filter(value => value !== null), false);
  const left = Math.max(...ya.ticks.map((t) => format(t, true).length)) * 6.4 + 12;
  const pad = { top: 10, right: 8, bottom: 26, left };
  const w = Math.max(10, width - pad.left - pad.right);
  const h = Math.max(10, height - pad.top - pad.bottom);
  const px = (v: number) => pad.left + ((v - xa.lo) / (xa.hi - xa.lo)) * w;
  const py = (v: number) => pad.top + h - ((v - ya.lo) / (ya.hi - ya.lo)) * h;
  const every = Math.max(1, Math.ceil((xa.ticks.length * 44) / w));
  const tip = hover && rows[hover.i];
  return (
    <div className="iui-chart-plot" style={{ height }}>
      <svg width={width} height={height} role="img" aria-label={`scatter chart of ${series.map(fieldLabel).join(", ")} by ${fieldLabel(x)}`} onPointerLeave={() => setHover(null)}>
        {ya.ticks.map((t) => (
          <g key={`y${t}`}>
            <line x1={pad.left} x2={pad.left + w} y1={py(t)} y2={py(t)} className="iui-chart-grid" strokeDasharray="3 4" />
            <text x={pad.left - 10} y={py(t) + 4} textAnchor="end" className="iui-chart-tick">{format(t, true)}</text>
          </g>
        ))}
        {xa.ticks.map((t, k) => (k % every === 0 ? <text key={`x${t}`} x={px(t)} y={height - 6} textAnchor="middle" className="iui-chart-tick">{Number(t.toFixed(6)).toLocaleString("en-US", { notation: Math.abs(t) >= 1e4 ? "compact" : "standard" })}</text> : null))}
        {series.map((s, si) =>
          rows.map((r, i) => r[x] == null || r[s] == null ? null : (
            <circle key={`${si}-${i}`} cx={px(num(r[x]))} cy={py(num(r[s]))} r={hover?.i === i && hover.si === si ? 6.5 : 5} fill={seriesColors[si]} fillOpacity={0.78} stroke="var(--chart-surface)" strokeWidth={1.5} onPointerEnter={() => setHover({ i, si })} />
          )),
        )}
      </svg>
      {tip && hover && (
        <div className="iui-chart-tooltip" style={{ left: Math.min(Math.max(px(num(tip[x])), 70), width - 70), top: Math.max(0, py(num(tip[series[hover.si]])) - 70) }}>
          <strong>{name ? String(tip[name]) : fieldLabel(series[hover.si])}</strong>
          <span>{fieldLabel(x)} <b>{num(tip[x]).toLocaleString("en-US", { maximumFractionDigits: 2 })}</b></span>
          <span><i style={{ background: seriesColors[hover.si] }} />{fieldLabel(series[hover.si])} <b>{format(num(tip[series[hover.si]]))}</b></span>
        </div>
      )}
    </div>
  );
}

function Pie({ spec, width }: { spec: Spec; width: number }) {
  const key = spec.series[0];
  const items = spec.rows.map((row) => ({ label: label(row, spec.x), value: Math.max(0, num(key ? row[key] : 0)) }));
  const total = items.reduce((sum, item) => sum + item.value, 0) || 1;
  const size = Math.max(80, Math.min(200, width < 420 ? width * 0.62 : 200));
  const r = size / 2;
  const inner = spec.type === "donut" ? r * 0.62 : 0;
  let angle = -Math.PI / 2;
  const point = (radius: number, a: number) => `${(r + radius * Math.cos(a)).toFixed(2)},${(r + radius * Math.sin(a)).toFixed(2)}`;
  return (
    <div className="iui-pie">
      <svg width={size} height={size} role="img" aria-label={`${spec.type} chart of ${fieldLabel(key ?? "values")} by ${fieldLabel(spec.x)}`}>
        {items.map((item, i) => {
          const sweep = (item.value / total) * Math.PI * 2;
          const a0 = angle;
          const a1 = (angle += sweep);
          const large = sweep > Math.PI ? 1 : 0;
          if (sweep >= Math.PI * 2 - 1e-6)
            return inner ? (
              <circle key={i} cx={r} cy={r} r={(r + inner) / 2} fill="none" stroke={seriesColor(i)} strokeWidth={r - inner} />
            ) : (
              <circle key={i} cx={r} cy={r} r={r} fill={seriesColor(i)} />
            );
          const d = inner
            ? `M${point(r, a0)}A${r},${r} 0 ${large} 1 ${point(r, a1)}L${point(inner, a1)}A${inner},${inner} 0 ${large} 0 ${point(inner, a0)}Z`
            : `M${r},${r}L${point(r, a0)}A${r},${r} 0 ${large} 1 ${point(r, a1)}Z`;
          return (
            <path key={i} d={d} fill={seriesColor(i)} stroke="var(--chart-surface)" strokeWidth={2}>
              <title>{`${item.label}: ${spec.format(item.value)}`}</title>
            </path>
          );
        })}
      </svg>
      <div className="iui-pie-legend">
        {items.map((item, i) => (
          <div key={i}>
            <i style={{ background: seriesColor(i) }} />
            <span>{item.label}</span>
            <b>{`${Math.round((item.value / total) * 1000) / 10}%`}</b>
          </div>
        ))}
      </div>
    </div>
  );
}

const chartProps = z.object({
  type: z.enum(["bar", "line", "area", "pie", "donut", "scatter"]),
  data: z.array(z.record(z.string(), z.union([z.string(), z.number(), z.null()]))),
  x: z.string().optional(),
  series: z.array(z.string()).optional(),
  format: z.enum(["number", "currency", "percent"]).optional(),
  currency: z.string().optional(),
  stacked: z.boolean().optional(),
  height: z.number().optional(),
  lineSeries: z.array(z.string()).optional(),
  focusAxis: z.boolean().optional(),
  secondaryAxis: z.object({
    series: z.array(z.string()),
    format: z.enum(["number", "currency", "percent"]).optional(),
    currency: z.string().optional(),
  }).optional(),
});

export type ChartProps = z.infer<typeof chartProps>;

type ChartViewProps = ChartProps & { openuiComponent?: "Chart"; seriesColors?: readonly string[]; barColor?: BarColor; referenceLines?: readonly ReferenceLine[] };

function toSpec(props: ChartViewProps): Spec | null {
  const rows = ((Array.isArray(props.data) ? props.data : []) as unknown[]).filter((r): r is Row => !!r && typeof r === "object" && !Array.isArray(r));
  const first = rows[0];
  if (!first) return null;
  const x = (props.x && props.x in first ? props.x : null) ?? Object.keys(first).find((k) => (props.type === "scatter" ? typeof first[k] === "number" : typeof first[k] === "string")) ?? Object.keys(first)[0];
  const series = (props.series?.length ? props.series.filter((s) => typeof s === "string") : [...new Set(rows.flatMap(row => Object.keys(row).filter(key => key !== x && typeof row[key] === "number")))]).slice(0, 8);
  const type = (["bar", "line", "area", "pie", "donut", "scatter"] as const).includes(props.type) ? props.type : "bar";
  const secondarySeries = series.filter((key) => props.secondaryAxis?.series.includes(key));
  const showSecondary = secondarySeries.length > 0 && secondarySeries.length < series.length && ["bar", "line", "area"].includes(type);
  return {
    type,
    rows,
    x,
    series,
    barColor: props.barColor,
    seriesColors: series.map((_, index) => props.seriesColors?.[index] ?? seriesColor(index)),
    referenceLines: props.referenceLines ?? [],
    stacked: !!props.stacked,
    lineSeries: props.lineSeries ?? [],
    focusAxis: !!props.focusAxis,
    height: Math.min(480, Math.max(140, props.height ?? 240)),
    format: makeFormat(props.format, props.currency),
    secondaryAxis: showSecondary ? {
      series: secondarySeries,
      format: makeFormat(props.secondaryAxis?.format ?? props.format, props.secondaryAxis?.currency ?? props.currency),
    } : undefined,
  };
}

export function ChartView(props: ChartViewProps) {
  const [ref, width] = useWidth();
  const spec = toSpec(props);
  const pie = spec?.type === "pie" || spec?.type === "donut";
  return (
    <figure data-openui-component={props.openuiComponent} className="iui-chart" ref={ref}>
      {spec && width > 0 ? pie ? <Pie spec={spec} width={width} /> : spec.type === "scatter" ? <Scatter spec={spec} width={width} /> : <Cartesian spec={spec} width={width} /> : <div style={{ height: spec?.height ?? 240 }} />}
      {spec && !pie && <Legend series={spec.series} seriesColors={spec.seriesColors} referenceLines={spec.referenceLines} />}
    </figure>
  );
}

export const Chart = defineComponent({
  name: "Chart",
  props: chartProps,
  description: 'Rows of data; x is the category key (a number key for scatter), series the value keys (default: every number key). percent values are like 45; currency is a code like "EUR". Set lineSeries on a bar chart to overlay the named series as lines. Set focusAxis on a line chart to scale to observed values. For bar, line and area charts, secondaryAxis can assign selected series to the right scale and format. Use null for missing values.',
  component: ({ props }) => <ChartView {...props} openuiComponent="Chart" />,
});
