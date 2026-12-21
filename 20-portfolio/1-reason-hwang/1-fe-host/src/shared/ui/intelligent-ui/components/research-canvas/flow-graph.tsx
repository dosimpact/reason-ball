"use client";

import { defineComponent } from "@openuidev/react-lang";
import { useId, useState } from "react";
import { z } from "zod/v4";

const graphTone = z.enum(["neutral", "info", "success", "warning", "danger"]);
export type GraphTone = z.infer<typeof graphTone>;

export const graphNodeSchema = z.object({
  id: z.string().min(1),
  label: z.string().min(1),
  group: z.string().optional(),
  value: z.string().optional(),
  subtitle: z.string().optional(),
  detail: z.string().optional(),
  tone: graphTone.optional(),
  tier: z.number().int().min(0).max(5).optional(),
});

export const graphEdgeSchema = z.object({
  source: z.string().min(1),
  target: z.string().min(1),
  label: z.string().optional(),
  value: z.string().optional(),
  tone: graphTone.optional(),
  dashed: z.boolean().optional(),
  bidirectional: z.boolean().optional(),
});

export type FlowGraphNode = z.infer<typeof graphNodeSchema>;
export type FlowGraphEdge = z.infer<typeof graphEdgeSchema>;
export type FlowGraphLayoutMode = "layered" | "circular";

export type PositionedNode = FlowGraphNode & {
  x: number;
  y: number;
  width: number;
  height: number;
  col: number;
  row: number;
  tone: GraphTone;
};

export type PositionedEdge = FlowGraphEdge & {
  index: number;
  path: string;
  labelX: number;
  labelY: number;
  tone: GraphTone;
  direction: "forward" | "backward" | "vertical" | "circular";
};

export type LaneHeader = {
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
};

export type FlowGraphLayoutResult = {
  width: number;
  height: number;
  nodes: PositionedNode[];
  edges: PositionedEdge[];
  lanes: LaneHeader[];
};

const NODE_W = 176;
const NODE_H = 74;
const COL_GAP = 96;
const ROW_GAP = 28;
const PAD_X = 36;
const BACKWARD_ARC_BAND = 56;

function truncate(text: string, limit: number): string {
  return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
}

function edgeText(edge: Pick<FlowGraphEdge, "label" | "value">): string {
  return [edge.label, edge.value].filter(Boolean).join(" · ");
}

function toneStroke(tone: GraphTone): string {
  switch (tone) {
    case "info":
      return "var(--iui-info)";
    case "success":
      return "var(--iui-success)";
    case "warning":
      return "var(--iui-warning)";
    case "danger":
      return "var(--iui-danger)";
    default:
      return "var(--iui-chart-neutral)";
  }
}

function toneSurface(tone: GraphTone): string {
  switch (tone) {
    case "info":
      return "var(--iui-info-soft)";
    case "success":
      return "var(--iui-success-soft)";
    case "warning":
      return "var(--iui-warning-soft)";
    case "danger":
      return "var(--iui-danger-soft)";
    default:
      return "color-mix(in srgb, var(--iui-chart-neutral) 10%, var(--chart-surface))";
  }
}

function assignBfsColumns(nodes: FlowGraphNode[], edges: FlowGraphEdge[]): Map<string, number> {
  const incoming = new Map<string, number>();
  const outgoing = new Map<string, string[]>();
  for (const node of nodes) {
    incoming.set(node.id, 0);
    outgoing.set(node.id, []);
  }
  for (const edge of edges) {
    if (edge.source === edge.target) continue;
    incoming.set(edge.target, (incoming.get(edge.target) ?? 0) + 1);
    outgoing.get(edge.source)?.push(edge.target);
  }
  const depth = new Map<string, number>();
  const queue = nodes
    .filter(node => (incoming.get(node.id) ?? 0) === 0)
    .map(node => node.id);
  if (!queue.length && nodes.length) queue.push(nodes[0].id);
  for (const id of queue) depth.set(id, 0);

  let cursor = 0;
  while (cursor < queue.length) {
    const id = queue[cursor++];
    const nextDepth = (depth.get(id) ?? 0) + 1;
    for (const target of outgoing.get(id) ?? []) {
      if (!depth.has(target)) {
        depth.set(target, nextDepth);
        queue.push(target);
      }
    }
  }
  // Connect disconnected components without overlapping earlier columns.
  for (const node of nodes) {
    if (!depth.has(node.id)) {
      depth.set(node.id, 0);
      const compQueue = [node.id];
      while (compQueue.length) {
        const id = compQueue.shift()!;
        const nextDepth = (depth.get(id) ?? 0) + 1;
        for (const target of outgoing.get(id) ?? []) {
          if (!depth.has(target)) {
            depth.set(target, nextDepth);
            compQueue.push(target);
          }
        }
      }
    }
  }
  return depth;
}

