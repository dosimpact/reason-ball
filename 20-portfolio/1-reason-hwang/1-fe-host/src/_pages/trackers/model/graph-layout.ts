import dagre from "@dagrejs/dagre";

export type LayoutNodeGeometry = { id: string; width: number; height: number };
export type LayoutEdge = { source: string; target: string };

export function compactGraphLayout(
  nodes: LayoutNodeGeometry[],
  edges: LayoutEdge[],
): Record<string, { x: number; y: number }> {
  const nodeGap = 24;
  const padding = 24;
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({ rankdir: "LR", nodesep: nodeGap, ranksep: 130, marginx: padding, marginy: padding });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const node of nodes) {
    graph.setNode(node.id, { width: node.width, height: node.height });
  }
  for (const edge of edges) {
    graph.setEdge(edge.source, edge.target);
  }
  dagre.layout(graph);

  const columns = new Map<number, LayoutNodeGeometry[]>();
  for (const node of nodes) {
    const x = Math.round(graph.node(node.id).x * 1000) / 1000;
    columns.set(x, [...(columns.get(x) ?? []), node]);
  }
  const heightOf = (column: LayoutNodeGeometry[]) =>
    column.reduce((sum, node) => sum + node.height, 0) + Math.max(0, column.length - 1) * nodeGap;
  const height = Math.max(0, ...[...columns.values()].map(heightOf));
  const positions: Record<string, { x: number; y: number }> = {};
  for (const [x, column] of columns) {
    column.sort((a, b) => graph.node(a.id).y - graph.node(b.id).y);
    let y = padding + (height - heightOf(column)) / 2;
    for (const node of column) {
      positions[node.id] = { x: x - node.width / 2, y };
      y += node.height + nodeGap;
    }
  }
  return positions;
}
