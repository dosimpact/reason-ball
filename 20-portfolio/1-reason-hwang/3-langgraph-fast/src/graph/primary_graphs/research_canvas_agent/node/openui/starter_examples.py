"""Reproducible OpenUI compositions for explicit Research Canvas starter questions."""

from dataclasses import dataclass
from textwrap import dedent

from .panels.price_evidence import price_provenance
from .program import literal


@dataclass(frozen=True)
class ExamplePanel:
    name: str
    title: str
    declarations: str


@dataclass(frozen=True)
class StarterExample:
    answer: str
    panels: tuple[ExamplePanel, ...]
    inline_program: str | None = None


def _sample_financials() -> StarterExample:
    comparison = "같은 분기의 가상 실적을 비교하고, 사업부 비중과 비용·이익의 흐름을 따로 살펴보세요."
    return StarterExample(
        answer=comparison,
        panels=(
            ExamplePanel("sampleOverview", "가상 기업 실적", r'''
                sampleOverview = Card([Title("가상 기업 실적"),Row([Badge("가상 데이터","info"),Caption("2025년 3분기 · 실제 기업 실적과 무관")],2),Text("가람과 누리의 성장과 수익성을 비교합니다."),sampleStats,Divider(),sampleFinancials,Disclosure("분석 메모 펼치기",[Markdown("### 비교 기준\n- **매출**은 백만 USD로 비교합니다.\n- **영업이익률**은 매출 대비 영업이익의 비중입니다.")])])
                sampleStats = Grid([sampleRevenueStat,sampleMarginStat],2,180,3)
                sampleRevenueStat = Box([Caption("가람 매출 (백만 USD)"),Title("100")],"col",1,3,"surface","md")
                sampleMarginStat = Box([Caption("가람 영업이익률"),Title("28%")],"col",1,3,"surface","md")
                sampleFinancials = Table(["가상 기업","매출 (백만 USD)","영업이익률 (%)"],[["가람",100,28],["누리",80,22]])
            '''),
            ExamplePanel("sampleTrends", "가상 분기 실적 추이", '''
                sampleTrends = Card([Title("가상 분기 실적 추이"),Caption("2025년 1~3분기 · 가람"),sampleMixedChart])
                sampleMixedChart = FinancialSeriesChart({title:"매출과 영업이익률",series:[
                  {id:"revenue",type:"histogram",title:"매출 (백만 USD)",priceScaleId:"left",color:"chart-1",data:[{time:"2025-03-31",value:72},{time:"2025-06-30",value:88},{time:"2025-09-30",value:100}]},
                  {id:"margin",type:"line",title:"영업이익률 (%)",priceScaleId:"right",color:"chart-2",data:[{time:"2025-03-31",value:21},{time:"2025-06-30",value:24},{time:"2025-09-30",value:28}]}
                ]})
            '''),
            ExamplePanel("sampleBusiness", "가상 사업부별 매출", '''
                $sampleShareChart = "pie"
                sampleSegments = [{sector:"클라우드","매출":48},{sector:"제품","매출":32},{sector:"서비스","매출":20}]
                sampleBusiness = Card([Title("가상 사업부별 매출"),Caption("2025년 3분기 · 두 가상 기업 · 백만 USD"),Caption("가람 비중 차트"),SegmentedControl($sampleShareChart,[{value:"pie",label:"파이"},{value:"donut",label:"도넛"},{value:"bar",label:"막대"}]),sampleShares,sampleTreemap,sampleSegmentComparison])
                sampleSegmentComparison = Table(["사업부","가람 매출","가람 비중 (%)","누리 매출","누리 비중 (%)"],[["클라우드",48,48,32,40],["제품",32,32,24,30],["서비스",20,20,24,30]])
                sampleShares = Chart($sampleShareChart,sampleSegments,"sector",["매출"])
                sampleTreemap = Treemap("가람 부문별 비중",@Each(sampleSegments,"segment",{label:segment.sector,value:segment["매출"]}),"백만 USD")
            '''),
            ExamplePanel("sampleFlows", "가상 매출의 흐름", '''
                sampleFlows = Card([Title("가상 매출의 흐름"),Caption("가람 · 2025년 3분기 · 백만 USD"),sampleSankey])
                sampleSankey = SankeyDiagram("매출에서 영업이익까지",[
                  {source:"매출",target:"매출원가",value:48},{source:"매출",target:"매출총이익",value:52},
                  {source:"매출총이익",target:"영업비용",value:24},{source:"매출총이익",target:"영업이익",value:28}
                ],"백만 USD")
            '''),
            ExamplePanel("sampleComparisons", "가상 기업 비교", '''
                sampleComparisons = Card([Title("가상 기업 비교"),Caption("모든 수치는 실습용 가정입니다."),sampleRadar,sampleHeatmap,sampleScatterCard])
                sampleRadar = RadarChart("기업 평가 (100점 척도)",["성장성","수익성","안정성","효율성","규모"],[{name:"가람",values:[81,67,80,42,68]},{name:"누리",values:[54,75,62,79,41]}],100)
                sampleHeatmap = Heatmap("2025년 3분기 월간 수익률",["7월","8월","9월"],[{label:"가람",values:[2.4,-1.1,3.8]},{label:"누리",values:[-3.2,null,0.2]}],"%")
                sampleScatterCard = Col([Caption("2025년 3분기 매출 성장률 (%)과 PER (배)"),sampleScatter],2)
                sampleScatter = Chart("scatter",[{name:"가람","성장률":8,PER:21},{name:"누리","성장률":12,PER:29},{name:"다솜","성장률":4,PER:15}],"성장률",["PER"])
            '''),
        ),
        inline_program=dedent(r'''
            root = Col([inlineComparison])
            inlineComparison = CanvasItem("starter:comparison","가상 기업 비교 기준",[Card([Title("가상 기업 비교 기준"),Markdown("같은 분기의 가상 실적을 비교해 보세요.\n\n- 매출은 **백만 USD**로 맞춥니다.\n- 영업이익률은 **%**로 비교합니다.")])])
        ''').strip(),
    )


