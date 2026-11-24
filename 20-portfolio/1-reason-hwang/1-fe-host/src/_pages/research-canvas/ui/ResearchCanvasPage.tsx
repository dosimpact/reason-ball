"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Client } from "@langchain/langgraph-sdk";
import { ArrowDownToLine, LayoutDashboard, Library, Plus, Redo2, Share2, Undo2 } from "lucide-react";
import type { Layout } from "react-grid-layout";

import { Button } from "@/shared/ui/button";
import { ResearchCanvasSymbolContext, withBase } from "@/shared/ui/intelligent-ui";
import { createThread, researchCanvasClient, getShare, importShare, publishShare, runResearchCanvas, searchSymbols, type Owned, type Published } from "../api/research-canvas";
import { appendBlocks, createResearchCanvas, linkedQuery, replaceSelected, snapshotResearchCanvas, type Block, type ResearchCanvas, type Draft, type Snapshot } from "../model/research-canvas";
import { readCanvases, readOwners, writeCanvases, writeOwners } from "../model/storage";
import { ResearchCanvasGrid } from "./ResearchCanvasGrid";
import { ResearchCanvasLibrary } from "./ResearchCanvasLibrary";
import "./research-canvas.css";

const starters = ["NVDA 최근 3개월 주가와 RSI를 보여줘", "AAPL 분기 매출을 표로 보여줘", "FRED 미국 기준금리 추이를 보여줘", "밸류에이션 가정을 바꾸는 폭포 차트를 만들어 줘"];
type View = "canvas" | "library" | "published";
type Data = Record<string, { value: unknown; ready: boolean; program: string; ticker: string; fetchedAt?: string }>;

function queryTicker(block: Block, ticker: string) {
  return block.linked !== false && block.query?.type !== "fred" ? ticker : "";
}
type Execution = { turnId: string; controller: AbortController; client: Client; thread?: string; run?: string; finishCreation?: () => void };

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "리서치 캔버스 요청에 실패했습니다.";
}

