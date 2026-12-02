"""Build views from comparable SEC fiscal facts with their filing provenance."""

import json
import re
from datetime import date
from math import isfinite


_QUARTER = re.compile(r"분기|\bquarter(?:s|ly)?\b", re.I)
_ANNUAL = re.compile(r"회계연도|연간|연도별|\b(?:annual|fiscal year)", re.I)
_REVENUE = re.compile(r"매출|\brevenue\b", re.I)
_OPERATING_MARGIN = re.compile(r"영업\s*이익률|\boperating (?:profit )?margin\b", re.I)
_SEGMENT = re.compile(r"사업\s*부문|사업부|\bsegments?\b", re.I)
_CHANGE = re.compile(r"증가|증감|성장|\b(?:increase|growth|change)\b", re.I)
_QUARTER_COUNT = re.compile(
    r"(?:최근\s*|\b(?:last|recent|past)\s+)(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟)"
    r"\s*(?:개\s*)?(?:공시\s*)?(?:분기|quarters?)",
    re.I,
)
_KOREAN_COUNTS = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8}
_TICKER = re.compile(r"\b[A-Z][A-Z.\-]{0,9}\b", re.ASCII)
_OTHER_SCOPE = re.compile(
    r"비교|사업\s*부문|사업부|지역|제품|순이익|영업이익|주가|예상|성장|증감|증가|감소|"
    r"\b(?:compare|versus|segments?|net income|operating|EPS|YoY|QoQ|forecast|growth|profit|FY\s*\d+|Q[1-4])\b"
    r"|(?<!\d)20\d{2}(?!\d)",
    re.I,
)


def requested_quarterly_revenue(question, ticker=None):
    """Identify a standalone consolidated quarterly revenue display."""
    if (
        not all(pattern.search(question) for pattern in (_QUARTER, _REVENUE))
        or _ANNUAL.search(question)
        or _OTHER_SCOPE.search(question)
        or not re.search(r"표|차트|그래프|\b(?:show|table|chart|plot)\b", question, re.I)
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
        return symbol, 4
    limit = _KOREAN_COUNTS.get(count[1]) or int(count[1])
    return (symbol, limit) if 1 <= limit <= 8 else None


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


def _quarterly_revenue_rows(snapshot, count):
    periods = {}
    for row in snapshot.get("rows", []):
        if (
            row.get("metric") != "revenue" or row.get("unit") != "USD"
            or row.get("form") not in {"10-K", "10-K/A", "10-Q", "10-Q/A"}
            or not _number(row.get("value")) or not row.get("filingUrl")
        ):
            continue
        try:
            start, end, filed = (date.fromisoformat(row[key]) for key in ("periodStart", "periodEnd", "filed"))
        except (KeyError, TypeError, ValueError):
            continue
        if 70 <= (end - start).days <= 110 and filed >= end:
            prior = periods.get(end)
            if prior is None or row["filed"] > prior["filed"]:
                periods[end] = row
    return [periods[end] for end in sorted(periods)[-count:]]


def quarterly_revenue_panels(symbol, count, snapshot):
    """Build a table, trend chart and source notes from the same verified quarterly facts."""
    quarters = _quarterly_revenue_rows(snapshot, count)
    coverage = f"표시 범위 {count}개 분기 중 SEC 공시에서 {len(quarters)}개 분기 확인."
    if not quarters:
        title = f"{symbol} 분기 매출 · 공시 확인"
        notes = [coverage]
        if isinstance(snapshot.get("error"), str):
            notes.append(snapshot["error"])
        return [(title, [f'Text({_literal(note)})' for note in notes])], coverage

    unit = "매출 (십억 USD)"
    table_rows = []
    for row in quarters:
        year, quarter = row.get("fiscalYear"), row.get("fiscalQuarter")
        fiscal = (
            f"FY{year} {quarter}"
            if type(year) is int and 1900 <= year <= 2199 and quarter in ("Q1", "Q2", "Q3", "Q4")
            else "미확인"
        )
        table_rows.append([fiscal, row["periodStart"], row["periodEnd"], row["value"] / 1e9, row["form"], row["filed"]])
    table = _table(
        ["회계 분기", "기간 시작일", "기간 종료일", unit, "공시 유형", "제출일"],
        table_rows, [_source(row) for row in quarters],
    )
    series = {"id": "revenue", "type": "histogram", "title": unit, "priceScaleId": "left",
              "data": [{"time": row[2], "value": row[3]} for row in table_rows]}
    notes = [
        coverage,
        f"{snapshot.get('source') or 'SEC EDGAR'} · 미국 공시의 연결 매출(USD)을 십억 USD로 환산했습니다.",
        "연간 및 누적 실적은 제외했습니다. 공시에 분기 단독 매출이 없으면 해당 기간은 표시하지 않습니다.",
    ]
    if any(row[0] == "미확인" for row in table_rows):
        notes.append("회계 연도와 분기를 확인할 수 없는 행은 기간 시작일·종료일로 구분했습니다.")
    return [
        (f"{symbol} 분기 매출 표", [table]),
        (f"{symbol} 분기 매출 추이", [
            f'Caption({_literal(f"가로축: 분기 종료일 · 세로축: {unit}")})',
            f'FinancialSeriesChart({_literal({"series": [series]})})',
        ]),
        (f"{symbol} 분기 매출 · 출처 및 제한", [
            *(f'Text({_literal(note)})' for note in notes),
            _source(quarters[-1], "가장 최근 표시 분기의 SEC 공시"),
        ]),
    ], coverage


def _trend(annual, count):
    annual = annual[-count:]
    rows = [[row["periodEnd"], row["revenue"] / 1e9, _margin(row)] for row in annual]
    summary = f'완료 회계연도 {len(rows)}/{count}개 확인 · 왼쪽 매출 (십억 USD) · 오른쪽 영업이익률 (%)'
    if any(row[2] is None for row in rows):
        summary += ' · 영업이익이 확인되지 않은 해당 연도는 공란으로 표시'
    if not rows:
        return [f'Text({_literal(summary)})']
    series = [
        {"id": "revenue", "type": "histogram", "title": "매출 (십억 USD)", "priceScaleId": "left",
         "color": "#168178", "data": [{"time": period, "value": revenue} for period, revenue, _ in rows]},
        {"id": "margin", "type": "line", "title": "영업이익률 (%)", "priceScaleId": "right",
         "color": "#7340ad", "data": [{"time": period, **({"value": margin} if margin is not None else {})}
                                      for period, _, margin in rows]},
    ]
    table = _table(["회계연도 종료일", "매출 (십억 USD)", "영업이익률 (%)"], rows, [_source(row) for row in annual])
    return [f'Caption({_literal(summary)})', f'FinancialSeriesChart({_literal({"series": series})})', table]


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
