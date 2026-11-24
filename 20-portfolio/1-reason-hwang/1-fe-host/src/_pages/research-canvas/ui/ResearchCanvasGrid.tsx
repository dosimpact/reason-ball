"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import ReactGridLayout, { noCompactor, useContainerWidth, type Layout } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";

import { Button } from "@/shared/ui/button";
import { OutputView, withBase } from "@/shared/ui/intelligent-ui";
import { researchCanvasQuery, linkedQuery, type Block, type Snapshot } from "../model/research-canvas";
import { researchCanvasCatalogEndpoint, fetchResearchCanvasData } from "../api/research-canvas";

type Props = {
  snapshot: Snapshot;
  busy?: boolean;
  frozen?: boolean;
  selected?: string[];
  onSelect?: (id: string, multiple: boolean) => void;
  onPatch?: (id: string, patch: Partial<Block>, history?: boolean) => void;
  onRemove?: (id: string) => void;
  onLayouts?: (layout: Layout) => void;
  onData?: (id: string, data: unknown, ready: boolean) => void;
  onQuote?: (quote: { id: string; text: string }) => void;
};

function Panel({ block, ticker, frozen, busy, onPatch, onData }: Pick<Props, "frozen" | "busy" | "onPatch" | "onData"> & { block: Block; ticker: string }) {
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState("");
  const [fetchedAt, setFetchedAt] = useState<string>();
  const cache = useRef<string | null>(null);
  const load = useRef<Promise<unknown> | null>(null);
  const active = useRef(true);
  const notify = useRef(onData);
  notify.current = onData;
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  const query = useMemo(() => block.query ? linkedQuery(block.query, ticker) : undefined, [block.query, ticker]);
  const adapters = useMemo(() => {
    async function getData(args: Record<string, unknown>, type: "price" | "sec" | "fred") {
      if (frozen) return block.data ?? { bars: [], rows: [], error: "발행 시 저장된 데이터가 없습니다." };
      if (!query || query.type !== type) return { bars: [], rows: [], error: "이 블록의 조회 설정이 유효하지 않습니다." };
      const parsed = researchCanvasQuery.safeParse({ ...query, ...args, type, ...(type !== "fred" && ticker ? { ticker } : {}) });
      const target = parsed.success ? parsed.data : query;
      const key = JSON.stringify(target);
      const update = notify.current;
      update?.(block.id, undefined, false);
      if (active.current) setError("");
      if (cache.current !== key || !load.current) {
        cache.current = key;
        load.current = fetchResearchCanvasData(target);
      }
      const request = load.current;
      try {
        const value = await request;
        if (active.current && load.current === request) {
          setFetchedAt(new Date().toISOString());
          notify.current?.(block.id, value, true);
        }
        return value;
      } catch (failure) {
        const message = failure instanceof Error ? failure.message : "데이터 조회에 실패했습니다.";
        if (active.current && load.current === request) {
          load.current = null;
          setError(message);
        }
        return { bars: [], rows: [], error: message };
      } finally {
        if (load.current === request) load.current = null;
      }
    }

    const querySec = (args: Record<string, unknown>) => getData(args, "sec");
    const queryFred = (args: Record<string, unknown>) => getData(args, "fred");
    return {
      technical_analysis_chart: (args: Record<string, unknown>) => getData(args, "price"),
      research_canvas_sec: querySec,
      research_canvas_fred: queryFred,
      // Published and browser-stored OpenUI programs retain their original tool names.
      desk_sec: querySec,
      desk_fred: queryFred,
      technical_analysis_catalog: async () => {
        if (frozen) return null;
        const response = await fetch(withBase(researchCanvasCatalogEndpoint));
        if (!response.ok) throw new Error("지표 목록 조회에 실패했습니다.");
        return response.json();
      },
    };
  }, [block.data, block.id, frozen, query, ticker]);

  const initial = useMemo(() => ({ ...block.state, ...(query && query.type !== "fred" ? { $ticker: query.ticker } : {}) }), [block.state, query]);
  return <div className="research-canvas-panel-body">
    {!frozen && query && <div className="research-canvas-data-actions">
      <span>{query.type === "fred" ? query.series : query.ticker}{fetchedAt && ` · 조회 시각 ${new Date(fetchedAt).toLocaleString("ko-KR")}`}</span>
      <Button size="xs" variant="outline" disabled={busy} onClick={() => {
        load.current = null;
        setRetry(value => value + 1);
      }}>데이터 새로고침</Button>
    </div>}
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    <fieldset disabled={busy || frozen} inert={busy || undefined}>
      <OutputView key={`${retry}:${block.program}:${ticker}`} program={block.program} tools={adapters} readOnly={frozen || busy}
        initialState={initial} onStateUpdate={state => { if (!busy && !frozen) onPatch?.(block.id, { state }); }} />
    </fieldset>
  </div>;
}

