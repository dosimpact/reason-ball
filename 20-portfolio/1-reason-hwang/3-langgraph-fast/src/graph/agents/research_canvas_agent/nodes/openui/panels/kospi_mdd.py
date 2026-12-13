"""Editable KOSPI MDD reference case with one shared refresh query."""

from domains.research_canvas.kospi import EVENTS

from ..program import literal

_KOSPI_COLUMNS = {
    "period": "연도",
    "year": "연도",
    "peakDate": "고점일",
    "peakHigh": "장중 고가 (pt)",
    "troughDate": "저점일",
    "troughLow": "장중 저가 (pt)",
    "days": "경과일",
    "sessions": "경과 거래일",
    "points": "하락폭 (pt)",
    "drawdownPct": "하락률 (%)",
    "event": "구간 내 확인 사건",
    "eventDate": "사건일",
    "annualReturnPct": "연간 가격수익률 (%)",
    "firstClose": "첫 종가 (pt)",
    "lastClose": "마지막 종가 (pt)",
    "firstDate": "첫 거래일",
    "lastDate": "마지막 거래일",
    "observations": "유효 일봉 수",
}


def kospi_ranking_panel(name, observation, panel):
    """Build a KOSPI table or ranking with its live source and calculation coverage."""
    if (
        observation.get("tool") != "kospi_drawdowns"
        or panel.dataset != "rows"
        or panel.plot not in ("table", "ranking", "bar", "selection", "heatmap")
    ):
        return None
    rank_plot = panel.plot in ("ranking", "bar") and panel.value_fields[:1] == ["drawdownPct"]
    category = panel.category if panel.category in ("period", "year") else "period"
    other_year_field = "year" if category == "period" else "period"
    default_fields = ["peakDate", "peakHigh", "troughDate", "troughLow", "drawdownPct"]
    fields = list(dict.fromkeys(
        key for key in [category, *(panel.value_fields or default_fields)]
        if key in _KOSPI_COLUMNS and key != other_year_field
    ))
    if "event" in fields or "eventDate" in fields:
        fields = list(dict.fromkeys([*fields, "peakDate", "troughDate", "eventDate", "event"]))
    data = f"{name}_kospi_data"
    rank = f"{name}_kospi_rank"
    sort_field = panel.value_fields[0] if panel.value_fields else None
    if rank_plot and panel.sort_direction == "asc" and panel.limit and panel.limit <= 10:
        order = f"{data}.top"
    elif panel.plot == "ranking" and sort_field in _KOSPI_COLUMNS:
        order = f'@Sort({data}.rows,{literal(sort_field)},{literal(panel.sort_direction)})'
    else:
        order = f"{data}.rows"
    years = list(dict.fromkeys(
        int(value) for value in getattr(panel, "criteria", [])
        if panel.plot in ("table", "bar") and len(value) == 4 and value.isascii() and value.isdecimal()
    ))
    observed_years = {row["year"] for row in observation.get("payload", {}).get("rows", [])}
    visible_years = [year for year in years if year in observed_years]
    if years and panel.plot in ("table", "bar"):
        selected = f'@Each({literal(visible_years)},"year",@Find({data}.rows,"year",year))'
    elif panel.limit is None:
        selected = order
    elif not rank_plot and panel.plot != "ranking":
        selected = f"@Take({order},-{panel.limit})"
    else:
        selected = f"@Take({order},{panel.limit})"
    columns = literal([_KOSPI_COLUMNS[key] for key in fields])
    cells = ",".join(f"row.{key}" for key in fields)
    table = f'Table({columns},@Each({rank},"row",[{cells}]))'
    detail = [
        f'Caption("일봉 범위 " + {data}.firstDate + " ~ " + {data}.asOf + " · 서버 조회 " + {data}.fetchedAt)',
        f'Caption(@Count({data}.rows) + "개 연도 중 " + @Count({rank}) + "개 표시 · 진행 중인 연도는 YTD")',
        f'@Count({data}.unavailableYears) > 0 ? Caption("관측값이 없는 연도 " + @Join({data}.unavailableYears,", ")) : Caption("")',
        f'@Count({data}.insufficientYears) > 0 ? Caption("낙폭을 계산할 유효 관측이 부족한 연도 " + @Join({data}.insufficientYears,", ")) : Caption("")',
        f'Text("고가·저가 누락 " + @Count({data}.missingDates) + "일 · 유효 일봉 " + {data}.observations + "개")',
        f'@Count({data}.missingDates) > 0 ? Caption("제외된 일봉 날짜 " + @Join(@Take({data}.missingDates,10),", ")) : Caption("")',
        f'@Count({data}.missingDates) > 10 ? Col([Title("제외 일봉 전체 날짜"),Text(@Join({data}.missingDates,", "))]) : Caption("")',
    ]
    missing_requested_years = [year for year in years if year not in observed_years]
    if missing_requested_years:
        detail.append(f'Caption({literal("요청했으나 유효 관측이 없는 연도 " + ", ".join(map(str, missing_requested_years)))})')
    lines = []
    selector = None
    if panel.plot == "selection":
        selected_year = f"${name}_kospi_year"
        selection = f"{name}_kospi_selection"
        lines.extend([
            f'{selected_year} = ""',
            f'{selection} = {selected_year} == "" ? @Last({data}.rows).period : {selected_year}',
        ])
        selector = f'Select({selected_year},@Each({data}.rows,"row",row.period),"연도 선택")'
        table = (
            f'Table({literal(["연도", "고점일", "장중 고가 (pt)", "저점일", "장중 저가 (pt)", "하락폭 (pt)", "하락률 (%)"])},'
            f'@Each(@Filter({data}.rows,"period","==",{selection}),"row",'
            '[row.period,row.peakDate,row.peakHigh,row.troughDate,row.troughLow,row.points,row.drawdownPct]))'
        )
    elif panel.plot == "heatmap":
        columns = literal([str(digit) for digit in range(10)])
        table = f'Heatmap("연도별 최대낙폭",{columns},{data}.heatmap,"%")'
        detail.append('Caption("행은 10년대, 열은 연도의 마지막 숫자입니다. 대시(—)는 관측 자료가 없는 해입니다.")')
    if rank_plot:
        detail.append(f'Chart("bar",@Each({rank},"row",{{{category}:row.{category},drawdownPct:row.drawdownPct}}),{literal(category)},["drawdownPct"],"percent")')
    detail.extend([
        table,
        'Caption("먼저 나온 장중 고가와 이후 거래일 저가를 비교합니다. 낙폭은 (저가 ÷ 고가 − 1) × 100입니다. 경과 거래일은 공급자 유효 일봉 행을 셉니다.")',
        f'Markdown("[Npay 증권 코스피 시세](" + {data}.sourceUrl + ")")',
    ])
    if "annualReturnPct" in fields:
        detail.append('Caption("연간 가격수익률은 (마지막 종가 ÷ 첫 종가 − 1) × 100입니다.")')
    if "event" in fields or "eventDate" in fields:
        detail.extend([
            'Caption("사건은 낙폭 구간에 포함된 공개 기록입니다. 하락과의 인과관계는 별도 검토가 필요합니다.")',
            f'Col([Title("표에 표시한 사건 원문"),Col(@Each({rank},"row",row.eventUrl ? Markdown("- [" + row.eventDate + " " + row.event + "](" + row.eventUrl + ")") : Caption("")))])',
        ])
    defaults = {
        "status": "loading", "rows": [], "top": [], "firstDate": "—", "asOf": "—",
        "fetchedAt": "—", "unavailableYears": [], "insufficientYears": [], "missingDates": [],
        "observations": 0, "heatmap": [],
        "sourceUrl": "https://stock.naver.com/domestic/index/KOSPI/price",
    }
    refresh = f"Col([Button(\"데이터 새로고침\",Action([@Run({data})])),{','.join(detail)}])"
    view = f"Col([{selector},{refresh}])" if selector else refresh
    return [
        f'{data} = Query("research_canvas_kospi_mdd",{{}},{literal(defaults)})',
        f"{rank} = {selected}",
        *lines,
        f"{name}_kospi_ranking = {view}",
    ]


