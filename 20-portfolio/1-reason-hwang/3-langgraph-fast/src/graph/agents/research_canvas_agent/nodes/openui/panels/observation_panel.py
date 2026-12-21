"""Translate a planner's field selections to a dated, read-only observation panel."""

from collections import Counter, defaultdict
from datetime import date
from math import isfinite
import re
from urllib.parse import urlparse

from ..program import literal
from .sec_fiscal_views import revenue_observation

_TREEMAP_MAX_ITEMS = 80
_BUSINESS_SEGMENT_AXIS = "StatementBusinessSegmentsAxis"
_ZSCORE_TITLE = re.compile(r"\bz[-_ ]?score\b|표준화\s*점수", re.IGNORECASE)
_SEGMENT_LABELS = {
    "ComputeAndNetworkingSegmentMember": "Compute & Networking",
    "GraphicsSegmentMember": "Graphics",
}


def zscore_requested(text: str) -> bool:
    return bool(_ZSCORE_TITLE.search(text))


def zscore_panel_error(panel, payload: dict) -> str | None:
    if panel.type != "observation" or panel.plot not in ("line", "bar"):
        return None
    if not zscore_requested(panel.title or ""):
        return None
    units = payload.get("fieldUnits") or {}
    if "σ" not in units.values():
        return (
            "Z-score 차트 패널에는 analyze_derived_series 도구로 산출한 관측값"
            "(observation_id, value_fields=['zScore'])을 사용해야 합니다. "
            "원시 단일 시계열을 Z-score 차트에 바인딩할 수 없습니다."
        )
    if not panel.value_fields or any(units.get(field) != "σ" for field in panel.value_fields):
        return (
            "Z-score 차트 패널의 value_fields에 'zScore'(단위 σ) 필드를 포함해야 합니다."
        )
    return None


def _iso_date(value):
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _reference_series_chart(rows, category, field, ref_lines):
    points = [
        {"time": row[category], "value": row[field]}
        if _number(row.get(field))
        else {"time": row[category]}
        for row in rows
    ]
    label = "Z-score (σ)" if field == "zScore" else field
    config = {
        "height": 280,
        "series": [{
            "id": field,
            "title": label,
            "type": "line",
            "color": "chart1",
            "priceScaleId": "right",
            "data": points,
            "priceLines": ref_lines,
        }],
    }
    return f"FinancialSeriesChart({literal(config)})"


def observation_catalog(observations: dict) -> dict:
    catalog = {}
    for key, observation in observations.items():
        payload = observation["payload"]
        catalog[key] = {
            "tool": observation["tool"],
            "arguments": observation["args"],
            **({"autoAdjust": payload["autoAdjust"]} if "autoAdjust" in payload else {}),
            "title": payload.get("title"),
            "unit": payload.get("unit"),
            "asOf": payload.get("asOf") or payload.get("periodEnd"),
            "evidenceKind": payload.get("evidenceKind"),
            "additiveFields": payload.get("additiveFields", {}),
            "rankingBasis": payload.get("rankingBasis"),
            "contributionFields": payload.get("contributionFields", {}),
            "fieldUnits": payload.get("fieldUnits", {}),
            **({"defaultPlotFields": payload["defaultPlotFields"]} if payload.get("defaultPlotFields") else {}),
            **({"referenceLines": payload["referenceLines"]} if payload.get("referenceLines") else {}),
            "fields": {
                name: list(dict.fromkeys(key for row in records for key in row if isinstance(row, dict)))
                for name in ("rows", "changes", "horizons", "gross", "weeklyChanges", "windowChanges", "balanceExtremes", "quarterlySegments")
                if (records := payload.get(name)) and isinstance(records[0], dict)
            },
        }
    return catalog


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _category(value):
    return _number(value) or isinstance(value, str) and bool(value.strip())


