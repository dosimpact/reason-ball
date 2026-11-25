"""Compose editable OpenUI dashboard sections from observed economic data."""

from __future__ import annotations

from datetime import date, timedelta

from domains.research_canvas.liquidity import (
    BIS_URL,
    BOK_URL,
    ERP_URL,
    NFCI_URL,
    Rows,
    align,
    change,
    load_liquidity_sources,
    net_liquidity,
    observation_date,
    observation_value,
    policy_gap,
    ratio,
    weekly,
)

from .program import literal

Stage = tuple[list[str], list[str]]

TEAL = "#086567"
BLUE = "#1889db"
PURPLE = "#6928c6"


def _card(*children: str) -> str:
    return f"Card([{','.join(children)}])"


def _heading(label: str) -> str:
    return f'Title({literal(label)},"md")'


def _caption(text: str) -> str:
    return f"Caption({literal(text)})"


def _banner(question: str, color: str = "#111111") -> str:
    return f'Box([Title({literal(question)},"lg")],null,null,4,{literal(color)},"lg")'


def _grid(*cards: str) -> str:
    return f"Grid([{','.join(cards)}],{len(cards)},136,2)"


def _metric(
    label: str, value: str, *, tone: str = "surface", note: str | None = None
) -> str:
    children = [_caption(label), f'Title({literal(value)},"xl")']
    if note:
        badge_tone = tone if tone in {"success", "danger"} else "neutral"
        children.append(f"Badge({literal(note)},{literal(badge_tone)})")
    return f'Box([{",".join(children)}],null,1,3,{literal("#eef5fd" if tone == "info" else tone)},"lg",true)'


def _number(
    value: float | None, unit: str, *, signed: bool = False, digits: int = 1
) -> str:
    if value is None:
        return "자료 없음"
    formatted = (
        f"{value:+,.{digits}f}"
        if signed and round(value, digits)
        else f"{value:,.{digits}f}"
    )
    return f"{formatted} {unit}".strip()


def _date_label(rows: Rows) -> str:
    return observation_date(rows[-1]) if rows else "관측일 없음"


def _latest(rows: Rows, key: str) -> float | None:
    return observation_value(rows[-1], key) if rows else None


def _change_card(
    label: str,
    value: float | None,
    unit: str,
    positive: str,
    negative: str,
    *,
    digits: int = 1,
) -> str:
    if value is None:
        return _metric(label, _number(value, unit))
    direction = round(value, digits)
    tone = "success" if direction > 0 else "danger" if direction < 0 else "surface"
    note = positive if direction > 0 else negative if direction < 0 else "보합"
    return _metric(
        label, _number(value, unit, signed=True, digits=digits), tone=tone, note=note
    )


def _chart(
    rows: Rows,
    keys: tuple[str, ...],
    *,
    kind: str = "line",
    units: str = "number",
    stacked: bool = False,
    height: int = 270,
    line_series: tuple[str, ...] = (),
    extended_charts: bool,
) -> str:
    if not rows:
        return 'Text("출처에서 비교 가능한 관측값을 확인하지 못했습니다.","sm","muted")'
    data = [{field: row[field] for field in ("date", *keys)} for row in rows]
    options = (
        f",{literal(line_series)},{literal(kind == 'line')}" if extended_charts else ""
    )
    return (
        f'Chart({literal(kind)},{literal(data)},"date",{literal(keys)},'
        f"{literal(units)},null,{literal(stacked)},{height}{options})"
    )


def _table(rows: Rows, columns: tuple[str, ...]) -> str:
    return f"Table({literal(columns)},{literal([[row[key] for key in columns] for row in rows])})"


def _link(label: str, url: str) -> str:
    return f"Link({literal(label)},{literal(url)})"


def _source_note(title: str, copy: str, label: str, url: str) -> str:
    return f'Box([{_heading(title)},{_caption(copy)},{_link(label, url)}],null,2,4,"#fff7bd","lg",true)'


def _net_driver(rows: Rows) -> str:
    values = {}
    for key in ("Fed", "TGA", "RRP"):
        value = change(rows, key, 4, max_lag=0)
        if value is None:
            return "자료 없음"
        values[key] = value
    net = sum(values.values())
    if abs(net) < 0.05:
        return "보합"
    driver = max(values, key=lambda key: values[key] * (1 if net > 0 else -1))
    return {"Fed": "연준 총자산", "TGA": "재무부 계정", "RRP": "역레포"}[driver]


def _contribution_charts(
    rows: Rows,
    bar_keys: tuple[str, ...],
    line_key: str,
    *,
    extended_charts: bool,
    height: int = 270,
) -> list[str]:
    if extended_charts or not rows:
        return [
            _chart(
                rows,
                (*bar_keys, line_key),
                kind="bar",
                stacked=True,
                height=height,
                line_series=(line_key,),
                extended_charts=extended_charts,
            )
        ]
    # The older renderer clamps negative values to zero in stacked bars.
    return [
        _chart(rows, bar_keys, kind="bar", height=height, extended_charts=False),
        _chart(rows, (line_key,), height=170, extended_charts=False),
    ]


