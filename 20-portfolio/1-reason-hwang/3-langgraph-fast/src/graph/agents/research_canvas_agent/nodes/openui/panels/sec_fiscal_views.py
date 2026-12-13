"""Build views from comparable SEC fiscal facts with their filing provenance."""

import json
import re
from datetime import date, timedelta
from math import isfinite

from domains.research_canvas.data import trailing_eps
from domains.research_canvas.sec_revenue import revenue_window

_QUARTER = re.compile(r"분기|\bquarter(?:s|ly)?\b", re.I)
_ANNUAL = re.compile(r"회계연도|연간|연도별|\b(?:annual|fiscal year)", re.I)
_REVENUE = re.compile(r"매출|\brevenue\b", re.I)
_OPERATING_MARGIN = re.compile(r"영업\s*이익률|\boperating (?:profit )?margin\b", re.I)
_SEGMENT = re.compile(r"사업\s*부문|사업부|\bsegments?\b", re.I)
_COLLECTION = re.compile(r"수집|동기화|다운로드|채워|\b(?:collect|sync|download|backfill)\b", re.IGNORECASE)
_CHANGE = re.compile(r"증가|증감|성장|\b(?:increase|growth|change)\b", re.I)
_QUARTER_COUNT = re.compile(
    r"(?:최근\s*|\b(?:last|recent|past)\s+)(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟)"
    r"\s*(?:개\s*)?(?:공시\s*)?(?:분기|quarters?)",
    re.I,
)
_KOREAN_COUNTS = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8}
_TICKER = re.compile(r"\b[A-Z][A-Z.\-]{0,9}\b", re.ASCII)
_NET_INCOME = re.compile(r"순이익|\bnet income\b", re.I)
_OTHER_NET_INCOME_SCOPE = re.compile(
    r"매출|영업이익|주당|희석|조정|지배주주|주가|비교|예상|추정|증가|증감|성장|감소|사업부|지역|제품|"
    r"\b(?:revenue|operating|diluted|adjusted|per share|EPS|price|compare|versus|forecast|growth|YoY|QoQ|FY\s*\d+|Q[1-4])\b"
    r"|(?<!\d)20\d{2}(?!\d)",
    re.I,
)
_TTM_PER = re.compile(
    r"(?P<symbol>[A-Z]{1,6}(?:[.-][A-Z])?)의\s+최근\s+완료\s+종가와\s+"
    r"SEC에\s+보고된\s+최근\s+(?:4\s*개|네)\s+연속\s+분기\s+희석\s+EPS를\s+"
    r"사용해\s+TTM\s+PER을\s+보여\s*(?:줘|주세요)[.?!]?"
)
_OTHER_SCOPE = re.compile(
    r"비교|사업\s*부문|사업부|지역|제품|순이익|영업이익|주가|예상|성장|증감|증가|감소|"
    r"\b(?:compare|versus|segments?|net income|operating|EPS|YoY|QoQ|forecast|growth|profit|FY\s*\d+|Q[1-4])\b"
    r"|(?<!\d)20\d{2}(?!\d)",
    re.I,
)


def _requested_quarterly_metric(question, ticker, metric, other_scope):
    if (
        not all(pattern.search(question) for pattern in (_QUARTER, metric))
        or _COLLECTION.search(question)
        or _ANNUAL.search(question)
        or other_scope.search(question)
    ):
        return None
    symbols = set(_TICKER.findall(question)) - {"SEC", "USD", "US", "GAAP", "XBRL"}
    if len(symbols) > 1:
        return None
    symbol = next(iter(symbols), ticker.upper() if ticker else "")
    if not _TICKER.fullmatch(symbol):
        return None
    count = _QUARTER_COUNT.search(question)
    if not count:
        if re.search(r"\d+\s*(?:개\s*)?(?:분기|quarters?)", question, re.I):
            return None
        return symbol, 8 if metric is _REVENUE else 4
    limit = _KOREAN_COUNTS.get(count[1]) or int(count[1])
    return (symbol, limit) if 1 <= limit <= 8 else None


