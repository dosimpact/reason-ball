import { useEffect, useState } from "react";
import { chartColor, chartDirectionToken, chartSeriesToken, parseChartColorToken, type ChartColorToken } from "@/shared/lib/openui-palette";
import { ChartView, type ChartProps } from "../chart";
import { createChartTokenResolver } from "../chart-colors";
import type { FinancialSnapshot, IndicatorInstance } from "./financial-schema";
import type { FinancialSeries, FinancialSeriesChartConfig } from "./series-chart/schema";

export const MIN_TRADING_VIEW_OBSERVATIONS = 10;

type Points = FinancialSeries["data"];

function observedDates(data: Points) {
  return data.flatMap(point => "value" in point || "open" in point ? [point.time] : []);
}

export function usesTradingView(config: FinancialSeriesChartConfig): boolean {
  const plotted = config.series.filter(series => observedDates(series.data).length > 0);
  const dates = new Set(plotted.flatMap(series => observedDates(series.data)));
  return dates.size >= MIN_TRADING_VIEW_OBSERVATIONS && (
    plotted.some(series => series.type === "candlestick" || series.type === "baseline"
      || series.markers?.length || series.priceLines?.length)
    || new Set(plotted.map(series => series.type)).size > 1
    || new Set(plotted.map(series => series.priceScaleId ?? "right")).size > 1
  );
}

const period = "기간";
const percent = (label: string): boolean => /%|퍼센트/.test(label);
const seriesLabel = (series: FinancialSeries) => series.title && series.title !== period ? series.title : series.id;

type ResolveToken = (color: string | undefined, fallback: ChartColorToken) => ChartColorToken;
type RegularChartProps = ChartProps & { seriesColors?: string[] };

const resolveNamedToken: ResolveToken = (value, fallback) =>
  (value && parseChartColorToken(value)) || fallback;

function alignedSeries(config: FinancialSeriesChartConfig, resolveToken: ResolveToken): RegularChartProps | null {
  const series = config.series;
  if (series.length < 2 || series.length > 8 || series.some(item =>
    item.type === "candlestick" || item.type === "baseline" || item.markers?.length || item.priceLines?.length)) return null;
  const labels = series.map(seriesLabel);
  if (new Set(labels).size !== labels.length || labels.includes(period)) return null;
  const columns = series.map(item => new Map(item.data.flatMap(point => "value" in point ? [[point.time, point.value]] : [])));
  const dates = [...new Set(series.flatMap(item => item.data.map(point => point.time)))].sort();
  if (columns.some(column => !column.size)) return null;
  const data = dates.map(date => ({
    [period]: date, ...Object.fromEntries(labels.map((label, position) => [label, columns[position].get(date) ?? null])),
  }));
  const useBars = series.some(item => item.type === "histogram");
  const right = series.some(item => item.priceScaleId === "left")
    ? labels.filter((_, index) => series[index].priceScaleId !== "left") : [];
  const primary = labels.filter(label => !right.includes(label));
  return {
    type: useBars ? "bar" : series.every(item => item.type === "area") ? "area" : "line",
    data, series: labels, x: period, height: config.height,
    seriesColors: series.map((item, index) => chartColor(resolveToken(item.color, chartSeriesToken(index)))),
    format: primary.every(percent) ? "percent" : "number",
    ...(useBars ? { lineSeries: labels.filter((_, index) => series[index].type !== "histogram") } : {}),
    ...(right.length ? { secondaryAxis: { series: right, format: right.every(percent) ? "percent" : "number" } } : {}),
  };
}

