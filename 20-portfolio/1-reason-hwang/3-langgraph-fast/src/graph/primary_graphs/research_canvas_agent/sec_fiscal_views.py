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