function assignLayeredColumns(nodes: FlowGraphNode[], edges: FlowGraphEdge[]): {
  columnOf: Map<string, number>;
  groupOrder: string[];
  useGroupLanes: boolean;
} {
  const groups = nodes.map(node => node.group?.trim() ?? "").filter(Boolean);
  const groupOrder = [...new Set(groups)];
  const hasExplicitTiers = nodes.some(node => typeof node.tier === "number");
  const columnOf = new Map<string, number>();

  if (hasExplicitTiers) {
    const bfsFallback = assignBfsColumns(nodes, edges);
    const groupCol = new Map(groupOrder.map((group, index) => [group, index]));
    const rawCols = new Map<string, number>();
    for (const node of nodes) {
      if (typeof node.tier === "number") {
        rawCols.set(node.id, node.tier);
      } else if (node.group?.trim() && groupCol.has(node.group.trim())) {
        rawCols.set(node.id, groupCol.get(node.group.trim())!);
      } else {
        rawCols.set(node.id, bfsFallback.get(node.id) ?? 0);
      }
    }
    const sorted = [...new Set(rawCols.values())].sort((a, b) => a - b);
    const compact = new Map(sorted.map((value, index) => [value, index]));
    for (const [id, col] of rawCols) columnOf.set(id, compact.get(col) ?? 0);
    // Keep group lane headers only when every distinct column matches a single non-empty group.
    const colGroups = new Map<number, Set<string>>();
    for (const node of nodes) {
      const col = columnOf.get(node.id) ?? 0;
      const g = node.group?.trim();
      if (!colGroups.has(col)) colGroups.set(col, new Set());
      if (g) colGroups.get(col)!.add(g);
    }
    const oneGroupPerCol = groupOrder.length >= 2
      && [...colGroups.values()].every(set => set.size === 1)
      && colGroups.size === groupOrder.length;
    return { columnOf, groupOrder, useGroupLanes: oneGroupPerCol };
  }

  if (groupOrder.length >= 2 && nodes.every(node => Boolean(node.group?.trim()))) {
    const indexByGroup = new Map(groupOrder.map((group, index) => [group, index]));
    for (const node of nodes) {
      columnOf.set(node.id, indexByGroup.get(node.group!.trim()) ?? 0);
    }
    return { columnOf, groupOrder, useGroupLanes: true };
  }

  return { columnOf: assignBfsColumns(nodes, edges), groupOrder: [], useGroupLanes: false };
}

