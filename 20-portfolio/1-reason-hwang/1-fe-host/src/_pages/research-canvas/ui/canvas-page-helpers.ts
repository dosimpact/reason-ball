import type { Client } from "@langchain/langgraph-sdk";

import { canvasCommonTicker } from "@/shared/lib/research-canvas-snapshot";
import {
  CanvasRequestError,
  createThread,
  getDraft,
  researchCanvasClient,
  runResearchCanvas,
  saveDraft,
  type ServerDraft,
} from "../api/research-canvas";
import { queryResultMetadata } from "../model/canvas-evidence";
import { projectCanvasPeriod, sharedPanelPeriod, canvasPeriodSettings, withCanvasPeriodSettings } from "../model/canvas-period";
import {
  canvasInitialState,
  canvasStateForSave,
  canvasTicker,
  extractBlockProgram,
  indexCanvasProgram,
  isLegacyCanvasBlock,
  materializeCanvas,
  normalizeCanvasProgram,
} from "../model/canvas-program";
import { bindingValue, blockEvidence, blockQueryContext } from "../model/canvas-query-context";
import { canvasValueKey } from "../model/canvas-save-conflict";
import { linkedQuery, snapshotResearchCanvas, type ResearchCanvas, type Snapshot } from "../model/research-canvas";
import type { CanvasActivity } from "../model/run-activity";

export type View = "canvas" | "library" | "published";
export type CanvasStateChanges = Parameters<typeof saveDraft>[2];
export type DraftEdit = {
  base: ResearchCanvas;
  revision: number;
  changes: CanvasStateChanges;
  committed?: (document: ResearchCanvas) => void;
};
export type CanvasQuote = { id: string; text: string };
export type Execution = {
  activities: CanvasActivity[];
  controller: AbortController;
  stream: AbortController;
  client: Client;
  thread?: string;
  run?: string;
  cancellation?: Promise<boolean>;
};
export type Turn = ResearchCanvas["conversation"][number];
export type Submission = Pick<Parameters<typeof runResearchCanvas>[0], "quote" | "canvas" | "selectedIds" | "skillIds">;

export function canvasStateChanges(document: ResearchCanvas, state: Record<string, unknown>): CanvasStateChanges | undefined {
  const materialized = materializeCanvas(snapshotResearchCanvas(document));
  const settings = canvasPeriodSettings(materialized.state);
  const panelPeriodChanged = settings.period && Object.hasOwn(state, "$period")
    && String(bindingValue(state.$period)) !== String(sharedPanelPeriod(materialized));
  const nextState = withCanvasPeriodSettings(canvasStateForSave(materialized, state), panelPeriodChanged ? { compare: false } : settings);
  const ticker = canvasCommonTicker({ state: nextState }) || canvasTicker(materialized);
  if (ticker) nextState.$ticker = ticker;
  if (canvasValueKey(materialized.state) === canvasValueKey(nextState)) return;
  const { program, blocks } = materialized;
  return {
    ...(program === document.program ? {} : { program, blocks }), state: nextState,
  };
}

export function isRetryableSave(failure: unknown) {
  return !(failure instanceof CanvasRequestError) || failure.status >= 500 || failure.status === 429;
}

export function buildCanvasContext(before: Snapshot, blockIds: string[], nativeData: Record<string, unknown>) {
  const { snapshot } = projectCanvasPeriod(before);
  const bindings = canvasInitialState(snapshot, false);
  const ticker = canvasCommonTicker({ state: bindings });
  const evidenceTargets = new Set(blockIds.slice(0, 4));
  let evidenceBudget = 32_000;
  return before.blocks.map(block => {
    const { id, title, query, analysisAt, declaration, parentId } = block;
    const legacyLinked = isLegacyCanvasBlock(block) && block.linked !== false;
    const currentQuery = blockQueryContext(block, snapshot, bindings, nativeData);
    const meta = queryResultMetadata(currentQuery && nativeData[currentQuery.key]);
    const evidence = evidenceTargets.has(id)
      ? blockEvidence(extractBlockProgram(snapshot, id), bindings, nativeData).filter(entry => {
          const size = JSON.stringify(entry.data).length;
          if (size > evidenceBudget) return false;
          evidenceBudget -= size;
          return true;
        })
      : undefined;
    return {
      id, title: title.slice(0, 160), analysisAt, statement: declaration, parentId,
      query: currentQuery?.query ?? (query && legacyLinked ? linkedQuery(query, ticker) : query),
      queryIsCurrent: !!currentQuery,
      evidence,
      source: meta.source ?? block.source, sourceUrl: meta.sourceUrl ?? block.sourceUrl,
      asOf: meta.asOf ?? block.asOf,
    };
  });
}

export function newExecution(): Execution {
  return { activities: [], controller: new AbortController(), stream: new AbortController(), client: researchCanvasClient() };
}

export async function initializeDraft(canvas: ResearchCanvas, signal?: AbortSignal): Promise<ServerDraft> {
  if (canvas.threadId) {
    try { return await saveDraft(canvas.threadId, 0, canvas, signal); }
    catch (failure) {
      if (failure instanceof CanvasRequestError && failure.status === 409) {
        const draft = await getDraft(canvas.threadId, signal);
        if (draft) return draft;
      }
      if (!(failure instanceof CanvasRequestError && failure.status === 404)) throw failure;
    }
  }
  const threadId = await createThread(researchCanvasClient(), signal);
  return saveDraft(threadId, 0, { ...canvas, threadId }, signal);
}

export async function normalizeDraftBoundaries(draft: ServerDraft, signal: AbortSignal, retry = true): Promise<ServerDraft> {
  const { document, revision } = draft;
  if (!document.program || !document.threadId) return draft;
  const program = normalizeCanvasProgram(document.program);
  if (program === document.program) return draft;
  const indexed = indexCanvasProgram(document, program);
  try {
    return await saveDraft(document.threadId, revision, { program: indexed.program, blocks: indexed.blocks }, signal);
  } catch (failure) {
    if (retry && failure instanceof CanvasRequestError && failure.status === 409) {
      const latest = await getDraft(document.threadId, signal);
      if (latest) return normalizeDraftBoundaries(latest, signal, false);
    }
    throw failure;
  }
}

export function setCanvasLocation(canvas?: ResearchCanvas, thread = canvas?.threadId) {
  const url = new URL(window.location.href);
  url.search = "";
  url.hash = "";
  if (canvas) url.searchParams.set("id", canvas.id);
  if (thread) url.searchParams.set("thread", thread);
  history.replaceState(null, "", url);
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "리서치 캔버스 요청에 실패했습니다.";
}
