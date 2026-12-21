import { useEffect, useLayoutEffect, useMemo, useRef, useState, type Dispatch, type FormEvent, type MutableRefObject, type SetStateAction } from "react";

import { withBase } from "@/shared/ui/intelligent-ui";
import { getShare, listOwnedShares, publishShare, type Owned, type Published, type ServerDraft } from "../api/research-canvas";
import { queryResultMetadata } from "../model/canvas-evidence";
import { projectCanvasPeriod } from "../model/canvas-period";
import { canvasInitialState, canvasTicker, pruneCanvasProgram } from "../model/canvas-program";
import { pruneCanvasPublication } from "../model/canvas-publication";
import { blockQueryContext, canvasQueryBlockers, currentCanvasQueryResults } from "../model/canvas-query-context";
import type { CanvasConflict } from "../model/canvas-save-conflict";
import { createResearchCanvas, type ResearchCanvas, type Snapshot } from "../model/research-canvas";
import { errorMessage, initializeDraft, setCanvasLocation, type DraftEdit, type Execution, type View } from "./canvas-page-helpers";

type SharingParams = {
  guest: boolean;
  view: View;
  setView: Dispatch<SetStateAction<View>>;
  canvas: ResearchCanvas | undefined;
  materialized: Snapshot | undefined;
  nativeData: Record<string, unknown>;
  queryFailures: ReadonlySet<string>;
  queriesReady: boolean;
  busy: boolean;
  readOnly: boolean;
  locked: boolean;
  navigationLocked: boolean;
  canvasRunning: boolean;
  saving: MutableRefObject<boolean>;
  pendingCanvasState: MutableRefObject<Record<string, unknown> | null>;
  conflict: CanvasConflict | undefined;
  canvasStateFailure: "retry" | "conflict" | undefined;
  retryEdit: DraftEdit | undefined;
  execution: MutableRefObject<Execution | null>;
  requestedThread: MutableRefObject<string | undefined>;
  canvasPaneRef: MutableRefObject<HTMLDivElement | null>;
  shareRequest: MutableRefObject<AbortController | null>;
  openCanvas: () => void;
  acceptDraft: (draft: ServerDraft, reset?: boolean) => void;
  setSyncing: Dispatch<SetStateAction<boolean>>;
  setError: Dispatch<SetStateAction<string>>;
};

