"use client";

import { canvasHomeRequest } from "@/shared/lib/research-canvas-navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { ArrowDownToLine, ArrowRight, ArrowUp, ChevronDown, FolderOpen, House, LayoutDashboard, Library, LoaderCircle, LogOut, Pencil, Plus, Send, Square, X } from "lucide-react";

import { SidebarSlot } from "@/widgets/host-navigation";
import { CanvasOpening, CanvasSidebarHistory } from "./CanvasSidebarHistory";
import { Button } from "@/shared/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/shared/ui/dropdown-menu";
import { Input } from "@/shared/ui/input";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { Popover, PopoverContent, PopoverTrigger } from "@/shared/ui/popover";
import { ConversationText } from "@/shared/ui/agent-conversation";
import { ResearchCanvasSymbolContext, withBase } from "@/shared/ui/intelligent-ui";
import { canvasCommonTicker } from "@/shared/lib/research-canvas-snapshot";
import {
  getActiveCanvasRun, importShare, joinResearchCanvas, listCanvases, getDraft, isCanvasThreadRunning, recoverCanvasRun,
  runResearchCanvas, searchSymbols, type ResearchCanvasSkill, type ServerDraft,
} from "../api/research-canvas";
import { createResearchCanvas, snapshotResearchCanvas, type ResearchCanvas, type Snapshot } from "../model/research-canvas";
import { rememberCanvas, type CanvasSummary } from "../model/storage";
import { canNestCanvasBlock, canvasStatements, canvasTicker, materializeCanvas, moveCanvasBlock, removeCanvasBlock } from "../model/canvas-program";
import { mergeCanvasPatch, pinInlineBlock } from "../model/incremental-editing";
import { recordCanvasActivity, type CanvasActivity } from "../model/run-activity";
import { canvasReferenceIds, MAX_CANVAS_REFERENCES, retainCanvasSelection, selectCanvasBlock, type CanvasSelection } from "../model/canvas-selection";
import { ResearchCanvasPromptInput } from "./ResearchCanvasPromptInput";
import { ResearchCanvasActivity } from "./ResearchCanvasActivity";
import { ResearchCanvasActions } from "./ResearchCanvasActions";
import { ResearchCanvasGrid } from "./ResearchCanvasGrid";
import { ResearchCanvasPeriodControls } from "./ResearchCanvasPeriod";
import { ResearchCanvasInlineAnswer } from "./ResearchCanvasInlineAnswer";
import { researchCanvasStarterGroups } from "../model/starter-groups";
import { ResearchCanvasHome } from "./ResearchCanvasHome";
import { ResearchCanvasLibrary } from "./ResearchCanvasLibrary";
import { ResearchCanvasShareSettings } from "./ResearchCanvasShareSettings";
import {
  buildCanvasContext,
  errorMessage,
  initializeDraft,
  newExecution,
  normalizeDraftBoundaries,
  setCanvasLocation,
  type CanvasQuote,
  type Execution,
  type Submission,
  type Turn,
  type View,
} from "./canvas-page-helpers";
import { useCanvasPersistence } from "./use-canvas-persistence";
import { useCanvasReadingPosition } from "./use-canvas-reading-position";
import { useCanvasSharing } from "./use-canvas-sharing";
import { ResearchCanvasWorkbench, workbenchDesktop, type WorkbenchPane } from "./ResearchCanvasWorkbench";
import "./research-canvas.css";

