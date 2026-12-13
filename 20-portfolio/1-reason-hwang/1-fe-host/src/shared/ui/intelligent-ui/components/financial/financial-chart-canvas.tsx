"use client";

import { CandlestickSeries, HistogramSeries, LineSeries, LineStyle, PriceScaleMode, createChart, type MouseEventParams } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { chartDirectionToken, chartSeriesToken, observeCanvasChartColors, type CanvasChartColors } from "../chart-colors";
import { candlestickColors, financialChartLayout, financialChartTheme, translucentChartColor } from "./chart-theme";
import { numberText } from "./financial-format";
import type { FinancialSnapshot, IndicatorInstance } from "./financial-schema";

export function FinancialChartCanvas({ snapshot, visible, lineView = false, logScale = false }: {
  snapshot: FinancialSnapshot; visible: IndicatorInstance[]; lineView?: boolean; logScale?: boolean;
}) {
  const [chartError, setChartError] = useState("");
  const [hovered, setHovered] = useState<FinancialSnapshot["bars"][number] | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || !snapshot.bars.length || snapshot.error) return;
    const element = ref.current;
    const bars = snapshot.bars;
    const barsByTime = new Map(bars.map(bar => [bar.time, bar]));
    const onCrosshairMove = ({ time, point }: MouseEventParams) => {
      setHovered(point && typeof time === "string" ? barsByTime.get(time) ?? null : null);
    };
    setHovered(null);
    const panes = ["price", "volume", ...visible.filter(item => item.panel === "oscillator").slice(0, 4).map(item => item.instanceId)];
    const chart = createChart(element, { autoSize: true, height: 340 + (panes.length - 1) * 120, layout: financialChartLayout(element), rightPriceScale: { minimumWidth: 72, mode: logScale ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal } });
    let stopTheme: (() => void) | undefined;
    setChartError("");
    try {
      if (bars.some((bar, index) => index > 0 && bar.time <= bars[index - 1].time)) throw new Error("가격 날짜가 중복되거나 시간순으로 정렬되지 않았습니다.");
      const themeUpdates: Array<(colors: CanvasChartColors) => void> = [];
      const priceTitle = snapshot.currency ?? "Price";
      const priceSeries = lineView
        ? chart.addSeries(LineSeries, { title: priceTitle, lineWidth: 2 })
        : chart.addSeries(CandlestickSeries, { title: priceTitle, borderVisible: false });
      if (lineView) priceSeries.setData(bars.map(bar => ({ time: bar.time, value: bar.close })));
      const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, title: "Volume" }, 1);
      themeUpdates.push(colors => {
        if (lineView) {
          priceSeries.applyOptions({ color: colors["chart-1"] });
        } else {
          priceSeries.applyOptions(candlestickColors(colors));
          priceSeries.setData(bars.map(bar => bar.open === bar.close
            ? { ...bar, color: colors["chart-neutral"], wickColor: colors["chart-neutral"] } : bar));
        }
        volume.setData(bars.map(bar => ({
          time: bar.time,
          value: bar.volume,
          color: translucentChartColor(colors[chartDirectionToken(bar.close - bar.open)], 0.82),
        })));
      });
      let colorIndex = 1;
      visible.forEach(indicator => {
        if (indicator.status === "error") return;
        const pane = indicator.panel === "price" ? 0 : panes.indexOf(indicator.instanceId);
        if (pane < 0) return;
        indicator.series.forEach(descriptor => {
          if (descriptor.values.length !== bars.length) throw new Error(`${indicator.label}: 지표와 가격의 시간축이 일치하지 않습니다.`);
          if (indicator.name === "VOLUME_LEVEL") {
            const price = descriptor.values.find(value => value !== null);
            if (price != null) {
              const line = priceSeries.createPriceLine({ price, title: descriptor.label, lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true });
              themeUpdates.push(colors => line.applyOptions({ color: colors[descriptor.key === "support" ? "chart-up" : "chart-down"] }));
            }
            return;
          }
          const token = chartSeriesToken(colorIndex++);
          const options = { title: `${indicator.label} ${descriptor.label} · ${descriptor.unit}`, priceFormat: { type: "custom" as const, formatter: (value: number) => numberText(value), minMove: 0.000001 } };
          const histogram = descriptor.display === "histogram";
          const series = histogram ? chart.addSeries(HistogramSeries, options, pane)
            : chart.addSeries(LineSeries, { ...options, lineWidth: 2, lineVisible: descriptor.display !== "markers", pointMarkersVisible: descriptor.display === "markers", pointMarkersRadius: 3, ...(descriptor.role && descriptor.role !== "middle" ? { lineStyle: LineStyle.Dashed } : {}) }, pane);
          const data = bars.map((bar, index) => {
            const value = descriptor.values[index];
            return value == null ? { time: bar.time } : { time: bar.time, value };
          });
          if (!histogram) series.setData(data);
          const thresholds = indicator.name === "RSI" ? [30, 70].map(price => series.createPriceLine({ price, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true })) : [];
          themeUpdates.push(colors => {
            series.applyOptions({ color: colors[token] });
            if (histogram) series.setData(data.map(point => point.value == null ? point : {
              ...point, color: colors[chartDirectionToken(point.value)],
            }));
            thresholds.forEach(line => line.applyOptions({ color: colors["chart-neutral"] }));
          });
        });
      });
      chart.panes().forEach((pane, index) => pane.setHeight(index === 0 ? 340 : 120));
      stopTheme = observeCanvasChartColors(element, colors => {
        chart.applyOptions(financialChartTheme(colors));
        themeUpdates.forEach(apply => apply(colors));
      });
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove(onCrosshairMove);
    } catch (error) { setChartError(error instanceof Error ? error.message : "차트를 표시하지 못했습니다."); }
    return () => {
      stopTheme?.();
      chart.unsubscribeCrosshairMove(onCrosshairMove);
      chart.remove();
    };
  }, [snapshot, visible, lineView, logScale]);
  return <>
    {snapshot.error ? <p role="alert">{snapshot.error}</p> : !snapshot.bars.length ? <p role="status">{snapshot.status === "loading" ? "가격과 지표를 불러오는 중…" : "표시할 가격 데이터가 없습니다."}</p> : <div className="relative min-w-0 w-full">
      <div ref={ref} data-testid="financial-chart-canvas" className="min-w-0 w-full" />
      {hovered && <div role="tooltip" className="pointer-events-none absolute start-2 top-2 z-10 rounded-md border bg-popover px-2 py-1 text-xs text-popover-foreground shadow-sm">
        <div className="font-medium">{hovered.time}</div>
        <div>시가 {numberText(hovered.open)} · 고가 {numberText(hovered.high)}</div>
        <div>저가 {numberText(hovered.low)} · 종가 {numberText(hovered.close)}</div>
        <div>거래량 {numberText(hovered.volume)}</div>
      </div>}
    </div>}
    {chartError && <p role="alert">{chartError}</p>}
  </>;
}
