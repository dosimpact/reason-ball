import type { Snapshot } from "./research-canvas";

export type CanvasHistoryEntry = { before: Snapshot; after: Snapshot };

function restoreChangedValues(
  current: Record<string, unknown> | undefined,
  from: Record<string, unknown> | undefined,
  to: Record<string, unknown> | undefined,
) {
  if (JSON.stringify(from) === JSON.stringify(to)) return current;
  const next = { ...current };
  for (const name of new Set([...Object.keys(from ?? {}), ...Object.keys(to ?? {})])) {
    if (JSON.stringify(from?.[name]) === JSON.stringify(to?.[name])) continue;
    if (to && Object.hasOwn(to, name)) next[name] = to[name];
    else delete next[name];
  }
  return to || Object.keys(next).length ? next : undefined;
}

export function applyCanvasHistory(current: Snapshot, { before, after }: CanvasHistoryEntry, undo: boolean): Snapshot {
  const [from, to] = undo ? [after, before] : [before, after];
  return {
    ticker: from.ticker === to.ticker ? current.ticker : to.ticker,
    program: from.program === to.program ? current.program : to.program,
    blocks: JSON.stringify(from.blocks) === JSON.stringify(to.blocks) ? current.blocks : to.blocks,
    state: restoreChangedValues(current.state, from.state, to.state),
    queryData: restoreChangedValues(current.queryData, from.queryData, to.queryData),
  };
}
