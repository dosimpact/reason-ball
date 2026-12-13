"use client";

import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { financialSnapshotSchema, wilderRsi } from "@/shared/ui/intelligent-ui";
import { canvasPeriods, comparablePriceWindows, summarizePriceWindow, type CanvasPeriod, type projectCanvasPeriod } from "../model/canvas-period";
import { evaluateCanvasQueries, matchingRsiPeriods } from "../model/canvas-query-context";
import { canvasInitialState } from "../model/canvas-program";

type Projection = ReturnType<typeof projectCanvasPeriod>;

export function ResearchCanvasPeriodControls({ projection, disabled, onChange }: {
  projection: Projection;
  disabled: boolean;
  onChange: (period: CanvasPeriod | undefined, compare: boolean) => void;
}) {
  if (!projection.primaryQuery) return null;
  const { period, compare } = projection.settings;
  return <div className="research-canvas-period-controls" role="group" aria-label="연결된 가격 차트 기간 설정">
    <label htmlFor="research-canvas-period">공통 기간</label>
    <NativeSelect id="research-canvas-period" size="sm" disabled={disabled} value={period ?? "panel"}
      onChange={event => onChange(event.target.value === "panel" ? undefined : event.target.value as CanvasPeriod, compare)}>
      <NativeSelectOption value="panel">패널 설정</NativeSelectOption>
      {Object.entries(canvasPeriods).map(([key, value]) => <NativeSelectOption key={key} value={key}>{value.label}</NativeSelectOption>)}
    </NativeSelect>
    <label className="research-canvas-check">
      <input type="checkbox" disabled={disabled || !period} checked={compare} onChange={event => onChange(period, event.target.checked)} />
      이전 기간 비교
    </label>
  </div>;
}

const signed = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const decimal = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2 });

function ComparisonTable({ windows, rsiPeriods }: {
  windows: NonNullable<ReturnType<typeof comparablePriceWindows>>;
  rsiPeriods: number[];
}) {
  const columns = [windows.current, windows.previous];
  const summary = columns.map(summarizePriceWindow);
  return <table>
    <caption className="sr-only">각 관측 구간의 첫 종가와 마지막 종가로 등락률을 계산합니다.</caption>
    <thead><tr><th scope="col">측정 항목</th><th scope="col">현재 기간</th><th scope="col">이전 기간</th></tr></thead>
    <tbody>
      <tr><th scope="row">관측 구간</th>{summary.map(item => <td key={item.first}>{item.first} ~ {item.last}</td>)}</tr>
      <tr><th scope="row">종가 등락률</th>{summary.map(item => <td key={item.first}>{item.percent === undefined ? "미집계" : `${signed.format(item.percent)}%`}</td>)}</tr>
      <tr><th scope="row">봉당 평균 거래량</th>{summary.map(item => <td key={item.first}>{decimal.format(item.averageVolume)}</td>)}</tr>
      {rsiPeriods.map(length => <tr key={length}><th scope="row">기간 말 RSI ({length}봉)</th>{columns.map((bars, index) => {
        const value = wilderRsi(bars, length, windows.prior[index]).at(-1)?.value;
        return <td key={bars[0].time}>{value === undefined ? "미집계" : decimal.format(value)}</td>;
      })}</tr>)}
    </tbody>
  </table>;
}

export function ResearchCanvasPeriodComparison({ projection, results, frozen = false }: {
  projection: Projection;
  results: Record<string, unknown>;
  frozen?: boolean;
}) {
  const { snapshot, settings, primaryQuery, comparisonQuery } = projection;
  if (!settings.period || !primaryQuery || !snapshot.program) return null;
  const period = canvasPeriods[settings.period];
  if (!comparisonQuery) return frozen ? <p className="research-canvas-period-label">공통 기간 {period.label}</p> : null;

  const state = canvasInitialState(snapshot, frozen);
  const queries = evaluateCanvasQueries(snapshot.program, state, results);
  const current = queries.find(query => query?.statementId === primaryQuery);
  const history = queries.find(query => query?.statementId === comparisonQuery);
  const currentResult = current && financialSnapshotSchema.safeParse(results[current.key]).data;
  const historyResult = history && financialSnapshotSchema.safeParse(results[history.key]).data;
  const windows = currentResult && historyResult && comparablePriceWindows(currentResult, historyResult, period.count);

  return <section className="research-canvas-period-comparison" aria-label="이전 기간 비교">
    <h2>이전 기간 비교 <span>{[currentResult?.symbol ?? current?.args.ticker, period.label, `각 ${period.count}봉`].filter(Boolean).join(" · ")}</span></h2>
    {windows ? <ComparisonTable windows={windows} rsiPeriods={matchingRsiPeriods(snapshot.program, primaryQuery, state)} />
      : <p role="status">{currentResult && historyResult ? "같은 관측 기준으로 완료된 두 기간을 확인할 수 없습니다." : "비교할 조회 결과를 기다리는 중입니다."}</p>}
  </section>;
}
