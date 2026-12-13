type Bar = { time: string; close: number };

export function rsiWarmup(snapshot: unknown): number[] {
  const values = (snapshot as { origin?: { rsiWarmupCloses?: unknown } })?.origin?.rsiWarmupCloses;
  return Array.isArray(values) && values.every(Number.isFinite) ? values : [];
}

export function wilderRsi(bars: Bar[], period: number, prior: number[] = []) {
  const closes = [...prior, ...bars.map(bar => bar.close)];
  let averageGain = 0;
  let averageLoss = 0;
  const points = [];
  for (let index = 1; index < closes.length; index++) {
    const change = closes[index] - closes[index - 1];
    const gain = Math.max(0, change);
    const loss = Math.max(0, -change);
    if (index <= period) {
      averageGain += gain;
      averageLoss += loss;
      if (index < period) continue;
      averageGain /= period;
      averageLoss /= period;
    } else {
      averageGain = (averageGain * (period - 1) + gain) / period;
      averageLoss = (averageLoss * (period - 1) + loss) / period;
    }
    if (index < prior.length) continue;
    const magnitude = averageGain + averageLoss;
    points.push({ time: bars[index - prior.length].time, value: magnitude < 1e-14 ? 0 : 100 * (averageGain / magnitude) });
  }
  return points;
}

export function rsiReadings(snapshot: unknown, periods: number[]) {
  const bars = (snapshot as { bars?: Bar[] })?.bars;
  if (!Array.isArray(bars) || !bars.length || !bars.every(bar => typeof bar?.time === "string" && Number.isFinite(bar.close))) return [];
  const prior = rsiWarmup(snapshot);
  return periods.map(period => {
    const last = wilderRsi(bars, period, prior).at(-1);
    return { period, asOf: bars[bars.length - 1].time, value: last ? Number(last.value.toFixed(2)) : null, priorBars: prior.length };
  });
}
