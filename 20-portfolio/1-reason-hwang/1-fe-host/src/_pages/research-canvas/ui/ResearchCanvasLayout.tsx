"use client";

import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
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
};

function NaturalPanel({ id, onHeight, children }: { id: string; onHeight: (id: string, height: number) => void; children: ReactNode }) {
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = content.current;
    if (!element) return;
    const measure = () => onHeight(id, Math.max(1, Math.ceil(element.getBoundingClientRect().height)));
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, [id, onHeight]);
  return <div ref={content} className="research-canvas-natural-panel">{children}</div>;
}

const panelGap = 12;
const rowHeight = 1;

export function ResearchCanvasLayout({ ids, children, blocks, layouts }: Props) {
  const { width, containerRef, mounted } = useContainerWidth();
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

  return <div ref={containerRef} data-openui-component="CanvasGrid" className="research-canvas-layout" data-grid-owner={owner}>
    {mounted && <ReactGridLayout width={width} layout={layout} compactor={noCompactor}
      autoSize={false} style={{ height: Math.max(0, bottom * (rowHeight + panelGap) - panelGap) }}
      gridConfig={{ cols: 1, rowHeight, margin: [panelGap, panelGap], containerPadding: [0, 0] }}
      dragConfig={{ enabled: false }}
      resizeConfig={{ enabled: false, handles: [] }}>
      {ordered.map(id => <div key={id} className="research-canvas-grid-panel">
        <NaturalPanel id={id} onHeight={reportHeight}>{children[ids.indexOf(id)]}</NaturalPanel>
      </div>)}
    </ReactGridLayout>}
  </div>;
}
