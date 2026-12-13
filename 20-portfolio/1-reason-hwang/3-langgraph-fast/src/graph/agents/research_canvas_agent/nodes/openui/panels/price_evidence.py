"""Derive daily price evidence from verified OHLCV and computed indicator series."""

import json
import operator
from calendar import monthrange
from datetime import date
from math import isfinite

_COMPARISON = {
    "gt": (operator.gt, ">"),
    "ge": (operator.ge, "≥"),
    "lt": (operator.lt, "<"),
    "le": (operator.le, "≤"),
}


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _literal(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _series(snapshot, name):
    return [
        series
        for item in snapshot.get("indicators", [])
        if item.get("status") == "success" and (name is None or item.get("name") == name)
        for series in item.get("series", [])
        if len(series.get("values", [])) == len(snapshot["bars"])
    ]


def _table(columns, rows, label):
    if not rows:
        return 'Text("조회한 기간에 조건을 충족한 관측일이 없습니다.")'
    return f'Col([Caption({_literal(label)}),Table({_literal(columns)},{_literal(rows)})])'


def _plot(series):
    return f"FinancialSeriesChart({_literal({'series': series})})"


def price_provenance(data_name: str) -> str:
    source = (
        f'{data_name}.source_url ? Link({data_name}.source ? {data_name}.source : "가격 자료",'
        f'{data_name}.source_url) : Caption({data_name}.source ? {data_name}.source : "")'
    )
    fields = [
        f'{data_name}.{field} ? Caption("{label} " + {data_name}.{field}) : Caption("")'
        for field, label in [
            ("as_of", "분석 기준일"),
            ("fetched_at", "조회 시각"),
            ("catalogVersion", "지표 카탈로그"),
            ("origin.date", "누적 기준 시작일"),
            ("origin.policy", "누적 기준 정책"),
        ]
    ]
    bars = f"{data_name}.bars"
    period = (
        f'@Count({bars}) > 0 ? Caption("표시 범위 " + @First({bars}).time + " ~ " + '
        f'@Last({bars}).time + " · " + @Count({bars}) + "봉") : Caption("")'
    )
    basis = f'Caption({data_name}.auto_adjust ? "수정주가" : "제공된 가격")'
    history = (
        f'{data_name}.origin.availableHistory ? '
        f'Caption("사용 이력 " + {data_name}.origin.availableHistory + "봉") : Caption("")'
    )
    return f'Col([Title("데이터 출처와 분석 기준"),{",".join([source, *fields, period, basis, history])}])'


def _line(bars, values, name, color):
    return {
        "id": name, "type": "line", "title": name, "color": color,
        "data": [{"time": bar["time"], **({"value": value} if _number(value) else {})}
                 for bar, value in zip(bars, values, strict=True)],
    }


def _volume(bars, limit, currency):
    ranked = sorted(bars, key=lambda bar: (-bar["volume"], bar["time"]))[:limit]
    markers = [
        {"time": bar["time"], "position": "aboveBar", "shape": "circle",
         "color": "#0e7490", "text": f"거래량 {rank}위"}
        for rank, bar in sorted(enumerate(ranked, 1), key=lambda entry: entry[1]["time"])
    ]
    chart = _plot([{"id": "price", "type": "candlestick", "title": f"가격 ({currency})",
                    "markers": markers,
                    "data": [{k: bar[k] for k in ("time", "open", "high", "low", "close")} for bar in bars]}])
    rows = [[bar["time"], *[round(bar[key], 2) for key in ("open", "high", "low", "close")], bar["volume"]]
            for bar in ranked]
    return [chart, _table(
        ["거래일", f"시가 ({currency})", "고가", "저가", "종가", "거래량"], rows,
        f"거래량 상위 {len(rows)}일 · 큰 거래량 우선 · 동률은 거래일 오름차순",
    )]


def _bands(snapshot, currency):
    bars = snapshot["bars"]
    bands = {series.get("role"): series["values"] for series in _series(snapshot, None)
             if series.get("role") in {"upper", "middle", "lower"}}
    if set(bands) != {"upper", "middle", "lower"}:
        return ['Text("같은 완료 봉에 정렬된 상단·중심·하단 밴드 자료를 확인하지 못했습니다.")']
    evaluated, rows = 0, []
    for bar, upper, lower in zip(bars, bands["upper"], bands["lower"], strict=True):
        if not (_number(upper) and _number(lower)):
            continue
        evaluated += 1
        close = bar["close"]
        if close > upper or close < lower:
            rows.append([bar["time"], round(close, 2), "상단 위" if close > upper else "하단 아래",
                         round(upper, 2), round(lower, 2)])
    chart = _plot([
        _line(bars, [bar["close"] for bar in bars], f"종가 ({currency})", "#075985"),
        _line(bars, bands["upper"], "상단", "#7c3aed"),
        _line(bars, bands["middle"], "중심", "#64748b"),
        _line(bars, bands["lower"], "하단", "#7c3aed"),
    ])
    claim = f"밴드가 계산된 완료 봉 {evaluated}/{len(bars)}개 · 경계와 같은 종가는 제외"
    return [f"Caption({_literal(claim)})", chart, _table(
        ["관측일", f"종가 ({currency})", "이탈", "상단", "하단"], rows, f"밴드 밖에서 끝난 {len(rows)}일",
    )] if evaluated else ['Text("밴드 조건을 확인할 수 있는 유효한 완료 봉이 없습니다.")']


def _threshold(bars, values, label, threshold, relation, currency):
    if threshold is None:
        return ['Text("비교할 지표 임계값을 확인하지 못했습니다.")']
    compare, sign = _COMPARISON[relation]
    observed = [(bar, value) for bar, value in zip(bars, values, strict=True) if _number(value)]
    rows = [[bar["time"], round(bar["close"], 2), round(value, 4)]
            for bar, value in observed if compare(value, threshold)]
    description = f"{label} {sign} {threshold:g} · 유효 관측 {len(observed)}/{len(bars)}개"
    if not observed:
        return [f"Caption({_literal(description)})", 'Text("유효한 지표 관측값을 확인하지 못했습니다.")']
    return [f"Caption({_literal(description)})", _table(
        ["관측일", f"종가 ({currency})", label], rows, f"조건 충족 {len(rows)}일",
    )]


def _rising(bars, values, label, currency):
    periods, start = [], None
    for index, (prior, current) in enumerate(zip(values, values[1:])):
        if _number(prior) and _number(current) and current > prior:
            start = index if start is None else start
        elif start is not None:
            periods.append((start, index))
            start = None
    if start is not None:
        periods.append((start, len(values) - 1))
    rows = [[bars[first]["time"], bars[last]["time"], round(values[first], 4),
             round(values[last], 4), round(values[last] - values[first], 4),
             round(bars[last]["close"] - bars[first]["close"], 2)] for first, last in periods]
    observed = sum(_number(value) for value in values)
    label_note = f"{label}이 연속으로 증가한 구간 · 유효 관측 {observed}/{len(bars)}개 · 종가 변화는 별도로 표시"
    if observed < 2:
        return ['Text("연속 비교에 필요한 유효한 지표 관측을 확인하지 못했습니다.")']
    return [f"Caption({_literal(label_note)})", _table(
        ["시작일", "종료일", f"{label} 시작", f"{label} 종료", "지표 변화", f"종가 변화 ({currency})"],
        rows, f"증가 구간 {len(rows)}개",
    )]


def _calendar_month_window(snapshot, months):
    bars = snapshot["bars"]
    latest = date.fromisoformat(bars[-1]["time"])
    year, month_index = divmod(latest.year * 12 + latest.month - 1 - months, 12)
    month = month_index + 1
    cutoff = date(year, month, min(latest.day, monthrange(year, month)[1])).isoformat()
    offset = next(index for index, bar in enumerate(bars) if bar["time"] >= cutoff)
    indicators = [
        {**item, "series": [
            {**series, "values": series["values"][offset:]} for series in item.get("series", [])
        ]} for item in snapshot.get("indicators", [])
    ]
    return {**snapshot, "bars": bars[offset:], "indicators": indicators}, cutoff


def price_evidence_view(snapshot, mode, *, indicator=None, threshold=None, relation="gt", limit=5, months=None):
    """Return an OpenUI snapshot with matching chart and condition evidence."""
    bars = snapshot.get("bars") or []
    if not bars:
        return [f'Text({_literal(snapshot.get("error") or "조회한 완료 봉이 없습니다.")})']
    cutoff = None
    starts_late = False
    if months is not None:
        snapshot, cutoff = _calendar_month_window(snapshot, months)
        starts_late = bars[0]["time"] > cutoff
        bars = snapshot["bars"]
    currency = snapshot.get("currency") or "가격 통화 미확인"
    scope = (f'{snapshot.get("symbol", "")} · {bars[0]["time"]} → {bars[-1]["time"]} · '
             f'완료 봉 {len(bars)}개 · {currency}')
    source = snapshot.get("source_url")
    items = [f"Caption({_literal(scope)})"]
    if cutoff:
        note = f"최근 {months}개월을 마지막 완료 봉 기준으로 정렬했습니다. 달력 시작일 {cutoff}."
        if starts_late:
            note += " 시작일 이전 자료를 확인할 수 없어 범위가 일부 부족할 수 있습니다."
        items.append(f"Caption({_literal(note)})")
    if mode == "volume_ranking":
        items.extend(_volume(bars, limit, currency))
    elif mode == "band_breaches":
        items.extend(_bands(snapshot, currency))
    else:
        computed = _series(snapshot, indicator)
        usable = computed[0] if len(computed) == 1 else None
        if usable is None:
            items.append('Text("조건에 사용할 단일 지표 시계열을 확인하지 못했습니다.")')
        else:
            items.append(f"FinancialChartPlot({_literal(snapshot)})")
            label = indicator or usable.get("label") or "지표"
            if mode == "indicator_threshold":
                items.extend(_threshold(bars, usable["values"], label, threshold, relation, currency))
            else:
                items.extend(_rising(bars, usable["values"], label, currency))
    if source:
        items.append(f'Link({_literal(snapshot.get("source") or "가격 자료")},{_literal(source)})')
    return items