export function useCanvasSharing({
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
  openCanvas,
  acceptDraft,
  setSyncing,
  setError,
}: SharingParams) {
  const [owners, setOwners] = useState<Owned[]>([]);
  const [published, setPublished] = useState<Published>();
  const [libraryPreview, setLibraryPreview] = useState<Published>();
  const previewHeading = useRef<HTMLHeadingElement>(null);
  const [sharing, setSharing] = useState(false);
  const [shareForm, setShareForm] = useState(false);
  const [shareTitle, setShareTitle] = useState("");
  const [shareTopic, setShareTopic] = useState("");
  const [listed, setListed] = useState(true);
  const [shareLink, setShareLink] = useState("");
  const [copyStatus, setCopyStatus] = useState("");
  const shareLinkInput = useRef<HTMLInputElement>(null);
  const shareTrigger = useRef<HTMLButtonElement>(null);
  const shareTitleInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (shareForm) shareTitleInput.current?.focus();
  }, [shareForm]);

  useEffect(() => {
    if (guest) return;
    function restoreLibraryNavigation() {
      const params = new URLSearchParams(window.location.search);
      if (params.get("view") === "library") {
        shareRequest.current?.abort();
        setView("library");
        setError("");
      } else if (libraryPreview && params.get("share") === libraryPreview.id) {
        setPublished(libraryPreview);
        setView("published");
        setError("");
      }
    }
    window.addEventListener("popstate", restoreLibraryNavigation);
    return () => window.removeEventListener("popstate", restoreLibraryNavigation);
  }, [guest, libraryPreview, setError, setView, shareRequest]);

  useLayoutEffect(() => {
    if (view === "published" && libraryPreview && libraryPreview.id === published?.id) {
      previewHeading.current?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }, [view, libraryPreview, published?.id]);

  useEffect(() => {
    if (guest) return;
    function restoreSession(event: PageTransitionEvent) {
      // A suspended tab may miss the logout notification.
      if (event.persisted) window.location.reload();
    }
    window.addEventListener("pageshow", restoreSession);
    const channel = new BroadcastChannel("research-canvas-session");
    let current: AbortController | undefined;
    function refreshOwners() {
      current?.abort();
      const controller = new AbortController();
      current = controller;
      void listOwnedShares(controller.signal).then(items => {
        if (!controller.signal.aborted) setOwners(items);
      }).catch(error => {
        if (!controller.signal.aborted) setError(errorMessage(error));
      });
    }
    if (view === "library") refreshOwners();
    channel.onmessage = ({ data }) => {
      if (data === "logout") window.location.replace(withBase("/research-canvas"));
      if (data === "shares" && view === "library") refreshOwners();
    };
    return () => {
      current?.abort();
      channel.close();
      window.removeEventListener("pageshow", restoreSession);
    };
  }, [guest, setError, view]);

  function loadInitialShare(shareId: string, signal: AbortSignal) {
    setView("published");
    shareRequest.current = new AbortController();
    const controller = shareRequest.current;
    signal.addEventListener("abort", () => controller.abort(), { once: true });
    void getShare(shareId, controller.signal).then(item => {
      if (!controller.signal.aborted) setPublished(item);
    }).catch(error => {
      if (!controller.signal.aborted) setError(errorMessage(error));
    }).finally(() => {
      if (shareRequest.current === controller) shareRequest.current = null;
    });
  }

  function resetShareDraft() {
    setShareForm(false);
    setShareLink("");
    setCopyStatus("");
  }

  function openShareForm(title: string) {
    if (shareForm) { shareTitleInput.current?.focus(); return; }
    setShareTitle(title.slice(0, 120));
    setShareTopic("");
    setListed(true);
    setShareForm(true);
  }

  function openShare(item: Published) {
    shareRequest.current?.abort();
    setError("");
    setPublished(item);
    setLibraryPreview(item);
    setView("published");
    const url = new URL(window.location.href);
    url.search = new URLSearchParams({ share: item.id }).toString();
    url.hash = "";
    history.pushState(null, "", url);
  }

  function openLibrary() {
    if (view === "published" && libraryPreview && libraryPreview.id === published?.id) {
      history.back();
      return;
    }
    if (view === "library" || navigationLocked || conflict || pendingCanvasState.current) return;
    if (canvasRunning) openCanvas();
    shareRequest.current?.abort();
    setView("library");
    setError("");
    const url = new URL(window.location.href);
    url.search = new URLSearchParams({ view: "library" }).toString();
    url.hash = "";
    history.replaceState(null, "", url);
  }

  async function importPublished(item: Published) {
    const snapshot = { ...item.snapshot, queryData: undefined, blocks: item.snapshot.blocks.map(({ data: _data, ...block }) => {
      void _data;
      return block;
    }) };
    if (saving.current || execution.current) return;
    saving.current = true;
    setSyncing(true);
    let draft: ServerDraft;
    try { draft = await initializeDraft(createResearchCanvas(snapshot, item.title)); }
    finally {
      saving.current = false;
      setSyncing(false);
    }
    openCanvas();
    acceptDraft(draft, true);
    requestedThread.current = draft.document.threadId;
    setCanvasLocation(draft.document);
  }

  function broadcast(event: "shares" | "logout") {
    const channel = new BroadcastChannel("research-canvas-session");
    channel.postMessage(event);
    channel.close();
  }

  function saveOwner(id: string, owner: Owned | null) {
    setOwners(current => [...current.filter(item => item.id !== id), ...(owner ? [owner] : [])]);
    broadcast("shares");
  }

  async function logout() {
    if (!window.confirm("로그아웃하면 이 게스트 계정의 캔버스에 다시 접근할 수 없습니다. 로그아웃할까요?")) return;
    try {
      const response = await fetch(withBase("/api/auth/logout"), { method: "POST" });
      if (!response.ok && response.status !== 401) throw new Error("로그아웃할 수 없습니다.");
      broadcast("logout");
      window.location.replace(withBase("/research-canvas"));
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  const publishedTicker = useMemo(() => published ? canvasTicker(published.snapshot, true) : "", [published]);
  const projection = useMemo(() => materialized?.program
    ? projectCanvasPeriod({ ...materialized, program: pruneCanvasProgram(materialized.program) }) : undefined, [materialized]);
  const publication = useMemo(() => {
    if (!projection?.snapshot.program) return undefined;
    const state = canvasInitialState(projection.snapshot, false);
    const queryData = currentCanvasQueryResults(projection.snapshot.program, state, nativeData);
    return queryData && { state, queryData };
  }, [projection, nativeData]);
  const allReady = !!materialized?.blocks.length && queriesReady && !!publication && !retryEdit;
  const queryBlockers = useMemo(() => projection && !publication
    ? canvasQueryBlockers(projection, canvasInitialState(projection.snapshot, false), nativeData, queryFailures)
    : undefined, [projection, publication, nativeData, queryFailures]);
  const outputBlockers = Array.from(queryBlockers?.values() ?? []);
  const outputWait = canvasStateFailure || retryEdit ? "작업본 저장 문제를 해결해 주세요."
    : busy ? "작업본을 불러오거나 저장하는 중입니다."
    : !materialized?.blocks.length ? "캔버스에 블록을 추가해 주세요."
    : !allReady && !outputBlockers.length ? "현재 조회 조건의 데이터가 준비되기를 기다리고 있습니다."
    : undefined;
  const showOutputStatus = !canvasRunning && !!(outputWait || outputBlockers.length || readOnly);

  function focusOutputBlock(id: string) {
    const block = canvasPaneRef.current?.querySelector<HTMLElement>(`[data-canvas-block="${CSS.escape(id)}"]`);
    block?.focus();
    block?.scrollIntoView({ block: "nearest" });
  }

  async function publish(event: FormEvent) {
    event.preventDefault();
    const title = shareTitle.trim();
    const topic = shareTopic.trim();
    if (!canvas || !materialized || !projection || !publication || locked || sharing || !allReady || !title) return;
    setSharing(true);
    setError("");
    try {
      const snapshot = { ...materialized, ...publication, blocks: materialized.blocks.map(block => {
        const active = blockQueryContext(block, projection.snapshot, publication.state, publication.queryData);
        const meta = queryResultMetadata(active && publication.queryData[active.key]);
        return {
          ...block, data: undefined, fetchedAt: active ? meta.fetchedAt : block.fetchedAt,
          source: active ? meta.source : block.source, sourceUrl: active ? meta.sourceUrl : block.sourceUrl,
          asOf: active ? meta.asOf : block.asOf,
          query: active?.query ?? block.query,
        };
      }) };
      const response = await publishShare(title, topic, listed, pruneCanvasPublication(snapshot));
      const owner = { title, topic, listed, imports: 0, updatedAt: new Date().toISOString(), ...response };
      saveOwner(owner.id, owner);
      setCopyStatus("");
      setShareLink(new URL(withBase(`/research-canvas?share=${encodeURIComponent(owner.id)}`), window.location.origin).href);
      setShareForm(false);
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setSharing(false); }
  }

  async function copyShareLink() {
    try {
      await navigator.clipboard.writeText(shareLink);
      setCopyStatus("공유 링크를 복사했습니다.");
    } catch {
      shareLinkInput.current?.focus();
      shareLinkInput.current?.select();
      setCopyStatus("공유 링크를 복사하지 못했습니다. 선택된 주소를 직접 복사하세요.");
    }
  }

  return {
    owners,
    published,
    setPublished,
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
    publication,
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
  };
}
