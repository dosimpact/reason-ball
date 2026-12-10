"use client";

import { createContext, useContext, type ComponentType, type ReactNode } from "react";
import { defineComponent } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { children } from "../style";

export const CanvasBoundaryContext = createContext<((id: string, title: string, children: ReactNode) => ReactNode) | null>(null);
export const CanvasGridContext = createContext<((ids: string[], children: ReactNode[]) => ReactNode) | null>(null);

/** Internal runtime adapter. Stored/AI programs keep their ordinary layout declarations. */
export const CanvasGrid = defineComponent({
  name: "CanvasGrid",
  props: z.object({ ids: z.array(z.string()), children }),
  description: "Internal canvas grid projection.",
  component: function CanvasGridView({ props, renderNode }) {
    const grid = useContext(CanvasGridContext);
    const nodes = props.children.map((child: unknown) => renderNode(child));
    return grid ? grid(props.ids, nodes) : <>{nodes}</>;
  },
});

export interface CanvasItemFrameProps {
  title: string;
  children: ReactNode;
}

/** Shared React frame; the OpenUI adapter below only supplies rendered children. */
function CanvasItemFrame({ title, children }: CanvasItemFrameProps) {
  return <section className="iui-canvas-item" aria-label={title}>{children}</section>;
}

type CanvasBlockBoundaryProps = CanvasItemFrameProps & { id: string };

export function withCanvasBoundary(Frame: ComponentType<CanvasItemFrameProps>) {
  return function CanvasBoundary({ id, title, children }: CanvasBlockBoundaryProps) {
    const boundary = useContext(CanvasBoundaryContext);
    if (boundary) return boundary(id, title, children);
    return <Frame title={title}>{children}</Frame>;
  };
}

export const CanvasBlockBoundary = withCanvasBoundary(CanvasItemFrame);

/** Compatibility adapter for saved programs authored before React owns the boundary. */
export const LegacyCanvasItem = defineComponent({
  name: "CanvasItem",
  props: z.object({ id: z.string().min(1), title: z.string().min(1), children }),
  description: "Read-only catalog compatibility for saved CanvasItem calls.",
  component: function CanvasItemView({ props, renderNode }) {
    return <CanvasBlockBoundary id={props.id} title={props.title}>
      {renderNode(props.children)}
    </CanvasBlockBoundary>;
  },
});
