"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Client } from "@langchain/langgraph-sdk";
import { ArrowDownToLine, LayoutDashboard, Library, Plus, Redo2, Share2, Undo2 } from "lucide-react";
import type { Layout } from "react-grid-layout";

import { Button } from "@/shared/ui/button";
import { DeskSymbolContext, withBase } from "@/shared/ui/intelligent-ui";
import { createThread, deskClient, getShare, importShare, publishShare, runDesk, searchSymbols, type Owned, type Published } from "../api/desk";
import { appendBlocks, createDesk, linkedQuery, replaceSelected, snapshotDesk, type Block, type Desk, type Draft, type Snapshot } from "../model/desk";
import { readDesks, readOwners, writeDesks, writeOwners } from "../model/storage";
import { DeskGrid } from "./DeskGrid";
import { DeskLibrary } from "./DeskLibrary";
import "./desk.css";

const starters = ["NVDA 최근 3개월 주가와 RSI를 보여줘", "AAPL 분기 매출을 표로 보여줘", "FRED 미국 기준금리 추이를 보여줘", "밸류에이션 가정을 바꾸는 폭포 차트를 만들어 줘"];
type View = "desk" | "library" | "published";
type Data = Record<string, { value: unknown; ready: boolean; program: string; ticker: string; fetchedAt?: string }>;

function queryTicker(block: Block, ticker: string) {
  return block.linked !== false && block.query?.type !== "fred" ? ticker : "";
}
type Execution = { controller: AbortController; client: Client; thread?: string; run?: string; finishCreation?: () => void };

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Desk 요청에 실패했습니다.";
}