def _sample_prices() -> StarterExample:
    sample_closes = {
        "AAPL": [70, 73, 72, 74, 75, 73, 77, 74, 78, 79],
        "NVDA": [104, 101, 108, 112, 110, 115, 118, 112, 116, 121],
    }
    snapshots = {
        ticker: {"symbol": ticker, "bars": [
            {"time": f"2025-04-{index:02}", "open": close, "high": close + 1,
             "low": close - 1, "close": close, "volume": 1000}
            for index, close in enumerate(closes, start=1)
        ]}
        for ticker, closes in sample_closes.items()
    }
    return StarterExample(
        answer="종목을 바꾸면 예제 가격표와 RSI가 함께 갱신됩니다. 아래 적정가 모형에서 ROE와 유지 기간을 조정할 수 있습니다.",
        panels=(
            ExamplePanel("samplePricePanel", "가상 주가와 RSI", f'''
                $sampleSymbol = "AAPL"
                $samplePriceStyle = "line"
                $sampleRsiLength = 3
                samplePrices = {literal(snapshots)}
                sampleSnapshot = samplePrices[$sampleSymbol]
                samplePricePanel = Card([Title("가상 주가와 RSI"),Caption("2025-04-01~2025-04-10 · AAPL과 NVDA의 실습용 수치 (USD/주)"),SymbolSearch($sampleSymbol,[{{ticker:"AAPL",name:"Apple"}},{{ticker:"NVDA",name:"NVIDIA"}}],"예제 종목 검색"),sampleSnapshot ? samplePriceViews : Text("이 예제에는 AAPL과 NVDA의 가상 수치가 준비되어 있습니다.")])
                samplePriceViews = Col([SegmentedControl($samplePriceStyle,[{{value:"line",label:"선"}},{{value:"area",label:"영역"}}]),samplePriceChart,samplePriceTable,Divider(),Slider($sampleRsiLength,2,6,1,"RSI 계산 기간","봉"),sampleRsi],3)
                samplePriceChart = Chart($samplePriceStyle,@Each(sampleSnapshot.bars,"bar",{{date:bar.time,"종가":bar.close}}),"date",["종가"],"currency","USD")
                samplePriceTable = Table(["관측일","가상 종가 (USD)"],@Each(@Take(sampleSnapshot.bars,-3),"bar",[bar.time,bar.close]))
                sampleRsi = ResearchCanvasRsi(sampleSnapshot,$sampleRsiLength)
            '''),
            sample_valuation_panel(),
        ),
    )


