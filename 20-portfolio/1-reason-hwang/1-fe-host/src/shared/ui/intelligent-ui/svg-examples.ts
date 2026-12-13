// Keep the rendered gallery examples and the model's worked examples identical.
export const svgPaletteExamples = [
  {
    id: "svg-series",
    title: "SVG 계열색 범례",
    note: "기호와 이름을 함께 표시하고, 계열마다 같은 팔레트 색을 유지합니다.",
    code: `root = Col([Svg([Circle(16, 20, 7, "chart1"), SvgText("제품", 30, 25, 14, "ink"), Rect(100, 13, 14, 14, "chart2"), SvgText("서비스", 122, 25, 14, "ink")], "0 0 200 40")])`,
  },
  {
    id: "svg-direction",
    title: "SVG 상승·하락·보합",
    note: "선의 방향과 색을 함께 바꿔 상승, 하락, 보합을 구분합니다.",
    code: `root = Col([Svg([Line(12, 32, 52, 8, "chart-up", 4), Line(80, 8, 120, 32, "chart-down", 4), Line(148, 20, 188, 20, "chart-neutral", 4)], "0 0 200 40")])`,
  },
];
