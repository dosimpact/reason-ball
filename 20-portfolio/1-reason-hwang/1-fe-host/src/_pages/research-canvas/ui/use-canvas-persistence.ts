import { useCallback, useEffect, useRef, useState, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { CanvasRequestError, getDraft, saveDraft, type ServerDraft } from "../api/research-canvas";
import { applyCanvasHistory, type CanvasHistoryEntry } from "../model/canvas-history";
import { type CanvasPeriod, withCanvasPeriodSettings } from "../model/canvas-period";
import { canvasValueKey, describeCanvasSaveConflict, type CanvasConflict } from "../model/canvas-save-conflict";
import type { CanvasSelection } from "../model/canvas-selection";
import { snapshotResearchCanvas, type Block, type ResearchCanvas, type Snapshot } from "../model/research-canvas";
import { canvasStateChanges, errorMessage, isRetryableSave, type CanvasStateChanges, type DraftEdit, type Execution } from "./canvas-page-helpers";

type PersistenceParams = {
  canvasRef: MutableRefObject<ResearchCanvas | undefined>;
  revisionRef: MutableRefObject<number | undefined>;
  execution: MutableRefObject<Execution | null>;
  acceptDraft: (draft: ServerDraft) => void;
  applyRefreshedDraft: (draft: ServerDraft) => ServerDraft;
  refreshDraft: (threadId: string, signal?: AbortSignal) => Promise<ServerDraft>;
  setSyncing: Dispatch<SetStateAction<boolean>>;
  setError: Dispatch<SetStateAction<string>>;
  setRendererVersion: Dispatch<SetStateAction<number>>;
  setSelection: Dispatch<SetStateAction<CanvasSelection>>;
};

export function useCanvasPersistence({
  canvasRef,
  revisionRef,
  execution,
  acceptDraft,
  applyRefreshedDraft,
  refreshDraft,
  setSyncing,
  setError,
  setRendererVersion,
  setSelection,
}: PersistenceParams) {
  const saving = useRef(false);
  const pendingCanvasState = useRef<Record<string, unknown> | null>(null);
  const canvasStateTask = useRef<Promise<boolean> | null>(null);
  const acknowledgedCanvasState = useRef<ServerDraft | undefined>(undefined);
  const ambiguousCanvasWrites = useRef<CanvasStateChanges[]>([]);
  const [canvasStateFailure, setCanvasStateFailure] = useState<"retry" | "conflict">();
  const [conflict, setConflict] = useState<CanvasConflict>();
  const [conflictCopy, setConflictCopy] = useState<"copied" | "manual">();
  const [savingState, setSavingState] = useState(false);
  const [retryEdit, setRetryEdit] = useState<DraftEdit>();
  const [writingEdit, setWritingEdit] = useState(false);
  const past = useRef<CanvasHistoryEntry[]>([]);
  const future = useRef<CanvasHistoryEntry[]>([]);

  useEffect(() => {
    if (!savingState && !canvasStateFailure) return;
    function preserveUnsavedEdits(event: BeforeUnloadEvent) {
      if (!pendingCanvasState.current && !conflict) return;
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", preserveUnsavedEdits);
    return () => window.removeEventListener("beforeunload", preserveUnsavedEdits);
  }, [savingState, canvasStateFailure, conflict]);

  const rememberEdit = useCallback((before: Snapshot, document: ResearchCanvas) => {
    past.current = [...past.current.slice(-49), { before, after: snapshotResearchCanvas(document) }];
    future.current = [];
  }, []);

  const clearHistory = useCallback(() => {
    past.current = [];
    future.current = [];
  }, []);

  function showSaveConflict(base: ResearchCanvas, local: CanvasStateChanges, server?: ResearchCanvas) {
    const edited = {
      ...base, ...local,
      program: local.program === null ? undefined : local.program ?? base.program,
      state: local.state === null ? undefined : local.state ?? base.state,
      queryData: local.queryData === null ? undefined : local.queryData ?? base.queryData,
    };
    setConflict(describeCanvasSaveConflict(base, edited, local, server));
    setConflictCopy(undefined);
    setCanvasStateFailure("conflict");
    setError("");
  }

  async function copyConflictedEdits() {
    if (!conflict) return;
    try {
      await navigator.clipboard.writeText(conflict.localEdit);
      setConflictCopy("copied");
    } catch {
      setConflictCopy("manual");
    }
  }

  async function writeEdit(edit: DraftEdit) {
    const { base, revision, changes, committed } = edit;
    if (!base.threadId || canvasRef.current?.threadId !== base.threadId || saving.current || execution.current || pendingCanvasState.current || conflict) return;
    if (revisionRef.current !== revision) {
      setRetryEdit(undefined);
      showSaveConflict(base, changes, canvasRef.current);
      return;
    }
    saving.current = true;
    setWritingEdit(true);
    setRetryEdit(undefined);
    setSyncing(true);
    setError("");
    try {
      const draft = await saveDraft(base.threadId, revision, changes);
      committed?.(draft.document);
      applyRefreshedDraft(draft);
    } catch (failure) {
      setRendererVersion(version => version + 1);
      if (failure instanceof CanvasRequestError && failure.status === 409) {
        const server = await getDraft(base.threadId).catch(() => undefined);
        if (server?.revision === revision + 1 && Object.entries(changes).every(([key, value]) =>
          canvasValueKey(server.document[key as keyof ResearchCanvas]) === canvasValueKey(value ?? undefined))) {
          committed?.(server.document);
          applyRefreshedDraft(server);
        } else {
          showSaveConflict(base, changes, server?.document);
        }
      } else {
        setRetryEdit(edit);
        setError(errorMessage(failure));
      }
    } finally {
      saving.current = false;
      setWritingEdit(false);
      setSyncing(false);
    }
  }

  async function persist(next: ResearchCanvas, committed?: (document: ResearchCanvas) => void) {
    const current = canvasRef.current;
    const revision = revisionRef.current;
    if (!current?.threadId || revision === undefined || saving.current || pendingCanvasState.current || execution.current || conflict) return;
    const { id: _id, threadId: _threadId, ...editable } = next;
    void _id;
    void _threadId;
    const changes = Object.fromEntries(Object.entries(editable).filter(([key, value]) =>
      JSON.stringify(current[key as keyof ResearchCanvas]) !== JSON.stringify(value),
    ).map(([key, value]) => [key, value ?? null]));
    if (Object.keys(changes).length) await writeEdit({ base: current, revision, changes, committed });
  }

  function edit(change: (current: ResearchCanvas) => Snapshot) {
    const current = canvasRef.current;
    if (execution.current || saving.current || !current) return;
    const baseline = snapshotResearchCanvas(current);
    try {
      const result = change(current);
      void persist({ ...current, blocks: result.blocks, program: result.program, state: result.state, queryData: result.queryData },
        document => rememberEdit(baseline, document));
    } catch (failure) { setError(errorMessage(failure)); }
  }

  function moveHistory(reverse: boolean) {
    const current = canvasRef.current;
    if (execution.current || saving.current || !current) return;
    const source = reverse ? past : future;
    const destination = reverse ? future : past;
    const entry = source.current.at(-1);
    if (!entry) return;
    void persist({ ...current, ...applyCanvasHistory(current, entry, reverse) }, document => {
      source.current.pop();
      destination.current.push(entry);
      setSelection({ ids: [] });
      // The renderer's store keeps removed bindings until it is remounted.
      if (Object.keys(current.state ?? {}).some(name => !Object.hasOwn(document.state ?? {}, name))) {
        setRendererVersion(version => version + 1);
      }
    });
  }

  function patch(id: string, change: Partial<Block>, history = false) {
    const current = canvasRef.current;
    if (!current || execution.current || saving.current) return;
    const entry = current.blocks.find(block => block.id === id);
    if (!entry || Object.entries(change).every(([key, value]) => JSON.stringify(entry[key as keyof Block]) === JSON.stringify(value))) return;
    const blocks = current.blocks.map(block => block.id === id ? { ...block, ...change } : block);
    void persist({ ...current, blocks }, history ? document => rememberEdit(snapshotResearchCanvas(current), document) : undefined);
  }

  async function saveCanvasState(initial: ServerDraft, thread: string) {
    let latest = initial;
    let retries = 1;
    try {
      while (pendingCanvasState.current) {
        const state = pendingCanvasState.current;
        const changes = canvasStateChanges(latest.document, state);
        if (changes) {
          try {
            latest = await saveDraft(thread, latest.revision, changes);
          } catch (failure) {
            if (failure instanceof CanvasRequestError && failure.status === 409) {
              const server = await getDraft(thread).catch(() => undefined);
              // A response may have been lost after the server accepted a write.
              // Only recognize that revision as ours if it matches the attempted values.
              const candidates = [...ambiguousCanvasWrites.current, changes];
              const acknowledged = server?.revision === latest.revision + 1 && candidates.some(candidate =>
                Object.entries(candidate).every(([name, value]) =>
                  canvasValueKey(server.document[name as keyof ResearchCanvas]) === canvasValueKey(value)));
              if (!acknowledged) {
                const local = canvasStateChanges(latest.document, pendingCanvasState.current ?? state) ?? changes;
                showSaveConflict(latest.document, local, server?.document);
                return false;
              }
              latest = server;
              acknowledgedCanvasState.current = latest;
              ambiguousCanvasWrites.current = [];
              continue;
            }
            if (!isRetryableSave(failure)) throw failure;
            ambiguousCanvasWrites.current.push(changes);
            if (!retries) throw failure;
            retries--;
            continue;
          }
          acknowledgedCanvasState.current = latest;
          ambiguousCanvasWrites.current = [];
        }
        // A newer renderer snapshot can arrive while this request is in flight.
        if (pendingCanvasState.current === state) pendingCanvasState.current = null;
      }
      if (acknowledgedCanvasState.current) acceptDraft(latest);
      acknowledgedCanvasState.current = undefined;
      ambiguousCanvasWrites.current = [];
      setCanvasStateFailure(undefined);
      return true;
    } catch (failure) {
      setCanvasStateFailure("retry");
      setError(errorMessage(failure));
      return false;
    } finally {
      canvasStateTask.current = null;
      saving.current = false;
      setSavingState(false);
    }
  }

  function flushCanvasState() {
    if (canvasStateTask.current) return canvasStateTask.current;
    if (!pendingCanvasState.current) return;
    const document = canvasRef.current;
    const revision = revisionRef.current;
    if (!document?.threadId || revision === undefined || canvasStateFailure === "conflict"
      || execution.current || saving.current) return;
    const thread = document.threadId;
    const initial = acknowledgedCanvasState.current ?? { document, revision };
    saving.current = true;
    setSavingState(true);
    setError("");
    canvasStateTask.current = Promise.resolve().then(() => saveCanvasState(initial, thread));
    return canvasStateTask.current;
  }

  function recordCanvasState(state: Record<string, unknown>) {
    if (!canvasRef.current?.threadId || revisionRef.current === undefined || conflict
      || execution.current || (saving.current && !canvasStateTask.current)) return;
    pendingCanvasState.current = state;
    void flushCanvasState();
  }

  async function discardConflictedCanvasState() {
    const thread = canvasRef.current?.threadId;
    if (!thread || saving.current) return;
    saving.current = true;
    setSyncing(true);
    try {
      await refreshDraft(thread);
      pendingCanvasState.current = null;
      acknowledgedCanvasState.current = undefined;
      ambiguousCanvasWrites.current = [];
      past.current = [];
      future.current = [];
      setRendererVersion(version => version + 1);
      setCanvasStateFailure(undefined);
      setConflict(undefined);
      setConflictCopy(undefined);
      setError("");
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      saving.current = false;
      setSyncing(false);
    }
  }

  function updatePeriod(period: CanvasPeriod | undefined, compare: boolean) {
    edit(current => ({ ...current, state: withCanvasPeriodSettings(current.state, { period, compare }) }));
  }

  return {
    saving,
    pendingCanvasState,
    canvasStateFailure,
    conflict,
    conflictCopy,
    savingState,
    retryEdit,
    setRetryEdit,
    writingEdit,
    past,
    future,
    rememberEdit,
    clearHistory,
    copyConflictedEdits,
    persist,
    writeEdit,
    edit,
    moveHistory,
    patch,
    flushCanvasState,
    recordCanvasState,
    discardConflictedCanvasState,
    updatePeriod,
  };
}