def sample_valuation_panel() -> ExamplePanel:
    """Return the editable fictional residual-income waterfall."""
    return ExamplePanel("sampleValuation", "가상 적정가 시나리오", '''
                $sampleBookInput = 100
                $sampleBookValue = 100
                $sampleRoe = 12
                $sampleYears = 3
                sampleCost = 10
                sampleAnnual = $sampleBookValue * ($sampleRoe - sampleCost) / 100
                sampleBridge = @Each(@Range(1,$sampleYears + 1),"year",{label:year + "년 차",value:sampleAnnual / @Pow(1 + sampleCost / 100,year)})
                sampleValuation = Card([Title("가상 적정가 시나리오"),Caption("잔여이익 모형 · USD/주 · 실제 투자 자료와 무관"),
                  Text("자기자본비용은 10%입니다. 순이익은 전액 배당하고, 가정한 유지 기간이 지나면 ROE는 자기자본비용으로 돌아옵니다."),
                  Input($sampleBookInput,"주당 장부가치 (USD)","number"),
                  Row([Button("장부가치 적용",Action([@Set($sampleBookValue,$sampleBookInput)]),"outline",null,null,null,$sampleBookInput > 0 ? false : true),sampleReset],2,"center","start",true),
                  Slider($sampleRoe,0,24,1,"자기자본이익률 가정","%"),Slider($sampleYears,1,10,1,"ROE 유지 기간","년"),sampleWaterfall])
                sampleReset = Button("가정 초기화",Action([@Set($sampleBookInput,100),@Set($sampleBookValue,100),@Set($sampleRoe,12),@Set($sampleYears,3)]),"outline")
                sampleWaterfall = WaterfallChart("잔여이익으로 계산한 주당가치",$sampleBookValue,sampleBridge,"USD")
            ''')


