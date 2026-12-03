import { bindingValue } from "./canvas-query-context";

type Scalar = string | number | boolean | null;
export type CanvasChatState = Record<string, Scalar | Record<string, Scalar>[]>;

function isScalar(value: unknown): value is Scalar {
  return value === null || typeof value === "boolean" ||
    (typeof value === "number" && Number.isFinite(value)) ||
    (typeof value === "string" && value.length <= 4000);
}

/** Carry user-entered records alongside scalar controls, within the graph request limits. */
export function canvasChatState(bindings: Record<string, unknown>): CanvasChatState {
  const state: CanvasChatState = {};
  let recordBytes = 0;
  const encoder = new TextEncoder();
  for (const [key, binding] of Object.entries(bindings)) {
    if (!key.startsWith("$")) continue;
    const value = bindingValue(binding);
    if (isScalar(value)) state[key] = value;
    else if (Array.isArray(value) && /(^\$|_)(history|assumptions)$/.test(key)) {
      const recent: Record<string, Scalar>[] = [];
      for (const row of value.slice(-100).reverse()) {
        if (!row || typeof row !== "object" || Array.isArray(row)) continue;
        const entries = Object.entries(row);
        if (entries.length > 16 || !entries.every(([k, v]) => k.length <= 80 && isScalar(v))) continue;
        const bytes = encoder.encode(JSON.stringify(row)).length;
        if (recordBytes + bytes > 12000) break;
        recordBytes += bytes;
        recent.push(row);
      }
      state[key] = recent.reverse();
    }
    if (Object.keys(state).length === 100) break;
  }
  return state;
}
