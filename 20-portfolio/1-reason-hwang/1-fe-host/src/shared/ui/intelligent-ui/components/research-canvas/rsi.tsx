import { defineComponent } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { financialSnapshotSchema, type FinancialSnapshot } from "../financial/financial-schema";
import { FinancialSeriesChartView } from "../financial/series-chart/financial-series-chart";

import { rsiWarmup, wilderRsi } from "@/shared/lib/canvas-rsi";

export const ResearchCanvasRsi = defineComponent({
  name: "ResearchCanvasRsi",
  props: z.object({ snapshot: financialSnapshotSchema, period: z.number().int().min(2).max(50) }),
  description: "Wilder RSI line from the same price Query bars as FinancialChartPlot; period may be a separate Slider binding. Requires more completed bars than period.",
  component: ({ props }) => <ResearchCanvasRsiView {...props} openuiComponent="ResearchCanvasRsi" />,
});

export function ResearchCanvasRsiView({ snapshot, period, openuiComponent }: { snapshot: FinancialSnapshot; period: number; openuiComponent?: "ResearchCanvasRsi" }) {
  if (snapshot?.error) return <p data-openui-component={openuiComponent} role="alert">{snapshot.error}</p>;
  if (!snapshot?.bars || snapshot.status === "loading") return <p data-openui-component={openuiComponent} role="status">RSI 조회 중…</p>;
  const prior = rsiWarmup(snapshot);
  const points = wilderRsi(snapshot.bars, period, prior);
  const latest = points.at(-1);
  if (!latest) return <p data-openui-component={openuiComponent}>RSI 계산에는 {period + 1}개 이상의 완료 봉이 필요합니다.</p>;
  const band = Number(latest.value.toFixed(2));
  const interpretation = band <= 30 ? "과매도 구간" : band >= 70 ? "과매수 구간" : "중립 구간";
  const warmup = snapshot.bars.slice(0, snapshot.bars.length - points.length).map(({ time }) => ({ time }));
  return <div data-openui-component={openuiComponent}>
    <p className="text-sm"><strong>{latest.time} · RSI({period}) {latest.value.toFixed(2)}</strong> · {interpretation} (기준 30 / 70)</p>
    <p className="text-sm text-muted-foreground">
      {snapshot.source} {snapshot.auto_adjust ? "수정 종가" : "종가"} · 선행 완료 봉 {prior.length}개 사용
      {warmup.length > 0 && <> · 처음 {warmup.length}개 완료 봉은 계산 준비 구간입니다.</>}
    </p>
    <FinancialSeriesChartView config={{
      title: `${snapshot.symbol ?? ""} RSI (${period}봉)`.trim(),
      height: 240,
      series: [{
        id: "rsi",
        title: "RSI",
        type: "line",
        data: [...warmup, ...points],
        priceLines: [
          { price: 30, title: "30", color: "chart-neutral", lineStyle: "dashed" },
          { price: 70, title: "70", color: "chart-neutral", lineStyle: "dashed" },
        ],
      }],
    }} />
  </div>;
}