export function DeskPage() {
  const [ready, setReady] = useState(false);
  const [desks, setDesks] = useState<Desk[]>([]);
  const [desk, setDesk] = useState<Desk>();
  const deskRef = useRef(desk);
  const desksRef = useRef(desks);
  const [owners, setOwners] = useState<Owned[]>([]);
  const [view, setView] = useState<View>("desk");
  const [published, setPublished] = useState<Published>();
  const [prompt, setPrompt] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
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
    const local = readDesks();
    desksRef.current = local;
    setDesks(local);
    setOwners(readOwners());
    const url = new URL(window.location.href);
    const id = url.searchParams.get("id");
    const saved = id ? local.find(item => item.id === id) : local[0];
    deskRef.current = saved;
    setDesk(saved);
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
    if (!tickerInput.trim() || busy) { setSymbols([]); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void searchSymbols(tickerInput.trim(), controller.signal).then(setSymbols).catch(() => {
        if (!controller.signal.aborted) setSymbols([]);
      });
    }, 220);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [tickerInput, busy]);

  function persist(next: Desk) {
    deskRef.current = next;
    setDesk(next);
    const updated = [next, ...desksRef.current.filter(item => item.id !== next.id)];
    desksRef.current = updated;
    setDesks(updated);
    try { writeDesks(updated); }
    catch { setError("브라우저 저장 공간에 Desk를 저장할 수 없습니다."); }
  }

  function findDesk(next?: Desk) {
    deskRef.current = next;
    setDesk(next);
    setSelected([]);
    setTickerInput("");
    setError("");
    setStatus("");
    setShareForm(false);
    setShareLink("");
    setQueryData({});
    setView("desk");
    past.current = [];
    future.current = [];
    const url = new URL(window.location.href);
    url.search = "";
    if (next) url.searchParams.set("id", next.id);
    history.replaceState(null, "", url);
  }

  function backToDesk() {
    setView("desk");
    setError("");
    const url = new URL(window.location.href);
    url.search = "";
    if (deskRef.current) url.searchParams.set("id", deskRef.current.id);
    history.replaceState(null, "", url);
  }

  function apply(snapshot: Snapshot, baseline: Snapshot) {
    const current = deskRef.current;
    if (!current) return;
    past.current = [...past.current.slice(-49), baseline];
    future.current = [];
    persist({ ...current, ...snapshot });
  }

  function edit(change: (current: Desk) => Snapshot) {
    const current = deskRef.current;
    if (!execution.current && current) apply(change(current), snapshotDesk(current));
  }

  function moveHistory(reverse: boolean) {
    const current = deskRef.current;
    if (execution.current || !current) return;
    const source = reverse ? past : future;
    const destination = reverse ? future : past;
    const next = source.current.pop();
    if (!next) return;
    destination.current.push(snapshotDesk(current));
    setSelected([]);
    persist({ ...current, ...next });
  }

  function updateTicker(value: string) {
    const input = value.trim();
    const match = symbols.find(symbol => symbol.name.toLowerCase() === input.toLowerCase()) ?? (symbols.length === 1 ? symbols[0] : undefined);
    const ticker = (match?.ticker ?? input).toUpperCase();
    if (!/^[A-Z0-9.^=-]{1,24}$/.test(ticker)) { setError("검색 결과에서 종목을 선택하거나 티커를 입력하세요."); return; }
    if (ticker === deskRef.current?.ticker) return;
    setTickerInput("");
    edit(current => ({ ...snapshotDesk(current), ticker }));
  }

  function patch(id: string, change: Partial<Block>, history = false) {
    const current = deskRef.current;
    if (!current || execution.current) return;
    const entry = current.blocks.find(block => block.id === id);
    if (!entry || Object.entries(change).every(([key, value]) => JSON.stringify(entry[key as keyof Block]) === JSON.stringify(value))) return;
    const blocks = current.blocks.map(block => block.id === id ? { ...block, ...change } : block);
    if (history) apply({ ticker: current.ticker, blocks }, snapshotDesk(current));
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

  async function handleRun(question: string, quote?: { id: string; text: string }) {
    const text = question.trim();
    if (!text || execution.current) return;
    let current = deskRef.current;
    if (!current) {
      current = createDesk(undefined, text.slice(0, 80));
      persist(current);
      findDesk(current);
    }
    const blockIds = quote ? [quote.id] : selected.filter(id => current?.blocks.some(block => block.id === id));
    if (blockIds.length > 8) { setError("한 번에 최대 8개 블록을 수정할 수 있습니다."); return; }
    const activeDeskTicker = current.ticker;
    const target = current.blocks.filter(block => blockIds.includes(block.id)).map(block => {
      const { id, title, program, query, source, sourceUrl, asOf, analysisAt } = block;
      return { id, title, program, query: query ? linkedQuery(query, queryTicker(block, activeDeskTicker)) : undefined, source, sourceUrl, asOf, analysisAt };
    });
    if (!target.length && current.blocks.length >= 24) { setError("Desk에는 블록을 최대 24개까지 추가할 수 있습니다."); return; }
    const before = snapshotDesk(current);
    const active: Execution = { controller: new AbortController(), client: deskClient(), thread: current.threadId };
    execution.current = active;
    setBusy(true);
    setStatus(target.length && !quote ? "선택한 블록을 편집하고 있습니다…" : "Desk 에이전트가 분석하고 있습니다…");
    setError("");
    setPrompt("");
    const added = new Map<string, Draft>();
    if (!target.length) active.finishCreation = () => {
      if (added.size) apply({ ...before, blocks: appendBlocks(before.blocks, [...added.values()]) }, before);
    };
    try {
      active.thread ??= await createThread(active.client, active.controller.signal);
      if (active.controller.signal.aborted) return;
      persist({ ...current, threadId: active.thread });
      const result = await runDesk({
        client: active.client, threadId: active.thread, question: text, ticker: before.ticker,
        ...(target.length ? { blocks: target } : {}), quote, signal: active.controller.signal,
        onStatus: message => { if (execution.current === active) setStatus(message); }, onRun: run => { active.run = run; },
        onBlock: block => {
          if (active.controller.signal.aborted || target.length || added.size >= 24 - before.blocks.length) return;
          if (added.has(block.id)) return;
          const assigned = { ...block, id: crypto.randomUUID() };
          added.set(block.id, assigned);
          setProgress(appendBlocks(before.blocks, [...added.values()]));
        },
      });
      if (active.controller.signal.aborted || !deskRef.current) return;
      if (target.length && !quote) {
        apply({ ...before, blocks: replaceSelected(before.blocks, blockIds, result.blocks) }, before);
      }
      active.finishCreation?.();
      persist({ ...deskRef.current, conversation: [...deskRef.current.conversation, { question: text, answer: result.answer }] });
      setStatus(quote ? "답변이 준비되었습니다." : "Desk가 업데이트되었습니다.");
    } catch (failure) {
      if (!active.controller.signal.aborted) {
        active.finishCreation?.();
        setError(errorMessage(failure));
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
    setStatus("실행을 취소했습니다.");
  }

  function openShare(item: Published) {
    setPublished(item);
    setView("published");
    const url = new URL(window.location.href);
    url.search = new URLSearchParams({ share: item.id }).toString();
    history.replaceState(null, "", url);
  }

  async function importPublished(item: Published) {
    const snapshot = { ...item.snapshot, blocks: item.snapshot.blocks.map(({ data: _data, ...block }) => {
      void _data;
      return block;
    }) };
    const next = createDesk(snapshot, item.title);
    next.threadId = await createThread(deskClient());
    persist(next);
    findDesk(next);
  }

  function saveOwners(next: Owned[]) {
    setOwners(next);
    try { writeOwners(next); }
    catch { setError("이 브라우저에 발행 관리 권한을 저장할 수 없습니다."); }
  }

  const allReady = !!desk?.blocks.length && desk.blocks.every(block => {
    if (!block.query) return true;
    const available = queryData[block.id];
    return available?.ready && available.program === block.program && available.ticker === queryTicker(block, desk.ticker);
  });

  async function publish(event: FormEvent) {
    event.preventDefault();
    if (!desk || busy || sharing || !allReady) return;
    setSharing(true);
    setError("");
    try {
      const snapshot = { ticker: desk.ticker, blocks: desk.blocks.map(block => {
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
      setShareLink(new URL(withBase(`/desk?share=${encodeURIComponent(owner.id)}`), window.location.origin).href);
      setShareForm(false);
    } catch (failure) { setError(errorMessage(failure)); }
    finally { setSharing(false); }
  }

  function recordData(block: Block, data: unknown, ready: boolean) {
    const ticker = queryTicker(block, desk?.ticker ?? "");
    setQueryData(previous => {
      const existing = previous[block.id];
      if (existing && existing.value === data && existing.ready === ready && existing.program === block.program && existing.ticker === ticker) return previous;
      return { ...previous, [block.id]: { value: data, ready, program: block.program, ticker, fetchedAt: ready ? new Date().toISOString() : undefined } };
    });
  }

  const visible = desk && { ticker: desk.ticker, blocks: progress ?? desk.blocks };
  return <main className="desk-shell">
    <header className="desk-top">
      <button type="button" className="desk-brand" disabled={busy} onClick={backToDesk}><LayoutDashboard size={18} /> Desk</button>
      <nav className="desk-view-tabs" aria-label="Desk 메뉴">
        <Button variant={view === "desk" ? "secondary" : "ghost"} disabled={busy} onClick={backToDesk}>내 Desk</Button>
        <Button variant={view === "library" ? "secondary" : "ghost"} disabled={busy} onClick={() => { setView("library"); setError(""); }}><Library size={15} /> 라이브러리</Button>
        <Button variant="outline" disabled={busy || !ready} onClick={() => { findDesk(); setPrompt(""); }}><Plus size={15} /> 새 Desk</Button>
      </nav>
    </header>
    {error && <p role="alert" className="desk-feedback desk-error">{error}</p>}
    {view === "library" && <DeskLibrary owners={owners} onOwners={saveOwners} onOpen={openShare} onImport={importPublished} />}
    {view === "published" && (published ? <section className="desk-workspace">
      <header className="desk-document-header">
        <div><p className="desk-kicker">공유 Desk · 읽기 전용</p><h1>{published.title}</h1>{published.topic && <p>{published.topic}</p>}</div>
        <div className="desk-block-actions">
          <Button variant="outline" onClick={() => window.print()}><ArrowDownToLine size={16} /> PDF / 인쇄</Button>
          <Button disabled={sharing} onClick={() => {
            setSharing(true);
            void importShare(published.id).then(importPublished).catch(failure => setError(errorMessage(failure))).finally(() => setSharing(false));
          }}>내 Desk로 가져오기</Button>
        </div>
      </header>
      <DeskGrid snapshot={published.snapshot} frozen />
    </section> : !error && <p role="status" className="desk-feedback">공유 Desk를 여는 중…</p>)}
    {view === "desk" && <section className={desk ? "desk-workspace" : "desk-home"}>
      {desk ? <header className="desk-document-header">
        <div><p className="desk-kicker">분석 Desk</p><h1>{desk.title}</h1></div>
        <div className="desk-block-actions">
          <Button variant="outline" size="sm" disabled={busy || !past.current.length} onClick={() => moveHistory(true)}><Undo2 size={15} /> 되돌리기</Button>
          <Button variant="outline" size="sm" disabled={busy || !future.current.length} onClick={() => moveHistory(false)}><Redo2 size={15} /> 다시 실행</Button>
          <Button variant="outline" size="sm" disabled={busy || !allReady} onClick={() => window.print()}><ArrowDownToLine size={15} /> PDF / 인쇄</Button>
          <Button size="sm" disabled={busy || !allReady} onClick={() => { setShareTitle(desk.title); setShareTopic(""); setListed(true); setShareForm(true); }}><Share2 size={15} /> 공유</Button>
        </div>
      </header> : <div className="desk-home-copy">
        <p className="desk-kicker">시장 리서치</p><h1>분석을 한 Desk에서.</h1>
        <p>종목과 질문을 입력해 차트, 공시, 경제지표를 한 화면에 모으세요.</p>
      </div>}
      {desks.length > 0 && <div className="desk-saved">
        <label>저장된 Desk <select value={desk?.id ?? ""} disabled={busy} onChange={event => findDesk(desks.find(item => item.id === event.target.value))}>
          <option value="">선택</option>{desks.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
      </div>}
      {desk && <form className="desk-symbol" onSubmit={event => { event.preventDefault(); updateTicker(tickerInput); }}>
        <label>연결 종목<input list="desk-symbols" value={tickerInput} placeholder={desk.ticker || "종목명 또는 티커"} disabled={busy} onChange={event => setTickerInput(event.target.value)} /></label>
        <datalist id="desk-symbols">{symbols.map(symbol => <option key={symbol.ticker} value={symbol.ticker}>{symbol.name}</option>)}</datalist>
        <Button type="submit" size="sm" variant="outline" disabled={busy || !tickerInput.trim()}>종목 적용</Button>
        {desk.ticker && <span>현재 {desk.ticker}</span>}
      </form>}
      <form className="desk-composer" onSubmit={event => { event.preventDefault(); void handleRun(prompt); }}>
        <label htmlFor="desk-question">{selected.length ? `선택한 블록 ${selected.length}개 수정` : desk ? "새 블록 추가 또는 질문" : "어떤 분석을 시작할까요?"}</label>
        <textarea id="desk-question" value={prompt} rows={desk ? 2 : 3} maxLength={4000} disabled={busy || !ready} onChange={event => setPrompt(event.target.value)} placeholder={selected.length ? "선택한 블록에 적용할 변경을 설명하세요." : starters[0]} />
        <div className="desk-composer-footer">
          {selected.length > 0 && <Button type="button" variant="ghost" disabled={busy} onClick={() => setSelected([])}>선택 해제</Button>}
          {status && <span role="status">{status}</span>}
          {busy ? <Button type="button" variant="outline" onClick={cancel}>취소</Button> : <Button type="submit" disabled={!ready || !prompt.trim()}>{selected.length ? "선택 블록 수정" : desk ? "보내기" : "Desk 만들기"}</Button>}
        </div>
      </form>
      {!desk && <div className="desk-starters" aria-label="분석 예시">{starters.map(item => <Button key={item} variant="outline" disabled={!ready} onClick={() => void handleRun(item)}>{item}</Button>)}</div>}
      {shareForm && <form className="desk-publish" onSubmit={event => void publish(event)}>
        <h2>Desk 공유</h2>
        <label>제목<input maxLength={120} required value={shareTitle} onChange={event => setShareTitle(event.target.value)} /></label>
        <label>주제<input maxLength={60} value={shareTopic} onChange={event => setShareTopic(event.target.value)} /></label>
        <label className="desk-check"><input type="checkbox" checked={listed} onChange={event => setListed(event.target.checked)} /> 라이브러리에 공개</label>
        <p>현재 배치와 조회 결과가 읽기 전용으로 발행됩니다.</p>
        <div className="desk-block-actions"><Button type="submit" disabled={sharing || !allReady}>발행</Button><Button type="button" variant="outline" onClick={() => setShareForm(false)}>취소</Button></div>
      </form>}
      {shareLink && <div role="status" className="desk-share-link">
        <a href={shareLink} target="_blank" rel="noreferrer">공유 Desk 열기</a>
        <input readOnly value={shareLink} aria-label="공유 링크" onFocus={event => event.target.select()} />
        <Button size="sm" variant="outline" onClick={() => void navigator.clipboard.writeText(shareLink).catch(() => {})}>링크 복사</Button>
      </div>}
      {visible && <DeskSymbolContext.Provider value={{ ticker: desk?.ticker ?? "", locked: busy, onTickerChange: updateTicker, search: searchSymbols }}>
        <DeskGrid key={desk?.id} snapshot={visible} busy={busy} selected={selected}
          onSelect={(id, multiple) => { if (!execution.current) setSelected(previous => multiple ? previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id] : [id]); }}
          onPatch={patch} onRemove={id => { edit(current => ({ ticker: current.ticker, blocks: current.blocks.filter(block => block.id !== id) })); setSelected(previous => previous.filter(item => item !== id)); }}
          onLayouts={saveLayouts} onData={(id, data, ready) => { const block = visible.blocks.find(item => item.id === id); if (block) recordData(block, data, ready); }}
          onQuote={quote => void handleRun(`선택한 문장을 이 블록의 근거와 연결해서 설명해 줘. “${quote.text}”`, quote)} />
      </DeskSymbolContext.Provider>}
      {!!desk?.conversation.length && <details className="desk-conversation" open={desk.conversation.some(turn => turn.answer)}>
        <summary>분석 대화</summary>
        {desk.conversation.map((turn, index) => <div key={index}><p><strong>질문</strong> {turn.question}</p>{turn.answer && <p><strong>답변</strong> {turn.answer}</p>}</div>)}
      </details>}
    </section>}
  </main>;
}
