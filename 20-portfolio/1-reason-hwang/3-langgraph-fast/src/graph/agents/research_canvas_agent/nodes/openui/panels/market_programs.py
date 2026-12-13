"""Interactive workbooks for volume-based levels, positioning, and the business cycle."""

from datetime import date, timedelta

from domains.research_canvas.oecd_cli import FRED_TABLE, OECD_EXPLORER

from ..program import literal


def volume_levels(ticker: str):
    return [
        (
            ["levels"],
            [
                f"$ticker = {literal(ticker)}",
                '$horizon = "6개월"',
                '$style = "candle"',
                '$scale = "linear"',
                '$lines = "표시"',
                'prices = Query("research_canvas_volume_profile",{ticker:$ticker,interval:$horizon == "6개월" ? "1d" : "1wk",count:$horizon == "6개월" ? 126 : ($horizon == "1년" ? 52 : 156),schema_version:2,instances:"[]"},{chart:{bars:[]},plain:{bars:[]},rows:[]})',
                'levels = Card([Title("거래량 가중 자동 지지·저항"),Caption("완료 봉의 가격과 거래량으로 거래가 집중된 가격대를 찾습니다."),SymbolSearch($ticker,[{ticker:"005930.KS",name:"삼성전자"},{ticker:"NVDA",name:"NVIDIA"},{ticker:"AAPL",name:"Apple"}],"종목 선택"),SegmentedControl($horizon,["6개월","1년","3년"]),Grid([Select($style,[{value:"candle",label:"캔들"},{value:"line",label:"종가선"}],"가격 표시"),Select($scale,[{value:"linear",label:"선형"},{value:"log",label:"로그"}],"가격 축"),Select($lines,["표시","숨김"],"지지·저항 구간")],3,125,2),rangeNote,plot,levelTable,valuation,method])',
                'rangeNote = @Count(prices.chart.bars) > 0 ? Caption(($horizon == "6개월" ? "일봉" : "주봉") + " · " + $horizon + " · 최근 완료 종가 " + @Round(prices.close,2) + " " + prices.chart.currency) : Caption("시세 조회 결과 대기")',
                'plot = FinancialChartPlot($lines == "표시" ? prices.chart : prices.plain,"levels",$style,$scale)',
                'levelTable = Table(["구분","가격","구간 거래량 (주)"],prices.rows)',
                '$eps = ""',
                '$basis = "TTM"',
                "$assumptions = []",
                'key = $ticker + ":" + $basis',
                'assumption = @Find($assumptions,"key",key)',
                'valuation = Col([Title("지지·저항 가격대별 이익배수"),Caption("종목 통화 기준의 주당순이익을 직접 입력합니다. TTM은 최근 12개월 실적, NTM은 향후 12개월 가정입니다."),SegmentedControl($basis,["TTM","NTM"]),Input($eps,"주당순이익","number"),Button("현재 종목에 EPS 적용",Action([@Set($assumptions,@Append(@Filter($assumptions,"key","!=",key),{key:key,eps:$eps})),@Set($eps,"")]),"outline","primary","sm",null,$eps > 0 ? false : true),assumption.eps > 0 ? Table(["구간","사용자 EPS","PER (배)"],@Each(prices.levels,"l",[l.kind,assumption.eps,@Round(l.price / assumption.eps,2)])) : Caption("양수 EPS를 적용하면 가격대별 PER을 계산합니다.")])',
                'method = Col([Title("가격대 계산 기준과 데이터 범위"),Text("선택 기간을 가격 구간 24개로 나누고 각 봉의 대표가격(고가·저가·종가 평균)에 거래량을 배분합니다. 마지막 종가 위·아래에서 각각 거래량이 가장 큰 두 구간의 가중평균 가격을 표시합니다. 6개월은 일봉, 1·3년은 주봉입니다. 구간은 해당 기간 전체를 사용한 사후 요약입니다."),Text("출처: Yahoo Finance 조정 OHLCV. 종목별 애널리스트 EPS 추정 이력과 선행 PER은 제공 범위 밖입니다.")])',
            ],
        )
    ]