def _technical_analysis() -> StarterExample:
    sma = literal('[{"instanceId":"sma-20","name":"SMA","parameters":{"timeperiod":20}}]')
    rsi = literal('[{"instanceId":"rsi-14","name":"RSI","parameters":{"timeperiod":14}}]')
    return StarterExample(
        answer="가격과 지표는 시세 조회 결과를 사용합니다. 각 패널의 조회 조건을 열어 종목·봉 수·지표 설정을 확인하고 새로고침할 수 있습니다.",
        panels=(
            ExamplePanel("exampleDaily", "가격·거래량", f'''
                $ticker = "AAPL"
                $period = "60"
                defaultPrices = Query("technical_analysis_chart",{{ticker:$ticker,count:$period,interval:"1d",schema_version:2,instances:{sma}}},{{bars:[],status:"loading"}})
                exampleDaily = Card([Title("가격·거래량"),Caption("완료 봉 · Yahoo Finance"),exampleDailyQuery])
                exampleDailyQuery = QueryPanel([exampleDailyChart,{price_provenance("defaultPrices")}],Action([@Run(defaultPrices)]),[SymbolSearch($ticker,[],"조회 종목"),Select($period,["60","120","200"],"조회 봉 수")])
                exampleDailyChart = FinancialChartPlot(defaultPrices)
            '''),
            ExamplePanel("exampleChartSettings", "기술지표 구성 실습", f'''
                $exampleInterval = "1wk"
                $exampleCount = "60"
                $exampleInstances = {rsi}
                $examplePlotStyle = "candle"
                indicatorCatalog = Query("technical_analysis_catalog",{{}},null)
                filteredPrices = Query("technical_analysis_chart",{{ticker:$ticker,count:$exampleCount,interval:$exampleInterval,schema_version:2,instances:$exampleInstances}},{{bars:[],indicators:[],status:"loading"}},0)
                exampleChartSettings = Card([Title("기술지표 구성 실습"),SegmentedControl($examplePlotStyle,[{{value:"candle",label:"캔들"}},{{value:"line",label:"선"}}]),exampleChartQuery])
                exampleChartQuery = QueryPanel([examplePlot,exampleIndicatorSummary,{price_provenance("filteredPrices")}],Action([@Run(filteredPrices)]),[Select($exampleInterval,[{{value:"1d",label:"일봉"}},{{value:"1wk",label:"주봉"}}],"지표 조회 주기"),Select($exampleCount,["60","120","200"],"지표 조회 봉 수")],$exampleInstances,indicatorCatalog)
                examplePlot = FinancialChartPlot(filteredPrices,"starter-price",$examplePlotStyle)
                exampleIndicatorSummary = Disclosure("지표 요약",[Table(["지표","시그널","계산 상태"],@Each(filteredPrices.indicators,"indicator",[indicator.label,indicator.signal ? indicator.signal.state : "—",indicator.status == "error" ? indicator.error : "완료"]))])
            '''),
        ),
    )


def _source_observations() -> StarterExample:
    return StarterExample(
        answer="SEC 공시의 회계 기간과 접수일, FRED 금리의 관측일과 단위를 비교할 수 있습니다. 조회 조건을 바꾸면 각 패널에서 해당 출처를 다시 조회합니다.",
        panels=(
            ExamplePanel("exampleFilings", "SEC 분기 재무", '''
                $ticker = "AAPL"
                filingResults = Query("research_canvas_sec",{ticker:$ticker},{rows:[],status:"loading"})
                exampleFilings = Card([Title("SEC 분기 재무"),Caption("SEC EDGAR · 표에서 회계 기간과 공시 근거를 확인하세요."),exampleSecQuery])
                exampleSecQuery = QueryPanel([exampleFilingTable],Action([@Run(filingResults)]),[SymbolSearch($ticker,[],"공시 종목")])
                exampleFilingTable = ResearchCanvasData("sec",filingResults)
            '''),
            ExamplePanel("exampleRates", "FRED 금리 관측", '''
                $exampleFredSeries = "DGS10"
                rateResults = Query("research_canvas_fred",{series:$exampleFredSeries},{rows:[],status:"loading"})
                exampleRates = Card([Title("FRED 금리 관측"),Caption("관측일 기준 · 단위는 %"),exampleRateQuery,Link("FRED에서 지표 정의 보기","https://fred.stlouisfed.org/series/" + $exampleFredSeries)])
                exampleRateQuery = QueryPanel([exampleRateChart,exampleRateTable],Action([@Run(rateResults)]),[Select($exampleFredSeries,[{value:"DGS10",label:"미국 10년 국채 수익률"},{value:"FEDFUNDS",label:"미국 연방기금금리"}],"금리 지표")])
                exampleRateChart = Chart("line",@Each(@Filter(rateResults.rows,"value","!=",null),"observation",{date:observation.date,"금리":observation.value}),"date",["금리"],"percent")
                exampleRateTable = ResearchCanvasData("fred",rateResults)
            '''),
        ),
    )


