"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode } from "react";
import { useRendererQuery, useTriggerAction, type ActionStep } from "@openuidev/react-lang";
import { GripVertical, Pin, PinOff, Square, SquareCheck, Trash2 } from "lucide-react";
import { Button } from "@/shared/ui/button";
import { CanvasBoundaryContext, OutputView, QueryPanelPresentationContext, ResearchCanvasSourceContext } from "@/shared/ui/intelligent-ui";
import { linkedQuery, type Block, type Snapshot } from "../model/research-canvas";
import {
  canNestCanvasBlock, canvasBlockPresentation, canvasInitialState, canvasStatements, extractBlockProgram, isLegacyCanvasBlock, materializeCanvas, renderCanvasProgram, type CanvasDropPosition,
} from "../model/canvas-program";
import { createCanvasTools } from "../model/canvas-tools";
import { projectCanvasPeriod, withCanvasPeriodSettings } from "../model/canvas-period";
import { declarationsWithQueries } from "../model/canvas-query-context";
import type { CanvasSelectionMode } from "../model/canvas-selection";
import { ResearchCanvasBlockEvidence } from "./ResearchCanvasBlockEvidence";
import { ResearchCanvasPeriodComparison } from "./ResearchCanvasPeriod";

type Props = {
  snapshot: Snapshot;
  queryResults?: Record<string, unknown>;
  busy?: boolean;
  frozen?: boolean;
  selected?: string[];
  onSelect?: (id: string, mode: CanvasSelectionMode) => void;
  onPatch?: (id: string, patch: Partial<Block>, history?: boolean) => void;
  onRemove?: (id: string) => void;
  onMove?: (id: string, target: string | undefined, position: CanvasDropPosition) => void;
  onStateUpdate?: (state: Record<string, unknown>) => void;
  onData?: (id: string, data: unknown, ready: boolean) => void;
  onQueryData?: (key: string, data: unknown, ready: boolean) => void;
  onQueryReady?: (ready: boolean) => void;
  onQuote?: (quote: { id: string; text: string }) => void;
};

type Drop = { id?: string; position: CanvasDropPosition };
const noResults: Record<string, unknown> = {};

function isBlockContent(target: EventTarget) {
  return target instanceof Element && !target.closest("input, select, button, a, summary, textarea, [contenteditable]");
}

function CanvasQueryStatus({ report }: { report: (ready: boolean) => void }) {
  const { isLoading, errors } = useRendererQuery();
  const ready = !isLoading && errors.length === 0;
  useEffect(() => report(ready), [ready, report]);
  return null;
}

function BlockRefresh({ statements, disabled }: { statements: string[]; disabled?: boolean }) {
  const trigger = useTriggerAction();
  const { isLoading } = useRendererQuery();
  return <Button size="xs" variant="outline" disabled={disabled || isLoading || !statements.length}
    onClick={() => {
      const steps = statements.map((statementId): ActionStep => ({ type: "run", statementId, refType: "query" }));
      void trigger("", undefined, { steps });
    }}>데이터 새로고침</Button>;
}

function BlockSource({ block, ancestors }: { block: Block; ancestors: Block[] }) {
  const source = block.sourceUrl && !ancestors.some(parent =>
    parent.sourceUrl === block.sourceUrl && parent.source === block.source);
  const sourceText = !block.sourceUrl && !block.query && block.source && !ancestors.some(parent =>
    parent.source === block.source && (!parent.query || parent.sourceUrl)) ? block.source : undefined;
  const asOf = !block.query && block.asOf && !ancestors.some(parent =>
    !parent.query && parent.source === block.source && parent.asOf === block.asOf);
  const analysisAt = ancestors.some(parent => parent.analysisAt === block.analysisAt) ? undefined : block.analysisAt;
  const fetchedAt = ancestors.some(parent => parent.fetchedAt === block.fetchedAt
    && parent.source === block.source && parent.sourceUrl === block.sourceUrl) ? undefined : block.fetchedAt;
  if (!source && !sourceText && !asOf && !analysisAt && !fetchedAt) return null;
  return <p className="research-canvas-source">
    {source && <a className="underline" target="_blank" rel="noreferrer" href={block.sourceUrl}>{block.source ?? "데이터 출처"}</a>}
    {[sourceText, asOf && `기준일 ${block.asOf}`].filter(Boolean).join(" · ")}
    {analysisAt && <span>분석 시각 {new Date(analysisAt).toLocaleString("ko-KR")}</span>}
    {fetchedAt && <span>조회 시각 {new Date(fetchedAt).toLocaleString("ko-KR")}</span>}
  </p>;
}