def metal_positions():
    return [
        (
            ["positioning"],
            [
                '$metal = "gold"',
                'cot = Query("research_canvas_positions",{metal:$metal},{rows:[],changes:[],columns:[],table:[]})',
                'positioning = Card([Title("금 · 은 · 구리 선물 포지션"),Caption("COMEX · 주간 · 선물 단독 · 단위 계약"),SegmentedControl($metal,[{value:"gold",label:"금"},{value:"silver",label:"은"},{value:"copper",label:"구리"}]),Col([Button("데이터 새로고침",Action([@Run(cot)])),charts,details]),Caption("보고 기준일 " + cot.asOf),guide])',
                "charts = Grid([weekly,change],2,300,3)",
                'weekly = Card([Title("최근 4주 순포지션"),Chart("bar",cot.rows,"date",["Managed Money","Other Reportables","Nonreportables","Producer/Merchant","Swap Dealers"])])',
                'change = Card([Title("최근 주간 순포지션 변화"),Chart("bar",cot.changes,"category",["변화"])])',
                "details = Table(cot.columns,cot.table)",
                'guide = Col([Title("참여자와 보고 기준"),Markdown("순포지션은 롱 계약에서 숏 계약을 뺀 값입니다. 음수는 순매도입니다. 생산자·상인, 스왑 딜러, 자산운용사, 기타 보고자, 미보고자로 구분합니다. 주간 변화는 최근 두 보고서 간 차이입니다.\\n\\n[CFTC 원자료와 다운로드](https://publicreporting.cftc.gov/d/72hh-3qpy)")])',
            ],
        )
    ]


def business_cycle(snapshot: dict | None = None):
    snapshot_lines = _business_cycle_snapshot(snapshot) if snapshot is not None else [
        'cli = Query("research_canvas_fred",{series:"USALOLITOAASTSAM"},{rows:[]})',
        'cycleCoverage = Caption("FRED 재배포 자료 · 실시간 조회")',
        'cycleComparison = null',
        "consecutivePair = @Count(months) > 1",
    ]
    return _cycle_workbook(snapshot_lines)


def _latest_cli(rows):
    if not rows:
        return "관측값 미확인"
    last = rows[-1]
    return f"{last['date'][:7]} · {last['value']:,.5f}".rstrip("0").rstrip(".")


def cycle_coverage(snapshot: dict):
    oecd, fred = snapshot["oecd"], snapshot["fred"]
    return f"OECD 원자료 {_latest_cli(oecd)} / FRED 재배포 {_latest_cli(fred)}."


def _business_cycle_snapshot(snapshot):
    oecd, fred = snapshot["oecd"], snapshot["fred"]
    chosen = oecd or fred
    rows = chosen[-12:]
    has_prior_month = len(rows) > 1 and (
        (date.fromisoformat(rows[-1]["date"]) - timedelta(days=1)).replace(day=1).isoformat()
        == rows[-2]["date"]
    )
    source = "OECD 원자료" if oecd else "FRED 재배포 대체" if fred else "조회 가능한 자료 없음"
    release = (f"FRED 갱신일 {snapshot['fredUpdated']}" if snapshot["fredUpdated"]
               else "FRED 갱신일 미확인")
    notice = (
        f"기록 기준 {source} · 조회일 {snapshot['fetched']} UTC · "
        f"OECD 관측월별 발표일 미확인 · {release}. "
        "조회 시점의 자료이며 과거 시점의 최초 발표치를 재현하지 않습니다."
    )
    comparison = (
        f'Caption({literal(cycle_coverage(snapshot))}),'
        f'Table(["공통 관측월","OECD 지수","FRED 지수","OECD−FRED (포인트)"],{literal(snapshot["common"])})'
        if snapshot["common"] else f'Caption({literal(cycle_coverage(snapshot) + " 공통 관측월 미확인.")})'
    )
    sources = (
        f"[OECD 자료 갱신 정보와 원자료]({OECD_EXPLORER}) · "
        f"[FRED 관측값·갱신일]({FRED_TABLE}). "
        "공통 월의 값도 개정판과 배포 시점에 따라 다를 수 있습니다."
    )
    return [
        f'cli = {literal({"rows": rows})}',
        f'consecutivePair = {"true" if has_prior_month else "false"}',
        f'cycleCoverage = Caption({literal(notice)})',
        (
            f'cycleComparison = Col([Title("OECD 원자료와 FRED 재배포 비교"),{comparison},'
            f'Markdown({literal(sources)})])'
        ),
    ]


