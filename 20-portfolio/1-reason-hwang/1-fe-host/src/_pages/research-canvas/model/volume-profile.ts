import type { FinancialSnapshot } from "@/shared/ui/intelligent-ui";

/** Approximate volume-at-price by assigning each completed bar to its typical price bin. */
export function volumeProfile(snapshot: FinancialSnapshot) {
  if (snapshot.schemaVersion !== 2 || !snapshot.bars.length) throw new Error("가격 관측값이 없습니다.");
  const bars = snapshot.bars;
  const low = Math.min(...bars.map(bar => bar.low));
  const high = Math.max(...bars.map(bar => bar.high));
  const step = (high - low) / 24 || 1;
  const bins = Array.from({ length: 24 }, () => ({ amount: 0, volume: 0 }));
  for (const bar of bars) {
    const typical = (bar.high + bar.low + bar.close) / 3;
    const bin = bins[Math.min(23, Math.max(0, Math.floor((typical - low) / step)))];
    bin.amount += typical * bar.volume;
    bin.volume += bar.volume;
  }
  const close = bars[bars.length - 1].close;
  const ranked = bins.filter(bin => bin.volume > 0).sort((a, b) => b.volume - a.volume)
    .map(bin => ({ price: bin.amount / bin.volume, volume: bin.volume }));
  const levels = [
    ...ranked.filter(bin => bin.price < close).slice(0, 2).map(bin => ({ ...bin, kind: "지지" })),
    ...ranked.filter(bin => bin.price > close).slice(0, 2).map(bin => ({ ...bin, kind: "저항" })),
  ];
  const indicators = levels.map((level, index) => ({
    instanceId: "volume-level-" + index, name: "VOLUME_LEVEL", label: level.kind + " " + level.price.toLocaleString("ko-KR", { maximumFractionDigits: 2 }),
    parameters: {}, panel: "price" as const, status: "success" as const, warnings: [],
    series: [{ key: level.kind === "지지" ? "support" : "resistance", label: level.kind, unit: snapshot.currency ?? "", display: "line" as const, values: bars.map(() => level.price) }],
  }));
  const detailedRows = levels.map(level => [
    level.kind, level.price.toLocaleString("ko-KR", { maximumFractionDigits: 2 }),
    level.volume.toLocaleString("ko-KR"),
    close > 0 ? ((level.price / close - 1) * 100).toLocaleString("ko-KR", { maximumFractionDigits: 2, signDisplay: "exceptZero" }) + "%" : "—",
  ]);
  return { detailedRows, close, chart: { ...snapshot, indicators }, plain: snapshot, levels, rows: levels.map(level => [
    level.kind, level.price.toLocaleString("ko-KR", { maximumFractionDigits: 2 }), level.volume.toLocaleString("ko-KR"),
  ]), asOf: snapshot.as_of, source: snapshot.source, currency: snapshot.currency };
}
