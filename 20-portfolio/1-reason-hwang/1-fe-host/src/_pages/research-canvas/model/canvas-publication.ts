import { canvasCommonTicker, normalizeCanvasTicker } from "@/shared/lib/research-canvas-snapshot";
import { canvasInitialState, canvasProgramTicker, canvasStateForSave, canvasStatements, pruneCanvasProgram, reachableCanvasReferences } from "./canvas-program";
import { canvasPeriodSettings, projectCanvasPeriod, withCanvasPeriodSettings } from "./canvas-period";
import { evaluateCanvasQueries } from "./canvas-query-context";
import type { Snapshot } from "./research-canvas";

export function pruneCanvasPublication(snapshot: Snapshot, historical = false): Snapshot {
  // A legacy snapshot stores independent programs, state and frozen data per block.
  if (historical && snapshot.program === undefined) return snapshot;
  if (historical && snapshot.ticker !== undefined && snapshot.program !== undefined) {
    const state = canvasInitialState(snapshot, true);
    // The old frozen renderer used the saved binding or the DSL default for native Queries.
    const ticker = canvasCommonTicker({ state: snapshot.state }) || canvasProgramTicker(snapshot.program);
    if (ticker) state.$ticker = ticker;
    snapshot = { ...snapshot, state };
  }
  snapshot = normalizeCanvasTicker(snapshot, true);
  const source = snapshot.program;
  if (source === undefined) return snapshot;
  if (!canvasCommonTicker(snapshot)) {
    const ticker = canvasProgramTicker(source);
    if (ticker) snapshot = { ...snapshot, state: { ...snapshot.state, $ticker: ticker } };
  }
  const program = pruneCanvasProgram(source);
  const statements = canvasStatements(program);
  const reachable = reachableCanvasReferences(statements);
  const storedState = snapshot.state && withCanvasPeriodSettings(
    Object.fromEntries(Object.entries(snapshot.state).filter(([name]) => name === "$ticker" || reachable.has(name))),
    canvasPeriodSettings(snapshot.state),
  );
  const blocks = snapshot.blocks.flatMap(block => {
    if (block.declaration && !statements.has(block.declaration)) return [];
    const { program: _program, state: _state, ...metadata } = block;
    void _program;
    void _state;
    return [metadata];
  });
  const state = historical || !storedState ? storedState : canvasStateForSave(snapshot, storedState);
  const current = { ...snapshot, program, state, blocks };
  if (!snapshot.queryData) return current;
  const { snapshot: projected } = projectCanvasPeriod(current);
  const queryKeys = new Set(evaluateCanvasQueries(projected.program!, canvasInitialState(projected, true), snapshot.queryData).flatMap(
    query => query ? [query.key] : [],
  ));
  return {
    ...current,
    queryData: Object.fromEntries(Object.entries(snapshot.queryData).filter(([key]) => queryKeys.has(key))),
  };
}

export function projectLiveCanvas(snapshot: Snapshot): Snapshot {
  const { queryData: _queryData, ...fields } = normalizeCanvasTicker(snapshot);
  void _queryData;
  const withoutResults = {
    ...fields,
    blocks: fields.blocks.map(({ data: _data, ...block }) => {
      void _data;
      return block;
    }),
  };
  if (withoutResults.program !== undefined) return pruneCanvasPublication(withoutResults);

  const reachableState = new Set(["$ticker"]);
  const blocks = withoutResults.blocks.map(block => {
    const program = pruneCanvasProgram(block.program!);
    const reachable = reachableCanvasReferences(canvasStatements(program));
    for (const name of reachable) reachableState.add(name);
    const state = block.state && Object.fromEntries(
      Object.entries(block.state).filter(([name]) => reachable.has(name)),
    );
    return { ...block, program, state };
  });
  const state = fields.state && Object.fromEntries(
    Object.entries(fields.state).filter(([name]) => reachableState.has(name)),
  );
  return { ...withoutResults, blocks, state };
}
