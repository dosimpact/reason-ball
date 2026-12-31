import { describe, expect, it } from "vitest";
import { layoutFlowGraph, type FlowGraphEdge, type FlowGraphNode } from "./flow-graph";

const fiveSectorNodes: FlowGraphNode[] = [
  { id: "hh_s", label: "가계 저축 (S)", group: "누출 (S·T·M)", value: "PSAVERT · PMSAVE", tone: "warning" },
  { id: "gov_t", label: "정부 조세 (T)", group: "누출 (S·T·M)", value: "W006RC1Q027SBEA", tone: "neutral" },
  { id: "row_m", label: "해외 수입 (M)", group: "누출 (S·T·M)", value: "IMPGS", tone: "info" },
  { id: "fed", label: "연준 (2층 컨트롤)", group: "금융 부문", value: "FEDFUNDS · WALCL", tone: "info" },
  { id: "banks", label: "시중은행 (1층 파이프)", group: "금융 부문", value: "BUSLOANS · TOTRESNS · BAMLH0A0HYM2", tone: "success" },
  { id: "biz_i", label: "기업 투자 (I)", group: "주입 (I·G·X)", value: "GPDI", tone: "success" },
  { id: "gov_g", label: "정부 지출 (G)", group: "주입 (I·G·X)", value: "GCE", tone: "info" },
  { id: "row_x", label: "해외 수출 (X)", group: "주입 (I·G·X)", value: "EXPGS · NETEXP", tone: "success" },
];

const fiveSectorEdges: FlowGraphEdge[] = [
  { source: "hh_s", target: "banks", label: "저축 예치" },
  { source: "gov_t", target: "gov_g", label: "세수 환류", dashed: true },
  { source: "row_m", target: "row_x", label: "무역 수지", bidirectional: true },
  { source: "fed", target: "banks", label: "정책금리·지준" },
  { source: "banks", target: "biz_i", label: "기업 신용 공급" },
  { source: "biz_i", target: "hh_s", label: "소득→가계 순환", tone: "info", dashed: true },
];

describe("layoutFlowGraph", () => {
  it("lays out cyclic 5-sector groups into lanes with forward, vertical, and backward arcs", () => {
    const result = layoutFlowGraph(fiveSectorNodes, fiveSectorEdges, "layered");
    expect(result.nodes).toHaveLength(8);
    expect(result.edges).toHaveLength(6);
    expect(result.lanes.map(lane => lane.label)).toEqual(["누출 (S·T·M)", "금융 부문", "주입 (I·G·X)"]);

    const forward = result.edges.find(edge => edge.source === "hh_s" && edge.target === "banks");
    const vertical = result.edges.find(edge => edge.source === "fed" && edge.target === "banks");
    const backward = result.edges.find(edge => edge.source === "biz_i" && edge.target === "hh_s");
    expect(forward?.direction).toBe("forward");
    expect(vertical?.direction).toBe("vertical");
    expect(backward?.direction).toBe("backward");
    expect(backward?.path).toMatch(/^M.*C/);
  });

  it("supports circular hub-and-spoke layout when tier=0 node exists", () => {
    const nodes: FlowGraphNode[] = [
      { id: "real", label: "실물경제 (GDP)", tier: 0, tone: "info" },
      { id: "hh", label: "가계 (S)", tier: 1 },
      { id: "fin", label: "금융 (2층/1층)", tier: 1 },
      { id: "biz", label: "기업 (I)", tier: 1 },
      { id: "gov", label: "정부 (T/G)", tier: 1 },
    ];
    const edges: FlowGraphEdge[] = [
      { source: "hh", target: "fin", label: "S" },
      { source: "fin", target: "biz", label: "I" },
      { source: "biz", target: "real", label: "산출" },
      { source: "real", target: "gov", label: "T" },
      { source: "gov", target: "real", label: "G" },
    ];
    const result = layoutFlowGraph(nodes, edges, "circular");
    expect(result.lanes).toEqual([]);
    const hub = result.nodes.find(node => node.id === "real")!;
    expect(hub.x + hub.width / 2).toBeCloseTo(result.width / 2, 1);
    expect(hub.y + hub.height / 2).toBeCloseTo(result.height / 2, 1);
    expect(result.edges).toHaveLength(5);
    expect(result.edges.every(edge => edge.direction === "circular")).toBe(true);
  });

  it("deduplicates nodes and filters edges with missing endpoints", () => {
    const nodes: FlowGraphNode[] = [
      { id: "a", label: "First A" },
      { id: "a", label: "Duplicate A" },
      { id: "b", label: "B" },
    ];
    const edges: FlowGraphEdge[] = [
      { source: "a", target: "b", label: "valid" },
      { source: "a", target: "missing", label: "drop" },
    ];
    const result = layoutFlowGraph(nodes, edges);
    expect(result.nodes.map(node => node.label)).toEqual(["First A", "B"]);
    expect(result.edges).toHaveLength(1);
    expect(result.edges[0].label).toBe("valid");
  });
});