def kospi_overview() -> list[tuple[list[str], list[str]]]:
    event_sources = "\n".join(
        f"- [{stamp} {label}]({url})" for stamp, label, url in EVENTS
    )
    return [
        (
            ["kospiIntro"],
            [
                'kospiIntro = Card([Title("코스피 연간 최대낙폭 (MDD)","lg"),Text("매년 첫 거래일부터 고점을 새로 추적합니다. 먼저 나온 장중 고가와 이후 거래일의 장중 저가를 비교해 하락률이 가장 큰 한 구간을 고릅니다."),Caption("같은 날의 고가·저가는 비교에서 제외합니다. 경과 거래일은 원자료에서 고점일 다음 관측부터 저점일까지 셉니다. 결측 거래일이 있으면 거래일 수와 MDD가 실제 시장 값과 다를 수 있습니다.")],"soft")',
            ],
        ),
        (
            ["kospiVerification"],
            [
                'kospiData = Query("research_canvas_kospi_mdd",{},{rows:[],top:[],status:"loading",asOf:"—",firstDate:"—",fetchedAt:"—",unavailableYears:[],missingDates:[]})',
                "kospiVerification = Col([Button(\"데이터 새로고침\",Action([@Run(kospiData)])),kospiDates])",
                'kospiDates = Card([Title("검토 완료일·시세 반영 기준"),Row([Card([Caption("산식 검증일"),Title("2026-11-25","xl"),Caption("연도 경계·고점과 저점의 순서·결측 처리에 대한 자동 테스트 기준일입니다.")],"soft"),Card([Caption("표에 반영된 마지막 확정 일봉"),Title(kospiData.asOf,"xl"),Caption("서버 조회 시각 " + kospiData.fetchedAt)],"soft")],3),Text("새로고침하면 원자료를 다시 받아 연간 표와 Top 10을 함께 갱신합니다. 한국 시간 기준 오늘 일봉은 제외하므로 장 마감 자료는 다음 날부터 반영됩니다."),Caption("최신 봉이 추가돼도 기존 최대낙폭보다 큰 하락이 발생하기 전에는 값이 유지됩니다. 시세 갱신은 사건 해설의 검토 완료와 별개입니다.")])',
            ],
        ),
        (
            ["kospiAnnual", "kospiTop"],
            [
                'kospiColumns = ["연도","고점일","장중 고가 (pt)","저점일","장중 저가 (pt)","경과일","경과 거래일","하락폭 (pt)","하락률 (%)","구간 내 확인 사건"]',
                'kospiAnnualRows = @Each(kospiData.rows,"row",[row.period,row.peakDate,row.peakHigh,row.troughDate,row.troughLow,row.days,row.sessions,row.points,row.drawdownPct,row.event])',
                'kospiRankRows = @Each(kospiData.top,"row",[row.period,row.peakDate,row.peakHigh,row.troughDate,row.troughLow,row.days,row.sessions,row.points,row.drawdownPct,row.event])',
                'kospiAnnual = Card([Title("전체 연도별 최대낙폭"),Caption(kospiData.firstDate + " ~ " + kospiData.asOf + " · 현재 연도는 연중 누적(YTD)"),Table(kospiColumns,kospiAnnualRows)])',
                'kospiTop = Card([Title("하락률 Top 10"),Caption("확인 가능한 일봉 범위에서 낙폭이 큰 순서"),Table(kospiColumns,kospiRankRows)])',
            ],
        ),
        (
            ["kospiSources"],
            [
                f"kospiEventSources = Markdown({literal(event_sources)})",
                'kospiSources = Card([Title("원자료와 확인 범위"),Markdown("[Npay 증권 코스피 차트·시세](https://stock.naver.com/domestic/index/KOSPI/price)"),Text("요청 범위는 1988년부터입니다. Npay 일봉 제공 범위는 1990년 1월 4일부터이며 1988·1989년은 표와 순위에서 제외합니다."),@Count(kospiData.missingDates) > 0 ? Caption("장중 고가·저가 누락으로 제외된 원자료 행 " + @Count(kospiData.missingDates) + "개") : Caption(""),Caption("하락률은 (저가 ÷ 앞선 고가 − 1) × 100으로 계산합니다. 구간 내 확인 사건은 공개 기록에서 날짜를 확인한 사건으로, 시세 하락의 인과관계는 별도 검토가 필요합니다."),Col([Title("사건 원문"),kospiEventSources])])',
            ],
        ),
    ]


def drawdown_snapshot(name, payload, panel):
    ranked = panel.plot == "ranking"
    rows = payload["top"][:panel.limit] if ranked else payload["rows"]
    fields = ["period", *panel.value_fields]
    headers = [_KOSPI_COLUMNS[field] for field in fields]
    values = [[row.get(field) for field in fields] for row in rows]
    note = (f"Npay 증권 · {payload['firstDate']}~{payload['asOf']} · {len(rows)}개 연도 · "
            "선행 장중 고가 대비 이후 거래일 저가의 변동률, 현재 연도는 연중 누적")
    source = payload.get("sourceUrl") or "https://stock.naver.com/domestic/index/KOSPI/price"
    return [
        f"{name}_table = Table({literal(headers)},{literal(values)})",
        f'{name}_drawdown = Col([Caption({literal(note)}),{name}_table,Link("Npay 증권",{literal(source)})])',
    ]