function layoutLayered(nodes: FlowGraphNode[], edges: FlowGraphEdge[]): FlowGraphLayoutResult {
  const { columnOf, groupOrder, useGroupLanes } = assignLayeredColumns(nodes, edges);
  const colBuckets = new Map<number, FlowGraphNode[]>();
  for (const node of nodes) {
    const col = columnOf.get(node.id) ?? 0;
    const list = colBuckets.get(col) ?? [];
    list.push(node);
    colBuckets.set(col, list);
  }
  const colCount = Math.max(1, ...[...colBuckets.keys()].map(col => col + 1));
  const maxRows = Math.max(1, ...[...colBuckets.values()].map(list => list.length));

  const hasBackward = edges.some(edge => (columnOf.get(edge.source) ?? 0) > (columnOf.get(edge.target) ?? 0));
  const hasSameColSkip = edges.some(edge => {
    const sc = columnOf.get(edge.source) ?? 0;
    const tc = columnOf.get(edge.target) ?? 0;
    if (sc !== tc) return false;
    const list = colBuckets.get(sc) ?? [];
    const sr = list.findIndex(item => item.id === edge.source);
    const tr = list.findIndex(item => item.id === edge.target);
    return Math.abs(sr - tr) > 1 || edge.source === edge.target;
  });

  const headerGutter = useGroupLanes ? 48 : 24;
  const topArcPad = hasBackward ? BACKWARD_ARC_BAND : 16;
  const bottomArcPad = hasBackward ? BACKWARD_ARC_BAND + 12 : 24;
  const rightExtra = hasSameColSkip ? 44 : 0;
  const gridHeight = maxRows * NODE_H + (maxRows - 1) * ROW_GAP;
  const nodesTop = headerGutter + topArcPad;
  const width = PAD_X * 2 + colCount * NODE_W + Math.max(0, colCount - 1) * COL_GAP + rightExtra;
  const height = nodesTop + gridHeight + bottomArcPad;

  const positionedNodes: PositionedNode[] = [];
  for (let col = 0; col < colCount; col++) {
    const bucket = colBuckets.get(col) ?? [];
    const stackHeight = bucket.length * NODE_H + Math.max(0, bucket.length - 1) * ROW_GAP;
    const startY = nodesTop + (gridHeight - stackHeight) / 2;
    const x = PAD_X + col * (NODE_W + COL_GAP);
    bucket.forEach((node, row) => {
      positionedNodes.push({
        ...node,
        x,
        y: startY + row * (NODE_H + ROW_GAP),
        width: NODE_W,
        height: NODE_H,
        col,
        row,
        tone: node.tone ?? "neutral",
      });
    });
  }

  const byId = new Map(positionedNodes.map(node => [node.id, node]));
  const lanes: LaneHeader[] = useGroupLanes
    ? Array.from({ length: colCount }, (_, col) => {
        const sample = (colBuckets.get(col) ?? [])[0];
        const label = sample?.group?.trim() || groupOrder[col] || `단계 ${col + 1}`;
        return {
          label,
          x: PAD_X + col * (NODE_W + COL_GAP) - 10,
          y: 12,
          width: NODE_W + 20,
          height: gridHeight + topArcPad + headerGutter - 6,
        };
      })
    : [];

  const pairCount = new Map<string, number>();
  let backwardSeen = 0;
  const positionedEdges: PositionedEdge[] = edges.map((edge, index) => {
    const src = byId.get(edge.source)!;
    const tgt = byId.get(edge.target)!;
    const pairKey = [edge.source, edge.target].sort().join("->");
    const pairIdx = pairCount.get(pairKey) ?? 0;
    pairCount.set(pairKey, pairIdx + 1);
    const laneOffset = pairIdx === 0 ? 0 : (pairIdx % 2 === 1 ? 1 : -1) * Math.ceil(pairIdx / 2) * 14;
    const tone: GraphTone = edge.tone ?? "neutral";

    if (src.col < tgt.col) {
      const x1 = src.x + src.width;
      const y1 = src.y + src.height / 2 + laneOffset * 0.4;
      const x2 = tgt.x;
      const y2 = tgt.y + tgt.height / 2 + laneOffset * 0.4;
      const dx = Math.max(36, (x2 - x1) * 0.45);
      const path = `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
      const t = (tgt.col - src.col) > 1 ? 0.35 : 0.5;
      const mt = 1 - t;
      const labelX = mt ** 3 * x1 + 3 * mt ** 2 * t * (x1 + dx) + 3 * mt * t ** 2 * (x2 - dx) + t ** 3 * x2;
      const labelY = mt ** 3 * y1 + 3 * mt ** 2 * t * y1 + 3 * mt * t ** 2 * y2 + t ** 3 * y2 + laneOffset * 0.5 - 8;
      return { ...edge, index, path, labelX, labelY, tone, direction: "forward" };
    }

    if (src.col > tgt.col) {
      // Alternate outer return arcs (bottom first, then top) so circular feedback stays clear.
      const useBottom = backwardSeen % 2 === 0;
      const bandStep = Math.floor(backwardSeen / 2) * 18;
      backwardSeen += 1;
      const x1 = src.x + src.width / 2;
      const x2 = tgt.x + tgt.width / 2;
      const y1 = useBottom ? src.y + src.height : src.y;
      const y2 = useBottom ? tgt.y + tgt.height : tgt.y;
      const arcY = useBottom
        ? nodesTop + gridHeight + 34 + bandStep
        : nodesTop - 28 - bandStep;
      const path = `M${x1},${y1} C${x1},${arcY} ${x2},${arcY} ${x2},${y2}`;
      const labelX = (x1 + x2) / 2;
      const labelY = 0.125 * y1 + 0.375 * arcY + 0.375 * arcY + 0.125 * y2 + (useBottom ? 12 : -10);
      return { ...edge, index, path, labelX, labelY, tone, direction: "backward" };
    }

    if (src.id === tgt.id) {
      const sx = src.x + src.width;
      const sy = src.y + src.height * 0.3;
      const ex = src.x + src.width;
      const ey = src.y + src.height * 0.72;
      const path = `M${sx},${sy} C${sx + 44},${sy - 14} ${ex + 44},${ey + 14} ${ex},${ey}`;
      return { ...edge, index, path, labelX: sx + 38, labelY: src.y + src.height / 2, tone, direction: "vertical" };
    }

    const rowDelta = tgt.row - src.row;
    if (Math.abs(rowDelta) === 1 && laneOffset === 0) {
      const down = rowDelta > 0;
      const x1 = src.x + src.width / 2;
      const y1 = down ? src.y + src.height : src.y;
      const x2 = tgt.x + tgt.width / 2;
      const y2 = down ? tgt.y : tgt.y + tgt.height;
      const path = `M${x1},${y1} L${x2},${y2}`;
      return { ...edge, index, path, labelX: x1 + 12, labelY: (y1 + y2) / 2, tone, direction: "vertical" };
    }

    const sideRight = src.x + src.width;
    const y1 = src.y + src.height / 2;
    const y2 = tgt.y + tgt.height / 2;
    const ctrlX = sideRight + 42 + Math.abs(laneOffset);
    const path = `M${sideRight},${y1} C${ctrlX},${y1} ${ctrlX},${y2} ${sideRight},${y2}`;
    return {
      ...edge,
      index,
      path,
      labelX: sideRight + 32 + Math.abs(laneOffset),
      labelY: (y1 + y2) / 2,
      tone,
      direction: "vertical",
    };
  });

  return { width, height, nodes: positionedNodes, edges: positionedEdges, lanes };
}

function ellipsePort(cx: number, cy: number, halfW: number, halfH: number, targetX: number, targetY: number) {
  const dx = targetX - cx;
  const dy = targetY - cy;
  if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) return { x: cx, y: cy };
  const scaleX = Math.abs(dx) / halfW;
  const scaleY = Math.abs(dy) / halfH;
  const scale = Math.max(scaleX, scaleY, 1e-6);
  return { x: cx + dx / scale, y: cy + dy / scale };
}

function layoutCircular(nodes: FlowGraphNode[], edges: FlowGraphEdge[]): FlowGraphLayoutResult {
  const centerNodes = nodes.some(node => node.tier === 0) && nodes.some(node => (node.tier ?? 1) > 0)
    ? nodes.filter(node => node.tier === 0)
    : [];
  const ringNodes = centerNodes.length ? nodes.filter(node => node.tier !== 0) : nodes;

  const radiusX = Math.max(220, ringNodes.length * 36);
  const radiusY = Math.max(170, ringNodes.length * 26);
  const width = Math.round(radiusX * 2 + NODE_W + 96);
  const height = Math.round(radiusY * 2 + NODE_H + 88);
  const cx = width / 2;
  const cy = height / 2;

  const positionedNodes: PositionedNode[] = [];
  centerNodes.forEach((node, idx) => {
    const spreadY = (idx - (centerNodes.length - 1) / 2) * (NODE_H + 22);
    positionedNodes.push({
      ...node,
      x: cx - NODE_W / 2,
      y: cy - NODE_H / 2 + spreadY,
      width: NODE_W,
      height: NODE_H,
      col: 0,
      row: idx,
      tone: node.tone ?? "neutral",
    });
  });

  ringNodes.forEach((node, idx) => {
    const angle = (idx / Math.max(1, ringNodes.length)) * 2 * Math.PI - Math.PI / 2;
    const nodeCx = cx + Math.cos(angle) * radiusX;
    const nodeCy = cy + Math.sin(angle) * radiusY;
    positionedNodes.push({
      ...node,
      x: nodeCx - NODE_W / 2,
      y: nodeCy - NODE_H / 2,
      width: NODE_W,
      height: NODE_H,
      col: idx + 1,
      row: 0,
      tone: node.tone ?? "neutral",
    });
  });

  const byId = new Map(positionedNodes.map(node => [node.id, node]));
  const pairCount = new Map<string, number>();
  const positionedEdges: PositionedEdge[] = edges.map((edge, index) => {
    const src = byId.get(edge.source)!;
    const tgt = byId.get(edge.target)!;
    const tone: GraphTone = edge.tone ?? "neutral";
    const scx = src.x + src.width / 2;
    const scy = src.y + src.height / 2;
    const tcx = tgt.x + tgt.width / 2;
    const tcy = tgt.y + tgt.height / 2;

    if (src.id === tgt.id) {
      const sx = src.x + src.width;
      const sy = src.y + src.height * 0.3;
      const ey = src.y + src.height * 0.72;
      const path = `M${sx},${sy} C${sx + 44},${sy - 14} ${sx + 44},${ey + 14} ${sx},${ey}`;
      return { ...edge, index, path, labelX: sx + 38, labelY: scy, tone, direction: "circular" };
    }

    const pairKey = [edge.source, edge.target].sort().join("->");
    const pairIdx = pairCount.get(pairKey) ?? 0;
    pairCount.set(pairKey, pairIdx + 1);
    const reverseFactor = edge.source > edge.target ? -1 : 1;
    const curveMagnitude = 20 + pairIdx * 18;

    const p1 = ellipsePort(scx, scy, src.width / 2, src.height / 2, tcx, tcy);
    const p2 = ellipsePort(tcx, tcy, tgt.width / 2, tgt.height / 2, scx, scy);
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const len = Math.hypot(dx, dy) || 1;
    const nx = (-dy / len) * curveMagnitude * reverseFactor;
    const ny = (dx / len) * curveMagnitude * reverseFactor;
    const ctrlX = (p1.x + p2.x) / 2 + nx;
    const ctrlY = (p1.y + p2.y) / 2 + ny;
    const path = `M${p1.x},${p1.y} Q${ctrlX},${ctrlY} ${p2.x},${p2.y}`;
    const labelX = 0.25 * p1.x + 0.5 * ctrlX + 0.25 * p2.x;
    const labelY = 0.25 * p1.y + 0.5 * ctrlY + 0.25 * p2.y;
    return { ...edge, index, path, labelX, labelY, tone, direction: "circular" };
  });

  return { width, height, nodes: positionedNodes, edges: positionedEdges, lanes: [] };
}

/** Compute deterministic SVG layout for directed, cyclic, or multi-sector node-and-edge graphs. */
export function layoutFlowGraph(
  rawNodes: FlowGraphNode[],
  rawEdges: FlowGraphEdge[],
  layout: FlowGraphLayoutMode = "layered",
): FlowGraphLayoutResult {
  const deduped = new Map<string, FlowGraphNode>();
  for (const node of rawNodes) {
    if (node?.id && node?.label && !deduped.has(node.id)) deduped.set(node.id, node);
  }
  const nodes = [...deduped.values()];
  const validIds = new Set(nodes.map(node => node.id));
  const edges = rawEdges.filter(edge => edge && validIds.has(edge.source) && validIds.has(edge.target));
  if (!nodes.length) return { width: 560, height: 220, nodes: [], edges: [], lanes: [] };
  return layout === "circular" ? layoutCircular(nodes, edges) : layoutLayered(nodes, edges);
}

const TONES: GraphTone[] = ["neutral", "info", "success", "warning", "danger"];

export const FlowGraph = defineComponent({
  name: "FlowGraph",
  props: z.object({
    title: z.string(),
    nodes: z.array(graphNodeSchema).min(2).max(24),
    edges: z.array(graphEdgeSchema).min(1).max(48),
    layout: z.enum(["layered", "circular"]).optional(),
  }),
  description:
    "Directed node-and-edge graph diagram for cyclic or multi-sector flows, transmission mechanisms, and system relationships with mixed units. Supports groups/tiers, metric values, status tones, and interactive node inspection. Use FlowGraph (not SankeyDiagram) for circular models like the 5-sector macroeconomic flow or mixed-unit graphs.",
  component: function FlowGraphView({ props: { title, nodes, edges, layout } }) {
    const markerPrefix = useId().replace(/:/g, "");
    const [selectedId, setSelectedId] = useState<string | null>(null);

    const computed = layoutFlowGraph(nodes, edges, layout ?? "layered");
    const activeId = selectedId && computed.nodes.some(node => node.id === selectedId) ? selectedId : null;
    const selectedNode = activeId ? computed.nodes.find(node => node.id === activeId) : undefined;
    const connectedIds = new Set<string>();
    if (activeId) {
      connectedIds.add(activeId);
      for (const edge of computed.edges) {
        if (edge.source === activeId || edge.target === activeId) {
          connectedIds.add(edge.source);
          connectedIds.add(edge.target);
        }
      }
    }

    if (!computed.nodes.length || !computed.edges.length) {
      return (
        <figure data-openui-component="FlowGraph" className="iui-research-canvas-figure iui-flow-graph" aria-label={title}>
          <figcaption>{title}</figcaption>
          <p>표시할 그래프 노드 또는 연결이 없습니다.</p>
        </figure>
      );
    }

    const byId = new Map(computed.nodes.map(node => [node.id, node]));
    const incidentEdges = activeId
      ? computed.edges.filter(edge => edge.source === activeId || edge.target === activeId)
      : [];

    const plot = (
      <div className="iui-research-canvas-table-wrap iui-flow-graph-wrap">
        <svg
          viewBox={`0 0 ${computed.width} ${computed.height}`}
          style={{ minWidth: Math.min(computed.width, 640) }}
          role="img"
          aria-label={title}
        >
          <defs>
            {TONES.map(tone => (
              <g key={tone}>
                <marker
                  id={`${markerPrefix}-end-${tone}`}
                  viewBox="0 0 10 10"
                  refX="8.5"
                  refY="5"
                  markerWidth="6.5"
                  markerHeight="6.5"
                  orient="auto"
                >
                  <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill={toneStroke(tone)} />
                </marker>
                <marker
                  id={`${markerPrefix}-start-${tone}`}
                  viewBox="0 0 10 10"
                  refX="1.5"
                  refY="5"
                  markerWidth="6.5"
                  markerHeight="6.5"
                  orient="auto"
                >
                  <path d="M 10 1.5 L 1 5 L 10 8.5 z" fill={toneStroke(tone)} />
                </marker>
              </g>
            ))}
          </defs>

          {computed.lanes.map(lane => (
            <g key={lane.label} className="iui-flow-graph-lane">
              <rect x={lane.x} y={lane.y} width={lane.width} height={lane.height} rx={10} />
              <text x={lane.x + lane.width / 2} y={lane.y + 20} textAnchor="middle">
                {truncate(lane.label, 20)}
              </text>
            </g>
          ))}

          {computed.edges.map(edge => {
            const highlighted = activeId != null && (edge.source === activeId || edge.target === activeId);
            const dimmed = activeId != null && !highlighted;
            const summary = edgeText(edge);
            const pillW = summary ? Math.min(144, Math.max(46, summary.length * 6.5 + 16)) : 0;
            return (
              <g
                key={`${edge.source}-${edge.target}-${edge.index}`}
                className="iui-flow-graph-edge"
                data-highlighted={highlighted || undefined}
                data-dimmed={dimmed || undefined}
              >
                <path
                  d={edge.path}
                  fill="none"
                  stroke={toneStroke(edge.tone)}
                  strokeWidth={highlighted ? 2.5 : 1.75}
                  strokeDasharray={edge.dashed ? "5 4" : undefined}
                  markerEnd={`url(#${markerPrefix}-end-${edge.tone})`}
                  markerStart={edge.bidirectional ? `url(#${markerPrefix}-start-${edge.tone})` : undefined}
                >
                  <title>
                    {byId.get(edge.source)?.label ?? edge.source} → {byId.get(edge.target)?.label ?? edge.target}
                    {summary ? ` (${summary})` : ""}
                  </title>
                </path>
                {summary && (
                  <g className="iui-flow-graph-edge-label">
                    <rect x={edge.labelX - pillW / 2} y={edge.labelY - 10} width={pillW} height={20} rx={999} />
                    <text x={edge.labelX} y={edge.labelY + 1} textAnchor="middle" dominantBaseline="middle">
                      {truncate(summary, 20)}
                      <title>{summary}</title>
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {computed.nodes.map(node => {
            const isSelected = activeId === node.id;
            const dimmed = activeId != null && !connectedIds.has(node.id);
            const cx = node.x + node.width / 2;
            const meta = [node.value, node.subtitle].filter(Boolean).join(" · ");
            const toggle = () => setSelectedId(current => current === node.id ? null : node.id);
            return (
              <g
                key={node.id}
                role="button"
                tabIndex={0}
                aria-pressed={isSelected}
                aria-label={[node.label, node.value, node.group].filter(Boolean).join(" · ")}
                className="iui-flow-graph-node"
                data-selected={isSelected || undefined}
                data-dimmed={dimmed || undefined}
                onClick={toggle}
                onKeyDown={event => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    toggle();
                  }
                }}
              >
                <rect
                  x={node.x}
                  y={node.y}
                  width={node.width}
                  height={node.height}
                  rx={10}
                  fill={toneSurface(node.tone)}
                  stroke={toneStroke(node.tone)}
                  strokeWidth={isSelected ? 2.5 : 1.5}
                />
                {node.group && (
                  <text x={cx} y={node.y + 16} textAnchor="middle" className="iui-flow-graph-node-group">
                    {truncate(node.group, 22)}
                  </text>
                )}
                <text x={cx} y={node.y + (node.group ? 34 : meta ? 29 : 41)} textAnchor="middle" className="iui-flow-graph-node-label">
                  {truncate(node.label, 20)}
                  <title>{node.label}</title>
                </text>
                {meta && (
                  <text x={cx} y={node.y + (node.group ? 54 : 50)} textAnchor="middle" className="iui-flow-graph-node-meta">
                    {truncate(meta, 24)}
                    <title>{meta}</title>
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
    );

    return (
      <figure data-openui-component="FlowGraph" className="iui-research-canvas-figure iui-flow-graph" aria-label={title}>
        <figcaption>{title}</figcaption>
        {plot}
        {selectedNode ? (
          <div className="iui-flow-graph-detail" role="region" aria-label={`${selectedNode.label} 상세`}>
            <div className="iui-flow-graph-detail-head">
              <strong>{selectedNode.label}</strong>
              {selectedNode.group && <span className="iui-flow-graph-pill">{selectedNode.group}</span>}
              {selectedNode.value && <span className="iui-flow-graph-value">{selectedNode.value}</span>}
              <button type="button" className="iui-flow-graph-clear" onClick={() => setSelectedId(null)}>
                선택 해제
              </button>
            </div>
            {selectedNode.subtitle && <p className="iui-flow-graph-subtitle">{selectedNode.subtitle}</p>}
            {selectedNode.detail && <p>{selectedNode.detail}</p>}
            {incidentEdges.length > 0 && (
              <ul className="iui-flow-graph-connections">
                {incidentEdges.map(edge => (
                  <li key={`${edge.source}-${edge.target}-${edge.index}`}>
                    <span>{byId.get(edge.source)?.label ?? edge.source}</span>
                    <span aria-hidden="true">{edge.bidirectional ? " ↔ " : " → "}</span>
                    <span>{byId.get(edge.target)?.label ?? edge.target}</span>
                    {edgeText(edge) && <strong> · {edgeText(edge)}</strong>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <p className="iui-flow-graph-hint">노드를 클릭하면 세부 지표와 연결 경로를 확인할 수 있습니다.</p>
        )}
        <details className="iui-research-canvas-disclosure">
          <summary>그래프 데이터</summary>
          <div className="iui-research-canvas-table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">노드</th>
                  <th scope="col">그룹</th>
                  <th scope="col">값</th>
                  <th scope="col">보조 설명</th>
                </tr>
              </thead>
              <tbody>
                {computed.nodes.map(node => (
                  <tr key={node.id}>
                    <th scope="row">{node.label}</th>
                    <td>{node.group ?? "—"}</td>
                    <td>{node.value ?? "—"}</td>
                    <td>{node.subtitle ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="iui-research-canvas-table-wrap" style={{ marginTop: "0.5rem" }}>
            <table>
              <thead>
                <tr>
                  <th scope="col">출발</th>
                  <th scope="col">도착</th>
                  <th scope="col">관계·지표</th>
                </tr>
              </thead>
              <tbody>
                {computed.edges.map(edge => (
                  <tr key={`${edge.source}-${edge.target}-${edge.index}`}>
                    <th scope="row">{byId.get(edge.source)?.label ?? edge.source}</th>
                    <td>{byId.get(edge.target)?.label ?? edge.target}</td>
                    <td>{edgeText(edge) || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </figure>
    );
  },
});
