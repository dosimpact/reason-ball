import { canvasInitialState, canvasStatements, pruneCanvasProgram, reachableCanvasReferences } from "./canvas-program";
import { canvasPeriodSettings, projectCanvasPeriod, withCanvasPeriodSettings } from "./canvas-period";
import { evaluateCanvasQueries } from "./canvas-query-context";
import type { Snapshot } from "./research-canvas";

export function pruneCanvasPublication(snapshot: Snapshot): Snapshot {
  // A legacy snapshot stores independent programs, state and frozen data per block.
  if (snapshot.program === undefined) return snapshot;
  const program = pruneCanvasProgram(snapshot.program);
  const statements = canvasStatements(program);
  const reachable = reachableCanvasReferences(statements);
  const state = snapshot.state && withCanvasPeriodSettings(
    Object.fromEntries(Object.entries(snapshot.state).filter(([name]) => reachable.has(name))),
    canvasPeriodSettings(snapshot.state),
  );
  const blocks = snapshot.blocks.flatMap(block => {
    if (block.declaration && !statements.has(block.declaration)) return [];
    const { program: _program, state: _state, ...metadata } = block;
    void _program;
    void _state;
    return [metadata];
  });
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