export function ResearchCanvasPage() {
  const [ready, setReady] = useState(false);
  const [canvases, setCanvases] = useState<ResearchCanvas[]>([]);
  const [canvas, setCanvas] = useState<ResearchCanvas>();
  const canvasRef = useRef(canvas);
  const canvasesRef = useRef(canvases);
  const [owners, setOwners] = useState<Owned[]>([]);
  const [view, setView] = useState<View>("canvas");
  const [published, setPublished] = useState<Published>();
  const [prompt, setPrompt] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [askSelected, setAskSelected] = useState(false);
  const chatLog = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const execution = useRef<Execution | null>(null);
  const past = useRef<Snapshot[]>([]);
  const future = useRef<Snapshot[]>([]);
  const [progress, setProgress] = useState<Block[]>();
  const [queryData, setQueryData] = useState<Data>({});
  const [sharing, setSharing] = useState(false);
  const [shareForm, setShareForm] = useState(false);
  const [shareTitle, setShareTitle] = useState("");
  const [shareTopic, setShareTopic] = useState("");
  const [listed, setListed] = useState(true);
  const [shareLink, setShareLink] = useState("");
  const [tickerInput, setTickerInput] = useState("");
  const [symbols, setSymbols] = useState<{ ticker: string; name: string }[]>([]);

  useEffect(() => {
    const local = readCanvases();
    canvasesRef.current = local;
    setCanvases(local);
    setOwners(readOwners());
    const url = new URL(window.location.href);
    const id = url.searchParams.get("id");
    const saved = id ? local.find(item => item.id === id) : local[0];
    canvasRef.current = saved;
    setCanvas(saved);
    const share = url.searchParams.get("share");
    const controller = new AbortController();
    if (share) {
      setView("published");
      void getShare(share, controller.signal).then(setPublished).catch(error => {
        if (!controller.signal.aborted) setError(errorMessage(error));
      });
    }
    setReady(true);
    return () => { controller.abort(); execution.current?.controller.abort(); };
  }, []);

  useEffect(() => {
    if (chatLog.current) chatLog.current.scrollTop = chatLog.current.scrollHeight;
  }, [canvas?.conversation, status, view]);

  useEffect(() => {
    if (!tickerInput.trim() || busy) { setSymbols([]); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void searchSymbols(tickerInput.trim(), controller.signal).then(setSymbols).catch(() => {
        if (!controller.signal.aborted) setSymbols([]);
      });
    }, 220);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [tickerInput, busy]);

  function persist(next: ResearchCanvas) {
    canvasRef.current = next;
    setCanvas(next);
    const updated = [next, ...canvasesRef.current.filter(item => item.id !== next.id)];
    canvasesRef.current = updated;
    setCanvases(updated);
    try { writeCanvases(updated); }
    catch { setError("브라우저 저장 공간에 캔버스를 저장할 수 없습니다."); }
  }

  function openCanvas(next?: ResearchCanvas) {
    canvasRef.current = next;
    setCanvas(next);
    setSelected([]);
    setAskSelected(false);
    setTickerInput("");
    setError("");
    setStatus("");
    setShareForm(false);
    setShareLink("");
    setQueryData({});
    setView("canvas");
    past.current = [];
    future.current = [];
    const url = new URL(window.location.href);
    url.search = "";
    url.hash = "";
    if (next) url.searchParams.set("id", next.id);
    history.replaceState(null, "", url);
  }

  function backToCanvas() {
    setView("canvas");
    setError("");
    const url = new URL(window.location.href);
    url.search = "";
    url.hash = "";
    if (canvasRef.current) url.searchParams.set("id", canvasRef.current.id);
    history.replaceState(null, "", url);
  }

  function apply(snapshot: Snapshot, baseline: Snapshot) {
    const current = canvasRef.current;
    if (!current) return;
    past.current = [...past.current.slice(-49), baseline];
    future.current = [];
    persist({ ...current, ...snapshot });
  }

  function edit(change: (current: ResearchCanvas) => Snapshot) {
    const current = canvasRef.current;
    if (!execution.current && current) apply(change(current), snapshotResearchCanvas(current));
  }

  function moveHistory(reverse: boolean) {
    const current = canvasRef.current;
    if (execution.current || !current) return;
    const source = reverse ? past : future;
    const destination = reverse ? future : past;
    const next = source.current.pop();
    if (!next) return;
    destination.current.push(snapshotResearchCanvas(current));
    setSelected([]);
    persist({ ...current, ...next });
  }

  function updateTicker(value: string) {
    const input = value.trim();
    const match = symbols.find(symbol => symbol.name.toLowerCase() === input.toLowerCase()) ?? (symbols.length === 1 ? symbols[0] : undefined);
    const ticker = (match?.ticker ?? input).toUpperCase();
    if (!/^[A-Z0-9.^=-]{1,24}$/.test(ticker)) { setError("검색 결과에서 종목을 선택하거나 티커를 입력하세요."); return; }
    if (ticker === canvasRef.current?.ticker) return;
    setTickerInput("");
    edit(current => ({ ...snapshotResearchCanvas(current), ticker }));
  }

  function patch(id: string, change: Partial<Block>, history = false) {
    const current = canvasRef.current;
    if (!current || execution.current) return;
    const entry = current.blocks.find(block => block.id === id);
    if (!entry || Object.entries(change).every(([key, value]) => JSON.stringify(entry[key as keyof Block]) === JSON.stringify(value))) return;
    const blocks = current.blocks.map(block => block.id === id ? { ...block, ...change } : block);
    if (history) apply({ ticker: current.ticker, blocks }, snapshotResearchCanvas(current));
    else persist({ ...current, blocks });
  }

  function saveLayouts(layout: Layout) {
    edit(current => ({
      ticker: current.ticker, blocks: current.blocks.map(block => {
        const position = layout.find(item => item.i === block.id);
        if (!position || block.pinned) return block;
        const { x, y, w, h } = position;
        return { ...block, layout: { x, y, w, h } };
      }),
    }));
  }

  function updateTurn(id: string, patch: Partial<ResearchCanvas["conversation"][number]>) {
    const current = canvasRef.current;
    if (!current) return;
    persist({ ...current, conversation: current.conversation.map(turn => turn.id === id ? { ...turn, ...patch } : turn) });
  }

  async function handleRun(question: string, quote?: { id: string; text: string }) {
    const text = question.trim();
    if (!text || execution.current) return;
    let current = canvasRef.current;
    if (!current) {
      current = createResearchCanvas(undefined, text.slice(0, 80));
      persist(current);
      openCanvas(current);
    }
    const blockIds = quote ? [quote.id] : selected.filter(id => current?.blocks.some(block => block.id === id));
    if (blockIds.length > 8) { setError("한 번에 최대 8개 블록을 선택할 수 있습니다."); return; }
    const before = snapshotResearchCanvas(current);
    const editing = blockIds.length > 0 && !quote && !askSelected;
    const answering = !!quote || (blockIds.length > 0 && askSelected);
    const evidence = before.blocks.map(block => {
      const { id, title, program, query, analysisAt } = block;
      const ticker = queryTicker(block, before.ticker);
      const available = queryData[id];
      const data = available?.ready && available.program === program && available.ticker === ticker ? available.value : undefined;
      const meta = data && typeof data === "object" ? data as { source?: string; sourceUrl?: string; source_url?: string; asOf?: string; as_of?: string } : {};
      return {
        id, title: title.slice(0, 160), program, analysisAt,
        query: query ? linkedQuery(query, ticker) : undefined,
        source: meta.source ?? block.source, sourceUrl: meta.sourceUrl ?? meta.source_url ?? block.sourceUrl,
        asOf: meta.asOf ?? meta.as_of ?? block.asOf,
      };
    });
    const canvasContext = evidence.map((block, index) => ({ ...block, ...before.blocks[index].layout }));
    const target = editing ? evidence.filter(block => blockIds.includes(block.id)) : undefined;
    const history = current.conversation.filter(turn => !turn.status || turn.status === "complete").slice(-4).flatMap(turn => [
      { role: "user" as const, text: turn.question.slice(0, 4000) },
      ...(turn.answer ? [{ role: "assistant" as const, text: turn.answer.slice(0, 4000) }] : []),
    ]);
    const turnId = crypto.randomUUID();
    current = { ...current, conversation: [...current.conversation, { id: turnId, question: text, status: "pending" }] };
    persist(current);
    const active: Execution = { turnId, controller: new AbortController(), client: researchCanvasClient(), thread: current.threadId };
    execution.current = active;
    setBusy(true);
    setStatus(editing ? "선택한 블록을 편집하고 있습니다…" : "리서치 캔버스 에이전트가 분석하고 있습니다…");
    setError("");
    setPrompt("");
    const added = new Map<string, Draft>();
    let capacityReached = false;
    if (!editing && !answering) active.finishCreation = () => {
      if (added.size) apply({ ...before, blocks: appendBlocks(before.blocks, [...added.values()]) }, before);
    };
    try {
      active.thread ??= await createThread(active.client, active.controller.signal);
      if (active.controller.signal.aborted) return;
      persist({ ...current, threadId: active.thread });
      const result = await runResearchCanvas({
        client: active.client, threadId: active.thread, question: text, ticker: before.ticker,
        blocks: target, quote, canvas: canvasContext, history,
        selectedIds: answering ? blockIds : undefined, contextMode: answering ? "answer" : "auto",
        signal: active.controller.signal,
        onStatus: message => { if (execution.current === active) setStatus(message); }, onRun: run => { active.run = run; },
        onBlock: block => {
          if (active.controller.signal.aborted || editing || answering || added.has(block.id)) return;
          if (added.size >= 24 - before.blocks.length) { capacityReached = true; return; }
          const assigned = { ...block, id: crypto.randomUUID() };
          added.set(block.id, assigned);
          setProgress(appendBlocks(before.blocks, [...added.values()]));
        },
      });
      if (active.controller.signal.aborted || !canvasRef.current) return;
      if (editing) {
        apply({ ...before, blocks: replaceSelected(before.blocks, blockIds, result.blocks) }, before);
      }
      active.finishCreation?.();
      updateTurn(turnId, {
        status: "complete",
        answer: result.answer || (editing ? "선택한 블록을 수정했습니다." : added.size ? "캔버스에 분석 블록을 추가했습니다." : "답변이 비어 있습니다."),
        ...(capacityReached ? { error: "캔버스에는 블록을 24개까지 추가할 수 있습니다." } : {}),
      });
      setStatus("");
    } catch (failure) {
      if (!active.controller.signal.aborted) {
        active.finishCreation?.();
        updateTurn(turnId, { status: "failed", error: errorMessage(failure) });
        setPrompt(text);
      }
      if (!active.controller.signal.aborted) setStatus("");
    } finally {
      if (execution.current === active) {
        execution.current = null;
        setProgress(undefined);
        setBusy(false);
      }
    }
  }

  function cancel() {
    const active = execution.current;
    if (!active) return;
    execution.current = null;
    active.controller.abort();
    active.finishCreation?.();
    if (active.thread && active.run) void active.client.runs.cancel(active.thread, active.run).catch(() => {});
    setProgress(undefined);
    setBusy(false);
    updateTurn(active.turnId, { status: "cancelled" });
    setStatus("");
  }

  function openShare(item: Published) {
    setPublished(item);
    setView("published");
    const url = new URL(window.location.href);
    url.search = new URLSearchParams({ share: item.id }).toString();
    url.hash = "";
    history.replaceState(null, "", url);
  }

  async function importPublished(item: Published) {
    const snapshot = { ...item.snapshot, blocks: item.snapshot.blocks.map(({ data: _data, ...block }) => {
      void _data;
      return block;
    }) };
    const next = createResearchCanvas(snapshot, item.title);
    next.threadId = await createThread(researchCanvasClient());
    persist(next);
    openCanvas(next);
  }

  function saveOwners(next: Owned[]) {
    setOwners(next);
    try { writeOwners(next); }
    catch { setError("이 브라우저에 발행 관리 권한을 저장할 수 없습니다."); }
  }

  const allReady = !!canvas?.blocks.length && canvas.blocks.every(block => {
    if (!block.query) return true;
    const available = queryData[block.id];
    return available?.ready && available.program === block.program && available.ticker === queryTicker(block, canvas.ticker);
  });

  async function publish(event: FormEvent) {
    event.preventDefault();
    if (!canvas || busy || sharing || !allReady) return;
    setSharing(true);
    setError("");
    try {
      const snapshot = { ticker: canvas.ticker, blocks: canvas.blocks.map(block => {
        const data = block.query ? queryData[block.id]?.value : undefined;
        const meta = data && typeof data === "object" ? data as { source?: string; sourceUrl?: string; source_url?: string; asOf?: string; as_of?: string } : {};
        return {
          ...block, data, fetchedAt: queryData[block.id]?.fetchedAt,
          source: meta.source ?? block.source, sourceUrl: meta.sourceUrl ?? meta.source_url ?? block.sourceUrl,
          asOf: meta.asOf ?? meta.as_of ?? block.asOf,
        };
      }) };
      const response = await publishShare(shareTitle.trim(), shareTopic.trim(), listed, snapshot);
      const owner = { title: shareTitle.trim(), topic: shareTopic.trim(), listed, imports: 0, updatedAt: new Date().toISOString(), ...response };
      saveOwners([...owners, owner]);
      setShareLink(new URL(withBase(`/research-canvas?share=${encodeURIComponent(owner.id)}`), window.location.origin).href);
      setShareForm(false);
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setSharing(false); }
  }

  function recordData(block: Block, data: unknown, ready: boolean) {
    const ticker = queryTicker(block, canvas?.ticker ?? "");
    setQueryData(previous => {
      const existing = previous[block.id];
      if (existing && existing.value === data && existing.ready === ready && existing.program === block.program && existing.ticker === ticker) return previous;
      return { ...previous, [block.id]: { value: data, ready, program: block.program, ticker, fetchedAt: ready ? new Date().toISOString() : undefined } };
    });
  }

  const visible = canvas && { ticker: canvas.ticker, blocks: progress ?? canvas.blocks };
  const selectedEditing = selected.length > 0 && !askSelected;
  const composer = <form className="research-canvas-composer" onSubmit={event => { event.preventDefault(); void handleRun(prompt); }}>
        <label htmlFor="research-canvas-question">{selected.length ? `선택한 블록 ${selected.length}개${askSelected ? "에 질문" : " 수정"}` : canvas ? "새 블록 추가 또는 질문" : "어떤 분석을 시작할까요?"}</label>
        <textarea id="research-canvas-question" value={prompt} rows={canvas ? 2 : 3} maxLength={4000} disabled={busy || !ready} onChange={event => setPrompt(event.target.value)} placeholder={selectedEditing ? "선택한 블록에 적용할 변경을 설명하세요." : canvas ? "캔버스에 대해 질문해 보세요." : starters[0]} />
        <div className="research-canvas-composer-footer">
          {selected.length > 0 && <>
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => setAskSelected(value => !value)}>{askSelected ? "선택 블록 편집" : "선택 블록에 질문"}</Button>
            <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => { setSelected([]); setAskSelected(false); }}>선택 해제</Button>
          </>}

          {busy ? <Button type="button" variant="outline" onClick={cancel}>취소</Button> : <Button type="submit" disabled={!ready || !prompt.trim()}>{selectedEditing ? "선택 블록 수정" : canvas ? "보내기" : "캔버스 만들기"}</Button>}
        </div>
      </form>;
  return <main className={`research-canvas-shell${view === "canvas" && canvas ? " research-canvas-shell-active" : ""}`}>
    <header className="research-canvas-top">
      <button type="button" className="research-canvas-brand" disabled={busy} onClick={backToCanvas}><LayoutDashboard size={18} /> 리서치 캔버스</button>
      <nav className="research-canvas-view-tabs" aria-label="리서치 캔버스 메뉴">
        <Button variant={view === "canvas" ? "secondary" : "ghost"} disabled={busy} onClick={backToCanvas}>내 캔버스</Button>
        <Button variant={view === "library" ? "secondary" : "ghost"} disabled={busy} onClick={() => { setView("library"); setError(""); }}><Library size={15} /> 라이브러리</Button>
        <Button variant="outline" disabled={busy || !ready} onClick={() => { openCanvas(); setPrompt(""); }}><Plus size={15} /> 새 캔버스</Button>
      </nav>
    </header>
    {error && <p role="alert" className="research-canvas-feedback research-canvas-error">{error}</p>}
    {view === "library" && <ResearchCanvasLibrary owners={owners} onOwners={saveOwners} onOpen={openShare} onImport={importPublished} />}
    {view === "published" && (published ? <section className="research-canvas-workspace">
      <header className="research-canvas-document-header">
        <div><p className="research-canvas-kicker">공유 캔버스 · 읽기 전용</p><h1>{published.title}</h1>{published.topic && <p>{published.topic}</p>}</div>
        <div className="research-canvas-block-actions">
          <Button variant="outline" onClick={() => window.print()}><ArrowDownToLine size={16} /> PDF / 인쇄</Button>
          <Button disabled={sharing} onClick={() => {
            setSharing(true);
            void importShare(published.id).then(importPublished).catch(failure => setError(errorMessage(failure))).finally(() => setSharing(false));
          }}>내 캔버스로 가져오기</Button>
        </div>
      </header>
      <ResearchCanvasGrid snapshot={published.snapshot} frozen />
    </section> : !error && <p role="status" className="research-canvas-feedback">공유 캔버스를 여는 중…</p>)}
    {view === "canvas" && <section className={canvas ? "research-canvas-workbench" : "research-canvas-home"}>
      <div className={canvas ? "research-canvas-pane" : undefined} id={canvas ? "research-canvas-workspace-pane" : undefined} role={canvas ? "region" : undefined} aria-label={canvas ? "분석 캔버스" : undefined}>
      {canvas ? <header className="research-canvas-document-header">
        <div><p className="research-canvas-kicker">리서치 캔버스</p><h1>{canvas.title}</h1></div>
        <div className="research-canvas-block-actions">
          <a className="research-canvas-mobile-jump" href="#research-canvas-chat">대화로 이동</a>
          <Button variant="outline" size="sm" disabled={busy || !past.current.length} onClick={() => moveHistory(true)}><Undo2 size={15} /> 되돌리기</Button>
          <Button variant="outline" size="sm" disabled={busy || !future.current.length} onClick={() => moveHistory(false)}><Redo2 size={15} /> 다시 실행</Button>
          <Button variant="outline" size="sm" disabled={busy || !allReady} onClick={() => window.print()}><ArrowDownToLine size={15} /> PDF / 인쇄</Button>
          <Button size="sm" disabled={busy || !allReady} onClick={() => { setShareTitle(canvas.title); setShareTopic(""); setListed(true); setShareForm(true); }}><Share2 size={15} /> 공유</Button>
        </div>
      </header> : <div className="research-canvas-home-copy">
        <p className="research-canvas-kicker">시장 리서치</p><h1>분석을 한 캔버스에서.</h1>
        <p>종목과 질문을 입력해 차트, 공시, 경제지표를 한 화면에 모으세요.</p>
      </div>}
      {canvases.length > 0 && <div className="research-canvas-saved">
        <label>저장된 캔버스 <select value={canvas?.id ?? ""} disabled={busy} onChange={event => openCanvas(canvases.find(item => item.id === event.target.value))}>
          <option value="">선택</option>{canvases.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
      </div>}
      {canvas && <form className="research-canvas-symbol" onSubmit={event => { event.preventDefault(); updateTicker(tickerInput); }}>
        <label>연결 종목<input list="research-canvas-symbols" value={tickerInput} placeholder={canvas.ticker || "종목명 또는 티커"} disabled={busy} onChange={event => setTickerInput(event.target.value)} /></label>
        <datalist id="research-canvas-symbols">{symbols.map(symbol => <option key={symbol.ticker} value={symbol.ticker}>{symbol.name}</option>)}</datalist>
        <Button type="submit" size="sm" variant="outline" disabled={busy || !tickerInput.trim()}>종목 적용</Button>
        {canvas.ticker && <span>현재 {canvas.ticker}</span>}
      </form>}
      {shareForm && <form className="research-canvas-publish" onSubmit={event => void publish(event)}>
        <h2>캔버스 공유</h2>
        <label>제목<input maxLength={120} required value={shareTitle} onChange={event => setShareTitle(event.target.value)} /></label>
        <label>주제<input maxLength={60} value={shareTopic} onChange={event => setShareTopic(event.target.value)} /></label>
        <label className="research-canvas-check"><input type="checkbox" checked={listed} onChange={event => setListed(event.target.checked)} /> 라이브러리에 공개</label>
        <p>현재 배치와 조회 결과가 읽기 전용으로 발행됩니다.</p>
        <div className="research-canvas-block-actions"><Button type="submit" disabled={sharing || !allReady}>발행</Button><Button type="button" variant="outline" onClick={() => setShareForm(false)}>취소</Button></div>
      </form>}
      {shareLink && <div role="status" className="research-canvas-share-link">
        <a href={shareLink} target="_blank" rel="noreferrer">공유 캔버스 열기</a>
        <input readOnly value={shareLink} aria-label="공유 링크" onFocus={event => event.target.select()} />
        <Button size="sm" variant="outline" onClick={() => void navigator.clipboard.writeText(shareLink).catch(() => {})}>링크 복사</Button>
      </div>}
      {visible && <ResearchCanvasSymbolContext.Provider value={{ ticker: canvas?.ticker ?? "", locked: busy, onTickerChange: updateTicker, search: searchSymbols }}>
        <ResearchCanvasGrid key={canvas?.id} snapshot={visible} busy={busy} selected={selected}
          onSelect={(id, multiple) => {
            if (execution.current) return;
            if (!selected.length) setAskSelected(false);
            setSelected(previous => multiple ? previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id] : [id]);
          }}
          onPatch={patch} onRemove={id => { edit(current => ({ ticker: current.ticker, blocks: current.blocks.filter(block => block.id !== id) })); setSelected(previous => previous.filter(item => item !== id)); }}
          onLayouts={saveLayouts} onData={(id, data, ready) => { const block = visible.blocks.find(item => item.id === id); if (block) recordData(block, data, ready); }}
          onQuote={quote => void handleRun(`선택한 문장을 이 블록의 근거와 연결해서 설명해 줘. “${quote.text}”`, quote)} />
      </ResearchCanvasSymbolContext.Provider>}
      {canvas && !visible?.blocks.length && <div className="research-canvas-empty">
        <LayoutDashboard size={28} aria-hidden="true" /><h2>캔버스</h2>
        <p>대화에서 만든 차트와 표가 여기에 표시됩니다.</p>
      </div>}
      </div>
      {canvas ? <aside id="research-canvas-chat" className="research-canvas-chat-pane" aria-labelledby="research-canvas-chat-heading">
        <header className="research-canvas-chat-heading">
          <h2 id="research-canvas-chat-heading">분석 대화</h2>
          <span>{selected.length ? `선택 블록 ${selected.length}개` : "전체 캔버스"}</span>
          <a className="research-canvas-mobile-jump" href="#research-canvas-workspace-pane">캔버스로 이동</a>
        </header>
        <div className="research-canvas-chat-log" role="log" aria-label="질문 및 답변" ref={chatLog}>
          {canvas.conversation.length ? canvas.conversation.map((turn, index) => <div className="research-canvas-chat-turn" key={turn.id ?? index}>
            <p className="research-canvas-chat-question"><span className="sr-only">질문 </span>{turn.question}</p>
            {turn.answer && <p className="research-canvas-chat-answer"><span className="sr-only">답변 </span>{turn.answer}</p>}
            {turn.status === "pending" && <p role="status" className="research-canvas-chat-status">{busy ? status || "분석 중…" : "실행 결과를 받지 못했습니다."}</p>}
            {turn.error && <p role="alert" className="research-canvas-chat-status research-canvas-error">{turn.error}</p>}
            {turn.status === "cancelled" && <p className="research-canvas-chat-status">실행을 취소했습니다.</p>}
          </div>) : <div className="research-canvas-chat-empty">
            <p>캔버스에 대해 질문하거나 새 분석을 요청하세요.</p>
          </div>}
        </div>
        {composer}
      </aside> : <>
        {composer}
        <div className="research-canvas-starters" aria-label="분석 예시">{starters.map(item => <Button key={item} variant="outline" disabled={!ready} onClick={() => void handleRun(item)}>{item}</Button>)}</div>
      </>}
    </section>}
  </main>;
}