def _policy(sources: dict, extended_charts: bool) -> Stage:
    levels, contributions = net_liquidity(
        *(sources.get(key, {}) for key in ("WALCL", "WDTGAL", "RRPONTSYD"))
    )
    net_key = "순유동성"
    delta_key = "순유동성 변화"
    money = weekly(
        align(
            {
                "ON RRP": sources.get("RRPONTSYAWARD", {}),
                "SOFR": sources.get("SOFR", {}),
                "IORB": sources.get("IORB", {}),
            }
        )
    )[-13:]
    kpis = _grid(
        _metric(
            "Fed 순유동성 근사값 · " + _date_label(levels),
            _number(_latest(levels, net_key), "$bn"),
            tone="info",
        ),
        _change_card(
            "최근 13주 변화",
            change(levels, net_key, 13, max_lag=0),
            "$bn",
            "유동성 팽창",
            "유동성 수축",
        ),
        _change_card(
            "최근 4주 변화",
            change(levels, net_key, 4, max_lag=0),
            "$bn",
            "유동성 팽창",
            "유동성 수축",
        ),
        _metric("최근 4주 변화 주도 요인", _net_driver(levels), tone="info"),
    )
    recent = contributions[-13:]
    contribution_charts = _contribution_charts(
        recent, ("Fed", "TGA", "RRP"), delta_key, extended_charts=extended_charts
    )
    chart_style = "누적 막대" if extended_charts else "막대"
    columns = ["기여도", *(observation_date(row)[5:] for row in recent)]
    table_rows = [
        [key, *((round(observation_value(row, key), 1) or 0) for row in recent)]
        for key in ("Fed", "TGA", "RRP", delta_key)
    ]
    contribution_table = (
        f"Table({literal(columns)},{literal(table_rows)})" if recent else ""
    )
    cards = ", ".join(
        filter(
            None,
            (
                _heading("순유동성 주간 변화 기여도 (13주)"),
                _caption(
                    f"{chart_style} = Δ연준 총자산 − ΔTGA − ΔRRP · 선 = 순유동성 변화 · 십억 USD · 수요일 기준"
                ),
                *contribution_charts,
                contribution_table,
            ),
        )
    )
    return ["policyLiquidity"], [
        f'policyLiquidity = Card([Title("[1] 정책 유동성","lg"),liquidityQuestion,{kpis},fedNet,netContributions,moneyQuestion,moneyMarket])',
        f"liquidityQuestion = {_banner('현재, 누가 글로벌 유동성의 팽창 혹은 경색을 주도하고 있는가?')}",
        f"fedNet = {_card(_heading('Fed 순유동성 추이 (13주)'), _caption('FRED · WALCL ÷ 1,000 − WDTGAL ÷ 1,000 − RRPONTSYD · 십억 USD · 수요일 RRP 미발표 시 전일 관측값'), _chart(levels[-13:], (net_key,), extended_charts=extended_charts))}",
        f"netContributions = Card([{cards}])",
        f"moneyQuestion = {_banner('단기자금은 연준 역레포로 흡수되는가, 민간 레포 시장으로 흐르는가?')}",
        f"moneyMarket = {_card(_heading('단기자금시장 금리 (13주)'), _caption(f'FRED · 주별 마지막 공통 관측일 · {_date_label(money)} · %'), _grid(*(_metric(key, _number(_latest(money, key), '%', digits=2), tone='info') for key in ('ON RRP', 'SOFR', 'IORB'))), _chart(money, ('ON RRP', 'SOFR', 'IORB'), units='percent', extended_charts=extended_charts))}",
    ]


