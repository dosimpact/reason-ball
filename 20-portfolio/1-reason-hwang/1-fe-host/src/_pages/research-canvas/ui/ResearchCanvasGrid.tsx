"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useRendererQuery, useTriggerAction, type ActionStep } from "@openuidev/react-lang";
import { GripVertical, Pin, PinOff, Square, SquareCheck, Trash2 } from "lucide-react";
import { Button } from "@/shared/ui/button";
import { canvasCommonTicker } from "@/shared/lib/research-canvas-snapshot";
import { CanvasBlockBoundary, CanvasBoundaryContext, CanvasGridContext, OutputView, ResearchCanvasSourceContext } from "@/shared/ui/intelligent-ui";
import { linkedQuery, type Block, type Snapshot } from "../model/research-canvas";
import {
  canvasGridBlocks, canvasBlockPresentation, canvasInitialState, canvasStatements, extractBlockProgram, isLegacyCanvasBlock, materializeCanvas, pruneCanvasProgram, renderCanvasProgram, visibleCanvasSiblings, type CanvasDropPosition,
} from "../model/canvas-program";
import { createCanvasTools } from "../model/canvas-tools";
import { currentValuations } from "../model/canvas-valuation-summary";
import { projectCanvasPeriod, withCanvasPeriodSettings } from "../model/canvas-period";
import { canvasPanelEvidence, compactQueryEvidence, declarationsWithQueries, evaluateCanvasQueries, type canvasQueryBlockers } from "../model/canvas-query-context";
import type { CanvasSelectionMode } from "../model/canvas-selection";
import { orderedCanvasGridIds, packCanvasGrid, reorderCanvasGrid } from "../model/canvas-grid";
import { ResearchCanvasLayout, type CanvasLayouts } from "./ResearchCanvasLayout";
import { ResearchCanvasQuerySources } from "./ResearchCanvasQuerySources";
import { ResearchCanvasPeriodComparison } from "./ResearchCanvasPeriod";
import { ResearchCanvasValuationSummary } from "./ResearchCanvasValuationSummary";
import { useCanvasDrag } from "./use-canvas-drag";

type CanvasMode = "editor" | "shared" | "snapshot";

type Props = {
  snapshot: Snapshot;
  queryResults?: Record<string, unknown>;
  busy?: boolean;
  frozen?: boolean;
  mode?: CanvasMode;
  savingState?: boolean;
  selected?: string[];
  onSelect?: (id: string, mode: CanvasSelectionMode) => void;
  onPatch?: (id: string, patch: Partial<Block>, history?: boolean) => void;
  onLayouts?: (layouts: CanvasLayouts) => void;
  onRemove?: (id: string) => void;
  onMove?: (id: string, target: string | undefined, position: CanvasDropPosition) => void;
  onStateUpdate?: (state: Record<string, unknown>) => void;
  onData?: (id: string, data: unknown, ready: boolean) => void;
  queryBlockers?: ReturnType<typeof canvasQueryBlockers>;
  queryFailures?: ReadonlySet<string>;
  onQueryData?: (key: string, data: unknown, ready: boolean, failed?: boolean) => void;
  onQueryReady?: (ready: boolean) => void;
  onQuote?: (quote: { id: string; text: string }) => void;
};

type Drop = { id?: string; position: CanvasDropPosition };
const dropLabel: Record<CanvasDropPosition, string> = {
  before: "앞으로", after: "뒤로", inside: "안으로",
  left: "왼쪽으로", right: "오른쪽으로", above: "위로", below: "아래로",
};
const noResults: Record<string, unknown> = {};
const noFailures: ReadonlySet<string> = new Set();

function isBlockContent(target: EventTarget) {
  return target instanceof Element && !target.closest("input, select, button, a, summary, textarea, [contenteditable], .iui-rich-text");
}

function CanvasQueryStatus({ report }: { report: (ready: boolean) => void }) {
  const { isLoading, errors } = useRendererQuery();
  const ready = !isLoading && errors.length === 0;
  useEffect(() => report(ready), [ready, report]);
  return null;
}

