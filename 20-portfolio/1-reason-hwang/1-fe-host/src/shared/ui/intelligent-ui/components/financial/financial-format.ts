export const numberText = (value: number | null | undefined) => value == null ? "값 없음" : value.toLocaleString("ko-KR", { maximumFractionDigits: 6 });
export const parametersText = (parameters: Record<string, unknown>) => Object.entries(parameters).map(([key, value]) => `${key}=${String(value)}`).join(", ");