def _sec_filing_cell(row):
    url = row.get("filingUrl")
    try:
        parsed_url = urlparse(url) if isinstance(url, str) else None
    except ValueError:
        parsed_url = None
    if not (
        parsed_url and parsed_url.scheme == "https" and parsed_url.netloc == "www.sec.gov"
        and parsed_url.path.startswith("/Archives/edgar/data/")
    ):
        return literal("공시 링크 없음")
    report = row.get("form")
    if not isinstance(report, str) or report not in {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A", "20-F", "20-F/A"}:
        report = "SEC 공시"
    filed = row.get("filed")
    label = f"{report} · {filed}" if isinstance(filed, str) and filed else report
    return f"Link({literal(label)},{literal(url)})"


def _table(columns, rows, extras=None):
    cells = [
        [row.get(key) if _category(row.get(key)) else None for key in columns]
        + ([extras[index]] if extras is not None else [])
        for index, row in enumerate(rows)
    ]
    headers = [*columns, "전체 대비 비중"] if extras is not None else columns
    if "filingUrl" in columns:
        source = columns.index("filingUrl")
        headers[source] = "SEC 공시"
        rendered = []
        for row, cell in zip(rows, cells, strict=True):
            fields = list(map(literal, cell))
            fields[source] = _sec_filing_cell(row)
            rendered.append("[" + ",".join(fields) + "]")
        return f"Table({literal(headers)},[{','.join(rendered)}])"
    return f"Table({literal(headers)},{literal(cells)})"


def _chart(plot, rows, category, values, unit=None):
    data = [{key: row.get(key) for key in [category, *values]} for row in rows]
    arguments = [plot, data, category, values]
    if unit == "%":
        arguments.append("percent")
    elif unit == "USD":
        arguments.extend(("currency", unit))
    return "Chart(" + ",".join(map(literal, arguments)) + ")"


def _quarterly_segment_rows(rows):
    eligible = []
    for row in rows:
        if not isinstance(row, dict) or (
            row.get("axis") != _BUSINESS_SEGMENT_AXIS or row.get("unit") != "USD"
            or not isinstance(row.get("member"), str) or not row["member"].strip()
            or not _number(row.get("value"))
        ):
            continue
        try:
            start = date.fromisoformat(row.get("periodStart"))
            end = date.fromisoformat(row.get("periodEnd"))
        except (TypeError, ValueError):
            continue
        if not 70 <= (end - start).days <= 110:
            continue
        eligible.append({**row, "periodStart": start.isoformat(), "periodEnd": end.isoformat()})
    return sorted(eligible, key=lambda row: (row["periodEnd"], row["periodStart"], row["member"]))


def _quarterly_segment_table(rows, labels):
    cells = []
    for row in rows:
        fields = [row["periodStart"], row["periodEnd"], labels[row["member"]], row["value"]]
        fields_source = _sec_filing_cell(row if row.get("form") in {"10-Q", "10-Q/A"} else {**row, "form": None})
        cells.append("[" + ",".join([*map(literal, fields), fields_source]) + "]")
    headers = ["분기 시작일", "분기 종료일", "사업부", "매출 (USD)", "SEC 공시"]
    return f"Table({literal(headers)},[{','.join(cells)}])"


def _quarterly_segment_view(rows, plot):
    rows = _quarterly_segment_rows(rows)
    if not rows:
        return 'Text("확인된 단일 분기 사업부 매출이 없습니다.")'

    members = sorted({row["member"] for row in rows})
    labels = {}
    for row in rows:
        member = row["member"]
        label = _SEGMENT_LABELS.get(member) or row.get("label")
        labels.setdefault(member, label if isinstance(label, str) and label.strip() else member)
    # Distinct filing members remain distinct even if descriptive labels collide.
    duplicates = Counter(labels.values())
    for member in members:
        if duplicates[labels[member]] > 1:
            labels[member] = f"{labels[member]} ({member})"

    children = ['Caption("SEC EDGAR · 공시의 단일 분기 사업부 매출")']
    if plot in ("line", "bar"):
        observations = defaultdict(set)
        for row in rows:
            observations[row["periodEnd"], row["member"]].add((row["periodStart"], row["value"]))
        periods = sorted({row["periodEnd"] for row in rows})
        series = {member: f"{labels[member]} (십억 USD)" for member in members}
        points = []
        for period in periods:
            point = {"periodEnd": period}
            for member in members:
                values = observations.get((period, member), set())
                # A missing or conflicting observation is a gap, not a zero.
                point[series[member]] = next(iter(values))[1] / 10**9 if len(values) == 1 else None
            points.append(point)
        children.extend([
            'Caption("사업부별 분기 매출 · 십억 USD · 분기 종료일 기준")',
            _chart(plot, points, "periodEnd", list(series.values())),
        ])
        if any(len(values) > 1 for values in observations.values()):
            children.append('Caption("같은 사업부·종료일에 서로 다른 관측값이 있어 해당 차트 값은 표시하지 않습니다.")')
    children.append(_quarterly_segment_table(rows, labels))
    return "Col([" + ",".join(children) + "])"


def _ranking(rows, category, value, columns, panel, unit):
    eligible = [
        row for row in rows
        if _category(row.get(category)) and _number(row.get(value))
    ]
    if not eligible:
        return ['Text("순위를 계산할 수치가 없습니다.")', _table(columns, rows)]
    ranked = sorted(eligible, key=lambda row: abs(row[value]) if panel.rank_by_absolute else row[value], reverse=panel.sort_direction == "desc")
    selected = ranked[:panel.limit]
    note = f"{len(ranked)}개 관측값 중 {len(selected)}개 표시"
    if len(ranked) < len(rows):
        note += f" · 순위를 산출할 수 없는 {len(rows) - len(ranked)}개 제외"
    table = _table(columns, selected)
    return [
        f"Caption({literal(note)})",
        _chart("bar", selected, category, [value], unit),
        table,
    ]


def _composition(rows, category, value, columns, panel, additive_fields):
    labels = [str(row.get(category)) for row in rows]
    valid = value in additive_fields and len(set(labels)) == len(rows) and all(
        _category(row.get(category)) and _number(row.get(value)) and row[value] >= 0
        for row in rows
    )
    total = sum(row[value] for row in rows) if valid else 0
    if not _number(total) or total <= 0:
        return ['Text("전체 대비 비중을 계산할 수 없습니다.")', _table(columns, rows)]
    ranked = sorted(rows, key=lambda row: row[value], reverse=True)
    limit = min(panel.limit or len(ranked), len(ranked))
    if len(ranked) > _TREEMAP_MAX_ITEMS:
        limit = min(limit, _TREEMAP_MAX_ITEMS - 1)
    selected = ranked[:limit]
    remainder = ranked[limit:]
    shares = [row[value] / total * 100 for row in selected]
    tiles = [
        {"label": str(row[category]), "value": share}
        for row, share in zip(selected, shares)
    ]
    subtotal = sum(row[value] for row in selected)
    note = f"전체 {len(rows)}개 합계 {total:,}"
    if remainder:
        others = sum(row[value] for row in remainder)
        tiles.append({"label": f"나머지 {len(remainder)}개 합계", "value": others / total * 100})
        note += f" · 상위 {limit}개 합계 비중 {subtotal / total:.2%}"
    details = []
    if panel.show_item_details:
        for row, share in zip(selected[:20], shares[:20]):
            table = _table(columns, [row], [f"{share:.2f}%"])
            details.append(f'Col([Title({literal(str(row[category]))}),{table}])')
        if remainder:
            details.append(f'Col([Title("나머지 종목"),{_table(columns, remainder, [f"{row[value] / total:.2%}" for row in remainder])}])')
    return [
        f"Caption({literal(note)})",
        f"Treemap({literal(panel.title)},{literal(tiles)},\"%\")",
        _table(columns, selected, [f"{share:.2f}%" for share in shares]),
        *details,
    ]


def observation_panel(observations, panel, *, extended_charts=False):
    observation = observations.get(panel.observation_id)
    if not observation:
        return 'Text("요청한 조사 자료를 확인할 수 없습니다.")'
    payload = observation["payload"]
    rows = payload.get(panel.dataset) or []
    if payload.get("evidenceKind") == "quarterly_revenue" and rows:
        note = literal(payload.get("scopeNote", "SEC 연결 분기 매출"))
        return f'Col([Caption({note}),{revenue_observation(rows, panel.plot)}])'
    if panel.dataset == "quarterlySegments":
        return _quarterly_segment_view(rows, panel.plot)
    fields = list(dict.fromkeys(
        key for row in rows for key, value in row.items() if _category(value)
    ))
    if not fields:
        return 'Text("표시할 관측값이 없습니다.")'
    x = panel.category if panel.category in fields else fields[0]
    values = list(dict.fromkeys(key for key in panel.value_fields if key in fields and key != x))
    if not values and panel.plot in ("line", "bar") and payload.get("defaultPlotFields"):
        values = [key for key in payload["defaultPlotFields"] if key in fields and key != x]
    columns = [x, *values] if values else fields[:8]
    sources = payload.get("sources", [])
    source = ", ".join(item["id"] for item in sources if item.get("id")) or payload.get("source")
    observed_at = payload.get("asOf") or payload.get("periodEnd")
    value = panel.value_fields[0] if panel.value_fields else None
    if panel.plot in ("ranking", "composition") and value in fields and not any(_number(row.get(value)) for row in rows):
        measure = (payload.get("rankingBasis") or {}).get("measure")
        numeric_choices = [key for key in values if any(_number(row.get(key)) for row in rows)]
        value = measure if measure in numeric_choices else next(iter(numeric_choices), value)
    unit = payload.get("fieldUnits", {}).get(value) or payload.get("unit")
    kind = "선별한 공개 참고자료" if payload.get("evidenceKind") == "curated_reference" else "생성 시점 관측값"
    caption = " · ".join(filter(None, (kind, source, observed_at, unit)))
    children = [f"Caption({literal(caption)})"]
    if (filed := payload.get("filed")):
        children.append(f"Caption({literal(f'공시 접수일 {filed}')})")
    if (note := payload.get("scopeNote")):
        children.append(f"Caption({literal(note)})")
    if (unavailable := payload.get("unavailableYears")):
        years = ", ".join(map(str, unavailable))
        children.append(f"Caption({literal(f'관측값이 없는 연도 {years}')})")
    if panel.plot in ("ranking", "composition") and (panel.category != x or value not in values):
        children.extend(['Text("비교할 항목과 수치를 지정해야 합니다.")', _table(columns, rows)])
    elif panel.plot == "contribution" and panel.dataset in payload.get("contributionFields", {}):
        spec = payload["contributionFields"][panel.dataset]
        components, total = spec["components"], spec["total"]
        keys = [*components, total]
        if extended_charts:
            args = ["bar", rows, x, keys, "number", None, True, 270, [total], False]
            children.append("Chart(" + ",".join(map(literal, args)) + ")")
        else:
            children.extend([_chart("bar", rows, x, components), _chart("line", rows, x, [total])])
        children.append(f'Col([Title("기여도 관측값"),{_table([x, *keys], rows)}])')
    elif panel.plot == "ranking":
        children.extend(_ranking(rows, x, value, columns, panel, unit))
    elif panel.plot == "composition":
        children.extend(_composition(
            rows, x, value, columns, panel, payload.get("additiveFields", {}).get(panel.dataset, [])
        ))
    else:
        table = _table(columns, rows)
        numeric = [
            key for key in values
            if any(_number(row.get(key)) for row in rows)
            and all(row.get(key) is None or _number(row[key]) for row in rows)
        ]
        units = {payload.get("fieldUnits", {}).get(field, payload.get("unit")) for field in numeric}
        if len(units) > 1 and panel.plot in ("line", "bar"):
            for field in numeric:
                field_unit = payload.get("fieldUnits", {}).get(field) or payload.get("unit")
                children.append(f"Caption({literal(field + (' · ' + field_unit if field_unit else ''))})")
                children.append(_chart(panel.plot, rows, x, [field], field_unit))
            children.append(f'Col([Title("관측값 표"),{table}])')
        elif numeric and panel.plot in ("line", "bar") and all(_category(row.get(x)) for row in rows):
            ref_lines = (payload.get("referenceLines") or {}).get(numeric[0]) if len(numeric) == 1 else None
            if (
                panel.plot == "line"
                and ref_lines
                and all(_iso_date(row.get(x)) for row in rows)
            ):
                children.append(_reference_series_chart(rows, x, numeric[0], ref_lines))
            else:
                children.append(_chart(panel.plot, rows, x, numeric))
            children.append(f'Col([Title("관측값 표"),{table}])')
        else:
            children.append(table)
    links = [
        f"[{item['id']}]({item['url']})"
        for item in sources
        if item.get("id") and str(item.get("url", "")).startswith("https://")
    ]
    source_url = payload.get("sourceUrl") or payload.get("source")
    if isinstance(source_url, str) and source_url.startswith("https://") and not links:
        links.append(f"[자료 원문]({source_url})")
    if links:
        children.append(f"Markdown({literal(' · '.join(links))})")
    return "Col([" + ",".join(children) + "])"
