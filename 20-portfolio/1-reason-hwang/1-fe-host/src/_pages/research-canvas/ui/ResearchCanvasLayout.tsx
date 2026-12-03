"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import ReactGridLayout, { noCompactor, useContainerWidth, type Layout, type LayoutItem } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import { adjustCanvasGrid, CANVAS_GRID_COLUMNS, CANVAS_GRID_GAP, CANVAS_GRID_ROW_HEIGHT } from "../model/canvas-grid";
import type { Block } from "../model/research-canvas";

export type CanvasLayouts = Map<string, Block["layout"]>;

// Keep the pointer's proposed coordinates so the canvas model can resolve the collision.
const previewCompactor = { ...noCompactor, allowOverlap: true };

type Props = {
  ids: string[];
  children: ReactNode[];
  blocks: Block[];
  layouts: CanvasLayouts;
  disabled: boolean;
  onLayouts?: (layouts: CanvasLayouts) => void;
};

/** The grid stays inside the one Renderer, including nested panels and shared Queries. */
export function ResearchCanvasLayout({ ids, children, blocks, layouts, disabled, onLayouts }: Props) {
  const { width, containerRef, mounted } = useContainerWidth();
  const narrow = width < 360;
  const active = useRef(false);
  const [gesture, setGesture] = useState(0);
  const owner = blocks.find(block => block.id === ids[0])?.parentId ?? "root";
  const layout = ids.map(id => {
    const block = blocks.find(block => block.id === id)!;
    return { i: id, ...layouts.get(id)!, static: block.pinned, minW: 4, minH: 4, maxH: 40 };
  });

  useEffect(() => {
    function cancel(event: KeyboardEvent) {
      if (event.key !== "Escape" || !active.current) return;
      active.current = false;
      setGesture(value => value + 1);
    }
    document.addEventListener("keydown", cancel, true);
    return () => document.removeEventListener("keydown", cancel, true);
  }, []);

  function finish(type: "move" | "resize", value: Layout, item: LayoutItem | null) {
    if (!active.current) return;
    active.current = false;
    if (!item) return;
    const before = layouts.get(item.i);
    if (!before) return;
    const siblings = blocks.filter(block => ids.includes(block.id))
      .map(block => ({ ...block, layout: layouts.get(block.id)! }));
    const changed = !disabled && adjustCanvasGrid(siblings, item.i, {
      type,
      columns: type === "move" ? item.x - before.x : item.w - before.w,
      rows: type === "move" ? item.y - before.y : item.h - before.h,
    });
    if (changed && onLayouts) {
      onLayouts(new Map([...layouts, ...changed]));
    } else if (value.some(({ i, x, y, w, h }) => {
      const original = layouts.get(i);
      return original && (original.x !== x || original.y !== y || original.w !== w || original.h !== h);
    })) {
      setGesture(previous => previous + 1);
    }
  }

  return <div ref={containerRef} className="research-canvas-layout" data-grid-owner={owner}>
    {mounted && (narrow ? <div className="research-canvas-grid-stack">{children}</div> : <ReactGridLayout
      key={gesture} width={width} layout={layout} compactor={previewCompactor}
      gridConfig={{ cols: CANVAS_GRID_COLUMNS, rowHeight: CANVAS_GRID_ROW_HEIGHT,
        margin: [CANVAS_GRID_GAP, CANVAS_GRID_GAP], containerPadding: [0, 0] }}
      dragConfig={{ enabled: !disabled, handle: `.research-canvas-drag[data-grid-parent="${owner}"]` }}
      resizeConfig={{ enabled: !disabled, handles: ["se"] }}
      onDragStart={() => { active.current = true; }} onResizeStart={() => { active.current = true; }}
      onDragStop={(value, _old, item) => finish("move", value, item)}
      onResizeStop={(value, _old, item) => finish("resize", value, item)}>
      {ids.map((id, index) => <div key={id} className="research-canvas-grid-panel">{children[index]}</div>)}
    </ReactGridLayout>)}
  </div>;
}
