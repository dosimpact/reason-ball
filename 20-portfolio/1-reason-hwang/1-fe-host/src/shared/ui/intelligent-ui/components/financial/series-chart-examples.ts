/** Syntax only. Substitute supplied observations; do not generate financial values. */
const demoPoints = [45, 55, 53, 52, 47, 48, 54, 56, 51, 48, 49, 53].map((value, index) => ({
  time: `2026-01-${String(index + 1).padStart(2, "0")}`, value,
}));
export const financialSeriesPromptExamples = [
  `root = Col([Text("가상 데이터 · 단일 지표와 수평 기준선"),FinancialSeriesChart(config)])
config = {title:"12개 관측값과 기준선",series:[{id:"indicator",type:"line",title:"제공된 지표",priceScaleId:"right",data:${JSON.stringify(demoPoints)},priceLines:[{price:50,color:"chart-neutral",title:"제공된 기준",lineStyle:"dashed"}]}]}`,
];
