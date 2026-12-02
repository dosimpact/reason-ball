"use client";

import { defineComponent, useStateField } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { Checkbox } from "@/shared/ui/checkbox";
import { FinancialChartCanvas } from "./financial-chart-canvas";
import { financialSnapshotSchema } from "./financial-schema";
import { useFinancialVisibility, type FinancialVisibilityProps } from "./financial-visibility";

export function FinancialChartPlotView(props: FinancialVisibilityProps & { style?: "line" | "candle"; scale?: "linear" | "log"; showIndicatorVisibility?: boolean }) {
  const { snapshot, indicators, visible, selectionError, toggle } = useFinancialVisibility(props);
  return <figure className="iui-financial-chart" style={{ margin: 0, minWidth: 0 }} aria-label={`${snapshot.symbol ?? "Financial"} ${props.style === "line" ? "line" : "candlestick"} chart`}>
    <figcaption><strong>{[snapshot.symbol, snapshot.interval, snapshot.currency].filter(Boolean).join(" · ")}</strong></figcaption>
    <FinancialChartCanvas snapshot={snapshot} visible={visible} lineView={props.style === "line"} logScale={props.scale === "log"} />
    {snapshot.warnings?.map(warning => <p key={warning} role="status">{warning}</p>)}
    {props.showIndicatorVisibility && indicators.length > 0 && <details className="iui-indicator-summary">
      <summary>차트에 표시할 지표</summary>
      {selectionError && <p role="alert">{selectionError}</p>}
      {indicators.map(indicator => <label key={indicator.instanceId} className="iui-indicator-toggle">
        <Checkbox aria-label={indicator.label} checked={visible.some(item => item.instanceId === indicator.instanceId)} onCheckedChange={checked => toggle(indicator.instanceId, checked === true)} />
        {indicator.label}
      </label>)}
    </details>}
    <div><small>TradingView Lightweight Charts™ · Copyright © 2025 TradingView, Inc. <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView</a></small></div>
  </figure>;
}

export const FinancialChartPlot = defineComponent({
  name: "FinancialChartPlot", props: z.object({ snapshot: financialSnapshotSchema, visibilityKey: z.string().optional(), style: z.enum(["line","candle"]).optional(), scale: z.enum(["linear","log"]).optional() }),
  description: "Verified price and volume plot with server-computed indicator overlays and up to four oscillator panes. No metadata or indicator summary. Never invent series values.",
  component: function FinancialChartPlotComponent({ props, statementId }) {
    const field = useStateField<Record<string, boolean>>(`${props.visibilityKey ?? statementId ?? "financial-chart-plot"}.visibility`, {});
    return <FinancialChartPlotView snapshot={props.snapshot} visibility={field.value} onVisibilityChange={field.setValue} style={props.style} scale={props.scale} showIndicatorVisibility={props.visibilityKey === undefined} />;
  },
});
