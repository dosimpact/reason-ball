/** Argument positions of editable child arrays in OpenUI container calls. */
export const researchCanvasChildSlots: Readonly<Record<string, readonly number[] | undefined>> = {
  CanvasItem: [2], // Saved program compatibility.
  Card: [0],
  Col: [0],
  Row: [0],
  Box: [0],
  Grid: [0],
  Form: [0],
};

export const researchCanvasDropContainers: ReadonlySet<string> = new Set(["Col", "Row", "Grid"]);

export const researchCanvasBlockComponents: ReadonlySet<string> = new Set([
  ...Object.keys(researchCanvasChildSlots),
  "Table", "ResearchCanvasData", "RichTextEditor",
  "Chart", "FinancialChartPlot", "FinancialSeriesChart", "ResearchCanvasRsi", "RadarChart", "WaterfallChart",
  "SankeyDiagram", "FlowGraph", "Heatmap", "Treemap", "Map", "Carousel", "HtmlView",
  "FinancialChart", "FinancialChartSummary", "DeskData",
]);