function BlockRefresh({ statements, disabled, retry = false }: { statements: string[]; disabled?: boolean; retry?: boolean }) {
  const trigger = useTriggerAction();
  const { isLoading } = useRendererQuery();
  return <Button size="xs" variant="outline" disabled={disabled || (!retry && isLoading) || !statements.length}
    onClick={() => {
      const steps = statements.map((statementId): ActionStep => ({ type: "run", statementId, refType: "query" }));
      void trigger("", undefined, { steps });
    }}>{retry ? "조회 다시 시도" : "데이터 새로고침"}</Button>;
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
  snapshot, queryResults = noResults, busy, frozen: legacyFrozen = false, mode = legacyFrozen ? "snapshot" : "editor", savingState = false, selected = [], onSelect, onPatch, onLayouts, onRemove, onMove, onStateUpdate, onData, onQueryData, onQueryReady, onQuote, queryBlockers, queryFailures = noFailures,
}: Props) {
  const frozen = mode === "snapshot";
  const shared = mode === "shared";
  const readOnly = mode !== "editor";
  const current = useMemo(() => materializeCanvas(snapshot, readOnly), [snapshot, readOnly]);
  const projection = useMemo(() => projectCanvasPeriod({
    ...current, program: pruneCanvasProgram(current.program ?? ""),
  }), [current]);
  const projected = projection.snapshot;
  const program = useMemo(() => renderCanvasProgram(projected), [projected]);
  const evidenceDeclarations = useMemo(() => declarationsWithQueries(projected.program ?? ""), [projected.program]);
  const evidencePrograms = useMemo(() => new Map(projected.blocks.flatMap(block =>
    block.declaration && evidenceDeclarations.has(block.declaration)
      ? [[block.id, extractBlockProgram(projected, block.id)] as const] : [],
  )), [evidenceDeclarations, projected]);
  const [sharedQueries, setSharedQueries] = useState<Record<string, { data: unknown; failed: boolean }>>({});
  const results = useMemo(() => {
    if (frozen) return current.queryData ?? noResults;
    if (!shared) return queryResults;
    return Object.fromEntries(Object.entries(sharedQueries).flatMap(([key, { data }]) => data === undefined ? [] : [[key, data]]));
  }, [current.queryData, frozen, queryResults, shared, sharedQueries]);
  const presentation = useMemo(() => canvasBlockPresentation(current), [current]);
  const blocksById = useMemo(() => new Map(current.blocks.map(block => [block.id, block])), [current.blocks]);
  const initialState = useMemo(() => withCanvasPeriodSettings(canvasInitialState(current, readOnly), { compare: false }), [current, readOnly]);
  const [activeInputs, setActiveInputs] = useState<{ program: string; state: Record<string, unknown> }>();
  const valuationSummary = useMemo(() => {
    const renderedState = activeInputs?.program === program ? { ...initialState, ...activeInputs.state } : initialState;
    const failures = shared
      ? new Set(Object.entries(sharedQueries).filter(([, result]) => result.failed).map(([key]) => key))
      : queryFailures;
    return currentValuations(projected.program ?? "", renderedState, results, current.blocks, failures);
  }, [activeInputs, current.blocks, initialState, program, projected.program, queryFailures, results, shared, sharedQueries]);
  const recordInputs = useCallback((state: Record<string, unknown>) => {
    setActiveInputs({ program, state });
    onStateUpdate?.(state);
  }, [onStateUpdate, program]);
  const panelEvidence = useMemo(() => {
    const entries = new Map(Array.from(evidencePrograms, ([id, source]) =>
      [id, canvasPanelEvidence(source, initialState, results, current.blocks, frozen)] as const));
    const descendantKeys = new Map<string, Set<string>>();
    for (const [id, queries] of entries) {
      for (const ancestor of presentation.get(id)?.ancestors ?? []) {
        const keys = descendantKeys.get(ancestor.id) ?? new Set<string>();
        for (const { query } of queries) keys.add(query.key);
        descendantKeys.set(ancestor.id, keys);
      }
    }
    return new Map(Array.from(entries, ([id, queries]) => [id, queries.filter(({ query }) => !descendantKeys.get(id)?.has(query.key))]));
  }, [current.blocks, evidencePrograms, frozen, initialState, presentation, results]);
  const sharedRefresh = useMemo(() => {
    const panels = new Map<string, { refresh: string[]; retry: string[] }>();
    if (!shared) return panels;
    const owners = new Map<string, string>();
    for (const [id, entries] of panelEvidence) {
      for (const { query } of entries) {
        if (owners.has(query.key)) continue;
        owners.set(query.key, id);
        const controls = panels.get(id) ?? { refresh: [], retry: [] };
        controls.refresh.push(query.statementId);
        if (sharedQueries[query.key]?.failed) controls.retry.push(query.statementId);
        panels.set(id, controls);
      }
    }
    if (projection.comparisonQuery) {
      const queries = evaluateCanvasQueries(projected.program ?? "", initialState, results);
      const primary = queries.find(query => query?.statementId === projection.primaryQuery);
      const comparison = queries.find(query => query?.statementId === projection.comparisonQuery);
      const owner = primary && owners.get(primary.key);
      const controls = owner ? panels.get(owner) : undefined;
      if (controls && comparison && !owners.has(comparison.key)) {
        controls.refresh.push(comparison.statementId);
        if (sharedQueries[comparison.key]?.failed) controls.retry.push(comparison.statementId);
      }
    }
    return panels;
  }, [initialState, panelEvidence, projected.program, projection, results, shared, sharedQueries]);
  const latest = useRef({ current, onData, onQueryData });
  latest.current = { current, onData, onQueryData };
  const legacyIds = JSON.stringify(current.blocks.filter(block => block.query && isLegacyCanvasBlock(block)).map(block => block.id).sort());
  const tools = useMemo(() => createCanvasTools(
    () => latest.current.current,
    (key, data, ready, failed) => {
      if (shared) setSharedQueries(previous => ({ ...previous, [key]: { data, failed: !!failed } }));
      else latest.current.onQueryData?.(key, data, ready, failed);
    },
    shared ? undefined : (id, value, ready) => latest.current.onData?.(id, value, ready),
    frozen,
  ), [legacyIds, frozen, shared]);

  const [quote, setQuote] = useState<{ id: string; text: string } | null>(null);
  const disabled = !!busy || readOnly;
  const inputsLocked = readOnly || (!!busy && !savingState);
  const root = useRef<HTMLDivElement>(null);
  const keyboardMoveFocus = useRef<{ id: string; control: "move" } | undefined>(undefined);
  const gridBlocks = useMemo(() => canvasGridBlocks(current), [current]);
  const layouts = useMemo(() => packCanvasGrid(gridBlocks), [gridBlocks]);

  function saveLayouts(next: CanvasLayouts) {
    if (disabled) return;
    if (onLayouts) onLayouts(next);
    else {
      const changed = current.blocks.find(block => JSON.stringify(next.get(block.id)) !== JSON.stringify(block.layout));
      if (changed) onPatch?.(changed.id, { layout: next.get(changed.id)! }, true);
    }
  }

  const drag = useCanvasDrag({ root, snapshot: current, gridBlocks, disabled, onLayouts: saveLayouts, onMove });
  const landing = drag.plan?.marker;
  const landingTitle = current.blocks.find(block => block.id === landing?.id)?.title;
  const direction = drag.plan?.drop.position;
  const landingText = landing ? landing.id
    ? `${landingTitle} ${dropLabel[direction === "above" || direction === "below" ? direction : landing.position]} 이동`
    : "캔버스 맨 아래로 이동" : "놓을 위치를 선택하세요. Escape로 취소합니다.";

  const report = useRef(onQueryReady);
  report.current = onQueryReady;
  const publishReadiness = useCallback((ready: boolean) => report.current?.(ready), []);

  function selectBlock(event: MouseEvent, id: string) {
    if (disabled) return;
    const touch = event.nativeEvent instanceof PointerEvent && event.nativeEvent.pointerType === "touch";
    const toggle = event.ctrlKey || event.metaKey || event.detail === 0 || touch;
    const mode = event.shiftKey ? "range" : toggle ? "toggle" : "single";
    onSelect?.(id, mode);
  }

  useEffect(() => {
    const pending = keyboardMoveFocus.current;
    if (disabled || !pending) return;
    keyboardMoveFocus.current = undefined;
    if (document.activeElement !== document.body) return;
    const selector = ".research-canvas-drag";
    const handle = Array.from(root.current?.querySelectorAll<HTMLButtonElement>(selector) ?? [])
      .find(button => button.closest("article")?.dataset.canvasBlock === pending.id);
    handle?.focus();
  }, [current, disabled]);

  function keyboardMove(event: ReactKeyboardEvent<HTMLButtonElement>, block: Block) {
    if (disabled || block.pinned || !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    if (!event.altKey) {
      const source = gridBlocks.find(item => item.id === block.id)!;
      const ids = orderedCanvasGridIds(gridBlocks.filter(item => item.parentId === source.parentId));
      const offset = event.key === "ArrowUp" || event.key === "ArrowLeft" ? -1 : 1;
      const next = reorderCanvasGrid(gridBlocks, block.id, ids.indexOf(block.id) + offset);
      if (next) { keyboardMoveFocus.current = { id: block.id, control: "move" }; saveLayouts(next); }
      return;
    }
    if (!onMove) return;
    const siblings = visibleCanvasSiblings(current, block.id).map(id => current.blocks.find(item => item.id === id)!);
    const index = siblings.findIndex(item => item.id === block.id);
    const previous = siblings[index - 1];
    const next = siblings[index + 1];
    let target: Drop | undefined;
    if (event.key === "ArrowUp" && previous) target = { id: previous.id, position: "before" };
    if (event.key === "ArrowDown" && next) target = { id: next.id, position: "after" };
    if (event.key === "ArrowLeft" && block.parentId) target = { id: block.parentId, position: "after" };
    if (event.key === "ArrowRight" && previous && drag.nestable.has(previous.id)) target = { id: previous.id, position: "inside" };
    if (!target) return;
    keyboardMoveFocus.current = { id: block.id, control: "move" };
    onMove(block.id, target.id, target.position);
  }

  function boundary(id: string, title: string, children: ReactNode) {
    const block = blocksById.get(id);
    const display = presentation.get(id);
    if (!block || !display) return <section aria-label={title}>{children}</section>;
    const { ancestors, compact, card, label } = display;
    const entries = panelEvidence.get(id) ?? [];
    const hasQuery = evidencePrograms.has(id);
    const failedQueries = shared ? sharedRefresh.get(id)?.retry : queryBlockers?.get(id)?.failed;
    const refreshStatements = sharedRefresh.get(id)?.refresh;
    const sourceUrls = [block, ...ancestors].flatMap(item => item.sourceUrl ? [item.sourceUrl] : []);
    const legacy = isLegacyCanvasBlock(block);
    const linked = block.linked !== false;
    const query = block.query && legacy ? linkedQuery(block.query, linked ? canvasCommonTicker({ state: initialState }) : "") : undefined;
    const queryStatements = legacy && query ? [...canvasStatements(extractBlockProgram(current, id))]
      .filter(([, expression]) => /^Query\s*\(/.test(expression)).map(([name]) => name) : [];

    const pinLabel = block.pinned ? "고정 해제" : "고정";
    const isSelected = !readOnly && selected.includes(id);
    const SelectionIcon = isSelected ? SquareCheck : Square;
    return <article className="research-canvas-block" aria-label={label} tabIndex={readOnly ? undefined : -1} data-card={card || undefined} data-compact={compact} data-frozen={readOnly} data-canvas-block={id} data-parent-id={block.parentId}
      data-drop-container={drag.nestable.has(id) || undefined}
      data-canvas-dragging={drag.sourceId === id || undefined}
      data-drop-position={landing?.id === id ? landing.position : undefined}
      data-selected={isSelected}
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
      {landing?.id === id && <span className="research-canvas-drop-label" aria-hidden="true">{landingText}</span>}
      {current.blocks[0]?.id === id && !shared && onQueryReady && <CanvasQueryStatus report={publishReadiness} />}
      {!readOnly && <div className="research-canvas-block-toolbar" role="group" aria-label={`${label} 블록 도구`}>
        <Button type="button" variant="ghost" size="icon-sm" className="research-canvas-drag"
          aria-label={`${label} 이동`} title="가장자리에 놓아 상하좌우 배치 · 방향키로 순서 이동 · Alt+방향키로 순서·그룹 변경" draggable={false} disabled={disabled || block.pinned}
          onPointerDown={event => drag.start(block.id, event)} onKeyDown={event => keyboardMove(event, block)}>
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
        {readOnly ? <h3>{title}</h3> : <button type="button" className="research-canvas-select" disabled={busy}
          title="참조 선택 · Ctrl/⌘로 추가 또는 해제 · Shift로 범위 선택" aria-pressed={isSelected} data-canvas-select onClick={event => selectBlock(event, id)}>
          <SelectionIcon size={16} aria-hidden="true" />{title}
        </button>}
      </div>}
      {!compact && !hasQuery && <BlockSource block={block} ancestors={ancestors} />}
      {!readOnly && quote?.id === id && <div className="research-canvas-quote">
        <span>“{quote.text.slice(0, 100)}”</span>
        <Button disabled={busy} variant="outline" size="xs" onClick={() => { onQuote?.(quote); setQuote(null); }}>질문에 인용 추가</Button>
      </div>}
      <div className="research-canvas-block-content" onMouseUp={event => {
        event.stopPropagation();
        if (disabled || event.shiftKey || event.ctrlKey || event.metaKey || (event.target instanceof Element && event.target.closest(".iui-rich-text"))) return;
        const selection = window.getSelection();
        if (selection?.anchorNode && selection.focusNode && event.currentTarget.contains(selection.anchorNode) && event.currentTarget.contains(selection.focusNode)) {
          const text = selection.toString().trim().slice(0, 2000);
          setQuote(text ? { id, text } : null);
        }
      }}>
        {!readOnly && legacy && query && <div className="research-canvas-data-actions">
          {query.type !== "fred" && <label className="research-canvas-source">
            <span>캔버스 종목과 연결</span><input type="checkbox" checked={linked} disabled={busy} onChange={event => {
              const next = event.target.checked;
              onPatch?.(id, { linked: next, ...(!next ? { query } : {}) }, true);
            }} />
          </label>}
          <span>{query.type === "fred" ? query.series : query.ticker}</span>
          {!failedQueries?.length && <BlockRefresh disabled={busy} statements={queryStatements} />}
        </div>}
        {!!valuationSummary.length && block.declaration?.startsWith("cash") && /초기 가정과 비교|가정 변경/.test(block.title) && (
          <p className="research-canvas-valuation-history">이 표와 해석은 작성 당시 가정을 기록합니다. 수정한 가정의 판단은 상단 ‘현재 가치평가 비교’에서 확인하세요.</p>
        )}
        <ResearchCanvasSourceContext.Provider value={{ urls: sourceUrls, evidence: entries.flatMap(entry => compactQueryEvidence(entry) ?? []) }}>
          {children}
        </ResearchCanvasSourceContext.Provider>
        {!frozen && (!!failedQueries?.length || !!refreshStatements?.length) && <div className="research-canvas-data-actions">
          <BlockRefresh disabled={busy} retry={!!failedQueries?.length}
            statements={failedQueries?.length ? failedQueries : refreshStatements ?? []} />
        </div>}
        {compact && !hasQuery && <BlockSource block={block} ancestors={ancestors} />}
        {entries.length > 0 && <ResearchCanvasQuerySources entries={entries} />}
      </div>
    </article>;
  }

  return <div ref={root} className="research-canvas-grid" data-drag-active={!!drag.sourceId}>
    {drag.sourceId && <p className="research-canvas-drag-status" role="status" aria-label="드롭 위치" aria-live="polite">{landingText}</p>}
    {landing && drag.markerRect && createPortal(<div className="research-canvas-drop-preview" data-drop-preview={landing.position}
      aria-hidden="true" style={{ left: drag.markerRect.left, top: drag.markerRect.top, width: drag.markerRect.width, height: drag.markerRect.height }}>
      <span>{landingText}</span>
    </div>, document.body)}
    <ResearchCanvasValuationSummary rows={valuationSummary} />
    <ResearchCanvasPeriodComparison projection={projection} results={results} frozen={readOnly} />
    {current.blocks.length > 0 && <CanvasGridContext.Provider value={(ids, children) => <ResearchCanvasLayout ids={ids} blocks={current.blocks} layouts={layouts}>
      {ids.map((id, index) => <CanvasBlockBoundary key={id} id={id} title={blocksById.get(id)?.title ?? ""}>
        {children[index]}
      </CanvasBlockBoundary>)}
    </ResearchCanvasLayout>}>
      <CanvasBoundaryContext.Provider value={boundary}>
        <fieldset className="research-canvas-runtime" data-frozen={readOnly} disabled={inputsLocked && !shared} inert={(busy && !savingState) || undefined}>
          <OutputView program={program} tools={tools} readOnly={inputsLocked} disableInputs={shared} initialState={initialState}
            onStateUpdate={inputsLocked ? undefined : recordInputs} />
        </fieldset>
      </CanvasBoundaryContext.Provider>
    </CanvasGridContext.Provider>}
    {drag.sourceId && <div className="research-canvas-root-drop" data-canvas-root-drop
      data-drop-position={landing && !landing.id ? "after" : undefined}>캔버스 맨 아래로 이동</div>}
  </div>;
}
