"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import ReactGridLayout, { noCompactor, useContainerWidth } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import { orderedCanvasGridIds } from "../model/canvas-grid";
import type { Block } from "../model/research-canvas";

export type CanvasLayouts = Map<string, Block["layout"]>;

type Props = {
  ids: string[];
  children: ReactNode[];
  blocks: Block[];
  layouts: CanvasLayouts;
  disabled: boolean;
  drag: { start: (id: string, event: Event) => void; move: (event: Event) => void; stop: (event: Event) => void; reset: number };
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

// During drag the live item can move over occupied slots. The persisted order packs the stack on release.
const dragCompactor = { ...noCompactor, allowOverlap: true };
const panelGap = 12;
const rowHeight = 1;

export function ResearchCanvasLayout({ ids, children, blocks, layouts, disabled, drag }: Props) {
  const { width, containerRef, mounted } = useContainerWidth();
  const active = useRef(false);
  const [gesture, setGesture] = useState(0);
  const [heights, setHeights] = useState<Record<string, number>>({});
  const owner = blocks.find(block => block.id === ids[0])?.parentId ?? "root";
  const siblings = blocks.filter(block => ids.includes(block.id)).map(block => ({ ...block, layout: layouts.get(block.id)! }));
  const ordered = orderedCanvasGridIds(siblings);
  let bottom = 0;
  const layout = ordered.map(id => {
    const y = bottom;
    // RGL height is h * rowHeight + (h - 1) * marginY. Keep the measured content height.
    const h = ((heights[id] ?? 1) + panelGap) / (rowHeight + panelGap);
    bottom += h;
    return { i: id, x: 0, y, w: 1, h, static: !!blocks.find(block => block.id === id)?.pinned, isResizable: false };
  });
  const reportHeight = useCallback((id: string, height: number) => {
    setHeights(previous => previous[id] === height ? previous : { ...previous, [id]: height });
  }, []);

  useEffect(() => {
    if (active.current) {
      active.current = false;
      setGesture(value => value + 1);
    }
  }, [drag.reset]);

  return <div ref={containerRef} className="research-canvas-layout" data-grid-owner={owner}>
    {mounted && <ReactGridLayout key={gesture} width={width} layout={layout} compactor={dragCompactor}
      autoSize={false} style={{ height: Math.max(0, bottom * (rowHeight + panelGap) - panelGap) }}
      gridConfig={{ cols: 1, rowHeight, margin: [panelGap, panelGap], containerPadding: [0, 0] }}
      dragConfig={{ enabled: !disabled, handle: `.research-canvas-drag[data-grid-parent="${owner}"]`, threshold: 4 }}
      resizeConfig={{ enabled: false, handles: [] }}
      onDragStart={(_value, _old, item, _placeholder, event) => {
        if (item) { active.current = true; drag.start(item.i, event); }
      }}
      onDrag={(_value, _old, _item, _placeholder, event) => { if (active.current) drag.move(event); }}
      onDragStop={(_value, _old, _item, _placeholder, event) => {
        if (!active.current) return;
        active.current = false;
        drag.stop(event);
        setGesture(value => value + 1);
      }}>
      {ordered.map(id => <div key={id} className="research-canvas-grid-panel">
        <NaturalPanel id={id} onHeight={reportHeight}>{children[ids.indexOf(id)]}</NaturalPanel>
      </div>)}
    </ReactGridLayout>}
  </div>;
}