def _field_notes() -> StarterExample:
    guide = literal(
        '<article style="padding:1rem"><strong>현장 확인 체크리스트</strong>'
        '<ul><li>방문 목적과 운영 시간 확인</li><li>확인한 사실과 추가 질문 구분</li></ul></article>'
    )
    return StarterExample(
        answer="가상의 사업장을 지도에서 선택하고, 방문 전 점검 항목을 넘겨 보세요. 조사 메모는 작성 후 이 캔버스에 반영할 수 있습니다.",
        panels=(
            ExamplePanel("sampleSitePanel", "가상 사업장 지도", '''
                $sampleSite = "서울 연구 거점"
                sampleSitePanel = Card([Title("가상 사업장 지도"),Caption("실습용 사업장 · 지도에 표시한 좌표는 방문 위치 예시입니다."),sampleSiteMap,Text("선택한 사업장 · " + $sampleSite)])
                sampleSiteMap = Map([MapMarker("서울 연구 거점",37.5666,126.9783,"연구"),MapMarker("인천 물류 거점",37.4563,126.7052,"물류"),MapMarker("성남 연구 거점",37.4200,127.1267,"연구")],false,$sampleSite,320)
            '''),
            ExamplePanel("sampleSiteVisit", "현장 방문 준비", '''
                sampleSiteVisit = Card([Title("현장 방문 준비"),Caption("옆으로 넘기며 사업장별 확인 항목을 확인하세요."),sampleVisitCards])
                sampleVisitCards = Carousel([
                  Card([Title("서울 연구 거점"),Text("연구 인력과 시험 설비의 운영 시간을 확인합니다.")]),
                  Card([Title("인천 물류 거점"),Text("입출고 동선과 보관 공간의 제약을 확인합니다.")]),
                  Card([Title("성남 연구 거점"),Text("시제품 제작 단계와 다음 검증 일정을 확인합니다.")])
                ],240,3)
            '''),
            ExamplePanel("sampleSiteNote", "현장 조사 메모", f'''
                $sampleNoteInput = ""
                $sampleSavedNote = ""
                $sampleVisitDate = ""
                $sampleVisitMethod = "현장 방문"
                $sampleReview = false
                $sampleSavedVisit = ""
                sampleVisitContext = $sampleVisitMethod + " · " + ($sampleVisitDate ? $sampleVisitDate : "날짜 미정") + ($sampleReview ? " · 후속 확인 필요" : "")
                sampleSiteNote = Card([Title("현장 조사 메모"),sampleNoteForm,$sampleSavedNote ? Col([Caption($sampleSavedVisit),Text($sampleSavedNote)],1) : Caption("캔버스에 반영한 메모가 여기에 표시됩니다."),sampleVisitGuide])
                sampleNoteForm = Form([
                  RadioGroup($sampleVisitMethod,["현장 방문","전화 확인"],"조사 방법","pills"),
                  DatePicker($sampleVisitDate,"조사일"),
                  Checkbox($sampleReview,"후속 확인 필요"),
                  TextArea($sampleNoteInput,"방문 메모"),
                  Button("메모 반영",Action([@Set($sampleSavedVisit,sampleVisitContext),@Set($sampleSavedNote,$sampleNoteInput)]),"outline",null,null,null,$sampleNoteInput == "")
                ])
                sampleVisitGuide = HtmlView({guide},145,"현장 확인 체크리스트")
            '''),
        ),
    )


STARTER_EXAMPLES = {
    "예제 데이터로 가상 기업의 실적과 사업 구성을 비교해 줘.": _sample_financials(),
    "예제 데이터로 종목을 바꾸고 RSI와 적정가 가정을 조정해 줘.": _sample_prices(),
    "실습 예제로 AAPL 주가와 기술지표 조회 설정을 보여줘.": _technical_analysis(),
    "실습 예제로 AAPL 공시와 FRED 금리의 조회·근거를 보여줘.": _source_observations(),
    "예제 데이터로 가상 기업의 사업장 지도와 현장 조사 메모를 만들어 줘.": _field_notes(),
}