function regularSeries(
  series: FinancialSeries,
  index: number,
  resolveToken: ResolveToken,
  height?: number,
): RegularChartProps | null {
  const label = seriesLabel(series);
  const type = series.type === "histogram" ? "bar" : series.type === "area" ? "area" : "line";
  if (series.type === "candlestick") {
    const data = series.data.flatMap(point => "open" in point ? [{
      [period]: point.time, 시가: point.open, 고가: point.high, 저가: point.low, 종가: point.close,
    }] : []);
    return data.length ? { type, data, x: period, series: ["시가", "고가", "저가", "종가"], height, focusAxis: true } : null;
  }
  const references = series.priceLines?.length ? series.priceLines : series.type === "baseline" ? [{ price: series.baseValue ?? 0, title: "기준선", color: undefined }] : [];
  const referenceLevels = Object.fromEntries(references.map((reference, index) => [
    reference.title && reference.title !== label && reference.title !== period ? reference.title : `기준선 ${index + 1}`,
    reference,
  ]));
  const levels = Object.fromEntries(Object.entries(referenceLevels).map(([name, { price }]) => [name, price]));
  const levelLabels = Object.keys(referenceLevels);
  const seriesColors = [
    chartColor(resolveToken(series.color, chartSeriesToken(index))),
    ...levelLabels.map(name => chartColor(resolveToken(referenceLevels[name].color, "chart-neutral"))),
  ];
  const data = series.data.map(point => ({ [period]: point.time, [label]: "value" in point ? point.value : null, ...levels }));
  return observedDates(series.data).length ? { type, data, x: period, series: [label, ...levelLabels], seriesColors, height, format: percent(label) ? "percent" : "number",
    ...(type === "bar" && levelLabels.length ? { lineSeries: levelLabels } : {}) } : null;
}

export function RegularSeriesCharts({ config }: { config: FinancialSeriesChartConfig }) {
  const [resolveToken, setResolveToken] = useState<ResolveToken>(() => resolveNamedToken);
  useEffect(() => {
    setResolveToken(() => createChartTokenResolver(document));
  }, []);
  const combined = alignedSeries(config, resolveToken);
  if (combined) return <ChartView {...combined} />;
  const series = config.series.flatMap((item, index) => {
    const props = regularSeries(item, index, resolveToken, config.height);
    return props ? [{ item, props }] : [];
  });
  return <div className="grid gap-3">
    {series.map(({ item, props }) => <div key={item.id}>
      <p className="text-sm font-medium">{item.title ?? item.id}</p>
      <ChartView {...props} />
      {!!item.markers?.length && <ul className="text-xs text-muted-foreground">
        {item.markers.map((marker, index) => <li key={index}>{marker.time} · {marker.text || "표시점"}</li>)}
      </ul>}
    </div>)}
  </div>;
}

export function ShortFinancialChart({ snapshot, indicators, lineView }: {
  snapshot: FinancialSnapshot; indicators: IndicatorInstance[]; lineView: boolean;
}) {
  if (snapshot.bars.some((bar, index) => index > 0 && bar.time <= snapshot.bars[index - 1].time)) {
    return <p role="alert">가격 날짜가 중복되거나 시간순으로 정렬되지 않았습니다.</p>;
  }
  const data = snapshot.bars.map(({ time, open, high, low, close, volume }) => ({
    [period]: time, 시가: open, 고가: high, 저가: low, 종가: close, 거래량: volume,
  }));
  return <div className="grid gap-3">
    <ChartView type="line" data={data} x={period} series={lineView ? ["종가"] : ["시가", "고가", "저가", "종가"]}
      format={snapshot.currency ? "currency" : "number"} currency={snapshot.currency} focusAxis />
    <ChartView type="bar" data={data} x={period} series={["거래량"]} height={160}
      barColor={index => {
        const { close, open } = snapshot.bars[index];
        return chartColor(chartDirectionToken(close - open));
      }} />
    {indicators.flatMap(indicator => indicator.series.map(series => {
      const label = `${indicator.label} · ${series.label}${series.unit ? ` (${series.unit})` : ""}`;
      const values = snapshot.bars.map((bar, index) => {
        const value = series.values[index];
        return { [period]: bar.time, [label]: typeof value === "number" && Number.isFinite(value) ? value : null };
      });
      const histogram = series.display === "histogram";
      return values.some(value => value[label] !== null) ? <div key={`${indicator.instanceId}:${series.key}`}>
        <p className="text-sm font-medium">{label}</p>
        <ChartView type={histogram ? "bar" : "line"} data={values} x={period} series={[label]} height={160}
          barColor={histogram ? index => chartColor(chartDirectionToken(Number(values[index][label]))) : undefined}
          format={percent(label) ? "percent" : "number"} />
      </div> : null;
    }))}
  </div>;
}
