"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useNodesState,
  type Edge,
  type Node,
  type NodeProps,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type {
  TrackerCorrelationPair,
  TrackerProjectDetail,
  TrackerSeriesItem,
  TrackerTrend,
} from "../api/contracts";
import { compactGraphLayout } from "../model/graph-layout";
import { formatPValue, stripMidnight } from "../model/format";
import styles from "./trackers.module.css";

type CausalNodeData = {
  title: string;
  kindLabel?: string;
  valueText?: string;
  trend?: TrackerTrend;
  subtitle?: string;
  tone?: string;
  seriesKey?: string;
  highlighted?: boolean;
  dimmed?: boolean;
  onSelectSeries?: (key: string) => void;
};

type CausalNode = Node<CausalNodeData>;

function formatTrend(trend: TrackerTrend): string {
  const arrow = trend.change > 0 ? "↑" : trend.change < 0 ? "↓" : "→";
  const digits = trend.unit === "백만 USD" || trend.unit === "계약" ? 0 : trend.unit === "bp" ? 1 : 2;
  const val = Math.abs(trend.change).toLocaleString("ko-KR", { maximumFractionDigits: digits });
  const unit = trend.unit === "%" || trend.unit === "pp" ? trend.unit : ` ${trend.unit}`;
  return `${trend.cadence} ${arrow} ${val}${unit}`;
}