def requested_quarterly_revenue(question, ticker=None):
    """Identify a standalone consolidated quarterly revenue display."""
    if re.search(r"표|차트|그래프|\b(?:show|table|chart|plot)\b", question, re.I):
        question = re.sub(r"전년\s*동기\s*대비\s*(?:증가|증감|성장)률|(?<![A-Za-z])YoY(?![A-Za-z])", "", question, flags=re.I)
        return _requested_quarterly_metric(question, ticker, _REVENUE, _OTHER_SCOPE)
    return None


def requested_quarterly_net_income(question, ticker=None):
    """Identify a consolidated quarterly net income table request."""
    if re.search(r"표|\btable\b", question, re.I) and not re.search(
        r"차트|그래프|\b(?:chart|plot)\b", question, re.I
    ):
        return _requested_quarterly_metric(question, ticker, _NET_INCOME, _OTHER_NET_INCOME_SCOPE)
    return None


def requested_ttm_per(question):
    """Identify an explicit TTM PER request with a specified price and EPS basis."""
    match = _TTM_PER.fullmatch(question.strip())
    return match["symbol"] if match else None


def requested_fiscal_view(question, mode):
    """Reject a planned annual view when its metrics or period conflict with the request."""
    if mode is None or (_QUARTER.search(question) and not _ANNUAL.search(question)):
        return None
    if mode == "annual_segments":
        return mode if all(pattern.search(question) for pattern in (_SEGMENT, _REVENUE, _CHANGE)) else None
    if mode == "annual_growth":
        return mode if all(pattern.search(question) for pattern in (_REVENUE, _OPERATING_MARGIN, _CHANGE)) else None
    if mode == "annual_metrics":
        return mode if all(pattern.search(question) for pattern in (_ANNUAL, _REVENUE, _OPERATING_MARGIN)) else None
    return None