export function ResearchCanvasPage({ guest = false, openingSavedCanvas = false }: { guest?: boolean; openingSavedCanvas?: boolean }) {
  const [ready, setReady] = useState(false);
  const [canvases, setCanvases] = useState<CanvasSummary[]>([]);
  const [canvas, setCanvas] = useState<ResearchCanvas>();
  const canvasRef = useRef(canvas);
  const [draftRevision, setDraftRevision] = useState<number>();
  const revisionRef = useRef<number | undefined>(undefined);
  const [syncing, setSyncing] = useState(false);
  const [loadError, setLoadError] = useState("");
  const loadFailed = Boolean(loadError);
  const loadRequest = useRef<AbortController | null>(null);
  const requestedThread = useRef<string | undefined>(undefined);
  const [rendererVersion, setRendererVersion] = useState(0);
  const canvasesRef = useRef(canvases);
  const [historyCursor, setHistoryCursor] = useState<string | null>(null);
  const [historyStatus, setHistoryStatus] = useState<"loading" | "failed" | "idle">("loading");
  const historyRequest = useRef<AbortController | null>(null);

  const loadMore = useCallback(async () => {
    if (historyRequest.current || (!historyCursor && historyStatus !== "failed")) return;
    const controller = new AbortController();
    historyRequest.current = controller;
    setHistoryStatus("loading");
    try {
      const page = await listCanvases(controller.signal, historyCursor ? { cursor: historyCursor } : undefined);
      if (controller.signal.aborted) return;
      const known = new Set(canvasesRef.current.map(item => item.threadId));
      canvasesRef.current = [...canvasesRef.current, ...page.items.filter(item => !known.has(item.threadId))];
      setCanvases(canvasesRef.current);
      setHistoryCursor(page.nextCursor ?? null);
      setHistoryStatus("idle");
    } catch {
      if (!controller.signal.aborted) setHistoryStatus("failed");
    } finally {
      if (historyRequest.current === controller) historyRequest.current = null;
    }
  }, [historyCursor, historyStatus]);
  const [view, setView] = useState<View>(guest ? "published" : "canvas");
  const shareRequest = useRef<AbortController | null>(null);
  const [prompt, setPrompt] = useState("");
  const [composerQuote, setComposerQuote] = useState<CanvasQuote>();
  const [selectedSkills, setSelectedSkills] = useState<ResearchCanvasSkill[]>([]);
  const [selection, setSelection] = useState<CanvasSelection>({ ids: [] });
  const selected = selection.ids;
  const questionInput = useRef<HTMLTextAreaElement>(null);
  const [activePane, setActivePane] = useState<WorkbenchPane>("canvas");
  const chatPaneRef = useRef<HTMLElement>(null);
  const chatLog = useRef<HTMLDivElement>(null);
  const followChat = useRef(true);
  const chatSize = useRef<{ width: number; height: number } | undefined>(undefined);
  const [activity, setActivity] = useState<{ turnId: string; initialStatus: string; items: CanvasActivity[]; latest?: CanvasActivity }>();
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [cancellable, setCancellable] = useState(false);
  const [localTurn, setLocalTurn] = useState<Turn>();
  const threadId = draftRevision === undefined ? undefined : canvas?.threadId;
  const [threadStatus, setThreadStatus] = useState<{ id: string; running: boolean }>();
  const threadStatusRef = useRef(threadStatus);
  const threadRunning = !!threadId && threadStatus?.id === threadId && threadStatus.running;
  const canvasRunning = running || threadRunning;
  const execution = useRef<Execution | null>(null);
  const openCanvasRef = useRef<() => void>(() => {});
  const [progress, setProgress] = useState<Snapshot>();
  const [queriesReady, setQueriesReady] = useState(false);
  const [nativeData, setNativeData] = useState<Record<string, unknown>>({});
  const [queryFailures, setQueryFailures] = useState<ReadonlySet<string>>(() => new Set());
  const homePicker = useRef<HTMLSelectElement>(null);
  const canvasBodyRef = useRef<HTMLDivElement>(null);
  const canvasPaneRef = useRef<HTMLDivElement>(null);
  const { returnToReading, askAboutSelection, restoreReadingPosition, clearReadingPosition } =
    useCanvasReadingPosition(canvasPaneRef, focusQuestion, () => activatePane("canvas"));

  function activatePane(pane: WorkbenchPane) {
    flushSync(() => setActivePane(pane));
  }

  function switchMobilePane(pane: WorkbenchPane) {
    activatePane(pane);
    (pane === "canvas" ? canvasPaneRef.current : chatPaneRef.current)?.focus({ preventScroll: true });
  }

  function focusQuestion() {
    if (!window.matchMedia(workbenchDesktop).matches) activatePane("chat");
    questionInput.current?.focus({ preventScroll: true });
  }

  const titleField = useRef<HTMLInputElement>(null);
  const [titleInput, setTitleInput] = useState<string>();
  const tickerField = useRef<HTMLInputElement>(null);
  const [tickerOpen, setTickerOpen] = useState(false);
  const [tickerInput, setTickerInput] = useState("");
  const [symbolResults, setSymbolResults] = useState<{ query: string; symbols: { ticker: string; name: string }[] }>();
  const symbols = symbolResults?.query === tickerInput.trim() ? symbolResults.symbols : [];

  const observeThread = useCallback((id: string, running: boolean) => {
    if (threadStatusRef.current?.id === id && threadStatusRef.current.running === running) return;
    threadStatusRef.current = { id, running };
    setThreadStatus(threadStatusRef.current);
  }, []);

  const showCanvas = useCallback((document?: ResearchCanvas, revision?: number) => {
    revisionRef.current = revision;
    canvasRef.current = document;
    setDraftRevision(revision);
    setCanvas(document);
  }, []);

  const acceptDraft = useCallback(({ document, revision }: ServerDraft, created = false) => {
    const previous = canvasRef.current;
    showCanvas(document, revision);
    const newTurn = previous !== undefined && previous.threadId === document.threadId
      && document.conversation.length > previous.conversation.length;
    canvasesRef.current = rememberCanvas(canvasesRef.current, document, created || newTurn);
    setCanvases(canvasesRef.current);
  }, [showCanvas]);

  const applyRefreshedDraft = useCallback((draft: ServerDraft) => {
    acceptDraft(draft);
    setLoadError("");
    setComposerQuote(quote => quote && draft.document.blocks.some(block => block.id === quote.id) ? quote : undefined);
    setSelection(current => retainCanvasSelection(current, id => draft.document.blocks.some(block => block.id === id)));
    return draft;
  }, [acceptDraft]);

  const refreshDraft = useCallback(async (threadId: string, signal?: AbortSignal) => {
    const draft = await getDraft(threadId, signal);
    if (!draft) throw new Error("서버에서 캔버스를 찾을 수 없습니다.");
    signal?.throwIfAborted();
    return applyRefreshedDraft(draft);
  }, [applyRefreshedDraft]);

  const {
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
  } = useCanvasPersistence({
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
  });

  const navigationLocked = syncing || savingState || !!canvasStateFailure || (!canvas && running);
  const busy = canvasRunning || syncing || savingState || !!canvasStateFailure || (!!threadId && threadStatus?.id !== threadId);
  const composerLocked = canvasRunning || syncing || (!!threadId && threadStatus?.id !== threadId);
  const readOnly = !!canvas && draftRevision === undefined;
  const locked = busy || readOnly;
  const materialized = useMemo(() => canvas && materializeCanvas(snapshotResearchCanvas(canvas)), [canvas]);

  const {
    owners,
    published,
    libraryPreview,
    previewHeading,
    sharing,
    setSharing,
    shareForm,
    setShareForm,
    shareTitle,
    setShareTitle,
    shareTopic,
    setShareTopic,
    listed,
    setListed,
    shareLink,
    copyStatus,
    shareLinkInput,
    shareTrigger,
    shareTitleInput,
    publishedTicker,
    projection,
    allReady,
    queryBlockers,
    outputBlockers,
    outputWait,
    showOutputStatus,
    loadInitialShare,
    resetShareDraft,
    openShareForm,
    openShare,
    openLibrary,
    importPublished,
    saveOwner,
    logout,
    focusOutputBlock,
    publish,
    copyShareLink,
  } = useCanvasSharing({
    guest,
    view,
    setView,
    canvas,
    materialized,
    nativeData,
    queryFailures,
    queriesReady,
    busy,
    readOnly,
    locked,
    navigationLocked,
    canvasRunning,
    saving,
    pendingCanvasState,
    conflict,
    canvasStateFailure,
    retryEdit,
    execution,
    requestedThread,
    canvasPaneRef,
    shareRequest,
    openCanvas: () => openCanvasRef.current(),
    acceptDraft,
    setSyncing,
    setError,
  });

  const loadCanvas = useCallback(async (thread?: string) => {
    loadRequest.current?.abort();
    threadStatusRef.current = undefined;
    setThreadStatus(undefined);
    requestedThread.current = thread;
    setLoadError("");
    setLocalTurn(undefined);
    showCanvas();
    setCanvasLocation(undefined, thread);
    if (!thread) {
      loadRequest.current = null;
      setSyncing(false);
      return;
    }
    const controller = new AbortController();
    loadRequest.current = controller;
    setSyncing(true);
    try {
      const busy = await isCanvasThreadRunning(thread, controller.signal).catch(() => undefined);
      if (controller.signal.aborted) return;
      if (busy) observeThread(thread, true);
      let draft = await getDraft(thread, controller.signal);
      if (controller.signal.aborted) return;
      if (!draft) throw new Error("서버에서 캔버스를 찾을 수 없습니다.");
      if (!busy) draft = await normalizeDraftBoundaries(draft, controller.signal);
      if (controller.signal.aborted) return;
      acceptDraft(draft);
      requestedThread.current = draft.document.threadId;
      setCanvasLocation(draft.document);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setLoadError(errorMessage(failure));
      }
    } finally {
      if (loadRequest.current === controller) {
        loadRequest.current = null;
        setSyncing(false);
      }
    }
  }, [acceptDraft, showCanvas, observeThread]);

  useEffect(() => {
    const url = new URL(window.location.href);
    const share = url.searchParams.get("share");
    const controller = new AbortController();
    if (!guest) {
      void listCanvases(controller.signal).then(async ({ items, nextCursor }) => {
        if (controller.signal.aborted) return;
        setHistoryCursor(nextCursor ?? null);
        setHistoryStatus("idle");
        canvasesRef.current = items;
        setCanvases(items);
        if (share || url.searchParams.get("view") === "library" || window.location.href !== url.href) return;
        const id = url.searchParams.get("id");
        let thread = url.searchParams.get("thread") ?? items.find(item => item.id === id)?.threadId;
        if (!thread && id && nextCursor) {
          thread = (await listCanvases(controller.signal, { id })).threadId;
          if (controller.signal.aborted || window.location.href !== url.href) return;
        }
        return loadCanvas(thread);
      }).catch(error => {
        if (controller.signal.aborted) return;
        setHistoryStatus("failed");
        setError(errorMessage(error));
      }).finally(() => {
        if (!controller.signal.aborted) setReady(true);
      });
    }
    if (share) {
      loadInitialShare(share, controller.signal);
    } else if (url.searchParams.get("view") === "library") {
      setView("library");
    }
    return () => { controller.abort(); historyRequest.current?.abort(); loadRequest.current?.abort(); execution.current?.controller.abort(); };
  }, [loadCanvas, guest]);

  useLayoutEffect(() => {
    if (followChat.current && chatLog.current) chatLog.current.scrollTop = chatLog.current.scrollHeight;
  }, [canvas?.conversation, localTurn, activity, view]);

  useEffect(() => {
    const log = chatLog.current;
    if (!canvas?.id || view !== "canvas" || !log) return;
    chatSize.current = { width: log.clientWidth, height: log.clientHeight };
    const observer = new ResizeObserver(() => {
      if (followChat.current) log.scrollTop = log.scrollHeight;
      chatSize.current = { width: log.clientWidth, height: log.clientHeight };
    });
    observer.observe(log);
    return () => { observer.disconnect(); chatSize.current = undefined; };
  }, [canvas?.id, view]);

  useEffect(() => {
    const query = tickerInput.trim();
    if (!query || busy || !tickerOpen) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void searchSymbols(query, controller.signal).then(symbols => {
        if (!controller.signal.aborted) setSymbolResults({ query, symbols });
      }).catch(() => {
        if (!controller.signal.aborted) setSymbolResults(undefined);
      });
    }, 220);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [tickerInput, busy, tickerOpen]);

  function openCanvas(next?: CanvasSummary) {
    if (saving.current || pendingCanvasState.current || conflict) return;
    // Detaching the reader must not interrupt the server-side run.
    if (execution.current) {
      execution.current.controller.abort();
      finishRun();
    }
    setPrompt("");
    setSelectedSkills([]);
    shareRequest.current?.abort();
    setRetryEdit(undefined);
    followChat.current = true;
    clearReadingPosition();
    setActivePane("canvas");
    if (canvasBodyRef.current) canvasBodyRef.current.scrollTop = 0;
    setSelection({ ids: [] });
    setComposerQuote(undefined);
    setTitleInput(undefined);
    setTickerOpen(false);
    setTickerInput("");
    setError("");
    setActivity(undefined);
    setLocalTurn(undefined);
    resetShareDraft();
    setNativeData({});
    setQueryFailures(new Set());
    setQueriesReady(false);
    setView("canvas");
    clearHistory();
    void loadCanvas(next?.threadId);
  }
  useEffect(() => {
    openCanvasRef.current = openCanvas;
  });

  function goHome() {
    if (navigationLocked) return;
    if (view !== "canvas" || canvas || requestedThread.current) openCanvas();
    requestAnimationFrame(() => homePicker.current?.focus());
  }

  useEffect(() => {
    if (guest) return;
    function handleHome(event: Event) {
      event.preventDefault();
      goHome();
    }
    window.addEventListener(canvasHomeRequest, handleHome);
    return () => window.removeEventListener(canvasHomeRequest, handleHome);
  });

  function startCanvas() {
    openCanvas();
    setPrompt("");
  }

  function backToCanvas() {
    if (view !== "canvas" && !canvasRef.current) {
      openCanvas(canvasesRef.current[0]);
      return;
    }
    if (view !== "canvas") {
      shareRequest.current?.abort();
      followChat.current = true;
      setError("");
    }
    setView("canvas");
    setCanvasLocation(canvasRef.current, requestedThread.current);
  }

  const finishRun = useCallback(() => {
    execution.current = null;
    setActivity(undefined);
    setProgress(undefined);
    setCancellable(false);
    setRunning(false);
  }, []);

  // Both the submitting tab and a returning tab render against the saved
  // revision. Stream patches are previews only, never a second draft write.
  const followRun = useCallback(async (
    active: Execution, document: ResearchCanvas, revision: number,
    turn: Turn & { id: string }, submission?: Submission,
  ) => {
    const { thread, run, controller, client } = active;
    if (!thread || (!submission && !run)) return;
    const turnId = turn.id;
    const initialStatus = submission ? "실행을 준비하고 있습니다…" : "진행 중인 분석에 다시 연결하고 있습니다…";
    const visible = () => execution.current === active && !controller.signal.aborted;
    setLocalTurn(turn);
    setActivity({ turnId, initialStatus, items: active.activities });
    setCancellable(!!run);
    try {
      const baseline = snapshotResearchCanvas(document);
      const before = materializeCanvas(baseline);
      let staged: Snapshot | undefined;
      let invalidPreview = false;
      const events = {
        signal: AbortSignal.any([controller.signal, active.stream.signal]),
        onActivity(event: CanvasActivity) {
          if (!visible() || active.cancellation) return;
          active.activities = recordCanvasActivity(active.activities, event);
          setActivity({ turnId, initialStatus, items: active.activities, latest: event });
        },
        onReplayStart() {
          if (!visible() || active.cancellation) return;
          staged = undefined;
          invalidPreview = false;
          active.activities = [];
          setActivity({ turnId, initialStatus, items: [] });
          setProgress(undefined);
        },
        onPatch(patch: Parameters<typeof mergeCanvasPatch>[1]) {
          if (!visible() || active.cancellation || invalidPreview) return;
          try {
            const targets = patch.selectedIds ?? [];
            staged = mergeCanvasPatch(staged ?? before, patch, targets);
            if (!targets.length) setProgress(staged);
          } catch {
            invalidPreview = true;
            setProgress(undefined);
          }
        },
      };
      let streamError = "";
      try {
        if (submission) {
          await runResearchCanvas({
            ...submission, ...events, client, threadId: thread, turnId,
            expectedRevision: revision, question: turn.question,
            onRun: id => {
              if (!visible()) return;
              active.run = id;
              setCancellable(!active.cancellation);
            },
          });
        } else if (run) {
          await joinResearchCanvas({ ...events, client, threadId: thread, runId: run });
        }
      } catch (failure) {
        if (!visible()) return;
        streamError = errorMessage(failure);
        setProgress(undefined);
        events.onActivity({ type: "status", message: "연결이 끊겨 서버에서 실행 결과를 확인하고 있습니다." });
      }
      if (!visible()) return;
      // A stream can end before the final revision becomes visible.
      let draft = !streamError && await getDraft(thread, controller.signal).catch(() => undefined);
      if (!draft || !draft.document.conversation.some(item => item.id === turnId && item.status !== "pending")) {
        draft = await recoverCanvasRun(thread, turnId, controller.signal);
      }
      if (!visible()) return;
      setCancellable(false);
      const cancelled = await active.cancellation;
      if (!visible()) return;
      applyRefreshedDraft(draft);
      const committed = draft.document.conversation.find(item => item.id === turnId);
      if (committed) {
        setLocalTurn(undefined);
        if (committed.status === "failed" && submission) setPrompt(turn.question);
        if (committed.status === "complete" && submission) {
          if (submission.skillIds?.length) setSelectedSkills([]);
          if (submission.quote) setComposerQuote(undefined);
        }
      } else if (cancelled) {
        setLocalTurn({ ...turn, status: "cancelled", activities: active.activities });
      } else {
        setLocalTurn({ ...turn, status: "failed", error: streamError || "서버에서 이 실행의 저장 결과를 확인할 수 없습니다.", activities: active.activities });
        if (submission) setPrompt(turn.question);
      }
      if (committed?.status === "complete" && draft.revision === revision + 1) {
        if (JSON.stringify(snapshotResearchCanvas(draft.document)) !== JSON.stringify(baseline)) rememberEdit(baseline, draft.document);
      } else if (draft.revision !== revision) {
        past.current = [];
        future.current = [];
      }
    } catch (failure) {
      if (visible()) {
        setLoadError(errorMessage(failure));
        showCanvas(canvasRef.current);
      }
    } finally {
      if (execution.current === active && !controller.signal.aborted) finishRun();
    }
  }, [applyRefreshedDraft, finishRun, rememberEdit, showCanvas]);

  useEffect(() => {
    if (view !== "canvas" || !threadId || running || canvasStateFailure === "conflict") return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll(id: string) {
      try {
        if (document.hidden || saving.current || execution.current) return;
        const active = await isCanvasThreadRunning(id, controller.signal);
        if (controller.signal.aborted || saving.current || pendingCanvasState.current || execution.current) return;
        if (canvasRef.current?.threadId !== id) return;
        if (active) {
          observeThread(id, true);
          const run = await getActiveCanvasRun(id, controller.signal);
          const current = canvasRef.current;
          if (!run || controller.signal.aborted || current?.threadId !== id || execution.current
            || saving.current || pendingCanvasState.current || revisionRef.current !== run.expectedRevision
            || current.conversation.some(item => item.id === run.turnId && item.status !== "pending")) return;
          const session = { ...newExecution(), thread: id, run: run.runId };
          execution.current = session;
          setRunning(true);
          setActivePane("chat");
          void followRun(session, current, run.expectedRevision, { id: run.turnId, question: run.question, status: "pending" });
          return;
        }
        if (threadStatusRef.current?.id === id && threadStatusRef.current.running) {
          const previousRevision = revisionRef.current;
          const draft = await getDraft(id, controller.signal);
          if (!draft || controller.signal.aborted || canvasRef.current?.threadId !== id || saving.current || pendingCanvasState.current || execution.current) return;
          applyRefreshedDraft(draft);
          if (draft.revision !== previousRevision) {
            past.current = [];
            future.current = [];
          }
          setLocalTurn(turn => draft.document.conversation.some(item => item.id === turn?.id) ? undefined : turn);
        }
        observeThread(id, active);
      } catch {
        if (!controller.signal.aborted && canvasRef.current?.threadId === id && threadStatusRef.current?.id !== id) observeThread(id, false);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(() => void poll(id), 2000);
      }
    }
    void poll(threadId);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [view, threadId, running, canvasStateFailure, observeThread, applyRefreshedDraft, followRun]);

  function renameCanvas(event: React.FormEvent) {
    event.preventDefault();
    const current = canvasRef.current;
    const title = titleInput?.trim();
    if (locked || !current || !title || title === current.title) return;
    void persist({ ...current, title }, () => setTitleInput(undefined));
  }

  function updateTicker(value: string) {
    if (execution.current || saving.current || revisionRef.current === undefined || !canvasRef.current) return false;
    const input = value.trim();
    const suggestions = input === tickerInput.trim() ? symbols : [];
    const match = suggestions.find(symbol =>
      symbol.ticker.toLowerCase() === input.toLowerCase() || symbol.name.toLowerCase() === input.toLowerCase(),
    ) ?? (suggestions.length === 1 ? suggestions[0] : undefined);
    const ticker = canvasCommonTicker({ state: { $ticker: (match?.ticker ?? input).toUpperCase() } });
    if (!ticker) { setError("검색 결과에서 종목을 선택하거나 티커를 입력하세요."); return false; }
    setError("");
    setTickerInput("");
    if (ticker === canvasTicker(canvasRef.current)) return true;
    edit(current => ({
      ...snapshotResearchCanvas(current), state: { ...current.state, $ticker: ticker },
    }));
    return true;
  }

  function updateTurn(id: string, patch: Partial<ResearchCanvas["conversation"][number]>) {
    const current = canvasRef.current;
    if (!current) return;
    const previous = current.conversation.find(turn => turn.id === id);
    if (!previous || Object.entries(patch).every(([key, value]) => JSON.stringify(previous[key as keyof typeof previous]) === JSON.stringify(value))) return;
    void persist({ ...current, conversation: current.conversation.map(turn => turn.id === id ? { ...turn, ...patch } : turn) });
  }

  async function handleRun(question: string, quote?: CanvasQuote, skills: ResearchCanvasSkill[] = []) {
    const text = question.trim() || (quote ? "선택한 문장을 이 블록의 근거와 연결해서 설명해 줘." : "");
    if (!text || canvasStateFailure || composerLocked || readOnly || execution.current || loadRequest.current || loadFailed) return;
    const stateSave = flushCanvasState();
    if (stateSave && !await stateSave) return;
    if (pendingCanvasState.current) return;
    if (execution.current || saving.current || loadRequest.current || threadStatusRef.current?.running) return;
    let current = canvasRef.current;
    let revision = revisionRef.current;
    if (current && revision === undefined) return;
    const active = newExecution();
    execution.current = active;
    setRunning(true);
    setError("");
    try {
      if (!current) {
        const draft = await initializeDraft(createResearchCanvas(undefined, text.slice(0, 80)), active.controller.signal);
        if (active.controller.signal.aborted) return;
        current = draft.document;
        revision = draft.revision;
        setActivePane("chat");
        acceptDraft(draft, true);
        requestedThread.current = current.threadId;
        setCanvasLocation(current);
      }
      if (!current.threadId || revision === undefined) throw new Error("서버에 캔버스가 연결되어 있지 않습니다.");
      active.thread = current.threadId;
      const blockIds = canvasReferenceIds(selected, quote?.id).filter(id => current?.blocks.some(block => block.id === id));
      const before = materializeCanvas(snapshotResearchCanvas(current));
      const canvasContext = buildCanvasContext(before, blockIds, nativeData);
      const turnId = crypto.randomUUID();
      const selectedBlocks = before.blocks.filter(block => blockIds.includes(block.id)).map(({ id, title }) => ({ id, title }));
      const turn = { id: turnId, question: text, status: "pending" as const, selectedBlocks };
      setPrompt("");
      await followRun(active, current, revision, turn, {
        quote: quote && blockIds.includes(quote.id) ? quote : undefined,
        canvas: canvasContext.length ? canvasContext : undefined,
        selectedIds: blockIds.length ? blockIds : undefined,
        skillIds: skills.length ? skills.map(skill => skill.id) : undefined,
      });
    } catch (failure) {
      if (execution.current === active && !active.controller.signal.aborted) {
        setError(errorMessage(failure));
        setPrompt(question);
        finishRun();
      }
    }
  }

  function cancel() {
    const active = execution.current;
    if (!active?.thread || !active.run || active.cancellation) return;
    setCancellable(false);
    active.cancellation = active.client.runs.cancel(active.thread, active.run, true, "interrupt", { signal: active.controller.signal })
      .then(() => {
        active.stream.abort();
        return true;
      })
      .catch(failure => {
        if (!active.controller.signal.aborted) {
          setError(errorMessage(failure));
          active.cancellation = undefined;
          setCancellable(true);
        }
        return false;
      });
  }

  const ticker = useMemo(() => canvas ? canvasTicker(canvas) : "", [canvas]);
  const visible = progress ?? materialized;
  const showTicker = ticker || !visible?.program || canvasStatements(visible.program).has("$ticker");
  const parent = materialized && selected.length === 1 && canNestCanvasBlock(materialized, selected[0])
    ? materialized.blocks.find(block => block.id === selected[0])
    : undefined;
  const selectedBlocks = materialized?.blocks.filter(block => selected.includes(block.id)) ?? [];
  const savedTurns = canvas?.conversation ?? [];
  const conversation = localTurn && !savedTurns.some(turn => turn.id === localTurn.id)
    ? [...savedTurns, localTurn] : savedTurns;
  const composerDisabled = composerLocked || readOnly || loadFailed || !ready;
  const referenceCount = canvasReferenceIds(selected, composerQuote?.id).length;
  const canSubmit = !composerDisabled && !canvasStateFailure && (!!prompt.trim() || !!composerQuote);
  const composer = <form className="research-canvas-composer" onSubmit={event => { event.preventDefault(); void handleRun(prompt, composerQuote, selectedSkills); }}>
        <label className={canvas ? "sr-only" : undefined} htmlFor="research-canvas-question">{canvas ? "새 블록 추가 또는 질문" : "어떤 분석을 시작할까요?"}</label>
        {(selectedBlocks.length > 0 || composerQuote) && <ul className="research-canvas-selection" aria-label="참조 블록">
          {composerQuote && <li className="research-canvas-selection-chip">
            <span title={composerQuote.text}>인용 · “{composerQuote.text.length > 100 ? `${composerQuote.text.slice(0, 100)}…` : composerQuote.text}”</span>
            <button type="button" disabled={busy} aria-label="인용 제거" title="인용 제거" onClick={() => {
              setComposerQuote(undefined);
              setSelection(previous => ({ ...previous, limitReached: false }));
              questionInput.current?.focus();
            }}><X size={14} aria-hidden="true" /></button>
          </li>}
          {selectedBlocks.map(block => <li className="research-canvas-selection-chip" key={block.id}>
            <span>{block.title}</span>
            <button type="button" disabled={busy} aria-label={`${block.title} 선택 해제`} title="선택 해제" onClick={() => {
              setSelection(previous => retainCanvasSelection(previous, id => id !== block.id));
              questionInput.current?.focus();
            }}><X size={14} aria-hidden="true" /></button>
          </li>)}
        </ul>}
        {selection.limitReached && <p role="status" className="research-canvas-selection-limit">
          참조는 최대 {MAX_CANVAS_REFERENCES}개입니다. 범위를 좁히거나 참조를 해제하세요.
        </p>}
        <ResearchCanvasPromptInput disabled={composerDisabled} selected={selectedSkills} inputRef={questionInput}
          prompt={prompt} onPromptChange={setPrompt} rows={canvas ? 2 : 3}
          onRemove={id => setSelectedSkills(previous => previous.filter(skill => skill.id !== id))}
          onSelect={skill => setSelectedSkills(previous => [...previous, skill])}
          placeholder={canvas ? "캔버스에 대해 질문하거나 변경을 요청하세요." : researchCanvasStarterGroups[0]?.questions[0]}
          referenceStatus={referenceCount ? `참조 ${referenceCount} / ${MAX_CANVAS_REFERENCES}개` : undefined}
          footerAction={!canvas && running
            ? <span role="status" className="inline-flex items-center gap-2 text-sm"><LoaderCircle className="animate-spin motion-reduce:animate-none" size={16} aria-hidden="true" />캔버스를 준비하고 있습니다…</span>
            : running
            ? <Button disabled={!cancellable} type="button" size="icon" variant="outline" aria-label="취소" title="취소" onClick={cancel}><Square aria-hidden="true" /></Button>
            : <Button type="submit" size={canvas ? "icon" : "default"} aria-label={canvas ? "보내기" : undefined}
                title={canvas ? "보내기" : undefined} disabled={!canSubmit}>
                {canvas ? <ArrowUp aria-hidden="true" /> : <>캔버스 만들기 <ArrowRight aria-hidden="true" /></>}
              </Button>} />
      </form>;
  const moreLabel = historyStatus === "failed" ? "다시 시도" : historyStatus === "loading" ? "불러오는 중…" : "더 보기";
  const savedPicker = !canvas && canvases.length > 0 ? (
    <div className="research-canvas-saved">
      <label htmlFor="research-canvas-saved"><FolderOpen aria-hidden="true" />저장된 캔버스</label>
      <NativeSelect ref={homePicker} id="research-canvas-saved" className="min-w-0 max-w-full" value="" disabled={busy} onChange={event => openCanvas(canvases.find(item => item.id === event.target.value))}>
        <NativeSelectOption value="">선택</NativeSelectOption>{canvases.map(item => <NativeSelectOption key={item.id} value={item.id}>{item.title}</NativeSelectOption>)}
      </NativeSelect>
      {historyCursor && <Button variant="ghost" disabled={historyStatus === "loading"} onClick={loadMore}>{moreLabel}</Button>}
      <Button variant="outline" disabled={busy} onClick={() => openCanvas(canvases[0])}>
        이어서 작업하기<span className="truncate">{canvases[0].title}</span>
      </Button>
    </div>
  ) : null;
  const canvasPane = canvas && <div ref={canvasPaneRef} className="research-canvas-pane" id="research-canvas-workspace-pane" role="region" aria-label="분석 캔버스" tabIndex={-1}>
      <header className="research-canvas-document-header">
        <nav aria-label="리서치 캔버스 메뉴">
          <DropdownMenu>
            <DropdownMenuTrigger disabled={navigationLocked} aria-label="저장된 캔버스" title="저장된 캔버스 · 새 캔버스 · 라이브러리" render={<Button variant="ghost" size="icon-lg" className="research-canvas-document-button" />}>
              <FolderOpen aria-hidden="true" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="research-canvas-saved-menu">
              <DropdownMenuItem disabled={!ready} onClick={startCanvas}><Plus /> 새 캔버스</DropdownMenuItem>
              <DropdownMenuItem onClick={openLibrary}><Library /> 라이브러리</DropdownMenuItem>
              <DropdownMenuItem disabled={navigationLocked} onClick={goHome}><House /> 캔버스 홈으로</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuRadioGroup value={canvas.id} onValueChange={id => openCanvas(canvases.find(item => item.id === id))}>
                {canvases.map(item => <DropdownMenuRadioItem key={item.id} value={item.id}>{item.title}</DropdownMenuRadioItem>)}
              </DropdownMenuRadioGroup>
              {historyCursor && <DropdownMenuItem disabled={historyStatus === "loading"} closeOnClick={false} onClick={loadMore}>{moreLabel}</DropdownMenuItem>}
            </DropdownMenuContent>
          </DropdownMenu>
        </nav>
        <div className="research-canvas-document-identity">
          <div className="research-canvas-title">
            <Popover open={titleInput !== undefined} onOpenChange={open => setTitleInput(open ? canvas.title : undefined)}>
              <h1 aria-label={canvas.title}>
                <PopoverTrigger disabled={locked} aria-label="캔버스 제목 수정" title={canvas.title}
                  className="research-canvas-title-trigger">
                  <span>{canvas.title}</span><Pencil size={14} aria-hidden="true" />
                </PopoverTrigger>
              </h1>
              <PopoverContent align="start" initialFocus={titleField} aria-label="캔버스 제목 수정" className="research-canvas-title-popover">
                <form className="grid gap-2" onSubmit={renameCanvas}>
                  <label htmlFor="research-canvas-title">캔버스 제목</label>
                  <Input ref={titleField} id="research-canvas-title" required value={titleInput ?? ""}
                    disabled={locked} onChange={event => setTitleInput(event.target.value)} />
                  <div className="flex justify-end gap-2">
                    <Button type="button" size="sm" variant="outline" disabled={syncing} onClick={() => setTitleInput(undefined)}>취소</Button>
                    <Button type="submit" size="sm" disabled={locked || !titleInput?.trim() || titleInput.trim() === canvas.title}>저장</Button>
                  </div>
                </form>
              </PopoverContent>
            </Popover>
          </div>
          <div className="research-canvas-save-status" data-error={!!canvasStateFailure || !!retryEdit || loadFailed}>
            <span role="status">{writingEdit || savingState ? "저장 중…" : canvasStateFailure === "conflict" ? "저장 충돌"
              : canvasStateFailure === "retry" || retryEdit ? "저장 실패" : loadFailed ? "불러오기 실패" : readOnly ? "불러오는 중…" : "저장됨"}</span>
            {(canvasStateFailure === "retry" || retryEdit) && <button type="button" disabled={savingState || syncing || canvasRunning}
              onClick={() => { if (canvasStateFailure === "retry") void flushCanvasState(); else if (retryEdit) void writeEdit(retryEdit); }}>저장 다시 시도</button>}
          </div>
          {ticker && <p className="research-canvas-document-ticker-print"><span className="sr-only">연결 종목 </span>{ticker}</p>}
        </div>
        <div className="research-canvas-document-controls">
          {showTicker && <Popover open={tickerOpen && !canvasRunning} onOpenChange={setTickerOpen}>
            <PopoverTrigger disabled={locked} title="연결 종목"
              render={<Button variant="secondary" size="lg" className="research-canvas-document-button research-canvas-document-ticker" />}>
              {ticker ? <><span className="sr-only">연결 종목 </span>{ticker}</> : "연결 종목"}
              <ChevronDown aria-hidden="true" />
            </PopoverTrigger>
            <PopoverContent align="end" initialFocus={tickerField} aria-label="연결 종목 설정" className="research-canvas-ticker-popover">
              <form className="research-canvas-symbol" onSubmit={event => {
                event.preventDefault();
                if (updateTicker(tickerInput)) setTickerOpen(false);
              }}>
                <label htmlFor="research-canvas-ticker">연결 종목</label>
                <Input ref={tickerField} id="research-canvas-ticker" list="research-canvas-symbols" value={tickerInput} placeholder={ticker || "종목명 또는 티커"} disabled={locked} onChange={event => setTickerInput(event.target.value)} />
                <datalist id="research-canvas-symbols">{symbols.map(symbol => <option key={symbol.ticker} value={symbol.ticker}>{symbol.name}</option>)}</datalist>
                <Button type="submit" size="sm" variant="outline" disabled={locked || !tickerInput.trim()}>종목 적용</Button>
              </form>
            </PopoverContent>
          </Popover>}
          <ResearchCanvasShareSettings key={threadId} threadId={readOnly ? undefined : threadId} title={canvas.title} />
          <Button ref={shareTrigger} size="sm" variant="outline" disabled={locked || !allReady}
            aria-describedby={showOutputStatus ? "canvas-output-status" : undefined}
            title="고정본 발행" aria-label="고정본 발행" onClick={() => openShareForm(canvas.title)}><Send aria-hidden="true" /><span>고정본 발행</span></Button>
          <ResearchCanvasActions key={canvas.id} busy={busy}
            program={materialized?.blocks.length ? materialized.program : undefined}
            canUndo={!locked && !!past.current.length} canRedo={!locked && !!future.current.length}
            canPrint={!busy && allReady} canLogout={!running && !savingState && !sharing}
            onHistory={moveHistory} onLogout={logout} />
        </div>
      </header>
      <div ref={canvasBodyRef} className="research-canvas-body" tabIndex={0} role="group" aria-label="캔버스 본문">
      {showOutputStatus && <div id="canvas-output-status" className="research-canvas-output-status" role="region" aria-label="고정본 발행 및 PDF 준비 상태">
        <p role="status">{outputWait || outputBlockers.length > 0
          ? <>고정본 발행과 PDF를 사용하려면 캔버스가 준비되어야 합니다. {outputWait}</>
          : "작업본을 불러오는 동안에는 고정본을 발행할 수 없습니다."}</p>
        {!!outputBlockers.length && <ul>{outputBlockers.map(({ block, label, failed, pending }) => <li key={block.id}>
          <span>{label} · {failed.length ? "조회 실패" : "조회 대기"}{failed.length > 0 && pending.length > 0 ? " · 조회 대기" : ""}</span>
          <Button size="xs" variant="outline" disabled={locked} onClick={() => focusOutputBlock(block.id)}>{label} 패널로 이동</Button>
        </li>)}</ul>}
      </div>}
      <div className="research-canvas-running-notice" role="status">
        {canvasRunning && (!!visible?.blocks.length || !running) && <><LoaderCircle size={16} aria-hidden="true" />AI가 실행 중입니다. 실행이 끝나면 캔버스를 조작할 수 있습니다.</>}
      </div>
      {projection && <ResearchCanvasPeriodControls projection={projection} disabled={locked} onChange={updatePeriod} />}
      {shareForm && <form className="research-canvas-publish" inert={canvasRunning} onSubmit={event => void publish(event)}>
        <h2>캔버스 고정본 발행</h2>
        <label>제목<Input ref={shareTitleInput} maxLength={120} required value={shareTitle} onChange={event => setShareTitle(event.target.value)} /></label>
        <label>주제<Input maxLength={60} value={shareTopic} onChange={event => setShareTopic(event.target.value)} /></label>
        <label className="research-canvas-check"><input type="checkbox" checked={listed} onChange={event => setListed(event.target.checked)} /> 라이브러리에 공개</label>
        <p>{listed ? "라이브러리에서 누구나 찾아볼 수 있습니다." : "공유 링크를 가진 사람이 열 수 있습니다."} 현재 배치와 조회 결과가 읽기 전용으로 발행됩니다.</p>
        <div className="research-canvas-block-actions"><Button type="submit" disabled={locked || sharing || !allReady || !shareTitle.trim()}>발행</Button><Button type="button" variant="outline" disabled={sharing} onClick={() => { setShareForm(false); shareTrigger.current?.focus(); }}>취소</Button></div>
      </form>}
      {shareLink && <div className="research-canvas-share-link" inert={canvasRunning}>
        <a href={shareLink} target="_blank" rel="noreferrer">공유 캔버스 열기</a>
        <Input ref={shareLinkInput} readOnly value={shareLink} aria-label="공유 링크" onFocus={event => event.target.select()} />
        <Button size="sm" variant="outline" onClick={() => void copyShareLink()}>링크 복사</Button>
        <p className="research-canvas-copy-status" role="status">{copyStatus}</p>
      </div>}
      {visible && <ResearchCanvasSymbolContext.Provider value={{ ticker, locked, onTickerChange: updateTicker, search: searchSymbols }}>
        <ResearchCanvasGrid key={`${canvas?.id}:${rendererVersion}`} snapshot={visible} queryResults={nativeData} busy={locked} savingState={savingState || (canvasStateFailure === "retry" && !syncing && !canvasRunning)} selected={selected}
          onSelect={(id, mode) => {
            if (locked || execution.current) return;
            setSelection(previous => selectCanvasBlock(previous, visible.blocks.map(block => block.id), id, mode, composerQuote?.id));
          }}
          onPatch={patch} onLayouts={layouts => edit(current => ({ ...snapshotResearchCanvas(current),
            blocks: current.blocks.map(block => ({ ...block, layout: layouts.get(block.id) ?? block.layout })),
          }))} onRemove={id => {
            edit(current => removeCanvasBlock(snapshotResearchCanvas(current), id));
          }}
          onMove={(id, targetId, position) => edit(current => moveCanvasBlock(snapshotResearchCanvas(current), id, targetId, position))}
          queryBlockers={queryBlockers} queryFailures={queryFailures}
          onStateUpdate={recordCanvasState} onQueryReady={setQueriesReady} onQueryData={(key, value, ready, failed) => {
            setQueryFailures(previous => {
              if (previous.has(key) === !!failed) return previous;
              const next = new Set(previous);
              if (failed) next.add(key);
              else next.delete(key);
              return next;
            });
            setNativeData(previous => {
              if (ready) return previous[key] === value ? previous : { ...previous, [key]: value };
              if (!Object.hasOwn(previous, key)) return previous;
              const next = { ...previous };
              delete next[key];
              return next;
            });
          }}
          onQuote={quote => {
            if (locked || execution.current) return;
            if (canvasReferenceIds(selected, quote.id).length > MAX_CANVAS_REFERENCES) {
              setSelection(previous => ({ ...previous, limitReached: true }));
            } else {
              setComposerQuote(quote);
              setSelection(previous => ({ ...previous, limitReached: false }));
            }
            focusQuestion();
          }} />
      </ResearchCanvasSymbolContext.Provider>}
      {canvas && !visible?.blocks.length && <div className="research-canvas-empty">
        <LayoutDashboard size={28} aria-hidden="true" /><h2>캔버스</h2>
        <p>대화에서 만든 차트와 표가 여기에 표시됩니다.</p>
      </div>}
      </div>
    </div>;
  const chatPane = <aside ref={chatPaneRef} id="research-canvas-chat" className="research-canvas-chat-pane" aria-label="분석 대화" tabIndex={-1}>
        <div className="research-canvas-chat-log" role="log" aria-label="질문 및 답변" ref={chatLog}
          onScroll={({ currentTarget: log }) => {
            const previous = chatSize.current;
            const resized = previous && (previous.width !== log.clientWidth || previous.height !== log.clientHeight);
            // Layout can clamp scrollTop before ResizeObserver delivers its new size.
            if (resized && followChat.current) log.scrollTop = log.scrollHeight;
            else followChat.current = log.scrollHeight - log.scrollTop - log.clientHeight <= 1;
          }}>
          {conversation.length ? conversation.map((turn, index) => <div className="research-canvas-chat-turn" key={turn.id ?? index}>
            <div className="research-canvas-chat-question">
              {turn.selectedBlocks && turn.selectedBlocks.length > 0 && <ul className="research-canvas-selection" aria-label="참조 블록">
                {turn.selectedBlocks.map(block => <li key={block.id}>{block.title}</li>)}
              </ul>}
              <p><span className="sr-only">질문 </span>{turn.question}</p>
            </div>
            {activity && activity.turnId === turn.id && turn.status === "pending"
              ? <ResearchCanvasActivity activities={activity.items} initialStatus={activity.initialStatus} latest={activity.latest} />
              : turn.activities?.length ? <ResearchCanvasActivity activities={turn.activities} /> : null}
            {turn.answer && !turn.inlineChatProgram && <div className="research-canvas-chat-answer"><span className="sr-only">답변 </span><ConversationText text={turn.answer} /></div>}
            {turn.inlineChatProgram && <ResearchCanvasInlineAnswer key={rendererVersion} program={turn.inlineChatProgram} answer={turn.answer} state={turn.inlineChatState} busy={locked}
              destination={parent?.title} onMessage={message => void handleRun(message)}
              onState={state => { if (turn.id && !execution.current) updateTurn(turn.id, { inlineChatState: state }); }}
              onPin={(inline, id, state) => edit(current => pinInlineBlock(snapshotResearchCanvas(current), inline, id, state, parent?.id))} />}
            {turn.status === "pending" && (!activity || activity.turnId !== turn.id) && <p role="status" className="research-canvas-chat-status">실행 결과를 받지 못했습니다.</p>}
            {turn.error && <p role="alert" className="research-canvas-chat-status research-canvas-error">{turn.error}</p>}
            {turn.status === "cancelled" && <p className="research-canvas-chat-status">실행을 취소했습니다.</p>}
          </div>) : <div className="research-canvas-chat-empty">
            <p>캔버스에 대해 질문하거나 새 분석을 요청하세요.</p>
          </div>}
        </div>
        {composer}
        {returnToReading && <button type="button" className="research-canvas-mobile-return" onClick={restoreReadingPosition}>읽던 블록으로 돌아가기</button>}
      </aside>;
  const opening = view === "canvas" && !canvas && (syncing || (!ready && openingSavedCanvas));
  const viewClass = view === "canvas" && !opening ? (canvas ? " research-canvas-shell-active" : " research-canvas-shell-landing") : "";
  return <div className={`research-canvas-shell${viewClass}`}>
    {!guest && <SidebarSlot>
      <CanvasSidebarHistory items={canvases} current={view === "canvas" ? threadId : undefined}
        disabled={!ready || navigationLocked || !!conflict} loading={historyStatus === "loading"}
        failed={historyStatus === "failed"} hasMore={!!historyCursor} onMore={loadMore} onOpen={openCanvas} />
    </SidebarSlot>}
    {!guest && !opening && !(view === "canvas" && canvas) && <header className="research-canvas-top">
      <nav className="research-canvas-view-tabs" aria-label="리서치 캔버스 메뉴">
        <Button aria-current={view === "canvas" ? "page" : undefined} variant={view === "canvas" ? "secondary" : "ghost"} disabled={busy} onClick={backToCanvas}>내 캔버스</Button>
        <Button aria-current={view === "library" ? "page" : undefined} variant={view === "library" ? "secondary" : "ghost"} disabled={navigationLocked} onClick={openLibrary}><Library size={15} /> 라이브러리</Button>
        <Button className="research-canvas-new" variant="outline" aria-label="새 캔버스" title="새 캔버스" disabled={navigationLocked || !ready} onClick={startCanvas}><Plus size={15} /><span>새 캔버스</span></Button>
        <Button variant="ghost" size="icon" title="로그아웃" aria-label="로그아웃" disabled={running || savingState || sharing} onClick={logout}><LogOut /></Button>
      </nav>
    </header>}
    {view === "canvas" && loadError && <p role="alert" className="research-canvas-feedback research-canvas-error">{loadError}</p>}
    {error && <p role="alert" className="research-canvas-feedback research-canvas-error">{error}</p>}
    {view === "canvas" && conflict && <section className="research-canvas-feedback research-canvas-conflict" aria-labelledby="research-canvas-conflict-heading">
      <h2 id="research-canvas-conflict-heading">작업본 저장 충돌</h2>
      <p>편집한 내용을 복사한 뒤 서버 작업본을 불러올 수 있습니다.</p>
      {conflict.localTitles.length > 0 && <p>내가 바꾼 블록 · {conflict.localTitles.join(", ")}</p>}
      {conflict.serverTitles.length > 0 && <p>서버에서 바뀐 블록 · {conflict.serverTitles.join(", ")}</p>}
      <div className="research-canvas-block-actions">
        <Button variant="outline" disabled={syncing} onClick={() => void copyConflictedEdits()}>내 편집 복사</Button>
        <Button variant="outline" disabled={syncing} onClick={() => void discardConflictedCanvasState()}>편집을 버리고 서버 작업본 불러오기</Button>
      </div>
      {conflictCopy === "copied" && <p role="status">내 편집 내용을 복사했습니다.</p>}
      {conflictCopy === "manual" && <>
        <p role="status">클립보드에 접근할 수 없습니다. 아래 내용을 선택해 복사하세요.</p>
        <textarea readOnly rows={4} aria-label="내 편집 내용" value={conflict.localEdit} onFocus={event => event.target.select()} />
      </>}
    </section>}
    {view === "canvas" && loadFailed && <Button variant="outline" disabled={busy} onClick={() => void loadCanvas(requestedThread.current)}>캔버스 다시 불러오기</Button>}
    {(view === "library" || view === "published" && libraryPreview) && <ResearchCanvasLibrary active={view === "library"} owners={owners} onOwner={saveOwner} onOpen={openShare} onImport={importPublished} />}
    {view === "published" && (published ? <section className="research-canvas-workspace">
      <header className="research-canvas-document-header">
        <div className="research-canvas-document-identity">
          <p className="research-canvas-kicker">공유 캔버스 · 읽기 전용</p>
          <h1 ref={previewHeading} tabIndex={-1}>{published.title}</h1>
          {published.topic && <p>{published.topic}</p>}
          {publishedTicker && <p className="research-canvas-document-ticker"><span className="sr-only">연결 종목 </span>{publishedTicker}</p>}
        </div>
        <div className="research-canvas-document-controls research-canvas-block-actions">
          {libraryPreview?.id === published.id && <Button variant="outline" onClick={openLibrary}>라이브러리로 돌아가기</Button>}
          <Button variant="outline" onClick={() => window.print()}><ArrowDownToLine size={16} /> PDF / 인쇄</Button>
          {guest ? <a href={withBase("/research-canvas")}>게스트로 시작</a> : <Button disabled={sharing} onClick={() => {
            setSharing(true);
            void importShare(published.id).then(importPublished).catch(failure => setError(errorMessage(failure))).finally(() => setSharing(false));
          }}>내 캔버스로 가져오기</Button>}
        </div>
      </header>
      <ResearchCanvasGrid snapshot={published.snapshot} frozen />
    </section> : !error && <p role="status" className="research-canvas-feedback">공유 캔버스를 여는 중…</p>)}
    {opening && <CanvasOpening />}
    {view === "canvas" && !opening && (canvas ? <ResearchCanvasWorkbench canvas={canvasPane} chat={chatPane}
      activePane={activePane} onPaneChange={switchMobilePane}
      selectionActions={selectedBlocks.length > 0 && <div className="research-canvas-selection-actions" role="group" aria-label="블록 선택 작업">
        <span role="status">블록 {selectedBlocks.length}개 선택</span>
        <Button type="button" disabled={composerDisabled} onClick={() => askAboutSelection(selection.anchor ?? selected[selected.length - 1])}>질문하기</Button>
        <Button type="button" variant="outline" disabled={locked} onClick={() => {
          setSelection({ ids: [] });
          canvasPaneRef.current?.focus({ preventScroll: true });
        }}>전체 해제</Button>
      </div>} />
      : <ResearchCanvasHome composer={composer} savedPicker={savedPicker} disabled={composerDisabled} onFillQuestion={question => {
        setPrompt(question);
        questionInput.current?.focus();
      }} />)}
  </div>;
}