def _cycle_workbook(snapshot_lines):
    return [
        (
            ["cycle"],
            [
                *snapshot_lines,
                "months = @Take(cli.rows,-12)",
                "latest = @Last(months)",
                "prev = @Last(@Slice(months,0,-1))",
                "delta = latest.value - prev.value",
                'phase = latest.value >= 100 ? (delta >= 0 ? "확장" : "둔화") : (delta >= 0 ? "회복" : "위축")',
                'cycle = Card([Title("경기순환 체크리스트 × 미국 OECD CLI"),Caption("월별 · 장기 추세 100 기준 · 진폭 조정"),cycleCoverage,(@Count(months) > 0 ? summary : Text("비교에 필요한 미국 OECD CLI 월별 관측을 아직 확인하지 못했습니다.")),(@Count(months) > 0 ? trend : null),checklist,cycleComparison,source])',
                'summary = Grid([Card([Caption("최근 관측 지수"),Title(@Round(latest.value,2) + "점"),Caption("관측월 " + latest.date)]),Card([Caption("지수 수준 · 전월 방향"),(consecutivePair ? Title(phase) : Text("직전 관측월 미확인")),(consecutivePair ? Caption("전월 대비 " + @Round(delta,3) + "포인트") : null)])],2,160,3)',
                "$history = []",
                'cliLine = {id:"cli",type:"line",color:"#107577",title:"미국 OECD CLI",data:@Each(months,"m",{time:m.date,value:m.value})}',
                'baseline = {id:"base",type:"line",color:"#95a5ab",title:"장기 추세 100",data:@Each(months,"m",{time:m.date,value:100})}',
                'votes = {id:"checks",type:"histogram",color:"#8665b8",title:"개선 항목 수",priceScaleId:"left",data:@Each(@Sort($history,"month"),"m",{time:m.month,value:m.score})}',
                'trend = FinancialSeriesChart({title:"OECD CLI와 월별 체크리스트 기록",series:@Count($history) > 0 ? [cliLine,baseline,votes] : [cliLine,baseline]})',
                '$month = "최신월"',
                'chosenMonth = $month == "최신월" ? latest.date : $month',
                'chosen = @Find(months,"date",chosenMonth)',
                'assessment = {month:chosenMonth,demand:$demand,credit:$credit,jobs:$jobs,'
                'rationale:@Trim($rationale),score:score,cli:@Round(chosen.value,2)}',
                'save = Button("이 달의 평가 저장",Action([@Set($history,@Append(@Filter($history,"month","!=",chosenMonth),'
                'assessment))]),"default","primary","sm",null,(filled == false || @Count(months) == 0 || chosen.date != chosenMonth))',
                'historyTable = Table(["관측월","주문·수요","신용 여건","고용","판단 근거","개선 항목 (3개 중)","OECD CLI"],'
                '@Each(@Sort($history,"month"),"m",[m.month,m.demand,m.credit,m.jobs,m.rationale,m.score,m.cli]))',
                '$demand = "미입력"',
                '$credit = "미입력"',
                '$jobs = "미입력"',
                '$rationale = ""',
                'filled = $demand != "미입력" && $credit != "미입력" && $jobs != "미입력"',
                'score = ($demand == "개선" ? 1 : 0) + ($credit == "개선" ? 1 : 0) + ($jobs == "개선" ? 1 : 0)',
                'checklist = Card([Title("나의 경기 판단"),Caption("세 항목의 판단과 근거를 같은 달의 CLI와 비교할 수 있습니다."),'
                'Select($month,@Concat(["최신월"],@Each(months,"m",m.date)),"평가 관측월"),'
                'Select($demand,["미입력","개선","악화"],"주문·수요"),'
                'Select($credit,["미입력","개선","악화"],"신용 여건"),'
                'Select($jobs,["미입력","개선","악화"],"고용"),TextArea($rationale,"판단 근거","세 항목을 판단한 이유를 입력하세요"),'
                'Text(filled ? ("개선 " + score + " / 3 · 평가 관측월 " + chosenMonth) : "입력 완료 대기"),save,historyTable])',
                'source = Markdown("국면은 지수의 100 상하와 전월 방향을 조합한 분류입니다. 체크리스트는 사용자 판단으로 저장됩니다.")',
            ],
        )
    ]
