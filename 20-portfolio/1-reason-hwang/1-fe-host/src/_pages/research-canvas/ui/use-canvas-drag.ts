"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { canNestCanvasBlock, type CanvasDropPosition } from "../model/canvas-program";
import { canvasDropPosition, planCanvasDrop, type CanvasDropPlan, type CanvasPoint } from "../model/canvas-drop";
import type { Block, Snapshot } from "../model/research-canvas";

function pointer(event: Event): CanvasPoint | undefined {
  if ("clientX" in event) return { x: (event as MouseEvent).clientX, y: (event as MouseEvent).clientY };
  if ("changedTouches" in event) {
    const touch = (event as TouchEvent).touches[0] ?? (event as TouchEvent).changedTouches[0];
    if (touch) return { x: touch.clientX, y: touch.clientY };
  }
}

type Props = {
  root: RefObject<HTMLDivElement | null>;
  snapshot: Snapshot;
  disabled: boolean;
  onLayouts: (layouts: Map<string, Block["layout"]>) => void;
  onMove?: (id: string, target: string | undefined, position: CanvasDropPosition) => void;
};

/** All nested RGLs share a single pointer transaction and one authoritative landing plan. */
export function useCanvasDrag({ root, snapshot, disabled, onLayouts, onMove }: Props) {
  const nestable = useMemo(() => new Set(snapshot.blocks.filter(block => canNestCanvasBlock(snapshot, block.id)).map(block => block.id)), [snapshot]);
  const latest = useRef({ snapshot, disabled, onLayouts, onMove, nestable });
  latest.current = { snapshot, disabled, onLayouts, onMove, nestable };
  const active = useRef<{ id: string; point?: CanvasPoint; origin?: DOMRect } | undefined>(undefined);
  const [sourceId, setSourceId] = useState<string>();
  const [plan, setPlan] = useState<CanvasDropPlan>();
  const [markerRect, setMarkerRect] = useState<DOMRect>();
  const [reset, setReset] = useState(0);

  const cancel = useCallback(() => {
    if (!active.current) return;
    active.current = undefined;
    setSourceId(undefined);
    setPlan(undefined);
    setMarkerRect(undefined);
    setReset(value => value + 1);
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
      if (!boundary || !element.contains(boundary)) continue;
      const id = boundary.dataset.canvasBlock!;
      // The moving subtree is transparent to hit testing. Do not reinterpret its
      // original footprint as a drop into the ancestor underneath it.
      const origin = state.origin;
      if (origin && point.x >= origin.left && point.x <= origin.right && point.y >= origin.top && point.y <= origin.bottom) {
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

  const move = useCallback((event: Event) => {
    if (!active.current) return;
    const point = pointer(event);
    if (!point) return;
    active.current.point = point;
    update(point);
  }, [update]);

  const start = useCallback((id: string, event: Event) => {
    const current = latest.current;
    if (current.disabled || current.snapshot.blocks.find(block => block.id === id)?.pinned) return;
    const element = Array.from(root.current?.querySelectorAll<HTMLElement>("article[data-canvas-block]") ?? [])
      .find(node => node.dataset.canvasBlock === id);
    active.current = { id, point: pointer(event), origin: element?.getBoundingClientRect() };
    setSourceId(id);
    setPlan(undefined);
    setMarkerRect(undefined);
  }, [root]);

  const stop = useCallback((event: Event) => {
    const state = active.current;
    if (!state) return;
    const point = pointer(event) ?? state.point;
    const next = point && landing(point);
    cancel();
    if (!next || latest.current.disabled) return;
    if (next.layouts) latest.current.onLayouts(next.layouts);
    else latest.current.onMove?.(state.id, next.drop.id, next.drop.position);
  }, [cancel, landing]);

  useEffect(() => { cancel(); }, [snapshot, disabled, cancel]);
  useEffect(() => {
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") cancel(); };
    const scroll = () => { if (active.current?.point) update(active.current.point); };
    document.addEventListener("keydown", key, true);
    document.addEventListener("scroll", scroll, true);
    window.addEventListener("blur", cancel);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("touchcancel", cancel);
    return () => {
      active.current = undefined;
      document.removeEventListener("keydown", key, true);
      document.removeEventListener("scroll", scroll, true);
      window.removeEventListener("blur", cancel);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("touchcancel", cancel);
    };
  }, [cancel, update]);

  return { sourceId, plan, markerRect, start, move, stop, reset };
}