function CausalCard({ data }: NodeProps<CausalNode>) {
  return (
    <div
      data-dimmed={data.dimmed ? "true" : "false"}
      className={`${styles.flowNode} ${data.highlighted ? styles.flowNodeActive : ""} ${data.dimmed ? styles.flowNodeDimmed : ""}`}
      style={data.tone ? { borderTop: `2px solid ${data.tone}` } : undefined}
    >
      <Handle type="target" position={Position.Left} />
      {data.kindLabel && (
        <div className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
          {data.kindLabel}
        </div>
      )}
      <div className="font-semibold leading-snug">{data.title}</div>
      {data.valueText && (
        <div className="mt-0.5 text-sm font-bold tabular-nums">{data.valueText}</div>
      )}
      {data.trend && (
        <div
          className={`mt-0.5 text-[10px] font-medium tabular-nums ${
            data.trend.change > 0
              ? "text-emerald-600 dark:text-emerald-400"
              : data.trend.change < 0
                ? "text-rose-600 dark:text-rose-400"
                : "text-muted-foreground"
          }`}
          title={`${data.trend.base_date} → ${data.trend.current_date}`}
        >
          {formatTrend(data.trend)}
        </div>
      )}
      {data.subtitle && (
        <div className="mt-0.5 text-[10px] text-muted-foreground">{data.subtitle}</div>
      )}
      {data.seriesKey && (
        <button
          type="button"
          onClick={event => {
            event.stopPropagation();
            data.onSelectSeries?.(data.seriesKey!);
          }}
          className="nodrag nopan mt-1 text-[10px] font-medium text-primary hover:underline"
        >
          ↗ 시계열 보기
        </button>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { card: CausalCard };

const KIND_LABELS: Record<string, string> = {
  source: "관측 지표",
  auxiliary: "보조 지표",
  axis: "점수 축",
  outcome: "관측 결과",
  score: "통합 점수",
};

export function TrackerCausalMap({
  causal,
  seriesMap,
  trends,
  correlations,
  onSelectSeries,
  onSelectEdge,
  formulaMode = false,
}: {
  causal: TrackerProjectDetail["causal"];
  seriesMap?: Record<string, TrackerSeriesItem>;
  trends?: Record<string, TrackerTrend>;
  correlations: TrackerCorrelationPair[];
  onSelectSeries?: (seriesKey: string) => void;
  onSelectEdge?: (edgeId: string) => void;
  formulaMode?: boolean;
}) {
  const [selectedGroups, setSelectedGroups] = useState<string[]>([]);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [nodes, setNodes, onNodesChange] = useNodesState<CausalNode>([]);
  const positionsRef = useRef<Record<string, { x: number; y: number }>>({});
  const signatureRef = useRef("");
  const flowRef = useRef<ReactFlowInstance<CausalNode> | null>(null);

  const corrByEdge = useMemo(
    () => new Map(correlations.map(item => [item.id, item])),
    [correlations],
  );

  const groups = causal?.groups ?? [];
  const activeEdgeSet = useMemo(() => {
    if (!selectedGroups.length) return null;
    const ids = new Set<string>();
    for (const gid of selectedGroups) {
      const grp = groups.find(item => item.id === gid);
      for (const eid of grp?.edgeIds ?? []) ids.add(eid);
    }
    return ids;
  }, [selectedGroups, groups]);

  const built = useMemo(() => {
    const rawEdges = causal?.edges ?? [];
    const seriesKeys = causal?.seriesKeys ?? {};
    const nodeMap = new Map<string, CausalNode>();

    const buildValueText = (sKey?: string) => {
      if (!sKey || !seriesMap?.[sKey]?.points?.length) return undefined;
      const item = seriesMap[sKey];
      const last = item.points.at(-1);
      if (!last) return undefined;
      const digits = item.unit === "백만 USD" || item.unit === "계약" || item.unit === "톤" ? 0 : 2;
      return `${last.value.toLocaleString("ko-KR", { maximumFractionDigits: digits })} ${item.unit}`;
    };

    if (causal?.nodes?.length) {
      for (const node of causal.nodes) {
        const sKey = node.seriesKey ?? seriesKeys[node.id];
        nodeMap.set(node.id, {
          id: node.id,
          type: "card",
          position: { x: 0, y: 0 },
          data: {
            title: node.title ?? node.label ?? node.id,
            kindLabel: node.kind ? KIND_LABELS[node.kind] ?? node.kind : undefined,
            valueText: buildValueText(sKey),
            trend: sKey ? trends?.[sKey] : undefined,
            subtitle: node.detail ?? node.role ?? node.group,
            tone: node.tone,
            seriesKey: sKey,
          },
        });
      }
    } else {
      for (const edge of rawEdges) {
        for (const id of [edge.source, edge.target]) {
          if (!nodeMap.has(id)) {
            const sKey = seriesKeys[id];
            nodeMap.set(id, {
              id,
              type: "card",
              position: { x: 0, y: 0 },
              data: {
                title: sKey ?? id,
                valueText: buildValueText(sKey),
                trend: sKey ? trends?.[sKey] : undefined,
                seriesKey: sKey,
              },
            });
          }
        }
      }
    }

    const activeNodes = new Set<string>();
    const edges: Edge[] = rawEdges.map(edge => {
      const id = edge.id ?? `${edge.source}-${edge.target}`;
      const corr = corrByEdge.get(id);
      const inGroup = activeEdgeSet ? activeEdgeSet.has(id) : true;
      const isSelected = selectedEdgeId === id;
      if (inGroup) {
        activeNodes.add(edge.source);
        activeNodes.add(edge.target);
      }
      const corrText =
        corr?.correlation !== null && corr?.correlation !== undefined
          ? `r=${corr.correlation.toFixed(2)}`
          : "";
      const label = [edge.label, corrText].filter(Boolean).join(" · ") || undefined;
      return {
        id,
        source: edge.source,
        target: edge.target,
        type: "smoothstep",
        label,
        animated: isSelected,
        labelStyle: { fill: "var(--foreground)", fontSize: 10, fontWeight: 600 },
        labelBgStyle: { fill: "var(--background)", fillOpacity: 0.92 },
        labelBgPadding: [4, 2],
        style: {
          stroke: isSelected ? "var(--primary)" : edge.tone ?? "var(--muted-foreground)",
          strokeWidth: isSelected ? 2.5 : 1.6,
          opacity: inGroup ? (isSelected ? 1 : 0.85) : 0.14,
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: isSelected ? "var(--primary)" : edge.tone ?? "var(--muted-foreground)",
        },
      };
    });

    const initialNodes = [...nodeMap.values()].map(node => ({
      ...node,
      data: {
        ...node.data,
        highlighted: selectedEdgeId
          ? edges.some(edge => edge.id === selectedEdgeId && (edge.source === node.id || edge.target === node.id))
          : false,
        dimmed: activeEdgeSet ? !activeNodes.has(node.id) : false,
        onSelectSeries,
      },
    }));

    return { initialNodes, edges };
  }, [causal, seriesMap, trends, corrByEdge, activeEdgeSet, selectedEdgeId, onSelectSeries]);

  useEffect(() => {
    setNodes(current =>
      built.initialNodes.map(node => {
        const previous = current.find(item => item.id === node.id);
        return {
          ...previous,
          ...node,
          measured: previous?.measured,
          position: positionsRef.current[node.id] ?? previous?.position ?? node.position,
        };
      }),
    );
  }, [built.initialNodes, setNodes]);

  useEffect(() => {
    if (!nodes.length || nodes.some(node => !node.measured?.width || !node.measured?.height)) return;
    const sig = JSON.stringify([
      nodes.map(node => [node.id, node.measured?.width, node.measured?.height]),
      built.edges.map(edge => [edge.source, edge.target]),
    ]);
    if (signatureRef.current === sig) return;
    signatureRef.current = sig;
    const layout = compactGraphLayout(
      nodes.map(node => ({
        id: node.id,
        width: node.measured?.width ?? 186,
        height: node.measured?.height ?? 84,
      })),
      built.edges,
    );
    setNodes(current =>
      current.map(node => ({
        ...node,
        position: positionsRef.current[node.id] ?? layout[node.id] ?? node.position,
      })),
    );
    requestAnimationFrame(() => {
      void flowRef.current?.fitView({ padding: 0.08, minZoom: 0.2, maxZoom: 1.05 });
    });
  }, [nodes, built.edges, setNodes]);

  const toggleGroup = (gid: string) => {
    setSelectedGroups(current =>
      current.includes(gid) ? current.filter(item => item !== gid) : [...current, gid],
    );
  };

  const resetLayout = () => {
    positionsRef.current = {};
    signatureRef.current = "";
    setNodes(current => [...current]);
  };

  const selectedEdge = (causal?.edges ?? []).find(
    edge => (edge.id ?? `${edge.source}-${edge.target}`) === selectedEdgeId,
  );
  const selectedCorr = selectedEdgeId ? corrByEdge.get(selectedEdgeId) : undefined;

  if (!built.initialNodes.length) {
    return (
      <div className="flex h-[200px] items-center justify-center rounded-lg border border-dashed border-border text-sm text-muted-foreground">
        게시된 인과 경로 정의가 없습니다.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2.5">
      {!formulaMode && groups.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="가설 경로 선택">
          <button
            type="button"
            aria-pressed={selectedGroups.length === 0}
            onClick={() => setSelectedGroups([])}
            className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
              selectedGroups.length === 0
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-background hover:bg-muted"
            }`}
          >
            전체 경로
          </button>
          {groups.map(group => {
            const active = selectedGroups.includes(group.id);
            return (
              <button
                key={group.id}
                type="button"
                aria-pressed={active}
                onClick={() => toggleGroup(group.id)}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  active
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-background hover:bg-muted"
                }`}
              >
                {group.label}
              </button>
            );
          })}
        </div>
      )}

      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>자동 배치 · 드래그로 조정 · 노드 클릭 시 시계열 모달 · 경로 클릭 시 상관 상세</span>
        <button
          type="button"
          onClick={resetLayout}
          className="rounded-md border border-border px-2 py-1 text-foreground hover:bg-muted"
        >
          자동 정렬
        </button>
      </div>

      <div className={formulaMode ? styles.formulaCanvas : styles.flowCanvas}>
        <ReactFlow
          nodes={nodes}
          edges={built.edges}
          nodeTypes={nodeTypes}
          onNodesChange={onNodesChange}
          onInit={instance => {
            flowRef.current = instance;
          }}
          onNodeClick={(_, node) => {
            if (node.data.seriesKey) onSelectSeries?.(node.data.seriesKey);
          }}
          onEdgeClick={(_, edge) => {
            setSelectedEdgeId(edge.id);
            onSelectEdge?.(edge.id);
          }}
          onNodeDragStop={(_, node) => {
            positionsRef.current[node.id] = node.position;
          }}
          fitView
          fitViewOptions={{ padding: 0.08, minZoom: 0.2, maxZoom: 1.05 }}
          minZoom={0.2}
          maxZoom={1.5}
          nodesConnectable={false}
          nodesDraggable
          panOnDrag
          zoomOnScroll={false}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={24} size={1} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>

      {selectedEdge && (
        <div className="rounded-md border border-border bg-background p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong>
              {selectedEdge.source} → {selectedEdge.target}
              {selectedEdge.label ? ` · ${selectedEdge.label}` : ""}
            </strong>
            <button
              type="button"
              onClick={() => setSelectedEdgeId(null)}
              className="text-muted-foreground hover:text-foreground"
            >
              닫기
            </button>
          </div>
          {(selectedEdge.description || selectedEdge.note) && (
            <p className="mt-1 text-muted-foreground">{selectedEdge.description ?? selectedEdge.note}</p>
          )}
          {selectedCorr && (
            <p className="mt-1 tabular-nums text-muted-foreground">
              상관계수 r={selectedCorr.correlation ?? "—"} · p={formatPValue(selectedCorr.p_value)} · n={selectedCorr.n} · 기간{" "}
              {stripMidnight(selectedCorr.start)} ~ {stripMidnight(selectedCorr.end)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
