"""Reactive price-volume view configured by an observed instrument and horizon."""

from ..program import literal


def volume_panel(name, observation, ticker_ref, include_eps=False):
    payload = observation["payload"]
    period = f"${name}_window"
    horizons = {"6개월": ("1d", 126), "1년": ("1wk", 52), "3년": ("1wk", 156)}
    actual = (payload["interval"], payload["requestedCount"])
    label = next((k for k, v in horizons.items() if v == actual), "조사 기간")
    horizons[label] = actual
    interval = literal(actual[0])
    count = str(actual[1])
    for key, (frequency, bars) in horizons.items():
        interval = f"{period} == {literal(key)} ? {literal(frequency)} : ({interval})"
        count = f"{period} == {literal(key)} ? {bars} : ({count})"
    data = f"{name}_data"
    style, scale = f"${name}_style", f"${name}_scale"
    overlay = f"${name}_overlay"
    eps_controls = []
    valuation = ""
    if include_eps:
        draft, basis, saved = (f"${name}_{k}" for k in ("eps", "basis", "assumptions"))
        key, assumption = f"{name}_key", f"{name}_assumption"
        eps_controls = [
            f'{draft} = ""', f'{basis} = "TTM"', f'{saved} = []',
            f'{key} = {ticker_ref} + ":" + {basis}',
            f'{assumption} = @Find({saved},"key",{key})',
            f'{name}_valuation = Col([Title("가격대별 이익배수"),Caption("주당순이익 입력 통화: " + {data}.currency),'
            f'SegmentedControl({basis},["TTM","NTM"]),Input({draft},"주당순이익","number"),'
            f'Button("EPS 적용",Action([@Set({saved},@Append(@Filter({saved},"key","!=",{key}),{{key:{key},eps:{draft}}})),@Set({draft},"")]),'
            f'"outline","primary","sm",null,{draft} > 0 ? false : true),'
            f'{assumption}.eps > 0 ? Table(["구간",{basis} + " EPS (" + {data}.currency + ")","PER (배)"],@Each({data}.levels,"l",[l.kind,{assumption}.eps,@Round(l.price / {assumption}.eps,2)])) : Caption("양수 EPS 입력 후 계산합니다.")])',
        ]
        valuation = f"{name}_valuation,"
    return [
        *eps_controls,
        f'{overlay} = "표시"',
        f"{period} = {literal(label)}", f'{style} = "candle"', f'{scale} = "linear"',
        f'{data} = Query("research_canvas_volume_profile",{{ticker:{ticker_ref},interval:{interval},count:{count},schema_version:2,instances:"[]"}},{{chart:{{bars:[]}},plain:{{bars:[]}},levels:[],rows:[],detailedRows:[],currency:""}})',
        f'{name}_chart = FinancialChartPlot({overlay} == "표시" ? {data}.chart : {data}.plain,{literal(name)},{style},{scale})',
        f'{name}_rows = Table(["구간","가격 (" + {data}.currency + ")","거래량","종가 대비 거리"],{data}.detailedRows)',
        f'{name}_content = Col([SymbolSearch({ticker_ref},[],"종목 선택"),SegmentedControl({period},{literal(list(horizons))}),'
        f'Select({style},[{{value:"candle",label:"캔들"}},{{value:"line",label:"종가선"}}],"가격 표시"),'
        f'Select({scale},[{{value:"linear",label:"선형"}},{{value:"log",label:"로그"}}],"가격 축"),'
        f'Select({overlay},["표시","숨김"],"가격대 표시"),{valuation}Col([Button("데이터 새로고침",Action([@Run({data})])),{data}.error ? Text({data}.error) : {name}_chart,{name}_rows]),Caption("완료 봉의 대표가격으로 거래량을 24개 가격 구간에 배분한 과거 거래 집중도입니다.")])',
    ]
