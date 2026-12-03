"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type RefObject } from "react";
import { canNestCanvasBlock, type CanvasDropPosition } from "../model/canvas-program";
import { canvasDropPosition, planCanvasDrop, type CanvasDropPlan, type CanvasPoint } from "../model/canvas-drop";
import type { Block, Snapshot } from "../model/research-canvas";

type PointerDrag = {
  id: string;
  pointerId: number;
  start: CanvasPoint;
  point: CanvasPoint;
  origin: DOMRect;
  panel: HTMLElement;
  offset: CanvasPoint;
  dragging: boolean;
};

function movePanel(drag: PointerDrag) {
  const rect = drag.panel.getBoundingClientRect();
  drag.offset = {
    x: drag.point.x - drag.start.x + drag.origin.left - (rect.left - drag.offset.x),
    y: drag.point.y - drag.start.y + drag.origin.top - (rect.top - drag.offset.y),
  };
  drag.panel.style.translate = `${drag.offset.x}px ${drag.offset.y}px`;
}

type Props = {
  root: RefObject<HTMLDivElement | null>;
  snapshot: Snapshot;
  disabled: boolean;
  onLayouts: (layouts: Map<string, Block["layout"]>) => void;
  onMove?: (id: string, target: string | undefined, position: CanvasDropPosition) => void;
};

/** One pointer gesture moves the grid panel while leaving its React subtree mounted. */
export function useCanvasDrag({ root, snapshot, disabled, onLayouts, onMove }: Props) {
  const nestable = useMemo(() => new Set(snapshot.blocks.filter(block => canNestCanvasBlock(snapshot, block.id)).map(block => block.id)), [snapshot]);
  const latest = useRef({ snapshot, disabled, onLayouts, onMove, nestable });
  latest.current = { snapshot, disabled, onLayouts, onMove, nestable };
  const active = useRef<PointerDrag | undefined>(undefined);
  const [sourceId, setSourceId] = useState<string>();
  const [plan, setPlan] = useState<CanvasDropPlan>();
  const [markerRect, setMarkerRect] = useState<DOMRect>();

  const cancel = useCallback(() => {
    if (!active.current) return;
    active.current.panel.style.removeProperty("translate");
    active.current = undefined;
    setSourceId(undefined);
    setPlan(undefined);
    setMarkerRect(undefined);
  }, []);

  const landing = useCallback((point: CanvasPoint) => {
    const state = active.current, element = root.current;
    const current = latest.current;
    if (!state || !element || current.disabled) return;
    const hits = document.elementsFromPoint(point.x, point.y);
    if (!hits[0] || !element.contains(hits[0])) return;
    if (hits.some(hit => hit.closest("[data-canvas-root-drop]"))) {
      return current.onMove ? planCanvasDrop(current.snapshot, state.id, { position: "inside" }, current.nestable) : undefined;
    }
    for (const hit of hits) {
      const boundary = hit.closest<HTMLElement>("article[data-canvas-block]");
      if (!boundary || !element.contains(boundary) || state.panel.contains(boundary)) continue;
      const id = boundary.dataset.canvasBlock!;
      // The moving subtree is transparent to hit testing. Do not reinterpret its
      // original footprint as a drop into the ancestor underneath it.
      const origin = state.origin;
      if (point.x >= origin.left && point.x <= origin.right && point.y >= origin.top && point.y <= origin.bottom) {
        for (let parent = current.snapshot.blocks.find(block => block.id === state.id)?.parentId; parent;
          parent = current.snapshot.blocks.find(block => block.id === parent)?.parentId) {
          if (parent === id) return;
        }
      }
      const position = canvasDropPosition(boundary.getBoundingClientRect(), point.y, current.nestable.has(id));
      const next = planCanvasDrop(current.snapshot, state.id, { id, position }, current.nestable);
      return next && (next.layouts || current.onMove) ? next : undefined;
    }
  }, [root]);

  const update = useCallback((point: CanvasPoint) => {
    const next = landing(point);
    setPlan(next);
    const element = next?.marker.id
      ? Array.from(root.current?.querySelectorAll<HTMLElement>("article[data-canvas-block]") ?? [])
        .find(node => node.dataset.canvasBlock === next.marker.id)
      : next ? root.current?.querySelector<HTMLElement>("[data-canvas-root-drop]") : undefined;
    setMarkerRect(element?.getBoundingClientRect());
  }, [landing, root]);

  const start = useCallback((id: string, event: ReactPointerEvent<HTMLButtonElement>) => {
    if (active.current || event.button !== 0 || !event.isPrimary || latest.current.disabled
      || latest.current.snapshot.blocks.find(block => block.id === id)?.pinned) return;
    const panel = event.currentTarget.closest<HTMLElement>(".research-canvas-grid-panel");
    if (!panel) return;
    const point = { x: event.clientX, y: event.clientY };
    active.current = {
      id, pointerId: event.pointerId, start: point, point, origin: panel.getBoundingClientRect(),
      panel, offset: { x: 0, y: 0 }, dragging: false,
    };
  }, []);

  useEffect(() => { cancel(); }, [snapshot, disabled, cancel]);
  useEffect(() => {
    const move = (event: PointerEvent) => {
      const drag = active.current;
      if (drag?.pointerId !== event.pointerId) return;
      drag.point = { x: event.clientX, y: event.clientY };
      if (!drag.dragging) {
        if (Math.hypot(drag.point.x - drag.start.x, drag.point.y - drag.start.y) < 4) return;
        drag.dragging = true;
        setSourceId(drag.id);
        window.getSelection()?.removeAllRanges();
      }
      event.preventDefault();
      movePanel(drag);
      update(drag.point);
    };
    const stop = (event: PointerEvent) => {
      const drag = active.current;
      if (drag?.pointerId !== event.pointerId) return;
      const next = drag.dragging && landing({ x: event.clientX, y: event.clientY });
      cancel();
      if (!next || latest.current.disabled) return;
      if (next.layouts) latest.current.onLayouts(next.layouts);
      else latest.current.onMove?.(drag.id, next.drop.id, next.drop.position);
    };
    const interrupt = (event: PointerEvent) => {
      if (active.current?.pointerId === event.pointerId) cancel();
    };
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") cancel(); };
    const scroll = () => {
      const drag = active.current;
      if (!drag?.dragging) return;
      movePanel(drag);
      update(drag.point);
    };
    document.addEventListener("pointermove", move, { capture: true, passive: false });
    document.addEventListener("pointerup", stop, true);
    document.addEventListener("pointercancel", interrupt, true);
    document.addEventListener("keydown", key, true);
    document.addEventListener("scroll", scroll, true);
    window.addEventListener("blur", cancel);
    return () => {
      const drag = active.current;
      drag?.panel.style.removeProperty("translate");
      active.current = undefined;
      document.removeEventListener("pointermove", move, true);
      document.removeEventListener("pointerup", stop, true);
      document.removeEventListener("pointercancel", interrupt, true);
      document.removeEventListener("keydown", key, true);
      document.removeEventListener("scroll", scroll, true);
      window.removeEventListener("blur", cancel);
    };
  }, [cancel, landing, update]);

  return { sourceId, plan, markerRect, start };
}
