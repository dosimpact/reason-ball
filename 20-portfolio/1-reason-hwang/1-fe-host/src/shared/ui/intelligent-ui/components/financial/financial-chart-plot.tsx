"use client";

import { defineComponent, useStateField } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { Checkbox } from "@/shared/ui/checkbox";
import { FinancialChartCanvas } from "./financial-chart-canvas";
import { financialSnapshotSchema } from "./financial-schema";
import { useFinancialVisibility, type FinancialVisibilityProps } from "./financial-visibility";
import { MIN_TRADING_VIEW_OBSERVATIONS, ShortFinancialChart } from "./regular-chart";

export function FinancialChartPlotView(props: FinancialVisibilityProps & { style?: "line" | "candle"; scale?: "linear" | "log"; showIndicatorVisibility?: boolean; openuiComponent?: "FinancialChartPlot" }) {
  const { snapshot, indicators, visible, selectionError, toggle } = useFinancialVisibility(props);
  const tradingView = new Set(snapshot.bars.map(bar => bar.time)).size >= MIN_TRADING_VIEW_OBSERVATIONS;
  const compact = !snapshot.error && snapshot.bars.length > 0 && !tradingView;
  const style = props.style === "line" || compact ? "line" : "candlestick";
  return <figure data-openui-component={props.openuiComponent} className="iui-financial-chart" style={{ margin: 0, minWidth: 0 }} aria-label={`${snapshot.symbol ?? "Financial"} ${style} chart`}>
    <figcaption><strong>{[snapshot.symbol, snapshot.interval, snapshot.currency].filter(Boolean).join(" · ")}</strong></figcaption>
    {compact ? <ShortFinancialChart snapshot={snapshot} indicators={visible} lineView={props.style === "line"} />
      : <FinancialChartCanvas snapshot={snapshot} visible={visible} lineView={props.style === "line"} logScale={props.scale === "log"} />}
    {snapshot.warnings?.map(warning => <p key={warning} role="status">{warning}</p>)}
    {props.showIndicatorVisibility && indicators.length > 0 && <details className="iui-indicator-summary">
      <summary>차트에 표시할 지표</summary>
      {selectionError && <p role="alert">{selectionError}</p>}
      {indicators.map(indicator => <label key={indicator.instanceId} className="iui-indicator-toggle">
        <Checkbox aria-label={indicator.label} checked={visible.some(item => item.instanceId === indicator.instanceId)} onCheckedChange={checked => toggle(indicator.instanceId, checked === true)} />
        {indicator.label}
      </label>)}
    </details>}
    {tradingView && <div><small>TradingView Lightweight Charts™ · Copyright © 2025 TradingView, Inc. <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView</a></small></div>}
  </figure>;
}

export const FinancialChartPlot = defineComponent({
  name: "FinancialChartPlot", props: z.object({ snapshot: financialSnapshotSchema, visibilityKey: z.string().optional(), style: z.enum(["line","candle"]).optional(), scale: z.enum(["linear","log"]).optional() }),
  description: "Query-backed price, volume and indicator chart using TradingView for at least 10 completed bars. Shorter snapshots use ordinary charts with the same values. Supports up to four oscillator panes. Preserve verified bars and indicators.",
  component: function FinancialChartPlotComponent({ props, statementId }) {
    const field = useStateField<Record<string, boolean>>(`${props.visibilityKey ?? statementId ?? "financial-chart-plot"}.visibility`, {});
    return <FinancialChartPlotView openuiComponent="FinancialChartPlot" snapshot={props.snapshot} visibility={field.value} onVisibilityChange={field.setValue} style={props.style} scale={props.scale} showIndicatorVisibility={props.visibilityKey === undefined} />;
  },
});