def _conditions(sources: dict, through: date, extended_charts: bool) -> Stage:
    rows = sources.get("nfci", [])
    latest = _latest(rows, "NFCI")
    nfci_charts = _contribution_charts(
        rows[-52:],
        ("Risk", "Credit", "Leverage"),
        "NFCI",
        height=315,
        extended_charts=extended_charts,
    )
    dollar = align({"광의 달러 지수": sources.get("DTWEXBGS", {})})
    dollar = _window(dollar, through)
    return ["macroConditions"], [
        'macroConditions = Card([Title("[2] 거시 금융 여건","lg"),nfciSource,nfciPanel,dollarQuestion,dollarPanel])',
        f"nfciSource = {_source_note('NFCI 데이터 다운로드', 'Chicago Fed가 발표한 위험·신용·레버리지 기여도와 종합 NFCI', 'nfci-data-series-csv.csv', NFCI_URL)}",
        f"nfciPanel = {_card(_heading('NFCI 구성요인별 기여도 (52주)'), _caption(f'{_date_label(rows)} · 0 미만의 종합 NFCI는 평균보다 완화적인 여건'), _grid(_metric('종합 NFCI', _number(latest, '', digits=3), tone='info'), _change_card('4주 변화', change(rows, 'NFCI', 4, max_lag=0), '', '여건 긴축', '여건 완화', digits=3), _change_card('13주 변화', change(rows, 'NFCI', 13, max_lag=0), '', '여건 긴축', '여건 완화', digits=3)), *nfci_charts)}",
        f"dollarQuestion = {_grid(_banner('달러가 약해지면서 달러 조달 여건이 완화되는가?', '#008c45'), _banner('달러가 강해지면서 달러 조달 여건이 타이트해지는가?', '#cb242d'))}",
        f"dollarPanel = {_card(_heading('광의 달러 지수 (13주)'), _caption('FRED DTWEXBGS · 상품·서비스 교역 상대 통화 대비 명목 지수 · 2006년 1월 = 100'), _chart(dollar, ('광의 달러 지수',), extended_charts=extended_charts))}",
    ]


def _window(rows: Rows, through: date) -> Rows:
    start = (through - timedelta(weeks=13)).isoformat()
    return [row for row in rows if observation_date(row) >= start]


def _erp_panel(rows: Rows) -> str:
    colors = (BLUE, TEAL, PURPLE)
    names = ("내재 ERP", "미국채 10년", "S&P 500")
    chart = 'Text("Damodaran 원본에서 최근 월간 데이터를 확인하지 못했습니다.","sm","muted")'
    if rows:
        series = [
            {
                "id": f"erp{index}",
                "title": key,
                "type": "line" if index == 2 else "histogram",
                "priceScaleId": "right" if index == 2 else "left",
                "color": colors[index],
                "data": [{"time": row["date"], "value": row[key]} for row in rows],
            }
            for index, key in enumerate(names)
        ]
        # The chart overlaps histogram series, so show the total bar first
        # and the ERP portion in front to expose both pieces of the total.
        series[1]["title"] = "주식 기대수익률 (금리 + ERP) %"
        series[1]["data"] = [
            {"time": row["date"], "value": row["주식 기대수익률"]} for row in rows
        ]
        series[0]["title"] = "내재 ERP %"
        chart = f"FinancialSeriesChart({literal({'height': 310, 'series': [series[1], series[0], series[2]]})})"
    table = _table(rows, ("date", *names, "주식 기대수익률")) if rows else ""
    return _card(
        *filter(
            None,
            (
                _heading("내재 주식 위험프리미엄 (Implied ERP)"),
                _caption(
                    "Damodaran · 월초 · T12m ERP · 금리와 ERP는 %, S&P 500은 지수"
                ),
                _grid(
                    _metric(
                        f"내재 주식 위험프리미엄 · {_date_label(rows)}",
                        _number(_latest(rows, "내재 ERP"), "%", digits=2),
                        tone="info",
                    ),
                    _metric(
                        f"주식의 기대수익률 · {_date_label(rows)}",
                        _number(_latest(rows, "주식 기대수익률"), "%", digits=2),
                        tone="info",
                    ),
                ),
                chart,
                table,
            ),
        )
    )


def _asset_layers(sources: dict, through: date, extended_charts: bool) -> Stage:
    spread = align({"금리차": sources.get("T10Y3M", {})}, scale=100)
    policy = policy_gap(
        *(sources.get(key, {}) for key in ("DFEDTARU", "DFEDTARL", "bok"))
    )
    policy_table = (
        _table(weekly(_window(policy, through))[-13:], ("date", "한미 금리차"))
        if policy
        else ""
    )
    return ["assetLayers"], [
        'assetLayers = Card([Title("[3] 자산별 상대 매력과 금리차","lg"),assetQuestion,cashBond,Divider(),erpSource,impliedErp,Divider(),koreaUsRates])',
        f"assetQuestion = {_banner('현재 시장은 현금·채권·주식 중 어디에 더 높은 보상을 주는가?')}",
        f"cashBond = {_card(_heading('현금 vs 채권'), _grid(_metric(f'10년–3개월 스프레드 · {_date_label(spread)}', _number(_latest(spread, '금리차'), 'bp', digits=0), tone='info')), _caption('미국채 10년–3개월 금리차 (13주) · FRED T10Y3M × 100 · 0bp 아래는 역전'), _chart(_window(spread, through), ('금리차',), extended_charts=extended_charts))}",
        f"erpSource = {_source_note('다모다란 교수의 ERP 데이터 다운로드', '공개 Excel 원본에서 월별 관측값을 읽습니다.', 'ERPbymonth.xlsx', ERP_URL)}",
        f"impliedErp = {_erp_panel(sources.get('erp', [])[-13:])}",
        f"koreaUsRates = {_card(*filter(None, (_heading('미국 기준금리 – 한국 기준금리'), _grid(_metric(f'한미 금리차 · {_date_label(policy)}', _number(_latest(policy, '한미 금리차'), 'bp', digits=1), tone='info')), _caption('미국은 Fed 목표 상·하단 중간값 · 한국은 해당일 유효한 한국은행 기준금리 · %'), _chart(_window(policy, through), ('한국은행 기준금리', 'Fed 목표금리 중간값'), units='percent', extended_charts=extended_charts), policy_table, _link('한국은행 기준금리 추이', BOK_URL))))}",
    ]


