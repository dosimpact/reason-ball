export function stripMidnight(value?: string | null): string {
  if (!value) return "—";
  return value.replace(/\s+00:00:00(?:\.\d+)?/g, "").replace(/T00:00:00(?:\.\d+)?Z?$/g, "");
}

export function formatPValue(p?: number | null): string {
  if (p === null || p === undefined || !Number.isFinite(p)) return "—";
  if (p < 0.001) return "<0.001";
  return p.toFixed(3);
}

export function formatSigned(value?: number | null, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(digits)}`;
}

export function signalBadgeLabel(signal?: string | null, customLabels?: Record<string, string>): string {
  if (!signal) return "자료 대기";
  if (customLabels?.[signal]) return customLabels[signal];
  const map: Record<string, string> = {
    strong_bullish: "강한 상승",
    bullish: "상승",
    neutral: "중립",
    bearish: "하락",
    strong_bearish: "강한 하락",
  };
  return map[signal] ?? signal;
}

export function formatPrice(value?: number | null, prefix = "$", digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${prefix}${value.toLocaleString("ko-KR", { maximumFractionDigits: digits })}`;
}