export function ResearchCanvasGrid({ snapshot, busy, frozen, selected = [], onSelect, onPatch, onRemove, onLayouts, onData, onQuote }: Props) {
  const { width, mounted, containerRef } = useContainerWidth();
  const narrow = width < 670;
  const [quote, setQuote] = useState<{ id: string; text: string } | null>(null);
  const [gesture, setGesture] = useState(0);
  const dragging = useRef(false);

  useEffect(() => {
    function cancel(event: KeyboardEvent) {
      if (event.key !== "Escape" || !dragging.current) return;
      dragging.current = false;
      setGesture(value => value + 1);
    }
    document.addEventListener("keydown", cancel);
    return () => document.removeEventListener("keydown", cancel);
  }, []);

  function saveLayout(next: Layout) {
    if (dragging.current && !busy && !frozen && !narrow) onLayouts?.(next);
    dragging.current = false;
  }

  const ordered = [...snapshot.blocks].sort((a, b) => a.layout.y - b.layout.y || a.layout.x - b.layout.x);
  return <div ref={containerRef} className="research-canvas-grid" data-narrow={narrow}>
    {mounted && <ReactGridLayout key={gesture} width={width} layout={ordered.map(block => ({
      i: block.id, ...block.layout, minW: 4, minH: 4, maxH: 40, static: frozen || block.pinned,
    }))} gridConfig={{ cols: 24, rowHeight: 28, margin: [12, 12], containerPadding: [0, 0] }}
      compactor={noCompactor} dragConfig={{ enabled: !busy && !frozen && !narrow, handle: ".research-canvas-drag" }}
      resizeConfig={{ enabled: !busy && !frozen && !narrow, handles: ["se"] }}
      onDragStart={() => { dragging.current = true; }} onResizeStart={() => { dragging.current = true; }}
      onDragStop={saveLayout} onResizeStop={saveLayout}>
      {ordered.map(block => <article key={block.id} className="research-canvas-block" data-selected={selected.includes(block.id)} onClick={event => {
        if (!(event.target instanceof Element) || event.target.closest("input, select, button, a, summary, textarea")) return;
        if (!window.getSelection()?.toString()) onSelect?.(block.id, event.shiftKey);
      }}>
        <div className="research-canvas-block-header">
          {!frozen && <button type="button" className="research-canvas-drag" aria-label={`${block.title} 이동`} disabled={busy || narrow || block.pinned}>⋮⋮</button>}
          {frozen ? <h3>{block.title}</h3> : <button type="button" className="research-canvas-select" disabled={busy} aria-pressed={selected.includes(block.id)}
            onClick={event => onSelect?.(block.id, event.shiftKey)}>{block.title}</button>}
          {!frozen && <div className="research-canvas-block-actions">
            <Button variant="ghost" size="xs" disabled={busy} onClick={() => onPatch?.(block.id, { pinned: !block.pinned }, true)}>{block.pinned ? "고정 해제" : "고정"}</Button>
            <Button variant="ghost" size="xs" disabled={busy} aria-label={`${block.title} 삭제`} onClick={() => onRemove?.(block.id)}>×</Button>
          </div>}
        </div>
        {!block.query && (block.source || block.asOf) && <p className="research-canvas-source">{[block.source, block.asOf && `기준일 ${block.asOf}`].filter(Boolean).join(" · ")}</p>}
        {(block.analysisAt || block.fetchedAt || block.sourceUrl) && <p className="research-canvas-source">
          {block.analysisAt && <span>분석 시각 {new Date(block.analysisAt).toLocaleString("ko-KR")}</span>}
          {block.fetchedAt && <span>조회 시각 {new Date(block.fetchedAt).toLocaleString("ko-KR")}</span>}
          {block.sourceUrl && <a className="underline" target="_blank" rel="noreferrer" href={block.sourceUrl}>{block.source ?? "데이터 출처"}</a>}
        </p>}
        {!frozen && quote?.id === block.id && <div className="research-canvas-quote">
          <span>“{quote.text.slice(0, 100)}”</span>
          <Button disabled={busy} variant="outline" size="xs" onClick={() => { onQuote?.(quote); setQuote(null); }}>인용하여 질문</Button>
        </div>}
        <div className="research-canvas-block-content" onMouseUp={event => {
          if (busy || frozen) return;
          const selection = window.getSelection();
          if (selection?.anchorNode && selection.focusNode && event.currentTarget.contains(selection.anchorNode) && event.currentTarget.contains(selection.focusNode)) {
            const quoted = selection.toString().trim().slice(0, 2000);
            setQuote(quoted ? { id: block.id, text: quoted } : null);
          }
        }}>
          {!frozen && block.query && block.query.type !== "fred" && <label className="research-canvas-source">
            <span>캔버스 종목과 연결</span><input type="checkbox" checked={block.linked !== false} disabled={busy}
              onChange={event => {
                const linked = event.target.checked;
                onPatch?.(block.id, { linked, ...(!linked && block.query ? { query: linkedQuery(block.query, snapshot.ticker) } : {}) }, true);
              }} />
          </label>}
          <Panel key={`${block.program}:${JSON.stringify(block.query)}:${block.linked !== false && block.query?.type !== "fred" ? snapshot.ticker : ""}`}
            block={block} ticker={block.linked !== false && block.query?.type !== "fred" ? snapshot.ticker : ""} busy={busy} frozen={frozen} onPatch={onPatch} onData={onData} />
        </div>
      </article>)}
    </ReactGridLayout>}
  </div>;
}
