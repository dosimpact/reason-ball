export function formatContentRate(total: number, content: number) {
  if (total === 0) return "—";
  const rate = (content / total) * 100;
  if (rate > 0 && rate < 0.1) return "<0.1%";
  if (rate > 99.9 && rate < 100) return ">99.9%";
  return `${rate.toLocaleString("ko-KR", { maximumFractionDigits: 1 })}%`;
}
