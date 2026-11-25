type ResearchCanvasExample = { id: string; title: string; signature: string; note: string; code: string };

function example(id: string, title: string, signature: string, note: string, content: string, statements = ""): ResearchCanvasExample {
  return { id: `research-canvas-${id}`, title, signature, note, code: `root = Col([sample], 3)\nsample = Col([${content}], 3)${statements ? `\n${statements}` : ""}` };
}

const rsiSampleBars = [100, 104, 101, 103, 106, 104, 107, 102, 108, 110].map((close, index) => ({
  time: `2025-04-${String(index + 1).padStart(2, "0")}`, open: close, high: close + 1, low: close - 1,
  close, volume: 1000,
}));

export const researchCanvasExamples = [
  example("rsi", "RSI 계산 기간", "ResearchCanvasRsi(snapshot, period)", "가격 관측값을 유지하면서 RSI 계산 기간을 바꿉니다.",
    'Slider($rsiLength, 2, 6, 1, "RSI 계산 기간", "봉"), ResearchCanvasRsi(prices, $rsiLength)',
    `$rsiLength = 3\nprices = ${JSON.stringify({ symbol: "샘플", bars: rsiSampleBars })}`),
  example("text-card", "텍스트와 카드", "Card(children), Text(text)", "핵심 판단을 카드 안에 요약합니다.",
    'Card([Title("실적 검토"), Text("매출 변화와 영업이익률을 함께 확인합니다.")])'),
  example("markdown", "마크다운", "Markdown(text)", "제목, 강조와 목록을 지원합니다.",
    'Markdown("### 분석 메모\\n- **매출**은 분기별로 확인\\n- 환율 영향을 주석에 기록")'),
  example("disclosure", "접이식 섹션", "Disclosure(title, children)", "공시 발췌 및 상세 근거를 필요할 때 펼칩니다.",
    'Disclosure("공시 근거 펼치기", [Text("예시 발췌: 매출은 서비스 및 제품 부문으로 분류됩니다.")])'),
  example("stat", "스탯", "Card(children), Title(text), Caption(text)", "단일 값을 크게 표시하고 단위와 기간을 적습니다.",
    'Card([Caption("기간 수익률"), Title("+8.4%"), Caption("샘플 · 최근 3개월")])'),
  example("table", "표", "Table(columns, rows)", "같은 기간의 기업별 지표를 정확한 값으로 비교합니다.",
    'Table(["기업", "매출 (십억 USD)", "영업이익률"], [["기업 A", 42, "18%"], ["기업 B", 31, "22%"]])'),
  example("line-bar", "선·막대 혼합 차트", "FinancialSeriesChart(config)", "가상 매출과 영업이익률을 좌우 축에 배치합니다.",
    'Caption("가상 데이터 · 실제 기업 실적과 무관"), FinancialSeriesChart(config)',
    'config = {title:"분기별 매출과 마진",series:[{id:"revenue",type:"histogram",color:"#168178",title:"매출 (십억 USD)",priceScaleId:"left",data:[{time:"2025-03-31",value:24},{time:"2025-06-30",value:34},{time:"2025-09-30",value:38}]},{id:"margin",type:"line",color:"#7340ad",title:"영업이익률 (%)",priceScaleId:"right",data:[{time:"2025-03-31",value:14},{time:"2025-06-30",value:17},{time:"2025-09-30",value:19}]}]}'),
  example("pie", "파이 차트", "Chart(\"pie\", data, x, series)", "가상 사업부별 비중을 비교합니다.",
    'Caption("가상 사업부 매출"), Chart("pie", [{"부문":"클라우드","값":48},{"부문":"제품","값":32},{"부문":"서비스","값":20}], "부문", ["값"])'),
  example("radar", "레이더 차트", "RadarChart(title, axes, series, maximum)", "동일한 척도로 정규화된 여러 지표를 비교합니다.",
    'RadarChart("기업 비교 (100점 척도)", ["성장성","수익성","안정성","효율성","규모"], [{name:"기업 A",values:[81,67,80,42,68]},{name:"기업 B",values:[54,75,62,79,41]}], 100)'),
  example("waterfall", "슬라이더와 폭포 차트", "Slider(value, min, max, step, label, unit), WaterfallChart(title, base, changes, unit)", "가상 잔여이익 모형에서 ROE와 유지 기간에 따른 주당가치 변화를 계산합니다.",
    'Caption("가상 시나리오 · 실제 기업이나 시세를 사용하지 않습니다."), Text(assumptions), Slider($roe, 0, 24, 1, "자기자본이익률 가정", "%"), Slider($years, 1, 10, 1, "ROE 유지 기간", "년"), WaterfallChart("잔여이익으로 계산한 주당가치", book, changes, "USD")',
    `$roe = 12
$years = 3
book = 100
cost = 10
assumptions = "장부가치 " + book + " USD/주와 자기자본비용 " + cost + "%를 고정합니다. 순이익은 전액 배당해 장부가치가 유지된다고 가정합니다. 유지 기간이 지나면 ROE는 자기자본비용으로 돌아옵니다. 주당가치는 장부가치에 연도별 할인 잔여이익을 더한 값입니다."
annual = book * ($roe - cost) / 100
changes = @Each(@Range(1, $years + 1), "year", {label: year + "년 차", value: annual / @Pow(1 + cost / 100, year)})`),
  example("sankey", "샌키 다이어그램", "SankeyDiagram(title, links, unit)", "매출에서 비용과 이익으로 이어지는 흐름을 보여 줍니다.",
    'SankeyDiagram("매출에서 순이익까지", [{source:"매출",target:"매출원가",value:48},{source:"매출",target:"매출총이익",value:52},{source:"매출총이익",target:"영업비용",value:24},{source:"매출총이익",target:"순이익",value:28}], "백만 USD")'),
  example("heatmap", "히트맵", "Heatmap(title, columns, rows, unit)", "종목별 수익률의 방향과 강도, 결측을 표시합니다.",
    'Heatmap("월간 수익률", ["1월","2월","3월"], [{label:"기업 A",values:[2.4,-1.1,3.8]},{label:"기업 B",values:[-3.2,null,0.2]}], "%")'),
  example("treemap", "트리맵", "Treemap(title, items, unit)", "가상 매출 값에 비례하는 면적으로 구성 비중을 표시합니다.",
    'Caption("가상 사업부 매출"), Treemap("부문별 매출", [{label:"클라우드",value:48},{label:"제품",value:32},{label:"서비스",value:20}], "백만 USD")'),
  example("scatter", "산점도", "Chart(\"scatter\", data, x, series)", "성장률(%)에 대한 기업별 PER(배)을 비교합니다.",
    'Chart("scatter", [{name:"기업 A",growth:8,PER:21},{name:"기업 B",growth:12,PER:29},{name:"기업 C",growth:4,PER:15}], "growth", ["PER"])'),
  example("symbol", "종목 검색 입력", "SymbolSearch(value, symbols, label)", "회사명 또는 티커를 선택하면 연결된 표와 차트가 함께 바뀝니다.",
    'SymbolSearch($ticker, [{ticker:"AAPL",name:"Apple"},{ticker:"NVDA",name:"NVIDIA"}]), Chart("line", data[$ticker].points, "period", ["value"]), Table(["종목","샘플 값"], [[$ticker,data[$ticker].latest]])',
    '$ticker = "AAPL"\ndata = {AAPL:{points:[{period:"1월",value:70},{period:"2월",value:73}],latest:73},NVDA:{points:[{period:"1월",value:104},{period:"2월",value:115}],latest:115}}'),
  example("sec", "SEC 분기 재무", 'ResearchCanvasData("sec", result)', "SEC 분기 재무 레코드의 단위, 접수일과 근거 링크를 표시합니다.",
    'ResearchCanvasData("sec", {source:"SEC EDGAR · 예제",asOf:"2025-04-25",rows:[{metric:"revenue",label:"매출",value:120,unit:"USD",form:"10-Q",periodEnd:"2025-03-31",filed:"2025-04-25",accession:"example"}]})'),
  example("fred", "FRED 경제지표", 'ResearchCanvasData("fred", result)', "기준일과 관측값을 출처와 함께 표시합니다.",
    'ResearchCanvasData("fred", {source:"FRED · 예제",sourceUrl:"https://fred.stlouisfed.org/series/DGS10",unit:"%",asOf:"2025-03-01",rows:[{date:"2025-02-01",value:4.32},{date:"2025-03-01",value:4.3}]})'),
];

export const researchCanvasPromptExamples = researchCanvasExamples
  .filter(({ id }) => ["research-canvas-disclosure", "research-canvas-waterfall", "research-canvas-radar", "research-canvas-sankey", "research-canvas-heatmap", "research-canvas-treemap", "research-canvas-symbol"].includes(id))
  .map(({ code }) => code);
