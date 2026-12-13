"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type RefObject } from "react";
import { canNestCanvasBlock, type CanvasDropPosition } from "../model/canvas-program";
import { canvasDropPosition, planCanvasDrop, type CanvasDrop, type CanvasDropPlan, type CanvasPoint } from "../model/canvas-drop";
import type { Block, Snapshot } from "../model/research-canvas";
import "./canvas-side-drop.css";

type DropPreview = { plan: CanvasDropPlan; element: HTMLElement; rect: DOMRect };

const blockSelector = "article[data-canvas-block]";
const rootDropSelector = "[data-canvas-root-drop]";

function blankCanvasDrop(root: HTMLElement, source: HTMLElement, point: CanvasPoint): CanvasDrop {
  const blocks = root.querySelectorAll<HTMLElement>(`${blockSelector}:not([data-parent-id])`);
  for (const block of blocks) {
    if (source.contains(block)) continue;
    const { top, height } = block.getBoundingClientRect();
    if (point.y < top + height / 2) return { id: block.dataset.canvasBlock, position: "before" };
  }
  return { position: "inside" };
}

type PointerDrag = {
  id: string;
  pointerId: number;
  start: CanvasPoint;
  point: CanvasPoint;
  origin: DOMRect;
  panel: HTMLElement;
  offset: CanvasPoint;
  dragging: boolean;
  lastDrop?: { snapshot: Snapshot; drop: CanvasDrop; plan?: CanvasDropPlan };
  preview?: DropPreview;
};

function movePanel(drag: PointerDrag) {
  const rect = drag.panel.getBoundingClientRect();
  drag.offset = {
    x: drag.point.x - drag.start.x + drag.origin.left - (rect.left - drag.offset.x),
    y: drag.point.y - drag.start.y + drag.origin.top - (rect.top - drag.offset.y),
  };
  drag.panel.style.translate = `${drag.offset.x}px ${drag.offset.y}px`;
}

function planForDrag(drag: PointerDrag, snapshot: Snapshot, grid: Block[], nestable: ReadonlySet<string>, drop: CanvasDrop) {
  const last = drag.lastDrop;
  if (last && last.snapshot === snapshot && last.drop.id === drop.id && last.drop.position === drop.position) return last.plan;
  const plan = planCanvasDrop(snapshot, drag.id, drop, nestable, grid);
  drag.lastDrop = { snapshot, drop, plan };
  return plan;
}

type Props = {
  root: RefObject<HTMLDivElement | null>;
  snapshot: Snapshot;
  gridBlocks: Block[];
  disabled: boolean;
  onLayouts: (layouts: Map<string, Block["layout"]>) => void;
  onMove?: (id: string, target: string | undefined, position: CanvasDropPosition) => void;
};

/** One pointer gesture moves the grid panel while leaving its React subtree mounted. */
export function useCanvasDrag({ root, snapshot, gridBlocks, disabled, onLayouts, onMove }: Props) {
  const nestable = useMemo(() => new Set(snapshot.blocks.filter(block => canNestCanvasBlock(snapshot, block.id)).map(block => block.id)), [snapshot]);
  const latest = useRef({ snapshot, gridBlocks, disabled, onLayouts, onMove, nestable });
  latest.current = { snapshot, gridBlocks, disabled, onLayouts, onMove, nestable };
  const active = useRef<PointerDrag | undefined>(undefined);
  const [sourceId, setSourceId] = useState<string>();
  const [preview, setPreview] = useState<DropPreview>();

  const cancel = useCallback(() => {
    if (!active.current) return;
    active.current.panel.style.removeProperty("translate");
    active.current = undefined;
    setSourceId(undefined);
    setPreview(undefined);
  }, []);

  const landing = useCallback((point: CanvasPoint) => {
    const state = active.current, element = root.current;
    const current = latest.current;
    if (!state || !element || current.disabled) return;
    const hits = document.elementsFromPoint(point.x, point.y);
    const top = hits[0];
    const pane = element.closest(".research-canvas-pane");
    if (!top || (!element.contains(top) && top !== pane)) return;
    const origin = state.origin;
    const overOrigin = point.x >= origin.left && point.x <= origin.right && point.y >= origin.top && point.y <= origin.bottom;
    for (const hit of hits) {
      const boundary = hit.closest<HTMLElement>(blockSelector);
      if (!boundary || !element.contains(boundary) || state.panel.contains(boundary)) continue;
      const id = boundary.dataset.canvasBlock!;
      // The moving subtree is transparent to hit testing. Do not reinterpret its
      // original footprint as a drop into the ancestor underneath it.
      if (overOrigin) {
        for (let parent = current.snapshot.blocks.find(block => block.id === state.id)?.parentId; parent;
          parent = current.snapshot.blocks.find(block => block.id === parent)?.parentId) {
          if (parent === id) return;
        }
      }
      const position = canvasDropPosition(boundary.getBoundingClientRect(), point, current.nestable.has(id));
      const next = planForDrag(state, current.snapshot, current.gridBlocks, current.nestable, { id, position });
      return next && (next.layouts || current.onMove) ? next : undefined;
    }
    const rootEnd = top.closest(rootDropSelector);
    if (overOrigin || (!rootEnd && top !== pane && top !== element && !top.closest(".research-canvas-runtime"))) return;
    const drop = rootEnd
      ? { position: "inside" as const }
      : blankCanvasDrop(element, state.panel, point);
    const next = planForDrag(state, current.snapshot, current.gridBlocks, current.nestable, drop);
    return next && (next.layouts || current.onMove) ? next : undefined;
  }, [root]);

  const update = useCallback((point: CanvasPoint) => {
    const drag = active.current;
    if (!drag) return;
    const next = landing(point);
    const previous = drag.preview;
    if (!next && !previous) return;

    let element = previous?.plan === next ? previous?.element : undefined;
    if (next && !element?.isConnected) {
      const selector = next.marker.id
        ? `${blockSelector}[data-canvas-block="${CSS.escape(next.marker.id)}"]`
        : rootDropSelector;
      element = root.current?.querySelector<HTMLElement>(selector) ?? undefined;
    }
    const rect = element?.getBoundingClientRect();
    if (previous && previous.plan === next && rect && previous.rect.x === rect.x && previous.rect.y === rect.y
      && previous.rect.width === rect.width && previous.rect.height === rect.height) return;
    drag.preview = next && element && rect ? { plan: next, element, rect } : undefined;
    setPreview(drag.preview);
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

  return { sourceId, nestable, plan: preview?.plan, markerRect: preview?.rect, start };
}