def _relative_strength(
    rows: Rows,
    label: str,
    title: str,
    through: date,
    positive: str,
    negative: str,
    *,
    extended_charts: bool,
) -> str:
    return _card(
        _heading(title),
        _caption(f"{label} · Yahoo Finance 완료 일봉의 공통 거래일 종가 비율"),
        _grid(
            _change_card(
                "최근 13주 변화",
                change(rows, label, 13),
                "",
                positive,
                negative,
                digits=4,
            ),
            _change_card(
                "최근 4주 변화",
                change(rows, label, 4),
                "",
                positive,
                negative,
                digits=4,
            ),
        ),
        _chart(_window(rows, through), (label,), extended_charts=extended_charts),
    )


def _quarter_change(rows: Rows, periods: int) -> float | None:
    if len(rows) <= periods:
        return None
    before, after = rows[-periods - 1], rows[-1]
    period = observation_date(after)
    year, quarter = int(period[:4]), int(period[-1])
    previous = year * 4 + quarter - 1 - periods
    expected = f"{previous // 4}-Q{previous % 4 + 1}"
    if before["date"] != expected:
        return None
    key = "USD 신용 잔액"
    return observation_value(after, key) - observation_value(before, key)


def _market(sources: dict, through: date, extended_charts: bool) -> Stage:
    emerging = ratio(sources.get("EEM", {}), sources.get("VEA", {}), "EEM / VEA")
    breadth = ratio(sources.get("RSP", {}), sources.get("SPY", {}), "RSP / SPY")
    credit = sources.get("bis", [])
    key = "USD 신용 잔액"
    credit_heading = 'Title("[5] 글로벌 달러 신용","lg")'
    return ["marketBreadth", "globalDollarCredit"], [
        'marketBreadth = Card([Title("[4] 위험선호와 시장 폭","lg"),emergingMarkets,Divider(),breadthQuestion,equalWeight])',
        f"emergingMarkets = {_relative_strength(emerging, 'EEM / VEA', '신흥국 vs 선진국 상대강도 (13주)', through, '신흥국 강세', '선진국 강세', extended_charts=extended_charts)}",
        f"breadthQuestion = {_grid(_banner('시장 전반으로 상승 온기가 퍼지는가?', '#008c45'), _banner('시가총액 상위 종목에 상승이 집중되는가?', '#cb242d'))}",
        f"equalWeight = {_relative_strength(breadth, 'RSP / SPY', '동일가중 vs 시가총액가중 (13주)', through, '동일가중 강세', '시가총액가중 강세', extended_charts=extended_charts)}",
        f"globalDollarCredit = {_card(credit_heading, _banner('미국 밖 비은행 차입자에 대한 달러 신용은 늘고 있는가?'), _grid(_metric('달러 신용 잔액 · ' + _date_label(credit), _number(_latest(credit, key), '$bn'), tone='info'), _change_card('전분기 대비 변화', _quarter_change(credit, 1), '$bn', '달러 신용 확장', '달러 신용 축소'), _change_card('전년 동기 대비 변화', _quarter_change(credit, 4), '$bn', '달러 신용 확장', '달러 신용 축소')), 'bisTrend')}",
        f"bisTrend = {_card(_heading('BIS 미국 외 비은행 차입자에 대한 USD 신용 잔액'), _caption('BIS E2.1 · 은행 대출과 채무증권 · 분기말 명목 잔액 · 십억 USD'), _chart(credit, (key,), extended_charts=extended_charts), _link('BIS Data Portal', BIS_URL))}",
    ]


def liquidity_stages(
    sources: dict, through: date, *, extended_charts: bool = True
) -> list[Stage]:
    return [
        _policy(sources, extended_charts),
        _conditions(sources, through, extended_charts),
        _asset_layers(sources, through, extended_charts),
        _market(sources, through, extended_charts),
    ]


async def global_liquidity(*, extended_charts: bool = True) -> list[Stage]:
    today = date.today()
    sources = await load_liquidity_sources(today)
    return liquidity_stages(sources, today, extended_charts=extended_charts)
