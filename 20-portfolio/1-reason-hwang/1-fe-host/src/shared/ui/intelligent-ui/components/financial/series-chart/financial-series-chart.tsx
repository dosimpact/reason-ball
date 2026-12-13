"use client";

import { defineComponent } from "@openuidev/react-lang";
import { AreaSeries, BaselineSeries, CandlestickSeries, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers, type IChartApi, type ISeriesApi, type SeriesType } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { z } from "zod/v4";
import { chartSeriesToken, observeCanvasChartColors, type CanvasChartColors, type ResolveChartColor } from "../../chart-colors";
import { candlestickColors, financialChartLayout, financialChartTheme, translucentChartColor } from "../chart-theme";
import { RegularSeriesCharts, usesTradingView } from "../regular-chart";
import { financialSeriesChartSchema, type FinancialSeries, type FinancialSeriesChartConfig } from "./schema";
export { financialSeriesChartSchema, type FinancialSeriesChartConfig } from "./schema";

function addSeries(chart: IChartApi, descriptor: FinancialSeries) {
  const common = { title: descriptor.title ?? descriptor.id, priceScaleId: descriptor.priceScaleId ?? "right" };
  switch (descriptor.type) {
    case "candlestick": return chart.addSeries(CandlestickSeries, { ...common, borderVisible: false });
    case "area": return chart.addSeries(AreaSeries, common);
    case "baseline": return chart.addSeries(BaselineSeries, { ...common, baseValue: { type: "price", price: descriptor.baseValue ?? 0 } });
    case "histogram": return chart.addSeries(HistogramSeries, common);
    default: return chart.addSeries(LineSeries, common);
  }
}

function setSeriesColors(
  series: ISeriesApi<SeriesType>,
  descriptor: FinancialSeries,
  colors: CanvasChartColors,
  color: string,
) {
  switch (descriptor.type) {
    case "candlestick":
      series.applyOptions(candlestickColors(colors));
      series.setData(descriptor.data.map(point => "open" in point && point.open === point.close
        ? { ...point, color, wickColor: color } : point));
      break;
    case "area":
      series.applyOptions({ lineColor: color, topColor: translucentChartColor(color, 0.28), bottomColor: "transparent" });
      break;
    case "baseline": {
      const up = descriptor.color ? color : colors["chart-up"];
      const down = descriptor.color ? color : colors["chart-down"];
      series.applyOptions({ topLineColor: up, bottomLineColor: down,
        topFillColor1: translucentChartColor(up, 0.28), topFillColor2: "transparent",
        bottomFillColor1: "transparent", bottomFillColor2: translucentChartColor(down, 0.28) });
      break;
    }
    default:
      series.applyOptions({ color });
  }
}

function bindSeriesTheme(chart: IChartApi, descriptor: FinancialSeries, index: number) {
  const series = addSeries(chart, descriptor) as ISeriesApi<SeriesType>;
  if (descriptor.type !== "candlestick") series.setData(descriptor.data);
  const markers = descriptor.markers?.length ? createSeriesMarkers(series, []) : undefined;
  const priceLines = (descriptor.priceLines ?? []).map(line => ({
    color: line.color,
    api: series.createPriceLine({
      price: line.price, title: line.title ?? "",
      lineStyle: line.lineStyle === "solid" ? LineStyle.Solid : line.lineStyle === "dotted" ? LineStyle.Dotted : LineStyle.Dashed,
      lineWidth: 1, axisLabelVisible: true,
    }),
  }));
  return (colors: CanvasChartColors, resolve: ResolveChartColor) => {
    const fallback = descriptor.type === "candlestick" ? "chart-neutral" : chartSeriesToken(index);
    setSeriesColors(series, descriptor, colors, resolve(descriptor.color, fallback));
    markers?.setMarkers((descriptor.markers ?? []).map(marker => ({
      ...marker,
      color: resolve(marker.color, marker.shape === "arrowUp" ? "chart-up" : marker.shape === "arrowDown" ? "chart-down" : "chart-neutral"),
    })));
    priceLines.forEach(line => line.api.applyOptions({ color: resolve(line.color, "chart-neutral") }));
  };
}

function SeriesCanvas({ config }: { config: FinancialSeriesChartConfig }) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    let chart: IChartApi | undefined;
    let resize: ResizeObserver | undefined;
    let stopTheme: (() => void) | undefined;
    setError("");
    try {
      const createdChart = createChart(element, {
        width: element.clientWidth, height: config.height ?? 360, layout: financialChartLayout(element),
        leftPriceScale: { visible: config.series.some(series => series.priceScaleId === "left") },
        rightPriceScale: { visible: config.series.some(series => series.priceScaleId !== "left") },
      });
      chart = createdChart;
      const applySeriesThemes = config.series.map((descriptor, index) => bindSeriesTheme(createdChart, descriptor, index));
      stopTheme = observeCanvasChartColors(element, (colors, resolve) => {
        createdChart.applyOptions(financialChartTheme(colors));
        applySeriesThemes.forEach(apply => apply(colors, resolve));
      });
      createdChart.timeScale().fitContent();
      resize = new ResizeObserver(() => chart?.applyOptions({ width: element.clientWidth }));
      resize.observe(element);
    } catch (cause) {
      setError(`Unable to display series chart: ${cause instanceof Error ? cause.message : "invalid chart options"}`);
      resize?.disconnect(); stopTheme?.(); chart?.remove(); chart = undefined;
    }
    return () => { resize?.disconnect(); stopTheme?.(); chart?.remove(); };
  }, [config]);
  return <>{error && <p role="alert">{error}</p>}<div ref={ref} data-testid="financial-series-chart-canvas" style={{ width: "100%", minWidth: 0 }} /></>;
}

export function FinancialSeriesChartView({ config, openuiComponent }: { config: unknown; openuiComponent?: "FinancialSeriesChart" }) {
  const parsed = useMemo(() => financialSeriesChartSchema.safeParse(config), [config]);
  if (!parsed.success) return <p data-openui-component={openuiComponent} role="alert">Invalid series chart: {parsed.error.issues.map(issue => `${issue.path.join(".")}: ${issue.message}`).slice(0, 5).join("; ")}</p>;
  const value = parsed.data;
  const hasData = value.series.some(series => series.data.some(point => "value" in point || "open" in point));
  return <section data-openui-component={openuiComponent} aria-label={value.title ?? "Time series chart"} style={{ minWidth: 0 }}>
    {value.title && <h3>{value.title}</h3>}
    {!hasData ? <p role="status">No series data to display.</p> : usesTradingView(value)
      ? <SeriesCanvas config={value} /> : <RegularSeriesCharts config={value} />}
  </section>;
}

export const FinancialSeriesChart = defineComponent({
  name: "FinancialSeriesChart", props: z.object({ config: financialSeriesChartSchema }),
  description: "TradingView for complex series with at least 10 distinct dates that have actual values. Use for OHLC, baselines, mixed chart types, independent scales, events or reference lines. Config accepts sorted ISO dates, optional whitespace, markers and priceLines. For short or simple comparisons use Chart; this component renders them with the ordinary Chart engine.",
  component: ({ props }) => <FinancialSeriesChartView openuiComponent="FinancialSeriesChart" config={props.config} />,
});
