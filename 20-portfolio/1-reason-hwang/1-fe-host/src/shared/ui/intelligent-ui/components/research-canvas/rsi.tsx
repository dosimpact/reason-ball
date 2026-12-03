import { defineComponent } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { financialSnapshotSchema, type FinancialSnapshot } from "../financial/financial-schema";
import { FinancialSeriesChartView } from "../financial/series-chart/financial-series-chart";

export function wilderRsi(bars: FinancialSnapshot["bars"], period: number) {
  let averageGain = 0;
  let averageLoss = 0;
  return bars.flatMap((bar, index) => {
    if (index === 0) return [];
    const change = bar.close - bars[index - 1].close;
    const gain = Math.max(0, change);
    const loss = Math.max(0, -change);
    if (index <= period) {
      averageGain += gain / period;
      averageLoss += loss / period;
    } else {
      averageGain = (averageGain * (period - 1) + gain) / period;
      averageLoss = (averageLoss * (period - 1) + loss) / period;
    }
    if (index < period) return [];
    const magnitude = averageGain + averageLoss;
    return [{ time: bar.time, value: magnitude ? 100 * averageGain / magnitude : 0 }];
  });
}

export const ResearchCanvasRsi = defineComponent({
  name: "ResearchCanvasRsi",
  props: z.object({ snapshot: financialSnapshotSchema, period: z.number().int().min(2).max(50) }),
  description: "Wilder RSI line from the same price Query bars as FinancialChartPlot; period may be a separate Slider binding. Requires more completed bars than period.",
  component: ({ props }) => <ResearchCanvasRsiView {...props} />,
});

export function ResearchCanvasRsiView({ snapshot, period }: { snapshot: FinancialSnapshot; period: number }) {
  if (!snapshot?.bars || snapshot.status === "loading") return <p role="status">RSI 조회 중…</p>;
  if (snapshot.bars.length <= period) return <p>RSI 계산에는 {period + 1}개 이상의 완료 봉이 필요합니다.</p>;
  const warmup = snapshot.bars.slice(0, period).map(({ time }) => ({ time }));
  return <div>
    <p className="text-sm text-muted-foreground">가격과 같은 기간을 표시합니다. 처음 {period}개 완료 봉은 계산 준비 구간으로 RSI 값이 비어 있습니다.</p>
    <FinancialSeriesChartView config={{
      title: `${snapshot.symbol ?? ""} RSI (${period}봉)`.trim(),
      height: 240,
      series: [{
        id: "rsi",
        title: "RSI",
        type: "line",
        data: [...warmup, ...wilderRsi(snapshot.bars, period)],
        priceLines: [
          { price: 30, title: "30", color: "chart-neutral", lineStyle: "dashed" },
          { price: 70, title: "70", color: "chart-neutral", lineStyle: "dashed" },
        ],
      }],
    }} />
  </div>;
}
