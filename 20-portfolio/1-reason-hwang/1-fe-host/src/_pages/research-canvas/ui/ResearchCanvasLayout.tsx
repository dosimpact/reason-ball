"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import ReactGridLayout, { verticalCompactor, useContainerWidth, type LayoutItem } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import { orderedCanvasGridIds, reorderCanvasGrid, type CanvasGridColumns } from "../model/canvas-grid";
import type { Block } from "../model/research-canvas";

export type CanvasLayouts = Map<string, Block["layout"]>;

type Props = {
  ids: string[];
  children: ReactNode[];
  blocks: Block[];
  layouts: CanvasLayouts;
  columns: CanvasGridColumns;
  disabled: boolean;
  onLayouts?: (layouts: CanvasLayouts) => void;
};

function NaturalPanel({ id, onHeight, children }: { id: string; onHeight: (id: string, height: number) => void; children: ReactNode }) {
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = content.current;
    if (!element) return;
    function measure() {
      if (document.fullscreenElement && element!.contains(document.fullscreenElement)) return;
      onHeight(id, Math.max(1, Math.ceil(element!.getBoundingClientRect().height)));
    }
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    document.addEventListener("fullscreenchange", measure);
    measure();
    return () => { observer.disconnect(); document.removeEventListener("fullscreenchange", measure); };
  }, [id, onHeight]);
  return <div ref={content} className="research-canvas-natural-panel">{children}</div>;
}

/** RGL handles drag previews; saved slots express order, while heights follow content. */
export function ResearchCanvasLayout({ ids, children, blocks, layouts, columns, disabled, onLayouts }: Props) {
  const { width, containerRef, mounted } = useContainerWidth();
  const effectiveColumns = width < 600 || ids.length < 2 ? 1 : columns;
  const active = useRef(false);
  const [gesture, setGesture] = useState(0);
  const [heights, setHeights] = useState<Record<string, number>>({});
  const owner = blocks.find(block => block.id === ids[0])?.parentId ?? "root";
  const siblings = blocks.filter(block => ids.includes(block.id)).map(block => ({ ...block, layout: layouts.get(block.id)! }));
  const ordered = orderedCanvasGridIds(siblings);
  const bottoms = [0, 0];
  const layout = ordered.map((id, index) => {
    const x = index % effectiveColumns;
    const y = bottoms[x];
    const h = heights[id] ?? 1;
    bottoms[x] += h;
    return { i: id, x, y, w: 1, h, static: !!blocks.find(block => block.id === id)?.pinned, isResizable: false };
  });
  const reportHeight = useCallback((id: string, height: number) => {
    setHeights(previous => previous[id] === height ? previous : { ...previous, [id]: height });
  }, []);

  useEffect(() => {
    function cancel(event: KeyboardEvent) {
      if (event.key !== "Escape" || !active.current) return;
      active.current = false;
      setGesture(value => value + 1);
    }
    document.addEventListener("keydown", cancel, true);
    return () => document.removeEventListener("keydown", cancel, true);
  }, []);

  function finish(item: LayoutItem | null) {
    if (!active.current) return;
    active.current = false;
    if (!item || disabled) return;
    const candidates = layout.filter(candidate => candidate.i !== item.i);
    const sameColumn = candidates.filter(candidate => candidate.x === item.x);
    const targets = sameColumn.length ? sameColumn : candidates;
    const nearest = [...targets].sort((a, b) => Math.abs(a.y - item.y) - Math.abs(b.y - item.y))[0];
    const targetIndex = nearest ? ordered.indexOf(nearest.i) : 0;
    const changed = reorderCanvasGrid(siblings, item.i, targetIndex, columns);
    if (changed && onLayouts) onLayouts(new Map([...layouts, ...changed]));
    // Reset RGL's transient position even if a pinned slot prevented the reorder.
    setGesture(previous => previous + 1);
  }

  return <div ref={containerRef} className="research-canvas-layout" data-grid-owner={owner} data-grid-columns={effectiveColumns}>
    {mounted && <ReactGridLayout key={gesture} width={width} layout={layout} compactor={verticalCompactor}
      gridConfig={{ cols: effectiveColumns, rowHeight: 1, margin: [0, 0], containerPadding: [0, 0] }}
      dragConfig={{ enabled: !disabled, handle: `.research-canvas-drag[data-grid-parent="${owner}"]` }}
      resizeConfig={{ enabled: false, handles: [] }}
      onDragStart={() => { active.current = true; }}
      onDragStop={(_value, _old, item) => finish(item)}>
      {ordered.map(id => <div key={id} className="research-canvas-grid-panel">
        <NaturalPanel id={id} onHeight={reportHeight}>{children[ids.indexOf(id)]}</NaturalPanel>
      </div>)}
    </ReactGridLayout>}
  </div>;
}