def _literal(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _annual(snapshot):
    dates = {}
    for row in snapshot.get("annualFinancials", []):
        end = row.get("periodEnd")
        try:
            date.fromisoformat(end)
        except (TypeError, ValueError):
            continue
        revenue = row.get("revenue")
        if _number(revenue) and revenue > 0 and row.get("filingUrl"):
            dates[end] = row
    return [dates[end] for end in sorted(dates)]


def _paired(annual):
    if len(annual) < 2:
        return None
    previous, current = annual[-2:]
    gap = (date.fromisoformat(current["periodEnd"]) - date.fromisoformat(previous["periodEnd"])).days
    return (previous, current) if 350 <= gap <= 380 else None


def _margin(row):
    income = row.get("operatingIncome")
    return round(income / row["revenue"] * 100, 2) if _number(income) else None


def _table(headers, rows, filings):
    displayed = [f'[{",".join(map(_literal, row))}, {source}]' for row, source in zip(rows, filings, strict=True)]
    return f'Table({_literal([*headers, "원문"])},[{",".join(displayed)}])'


def _source(row, label="SEC"):
    return f'Link({_literal(label)}, {_literal(row["filingUrl"])})'


def _quarterly_rows(snapshot, metric=None, unit=None, through=None):
    periods = {}
    for row in snapshot.get("rows", []):
        if (
            (metric is not None and row.get("metric") != metric)
            or (unit is not None and row.get("unit") != unit)
            or not (
                row.get("form") in {"10-K", "10-K/A", "10-Q", "10-Q/A"}
                or (
                    row.get("form") in {"8-K", "8-K/A"}
                    and row.get("quarterlySource") == "secEarningsExhibit"
                )
            )
            or not _number(row.get("value")) or not row.get("filingUrl")
        ):
            continue
        try:
            start, end, filed = (date.fromisoformat(row[key]) for key in ("periodStart", "periodEnd", "filed"))
        except (KeyError, TypeError, ValueError):
            continue
        if 70 <= (end - start).days <= 110 and filed >= end and (through is None or filed <= through):
            prior = periods.get(end)
            if prior is None or row["filed"] > prior["filed"]:
                periods[end] = row
    return periods


def _revenue_links(row):
    labels = [("filingUrl", row["form"]), ("nineMonthUrl", "9개월")]
    links = [f'Link({_literal(label)}, {_literal(row[key])})' for key, label in labels if row.get(key)]
    return links[0] if len(links) == 1 else f'Col([{",".join(links)}])'


def revenue_observation(quarters, plot):
    """Keep labels, amounts and dates identical in shortcut and Deep Agent views."""
    unit = "매출 (십억 USD)"
    if plot in ("line", "bar"):
        chart = [{"date": row["periodEnd"], unit: row["revenueUsdBillions"]} for row in quarters]
        return f'Chart("{plot}",{_literal(chart)},"date",{_literal([unit])})'
    table_rows = []
    for row in quarters:
        year, quarter = row.get("fiscalYear"), row.get("fiscalQuarter")
        fiscal = (
            f"FY{year} {quarter}"
            if type(year) is int and 1900 <= year <= 2199 and quarter in ("Q1", "Q2", "Q3", "Q4")
            else "미확인"
        )
        growth = f"{row['yoyPct']:+.2f}%" if _number(row.get("yoyPct")) else "—"
        method = "연간 − 9개월" if row.get("nineMonthUrl") else "단독 공시"
        table_rows.append([fiscal, row["periodStart"], row["periodEnd"], row["revenueUsdBillions"],
                           growth, method, row["filed"]])
    return _table(
        ["회계 분기", "기간 시작일", "기간 종료일", unit, "전년 동기 대비", "산출 기준", "제출일"],
        table_rows, [_revenue_links(row) for row in quarters],
    )


def quarterly_revenue_panels(symbol, count, snapshot):
    """Build a table, trend chart and source notes from the same verified quarterly facts."""
    if snapshot.get("evidenceKind") == "quarterly_revenue":
        quarters, missing = snapshot["rows"][-count:], snapshot.get("missingPeriods", [])
    else:
        quarters, missing = revenue_window(snapshot, count)
    coverage = f"표시 범위 {count}개 분기 중 SEC 공시에서 {len(quarters)}개 분기 확인."
    if not quarters:
        title = f"{symbol} 분기 매출 · 공시 확인"
        notes = [coverage]
        if isinstance(snapshot.get("error"), str):
            notes.append(snapshot["error"])
        return [(title, [f'Text({_literal(note)})' for note in notes])], coverage

    latest = quarters[-1]
    summary = f"{latest['periodEnd']} 종료 분기 매출 {latest['revenueUsdBillions']:,.3f}십억 USD."
    if latest["yoyPct"] is not None:
        summary += f" 전년 동기 대비 {latest['yoyPct']:+.2f}%."
    notes = [
        coverage,
        f"{snapshot.get('source') or 'SEC EDGAR'} · 미국 공시의 연결 매출(USD)을 십억 USD로 환산했습니다.",
        "전년 동기 대비는 같은 회계 분기와 비교하며 기준 매출을 확인할 수 없으면 —로 표시합니다.",
    ]
    if missing:
        notes.append("미확인 기간 · " + ", ".join(missing))
    if snapshot.get("freshnessNote"):
        notes.append(snapshot["freshnessNote"])
    if any(row.get("nineMonthUrl") for row in quarters):
        notes.append("산출 Q4는 같은 회계연도의 연간 매출에서 9개월 누적 매출을 차감했습니다.")
    return [
        (f"{symbol} 분기 매출 표", [revenue_observation(quarters, "table")]),
        (f"{symbol} 분기 매출 추이", [
            'Caption("가로축: 분기 종료일 · 세로축: 매출 (십억 USD)")',
            revenue_observation(quarters, "bar"),
        ]),
        (f"{symbol} 분기 매출 · 출처 및 제한", [
            *(f'Text({_literal(note)})' for note in notes),
            _source(latest, "가장 최근 표시 분기의 SEC 공시"),
        ]),
    ], f"{summary} {coverage} {snapshot.get('freshnessNote', '')}".strip()


def _quarter_slots(snapshot, count, metric, unit, through=None):
    """Use filing evidence for period dates, and identify gaps by relative position."""
    facts = _quarterly_rows(snapshot, metric, unit, through)
    ends = set(_quarterly_rows(snapshot, through=through))
    for row in [*_annual(snapshot), *snapshot.get("quarterlyFilings", [])]:
        try:
            end = date.fromisoformat(row["periodEnd"])
            filed = date.fromisoformat(row["filed"])
            if end <= filed and (through is None or filed <= through):
                ends.add(end)
        except (KeyError, TypeError, ValueError):
            continue
    if not ends:
        return [(f"최근 공시 기준 {offset + 1}번째 분기", None) for offset in range(count)]
    anchor = max(ends)
    slots = []
    for offset in range(count):
        expected = anchor - timedelta(days=91 * offset)
        end = min(ends, key=lambda end: (abs(end - expected), -end.toordinal()))
        if abs(end - expected).days <= 14:
            slots.append((end.isoformat(), facts.get(end)))
        else:
            slots.append((f"{anchor.isoformat()} 기준 {offset}분기 전 (종료일 미확인)", None))
    return slots


def _metric_table(slots, label, divisor):
    rows, sources = [], []
    for period, fact in slots:
        if fact is None:
            rows.append([period, "미확보", "—"])
            sources.append(_literal("—"))
        else:
            rows.append([period, fact["value"] / divisor, fact["filed"]])
            link_label = "SEC 8-K · Exhibit 99.1" if fact.get("quarterlySource") == "secEarningsExhibit" else "SEC"
            sources.append(_source(fact, link_label))
    return _table(["분기 종료일 또는 기간", label, "제출일"], rows, sources)


def quarterly_net_income_panel(snapshot, count):
    slots = _quarter_slots(snapshot, count, "netIncome", "USD")
    confirmed = sum(fact is not None for _, fact in slots)
    coverage = f"최근 공시 기준 {count}개 분기 중 SEC 공시에서 순이익 {confirmed}개 확인."
    return [
        f'Caption({_literal(coverage)})',
        _metric_table(slots, "순이익 (십억 USD)", 1e9),
        'Text("연결 분기 단독 실적을 표시하며, 확인된 수치가 없는 기간은 미확보로 표시합니다.")',
    ], coverage


def observed_ttm_inputs(symbol, observations):
    """Use only the two matching snapshots selected by the agent for this edit."""
    if not symbol or len(observations) != 2:
        return None
    by_tool = {item["tool"]: item["payload"] for item in observations.values()}
    close = by_tool.get("read_market_closes", {})
    eps = by_tool.get("read_sec_quarters", {})
    if (
        close.get("ticker") != symbol or eps.get("ticker") != symbol
        or close.get("autoAdjust") is not False or close.get("interval") != "1d"
        or not close.get("rows") or close.get("asOf") != close["rows"][-1].get("date")
        or eps.get("metric") != "dilutedEps" or eps.get("through") != close.get("asOf")
        or eps.get("requestedCount") != 4
    ):
        return None
    price = {
        "symbol": symbol, "currency": close.get("currency"), "auto_adjust": False,
        "bars": close["rows"], "as_of": close["asOf"], "source_url": close.get("sourceUrl"),
    }
    return price, eps


def ttm_per_panel(price, snapshot):
    bars = price.get("bars") or []
    latest = bars[-1] if bars else {}
    close = latest.get("close")
    price_link = price.get("source_url")
    try:
        day = date.fromisoformat(price["as_of"])
    except (KeyError, TypeError, ValueError):
        day = None
    items = []
    if day and _number(close) and price_link:
        label = "조정 종가" if price.get("auto_adjust") else "종가"
        currency = price.get("currency") or ""
        items.extend([
            f'Text({_literal(f"{day.isoformat()} · {label} {close:,.2f} {currency}")})',
            f'Link("Yahoo Finance 일봉", {_literal(price_link)})',
        ])
    else:
        items.append('Text("최근 완료 종가를 확인하지 못했습니다.")')
    slots = _quarter_slots(snapshot, 4, "dilutedEps", "USD/shares", through=day)
    items.append(_metric_table(slots, "희석 EPS (USD/주)", 1))
    confirmed = [row for _, row in slots if row is not None]
    matched = None
    if day and price_link and not price.get("auto_adjust") and not snapshot.get("missingCount"):
        matched = trailing_eps(price, {**snapshot, "rows": confirmed, "asOf": slots[0][0]})
    if matched is None:
        result = f"확인된 희석 EPS {len(confirmed)}/4개 · TTM PER 산출 불가. 같은 종목의 USD 종가와 해당 거래일까지 공시된 연속 4개 분기의 희석 EPS 합계(양수)가 필요합니다."
    else:
        result = f"TTM PER {matched['ratio']:.2f}배 = 종가 {matched['price']:,.2f} USD ÷ 최근 4개 분기 희석 EPS 합계 {matched['eps']:.2f} USD/주."
    return [*items, f'Text({_literal(result)})'], result


def _trend(annual, count):
    annual = annual[-count:]
    rows = [[row["periodEnd"], row["revenue"] / 1e9, _margin(row)] for row in annual]
    summary = f'완료 회계연도 {len(rows)}/{count}개 확인 · 왼쪽 매출 (십억 USD) · 오른쪽 영업이익률 (%)'
    if any(row[2] is None for row in rows):
        summary += ' · 영업이익이 확인되지 않은 해당 연도는 공란으로 표시'
    if not rows:
        return [f'Text({_literal(summary)})']
    revenue_label, margin_label = "매출 (십억 USD)", "영업이익률 (%)"
    chart_rows = [
        {"date": period, revenue_label: revenue, margin_label: margin}
        for period, revenue, margin in rows
    ]
    chart = (
        f'Chart("bar",{_literal(chart_rows)},"date",{_literal([revenue_label, margin_label])},'
        f'"number","",false,240,{_literal([margin_label])},false,'
        f'{_literal({"series": [margin_label], "format": "percent"})})'
    )
    table = _table(["회계연도 종료일", revenue_label, margin_label], rows, [_source(row) for row in annual])
    return [f'Caption({_literal(summary)})', chart, table]


def _growth(annual):
    pair = _paired(annual)
    if pair is None:
        return ['Text("비교 가능한 연속 두 회계연도 자료를 확인하지 못했습니다.")']
    previous, current = pair
    growth = round((current["revenue"] / previous["revenue"] - 1) * 100, 2)
    rows = [[previous["periodEnd"], current["periodEnd"], previous["revenue"] / 1e9,
             current["revenue"] / 1e9, growth, _margin(current)]]
    filings = [f'Col([{_source(previous, "전년")},{_source(current, "당기")}])']
    return [
        'Caption("공시 회계연도별 비교 · 매출 성장률은 각 회사의 직전 회계연도 기준")',
        _table(["전년 종료일", "당기 종료일", "전년 매출 (십억 USD)", "당기 매출 (십억 USD)",
                "매출 성장률 (%)", "영업이익률 (%)"], rows, filings),
    ]


def _segments(annual, segment_rows):
    pair = _paired(annual)
    if pair is None:
        return ['Text("연속 두 회계연도의 연결 매출을 확인하지 못했습니다.")']
    previous, current = pair
    end_dates = (previous["periodEnd"], current["periodEnd"])
    cohorts = {end: {} for end in end_dates}
    for row in segment_rows:
        end, member = row.get("periodEnd"), row.get("member")
        if end in cohorts and member and _number(row.get("value")) and row.get("filingUrl"):
            cohorts[end][member] = row
    prior, latest = (cohorts[end] for end in end_dates)
    reconciled = (prior and prior.keys() == latest.keys()
                  and all(sum(row["value"] for row in group.values()) == annual["revenue"]
                          for group, annual in ((prior, previous), (latest, current))))
    if not reconciled:
        return [
            f'Caption({_literal(f"연결 회계연도 {end_dates[0]} → {end_dates[1]}")})',
            'Text("동일한 사업 부문 분류로 연결 매출과 일치하는 비교 자료를 확보하지 못했습니다.")',
            _table(["항목", "전년 매출 (백만 USD)", "당기 매출 (백만 USD)", "증가액 (백만 USD)"],
                   [["회사 전체", previous["revenue"] / 1e6, current["revenue"] / 1e6,
                     (current["revenue"] - previous["revenue"]) / 1e6]], [_source(current)]),
        ]
    amounts = [(latest[key], prior[key], latest[key]["value"] - prior[key]["value"]) for key in latest]
    amounts.sort(key=lambda item: item[2], reverse=True)
    rows = [[row.get("segment") or row["member"], earlier["value"] / 1e6, row["value"] / 1e6, delta / 1e6]
            for row, earlier, delta in amounts]
    sources = [f'Col([{_source(earlier, "전년")},{_source(row, "당기")}])' for row, earlier, _ in amounts]
    rows.append(["회사 전체", previous["revenue"] / 1e6, current["revenue"] / 1e6,
                 (current["revenue"] - previous["revenue"]) / 1e6])
    sources.append(f'Col([{_source(previous, "전년")},{_source(current, "당기")}])')
    summary = f'회계연도 종료일 {end_dates[0]} → {end_dates[1]} · 최대 증가액 {rows[0][0]} {rows[0][3]:+,g}백만 USD'
    return [f'Caption({_literal(summary)})',
            _table(["공시 사업 부문", "전년 매출 (백만 USD)", "당기 매출 (백만 USD)", "증가액 (백만 USD)"],
                   rows, sources)]


def fiscal_view(kind, symbol, snapshot, *, count=3, through=None):
    """Return a title and body derived only from the panel's SEC fiscal observations."""
    annual = _annual(snapshot)
    if through:
        annual = [row for row in annual if row["periodEnd"] <= through]
    if kind == "annual_segments":
        return f"{symbol} 연간 공시 사업 부문별 매출 증감", _segments(annual, snapshot.get("annualSegments", []))
    if kind == "annual_growth":
        return f"{symbol} 회계연도별 매출 성장률과 영업이익률", _growth(annual)
    return f"{symbol} 최근 {count}개 회계연도 매출과 영업이익률", _trend(annual, count)


def select_overview_quarter(ticker, observations):
    """Use the original 10-Q already read during an introduction, never a YTD or event row."""
    reports = []
    annual_end = ""
    for item in observations.values():
        data = item.get("payload", {})
        if data.get("ticker") != ticker:
            continue
        filing = data.get("filing") or {}
        form = filing.get("form", "")
        if data.get("evidenceKind") == "annual_company_financials":
            annual_end = max(annual_end, data.get("asOf") or "")
        if item.get("tool") != "read_filing_report" or data.get("status") != "ready":
            continue
        if form.startswith("10-K"):
            annual_end = max(annual_end, filing.get("reportDate") or "")
        if not form.startswith("10-Q"):
            continue
        for row in data.get("rows", []):
            try:
                start, end, filed = (date.fromisoformat(day) for day in
                                     (row["periodStart"], row["periodEnd"], filing["filingDate"]))
            except (KeyError, TypeError, ValueError):
                continue
            if (row["periodEnd"] == filing.get("reportDate") and 70 <= (end-start).days <= 110
                    and end <= filed and row.get("unit") == "USD" and _number(row.get("revenue"))
                    and row.get("filingUrl") and row["filingUrl"] == filing.get("sourceUrl")):
                reports.append((row, filing))
    if not reports:
        return None
    row, filing = max(reports, key=lambda pair: (pair[0]["periodEnd"], pair[1]["filingDate"]))
    if row["periodEnd"] <= annual_end:
        return None
    return row, filing


def overview_quarter(ticker, observations):
    selected = select_overview_quarter(ticker, observations)
    if not selected:
        return None
    row, filing = selected
    labels = {"revenue": "매출", "operatingIncome": "영업이익", "netIncome": "순이익"}
    fields = [k for k in labels if _number(row.get(k))]
    headers = ["분기 시작", "분기 말", "제출일", *(labels[k] + " (백만 USD)" for k in fields)]
    values = [row["periodStart"], row["periodEnd"], filing["filingDate"], *(row[k] / 1e6 for k in fields)]
    return _table(headers, [values], [_source(row, filing["form"])])