export function ResearchCanvasGrid({
  snapshot, queryResults = noResults, busy, frozen = false, selected = [], onSelect, onPatch, onRemove, onMove, onStateUpdate, onData, onQueryData, onQueryReady, onQuote,
}: Props) {
  const current = useMemo(() => materializeCanvas(snapshot), [snapshot]);
  const projection = useMemo(() => projectCanvasPeriod(current), [current]);
  const projected = projection.snapshot;
  const program = useMemo(() => renderCanvasProgram(projected), [projected]);
  const evidenceDeclarations = useMemo(() => declarationsWithQueries(projected.program ?? ""), [projected.program]);
  const results = frozen ? current.queryData ?? noResults : queryResults;
  const presentation = useMemo(() => canvasBlockPresentation(current), [current]);
  const initialState = useMemo(() => withCanvasPeriodSettings(canvasInitialState(current, frozen), { compare: false }), [current, frozen]);
  const latest = useRef({ current, onData, onQueryData });
  latest.current = { current, onData, onQueryData };
  const legacyIds = JSON.stringify(current.blocks.filter(block => block.query && isLegacyCanvasBlock(block)).map(block => block.id).sort());
  const tools = useMemo(() => createCanvasTools(
    () => latest.current.current,
    (...args) => latest.current.onQueryData?.(...args),
    (...args) => latest.current.onData?.(...args),
    frozen,
  ), [legacyIds, frozen]);

  const [quote, setQuote] = useState<{ id: string; text: string } | null>(null);
  const [dragging, setDragging] = useState<string>();
  const [drop, setDrop] = useState<Drop>();
  const dragId = useRef<string | undefined>(undefined);
  const disabled = !!busy || frozen;
  const root = useRef<HTMLDivElement>(null);
  const keyboardMoveFocus = useRef<string | undefined>(undefined);
  const legacyLayout = current.blocks.filter(block => !block.parentId).every(isLegacyCanvasBlock);
  const [resize, setResize] = useState<{ id: string; layout: Block["layout"] }>();
  const resizing = useRef<{ id: string; x: number; y: number; widthStep: number; layout: Block["layout"] } | null>(null);
  const report = useRef(onQueryReady);
  report.current = onQueryReady;
  const publishReadiness = useCallback((ready: boolean) => report.current?.(ready), []);

  function selectBlock(event: MouseEvent, id: string) {
    if (disabled) return;
    const mode = event.shiftKey ? "range" : event.ctrlKey || event.metaKey || event.detail === 0 ? "toggle" : "single";
    onSelect?.(id, mode);
  }

  function finishDrag() {
    dragId.current = undefined;
    setDragging(undefined);
    setDrop(undefined);
  }

  useEffect(() => {
    function cancel(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      finishDrag();
      resizing.current = null;
      setResize(undefined);
    }
    document.addEventListener("keydown", cancel);
    return () => document.removeEventListener("keydown", cancel);
  }, []);

  useEffect(() => {
    const id = keyboardMoveFocus.current;
    if (disabled || !id) return;
    keyboardMoveFocus.current = undefined;
    if (document.activeElement !== document.body) return;
    const handle = Array.from(root.current?.querySelectorAll<HTMLButtonElement>(".research-canvas-drag") ?? [])
      .find(button => button.closest("article")?.dataset.canvasBlock === id);
    handle?.focus();
  }, [current, disabled]);

  function start(event: DragEvent<HTMLButtonElement>, id: string) {
    if (disabled) return;
    event.stopPropagation();
    dragId.current = id;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", id);
    setDragging(id);
  }

  function position(event: DragEvent<HTMLElement>, id?: string): Drop {
    if (!id) return { position: "inside" };
    const bounds = event.currentTarget.getBoundingClientRect();
    const vertical = (event.clientY - bounds.top) / bounds.height;
    const horizontal = (event.clientX - bounds.left) / bounds.width;
    if (horizontal < 0.18 || horizontal > 0.82) return { id, position: horizontal < 0.5 ? "before" : "after" };
    if (vertical > 0.25 && vertical < 0.75 && canNestCanvasBlock(current, id)) return { id, position: "inside" };
    return { id, position: vertical < 0.5 ? "before" : "after" };
  }

  function hover(event: DragEvent<HTMLElement>, id?: string) {
    if (disabled || !dragId.current) return;
    event.stopPropagation();
    if (id === dragId.current) { setDrop(undefined); return; }
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    setDrop(position(event, id));
  }

  function commit(event: DragEvent<HTMLElement>, id?: string) {
    if (disabled || !dragId.current) return;
    event.preventDefault();
    event.stopPropagation();
    const target = position(event, id);
    onMove?.(dragId.current, target.id, target.position);
    finishDrag();
  }

  function keyboardMove(event: ReactKeyboardEvent<HTMLButtonElement>, block: Block) {
    if (!onMove || !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const siblings = current.blocks.filter(item => item.parentId === block.parentId);
    const index = siblings.findIndex(item => item.id === block.id);
    const previous = siblings[index - 1];
    const next = siblings[index + 1];
    let target: Drop | undefined;
    if (event.key === "ArrowUp" && previous) target = { id: previous.id, position: "before" };
    if (event.key === "ArrowDown" && next) target = { id: next.id, position: "after" };
    if (event.key === "ArrowLeft" && block.parentId) target = { id: block.parentId, position: "after" };
    if (event.key === "ArrowRight" && previous && canNestCanvasBlock(current, previous.id)) target = { id: previous.id, position: "inside" };
    if (!target) return;
    keyboardMoveFocus.current = block.id;
    onMove(block.id, target.id, target.position);
  }

  function startResize(event: PointerEvent<HTMLButtonElement>, block: Block) {
    const width = root.current?.clientWidth;
    if (!width) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    resizing.current = { id: block.id, x: event.clientX, y: event.clientY, widthStep: (width + 12) / 24, layout: block.layout };
  }

  function resizedLayout(event: PointerEvent<HTMLButtonElement>) {
    const start = resizing.current;
    if (!start) return;
    return {
      id: start.id,
      layout: {
        ...start.layout,
        w: Math.max(4, Math.min(24 - start.layout.x, start.layout.w + Math.round((event.clientX - start.x) / start.widthStep))),
        h: Math.max(4, Math.min(40, start.layout.h + Math.round((event.clientY - start.y) / 40))),
      },
    };
  }

  function finishResize(event?: PointerEvent<HTMLButtonElement>) {
    const result = event ? resizedLayout(event) : undefined;
    if (result) onPatch?.(result.id, { layout: result.layout }, true);
    resizing.current = null;
    setResize(undefined);
  }

  function boundary(id: string, title: string, children: ReactNode) {
    const block = current.blocks.find(item => item.id === id);
    const display = presentation.get(id);
    if (!block || !display) return <section aria-label={title}>{children}</section>;
    const { ancestors, compact, card, label } = display;
    const hasQuery = !!block.declaration && evidenceDeclarations.has(block.declaration);
    const hasEvidence = hasQuery || !!(block.source || block.sourceUrl || block.asOf || block.fetchedAt || block.analysisAt);
    const sourceUrls = [block, ...ancestors].flatMap(item => item.sourceUrl ? [item.sourceUrl] : []);
    const legacy = isLegacyCanvasBlock(block);
    const linked = block.linked !== false;
    const query = block.query ? linkedQuery(block.query, linked ? current.ticker : "") : undefined;
    const queryStatements = legacy && query ? [...canvasStatements(extractBlockProgram(current, id))]
      .filter(([, expression]) => /^Query\s*\(/.test(expression)).map(([name]) => name) : [];
    const layout = resize?.id === id ? resize.layout : block.layout;
    const pinLabel = block.pinned ? "고정 해제" : "고정";
    const isSelected = selected.includes(id);
    const SelectionIcon = isSelected ? SquareCheck : Square;
    return <article className="research-canvas-block" aria-label={label} data-compact={compact} data-canvas-block={id} data-parent-id={block.parentId}
      style={{
        "--canvas-block-x": layout.x + 1, "--canvas-block-y": layout.y + 1,
        "--canvas-block-span": layout.w, "--canvas-block-height": layout.h,
      } as CSSProperties}
      data-selected={isSelected} data-drop={drop?.id === id ? drop.position : undefined}
      onDragOver={event => hover(event, id)} onDrop={event => commit(event, id)}
      onMouseDown={event => {
        if (!disabled && event.button === 0 && event.shiftKey && isBlockContent(event.target)) event.preventDefault();
      }}
      onClick={event => {
        event.stopPropagation();
        if (!isBlockContent(event.target)) return;
        if (event.shiftKey || event.ctrlKey || event.metaKey || !window.getSelection()?.toString()) selectBlock(event, id);
      }}
      onContextMenu={event => {
        event.stopPropagation();
        // macOS sends contextmenu instead of click for a Control-modified primary click.
        if (disabled || !event.ctrlKey || event.button !== 0 || !(event.target instanceof Element)) return;
        if (!isBlockContent(event.target) && !event.target.closest("[data-canvas-select]")) return;
        event.preventDefault();
        selectBlock(event, id);
      }}>
      {current.blocks[0]?.id === id && onQueryReady && <CanvasQueryStatus report={publishReadiness} />}
      {!frozen && <div className="research-canvas-block-toolbar" role="group" aria-label={`${label} 블록 도구`}>
        <Button type="button" variant="ghost" size="icon-sm" className="research-canvas-drag"
          aria-label={`${label} 이동`} title="이동" draggable={!disabled && !block.pinned} disabled={disabled || block.pinned}
          onDragStart={event => start(event, id)} onDragEnd={finishDrag} onKeyDown={event => keyboardMove(event, block)}>
          <GripVertical aria-hidden="true" />
        </Button>
        <Button type="button" variant="ghost" size="icon-sm" disabled={busy} aria-label={pinLabel} title={pinLabel}
          aria-pressed={!!block.pinned} onClick={() => onPatch?.(id, { pinned: !block.pinned }, true)}>
          {block.pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
        </Button>
        <Button type="button" variant="ghost" size="icon-sm" disabled={busy} aria-label={`${label} 삭제`} title="삭제"
          onClick={() => onRemove?.(id)}>
          <Trash2 aria-hidden="true" />
        </Button>
        {compact && <Button type="button" variant="ghost" size="icon-sm" disabled={busy}
          aria-label={label} title="참조 선택 · Ctrl/⌘로 추가 또는 해제 · Shift로 범위 선택" aria-pressed={isSelected} data-canvas-select
          onClick={event => selectBlock(event, id)}>
          <SelectionIcon aria-hidden="true" />
        </Button>}
      </div>}
      {!compact && <div className="research-canvas-block-header">
        {frozen ? <h3>{title}</h3> : <button type="button" className="research-canvas-select" disabled={busy}
          title="참조 선택 · Ctrl/⌘로 추가 또는 해제 · Shift로 범위 선택" aria-pressed={isSelected} data-canvas-select onClick={event => selectBlock(event, id)}>
          <SelectionIcon size={16} aria-hidden="true" />{title}
        </button>}
      </div>}
      {!compact && <BlockSource block={block} ancestors={ancestors} />}
      {!frozen && quote?.id === id && <div className="research-canvas-quote">
        <span>“{quote.text.slice(0, 100)}”</span>
        <Button disabled={busy} variant="outline" size="xs" onClick={() => { onQuote?.(quote); setQuote(null); }}>인용하여 질문</Button>
      </div>}
      <div className="research-canvas-block-content" onMouseUp={event => {
        event.stopPropagation();
        if (disabled || event.shiftKey || event.ctrlKey || event.metaKey) return;
        const selection = window.getSelection();
        if (selection?.anchorNode && selection.focusNode && event.currentTarget.contains(selection.anchorNode) && event.currentTarget.contains(selection.focusNode)) {
          const text = selection.toString().trim().slice(0, 2000);
          setQuote(text ? { id, text } : null);
        }
      }}>
        {!frozen && legacy && query && <div className="research-canvas-data-actions">
          {query.type !== "fred" && <label className="research-canvas-source">
            <span>캔버스 종목과 연결</span><input type="checkbox" checked={linked} disabled={busy} onChange={event => {
              const next = event.target.checked;
              onPatch?.(id, { linked: next, ...(!next ? { query } : {}) }, true);
            }} />
          </label>}
          <span>{query.type === "fred" ? query.series : query.ticker}</span>
          <BlockRefresh disabled={busy} statements={queryStatements} />
        </div>}
        <ResearchCanvasSourceContext.Provider value={sourceUrls}>
          {card ? <QueryPanelPresentationContext.Provider value="embedded">{children}</QueryPanelPresentationContext.Provider> : children}
        </ResearchCanvasSourceContext.Provider>
        {compact && <BlockSource block={block} ancestors={ancestors} />}
        {hasEvidence && <ResearchCanvasBlockEvidence block={block} blocks={current.blocks} hasQuery={hasQuery} frozen={frozen}
          getProgram={() => extractBlockProgram(projected, block.id)} state={initialState} results={results} />}
      </div>
      {legacyLayout && !block.parentId && !frozen && !block.pinned && <button className="research-canvas-resize" type="button"
        aria-label={`${title} 크기 조절`} disabled={busy} onPointerDown={event => startResize(event, block)}
        onPointerMove={event => { const next = resizedLayout(event); if (next) setResize(next); }}
        onPointerUp={finishResize} onPointerCancel={() => finishResize()}
        onKeyDown={event => {
          if (!event.key.startsWith("Arrow")) return;
          event.preventDefault();
          const w = Math.max(4, Math.min(24 - layout.x, layout.w + Number(event.key === "ArrowRight") - Number(event.key === "ArrowLeft")));
          const h = Math.max(4, Math.min(40, layout.h + Number(event.key === "ArrowDown") - Number(event.key === "ArrowUp")));
          onPatch?.(id, { layout: { ...layout, w, h } }, true);
        }}>◢</button>}
    </article>;
  }

  return <div ref={root} className="research-canvas-grid" data-dragging={!!dragging} data-legacy-layout={legacyLayout}
    onDragOver={event => hover(event)} onDrop={event => commit(event)}>
    <ResearchCanvasPeriodComparison projection={projection} results={results} frozen={frozen} />
    {current.blocks.length > 0 && <CanvasBoundaryContext.Provider value={boundary}>
      <fieldset className="research-canvas-runtime" data-frozen={frozen} disabled={disabled} inert={busy || undefined}>
        <OutputView program={program} tools={tools} readOnly={disabled} initialState={initialState}
          onStateUpdate={state => { if (!disabled) onStateUpdate?.(state); }} />
      </fieldset>
    </CanvasBoundaryContext.Provider>}
    {dragging && <div className="research-canvas-root-drop" data-drop={drop && !drop.id ? "inside" : undefined}>최상위에 놓기</div>}
  </div>;
}
