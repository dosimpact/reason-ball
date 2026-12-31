import { researchCanvasExamples } from "@/shared/ui/intelligent-ui-data";
import { legacyFinancialSnapshot } from "../financial-examples";

const demoComponents = [
  { name: "ResearchCanvasData", signature: "ResearchCanvasData(kind, result)", demos: ["sec", "fred"] },
  { name: "ResearchCanvasRsi", demos: ["rsi"] },
  { name: "RadarChart", demos: ["radar"] },
  { name: "WaterfallChart", demos: ["waterfall"] },
  { name: "SankeyDiagram", demos: ["sankey"] },
  { name: "FlowGraph", demos: ["flow-graph"] },
  { name: "Heatmap", demos: ["heatmap"] },
  { name: "Treemap", demos: ["treemap"] },
];

export const canvasComponentStories = demoComponents.flatMap(({ name, signature, demos }) => {
  const examples = researchCanvasExamples.filter(example => demos.some(demo => example.id === `research-canvas-${demo}`));
  const [first] = examples;
  if (!first) return [];
  return [{
    id: `components-${name.toLowerCase()}`, name, category: "canvas",
    signature: signature ?? first.signature, description: first.note, note: "화면 확인용 가상 데이터입니다.",
    examples: examples.map(({ title, code }) => ({ title, code })),
  }];
});

const compatibilityNote = "기존 캔버스 저장본과의 호환에 사용합니다. 예제는 가상 데이터로 표시합니다.";
const smaSnapshot = JSON.stringify(legacyFinancialSnapshot(["SMA"]));

export const legacyCanvasComponentStories = [
  {
    id: "components-financialchart", name: "FinancialChart", category: "canvas", legacyFinancial: true,
    signature: "FinancialChart(snapshot)", description: "가격·거래량 차트와 지표 요약을 함께 표시합니다.", note: compatibilityNote,
    examples: [{ title: "가격 차트와 이동평균", code: `root = Col([FinancialChart(snapshot)])\nsnapshot = ${smaSnapshot}` }],
  },
  {
    id: "components-financialchartsummary", name: "FinancialChartSummary", category: "canvas", legacyFinancial: true,
    signature: "FinancialChartSummary(snapshot, visibilityKey?)", description: "최신 지표값과 설정을 접이식으로 표시합니다.", note: compatibilityNote,
    examples: [{ title: "이동평균 지표 요약", code: `root = Col([FinancialChartSummary(snapshot)])\nsnapshot = ${smaSnapshot}` }],
  },
  {
    id: "components-deskdata", name: "DeskData", category: "canvas",
    signature: "DeskData(kind, result)", description: "이전 저장본에서 SEC·FRED 데이터를 표시하는 ResearchCanvasData 호환 이름입니다.", note: compatibilityNote,
    examples: [{ title: "저장된 경제지표 표", code: 'root = Col([DeskData("fred", {source:"예시 관측값", unit:"%", rows:[{date:"2026-01-02", value:4.3}]})])' }],
  },
];
