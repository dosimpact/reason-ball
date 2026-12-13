"""Bounded checks for saved example programs. They do not execute UI controls or queries."""

import ast
import itertools
import json
import math
import operator
import re
from datetime import date

from evidence_checks import tables

from graph.agents.research_canvas_agent.nodes.openui.program import (
    argument_ranges,
    statements,
    tokens,
)

_CASES = {26, 29, 34, 35, 36, 37, 38}


def _reachable(program):
    parts = statements(program)
    seen, pending = set(), ["root"]
    refs = re.compile(r"(?<![\w$.])\$?[A-Za-z_]\w*")
    while pending:
        name = pending.pop()
        if name not in parts or name in seen:
            continue
        seen.add(name)
        right = parts[name].split("=", 1)[1]
        pending.extend(refs.findall(tokens(right)))
    return {name: expression for name, expression in parts.items() if name in seen}


def _calls(source, name):
    for m in re.finditer(rf"(?<![\w$]){re.escape(name)}\s*\(", tokens(source)):
        args = argument_ranges(source, m.end())
        if args:
            yield [source[start:end].strip() for start, end in args]


def _json(source):
    # OpenUI literals admit unquoted property keys. Only normalize keys
    # outside of string literals. Data is still parsed as JSON.
    keys = list(re.finditer(r"([,{]\s*)([A-Za-z_][\w]*)(\s*:)", tokens(source)))
    for match in reversed(keys):
        a, b = match.span(2)
        source = source[:a] + '"' + source[a:b] + '"' + source[b:]
    return json.loads(source)


def _numeric(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError("유한한 숫자 입력 필요")
    return value


def _arithmetic(expression, env):
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    def walk(node):
        match node:
            case ast.Constant(value=value):
                return _numeric(value)
            case ast.Name(id=name):
                return _numeric(env[name])
            case ast.BinOp(left=left, op=op, right=right) if type(op) in ops:
                return _numeric(ops[type(op)](walk(left), walk(right)))
            case _:
                raise ValueError("지원하지 않는 산식")

    tree = ast.parse(expression.replace("$", "state_"), mode="eval")
    return walk(tree.body)


def _has_binding(source, component, binding, arg_idx=0):
    return any(
        len(call) > arg_idx and call[arg_idx] == binding
        for call in _calls(source, component)
    )


def _eps(program, data, check):
    rounds = list(_calls(program, "@Round"))
    check("ux", len(rounds) == 4, "기준가와 세 민감도 계산 바인딩")
    inputs = [
        args[0]
        for args in _calls(program, "Input")
        if len(args) == 3 and _json(args[2]) == "number"
    ]
    if len(inputs) != 2 or len(rounds) != 4:
        return
    eps, multiple = inputs
    amounts = [_numeric(_json(data(k))) for k in inputs]
    check("number", amounts == [5, 20], ["문항의 EPS 5 USD와 목표 PER 20배", amounts])
    reference = [[100, 90, 100, 110], [150, 135, 150, 165]]
    results = []
    for values in (amounts, [6, 25]):
        env = {
            name.replace("$", "state_"): value
            for name, value in zip(inputs, values, strict=True)
        }
        results.append(
            [round(_arithmetic(args[0], env), _json(args[1])) for args in rounds]
        )
    check(
        "number",
        results == reference,
        ["저장 산식의 기본값 및 대체 입력 검산", results],
    )
    check(
        "ux",
        f'{eps} != ""' in program
        and re.search(rf"{re.escape(multiple)}\s*>\s*0", program),
        "빈 EPS와 비양수 PER의 계산 차단 조건",
    )
    check("unit", '"USD"' in program, "USD 표시")


def _waterfall(program, data, check):
    waterfalls = list(_calls(program, "WaterfallChart"))
    if len(waterfalls) != 1 or len(waterfalls[0]) != 4:
        check("ux", False, "단일 워터폴의 출발값과 증감 바인딩")
        return
    _, book, bridge, unit = waterfalls[0]
    source = data(bridge)
    each = list(_calls(source, "@Each"))
    ranges = list(_calls(source, "@Range"))
    powers = list(_calls(source, "@Pow"))
    inputs = list(_calls(program, "Input"))
    numerator = re.search(r"\bvalue\s*:\s*([A-Za-z_][\w]*)\s*/\s*@Pow", source)
    if not numerator:
        check("number", False, "연간 잔여이익이 할인 합계에 연결되지 않음")
        return
    annual = data(numerator[1])
    sliders = [
        args for args in _calls(program, "Slider") if args[0] in tokens(annual + source)
    ]
    if not (
        len(each) == len(ranges) == len(powers) == len(inputs) == 1
        and len(sliders) == 2
    ):
        check("ux", False, "장부가 적용, ROE·유지 기간 및 연도별 할인")
        return
    book_input = inputs[0][0]
    roe = next(args[0] for args in sliders if args[0] in annual)
    years = next(args[0] for args in sliders if args[0] in source)
    year = _json(each[0][1])
    check(
        "ux",
        _has_binding(program, "@Set", book)
        and [book, book_input] in list(_calls(program, "@Set"))
        and _json(unit) == "USD",
        "값 적용 액션과 주당 가치 화폐 연결",
    )
    starts_at_one = ranges[0][0] == "1"
    ends_at_year = re.sub(r"\s+", "", ranges[0][1]) == f"{years}+1"
    exponent_matches = powers[0][1] == year
    check(
        "period",
        starts_at_one and ends_at_year and exponent_matches,
        "1년 차부터 유지 기간까지 같은 지수의 할인",
    )
    variables = re.findall(r"(?<![$\w])[a-zA-Z_][\w]*", annual)
    if len(set(variables)) != 1:
        check("number", False, "자기자본비용 산식 확인 불가")
        return
    cost = variables[0]
    rate = _numeric(_json(data(cost)))
    cases = [(_json(data(book)), _json(data(roe)), _json(data(years))), (120, 18, 4)]
    for b, r, n in cases:
        env = {
            book.replace("$", "state_"): b,
            roe.replace("$", "state_"): r,
            cost: rate,
        }
        calculated = b + sum(
            _arithmetic(annual, env) / _arithmetic(powers[0][0], env) ** year_index
            for year_index in range(1, n + 1)
        )
        reference = b + sum(
            b * (r - rate) / 100 / (1 + rate / 100) ** y for y in range(1, n + 1)
        )
        check(
            "number",
            math.isclose(calculated, reference, abs_tol=1e-9),
            ["저장 산식·독립 잔여이익 할인 검산", [b, r, n], calculated, reference],
        )


def _financial_mix(program, data, check):
    overview = next(
        (
            rows
            for headers, rows in tables(program)
            if headers
            == [
                "가상 기업",
                "매출 (백만 USD)",
                "영업이익률 (%)",
            ]
        ),
        [],
    )
    segments = next(
        (
            rows
            for headers, rows in tables(program)
            if headers
            == [
                "사업부",
                "가람 매출",
                "가람 비중 (%)",
                "누리 매출",
                "누리 비중 (%)",
            ]
        ),
        [],
    )
    if len(overview) != 2 or len(segments) < 2:
        check("fulfillment", False, "가상 기업 실적과 두 기업 사업부 비교표")
        return
    for idx, issuer in enumerate(overview):
        revenue, ratio = _numeric(issuer[1]), _numeric(issuer[2])
        value_column = 1 + idx * 2
        amount = [_numeric(row[value_column]) for row in segments]
        percentages = [_numeric(row[value_column + 1]) for row in segments]
        check(
            "number",
            revenue > 0
            and math.isclose(sum(amount), revenue)
            and all(
                x >= 0 and math.isclose(100 * x / revenue, y)
                for x, y in zip(amount, percentages, strict=True)
            ),
            ["사업부 합계와 개별 비중", issuer[0], revenue, amount, percentages],
        )
        check("number", 0 <= ratio <= 100, ["영업이익률의 예제 범위", issuer[0], ratio])
    flows = list(_calls(program, "SankeyDiagram"))
    if len(flows) != 1:
        check("ux", False, "회계 흐름도")
        return
    edges = _json(flows[0][1])
    incoming = sum(e["value"] for e in edges if e["target"] == "매출총이익")
    outgoing = sum(e["value"] for e in edges if e["source"] == "매출총이익")
    operating = sum(e["value"] for e in edges if e["target"] == "영업이익")
    revenue = sum(e["value"] for e in edges if e["source"] == "매출")
    check(
        "number",
        incoming == outgoing
        and revenue == overview[0][1]
        and operating == revenue * overview[0][2] / 100,
        "매출·총이익의 흐름 보존 및 영업이익의 표 일치",
    )
    trend = next(
        (c for c in _calls(program, "Chart") if len(c) > 10 and _json(c[0]) == "bar"),
        [],
    )
    if not trend:
        check("ux", False, "분기 추이와 보조 축")
        return
    points = _json(data(trend[1]))
    check(
        "number",
        points[-1]["매출 (백만 USD)"] == overview[0][1]
        and points[-1]["영업이익률 (%)"] == overview[0][2],
        "마지막 분기 차트와 비교표의 일치",
    )
    check(
        "period",
        [r["date"] for r in points] == ["2025-03-31", "2025-06-30", "2025-09-30"],
        "예제의 2025년 세 분기",
    )


def _rsi(closes, n):
    deltas = [b - a for a, b in itertools.pairwise(closes)]
    up = sum(max(0, d) for d in deltas[:n]) / n
    down = sum(max(0, -d) for d in deltas[:n]) / n
    for d in deltas[n:]:
        up = (up * (n - 1) + max(0, d)) / n
        down = (down * (n - 1) + max(0, -d)) / n
    return 100 * up / (up + down) if up + down else 0


def _prices(program, data, check):
    self_rsi = list(_calls(program, "ResearchCanvasRsi"))
    if len(self_rsi) != 1 or len(self_rsi[0]) != 2:
        check("ux", False, "RSI 스냅샷과 조정 기간")
        return
    snapshot, length = self_rsi[0]
    if not length.startswith("$"):
        check("ux", False, "RSI 계산 기간을 조절 입력에 연결해야 합니다.")
        return
    selection = re.fullmatch(
        r"([A-Za-z_][\w]*)\s*\[\s*(\$[A-Za-z_][\w]*)\s*\]", data(snapshot)
    )
    if not selection:
        check("ux", False, "선택 종목에서 RSI 데이터로 이어지는 바인딩")
        return
    storage, symbol = selection.groups()
    snapshots = _json(data(storage))
    default = _json(data(symbol))
    n = _json(data(length))
    chart_inputs = [c[1] for c in _calls(program, "Chart") if len(c) > 2]
    check(
        "ux",
        _has_binding(program, "SymbolSearch", symbol)
        and _has_binding(program, "Slider", length)
        and any(f"{snapshot}.bars" in args for args in chart_inputs)
        and bool(re.search(rf"@Take\(\s*{re.escape(snapshot)}\.bars", program)),
        "종목·기간 변경이 가격/표/지표의 단일 스냅샷에 연결",
    )
    check(
        "provenance",
        not list(_calls(program, "Query")) and "실습용 수치" in program,
        "가상 스냅샷의 출처 표기와 실시간 조회 배제",
    )
    selections = next(
        (c for c in _calls(program, "SymbolSearch") if c[0] == symbol), []
    )
    slider = next((c for c in _calls(program, "Slider") if c[0] == length), [])
    available = (
        {row["ticker"] for row in _json(selections[1])}
        if len(selections) > 1
        else set()
    )
    slider_min, slider_max = map(_json, slider[1:3]) if len(slider) >= 3 else (0, 0)
    check(
        "number",
        default in snapshots
        and len(snapshots) >= 2
        and available == set(snapshots)
        and isinstance(n, int)
        and 1 < slider_min <= n <= slider_max,
        "예제 종목 두 개와 유효한 RSI 기본 기간",
    )
    for key, snap in snapshots.items():
        bars = snap["bars"]
        dates = [date.fromisoformat(b["time"]) for b in bars]
        closes = [_numeric(b["close"]) for b in bars]
        valid = (
            1 <= n <= slider_max < len(dates)
            and dates == sorted(set(dates))
            and all(
                _numeric(b["low"])
                <= min(_numeric(b["open"]), c)
                <= max(b["open"], c)
                <= _numeric(b["high"])
                for b, c in zip(bars, closes, strict=True)
            )
        )
        check(
            "number", valid and key == snap["symbol"], [key, "가상 OHLC 및 가격 입력"]
        )
        if valid:
            expected = [_rsi(closes, period) for period in (n, slider_max)]
            check(
                "number",
                all(0 <= value <= 100 for value in expected),
                [
                    key,
                    "독립 검산한 예상 RSI. 조작 후 표시값은 별도 검증",
                    (n, slider_max),
                    expected,
                ],
            )


def _query_specs(parts):
    result = {}
    for key, line in parts.items():
        expression = line.split("=", 1)[1].strip()
        if expression.startswith("Query("):
            args = next(_calls(expression, "Query"))
            result[key] = (
                _json(args[0]),
                {
                    s.split(":", 1)[0].strip().strip('"'): s.split(":", 1)[1].strip()
                    for a, b in argument_ranges(args[1], 1)
                    if ":" in (s := args[1][a:b])
                },
            )
    return result


def _bound(value, data):
    return _json(data(value)) if value.startswith("$") else _json(value)


def _live_prices(program, parts, data, check):
    specs = _query_specs(parts)
    prices = [
        (name, args)
        for name, (source, args) in specs.items()
        if source == "technical_analysis_chart"
    ]
    catalogs = [
        name
        for name, (source, _) in specs.items()
        if source == "technical_analysis_catalog"
    ]
    check(
        "fulfillment",
        len(prices) == 2 and len(catalogs) == 1,
        "시세 조회 2개·기술지표 카탈로그 연동",
    )
    for name, args in prices:
        ticker, count, interval, instances = (
            args[k] for k in ("ticker", "count", "interval", "instances")
        )
        choices = json.loads(_bound(instances, data))
        live = (
            _bound(ticker, data) == "AAPL"
            and _has_binding(program, "SymbolSearch", ticker)
            and _has_binding(program, "Select", count)
            and _has_binding(program, "@Run", name)
            and _has_binding(program, "FinancialChartPlot", name)
            and any(
                len(link) == 2 and link[1] == f"{name}.source_url"
                for link in _calls(program, "Link")
            )
            and f"@First({name}.bars).time" in program
            and f"@Last({name}.bars).time" in program
        )
        check(
            "provenance",
            live,
            [name, "조회 결과를 실제 표시·새로고침·출처·범위에 연결한 설정"],
        )
        if interval.startswith("$"):
            check(
                "ux",
                _has_binding(program, "Select", interval)
                and any(
                    len(c) == 2 and c == [instances, catalogs[0]]
                    for c in _calls(program, "IndicatorControls")
                )
                if catalogs
                else False,
                [name, "가변 주기와 지표 파라미터"],
            )
            period = next(
                (x["parameters"]["timeperiod"] for x in choices if x["name"] == "RSI"),
                None,
            )
            check(
                "period",
                isinstance(period, int)
                and period > 1
                and _bound(interval, data) in ("1d", "1wk")
                and int(_bound(count, data)) >= period,
                [name, "기본 주기·봉 수·RSI 계산 설정", period],
            )
        else:
            period = next(
                (x["parameters"]["timeperiod"] for x in choices if x["name"] == "SMA"),
                None,
            )
            check(
                "period",
                _json(interval) == "1d"
                and isinstance(period, int)
                and period > 1
                and int(_bound(count, data)) >= period,
                [name, "일별과 SMA 기본 설정", period],
            )


def _live_sources(program, parts, data, check):
    specs = _query_specs(parts)
    connectors = {"research_canvas_sec": "sec", "research_canvas_fred": "fred"}
    matching = [
        (name, connectors[source], args)
        for name, (source, args) in specs.items()
        if source in connectors
    ]
    check(
        "fulfillment",
        len(matching) == 2 and {kind for _, kind, _ in matching} == {"sec", "fred"},
        "서로 다른 공식 조회 경로의 SEC와 FRED",
    )
    for name, kind, args in matching:
        check(
            "ux",
            [json.dumps(kind), name] in list(_calls(program, "ResearchCanvasData"))
            and _has_binding(program, "@Run", name),
            [kind, "표와 새로고침이 같은 조회 결과에 연결"],
        )
        if kind == "sec":
            ticker = args["ticker"]
            check(
                "provenance",
                _bound(ticker, data) == "AAPL"
                and _has_binding(program, "SymbolSearch", ticker),
                "사용자가 선택하는 SEC 발행사 기본 AAPL",
            )
        else:
            series = args["series"]
            series_value = _bound(series, data)
            check(
                "provenance",
                series_value in ("DGS10", "FEDFUNDS")
                and _has_binding(program, "Select", series)
                and any(
                    len(c) > 1
                    and c[1] == '"https://fred.stlouisfed.org/series/" + ' + series
                    for c in _calls(program, "Link")
                ),
                "현재 지표를 따라가는 FRED 정의 원문",
            )
            check(
                "unit",
                any(
                    len(c) > 4
                    and c[0] == '"line"'
                    and f"{name}.rows" in c[1]
                    and c[2] == '"date"'
                    and c[4] == '"percent"'
                    for c in _calls(program, "Chart")
                ),
                "조회와 같은 날짜·퍼센트 계열의 라인 차트",
            )


def _site_notes(program, data, check):
    maps = list(_calls(program, "Map"))
    markers = list(_calls(program, "MapMarker"))
    if len(maps) != 1 or len(maps[0]) < 3 or len(markers) < 2:
        check("fulfillment", False, "선택 가능한 가상 사업장 지도")
        return
    names = [_json(m[0]) for m in markers]
    coordinates = [tuple(_numeric(_json(x)) for x in m[1:3]) for m in markers]
    site = maps[0][2]
    loop = list(_calls(program, "Carousel"))
    visited = list(_calls(loop[0][0], "Title")) if len(loop) == 1 else []
    check(
        "ux",
        len(set(names)) == len(names)
        and len(set(coordinates)) == len(names)
        and all(-90 <= lat <= 90 and -180 <= lon <= 180 for lat, lon in coordinates)
        and _json(data(site)) in names
        and {_json(t[0]) for t in visited} == set(names),
        "유효한 고유 좌표·지도 기본 선택·사업장별 방문 카드",
    )
    controls = {
        kind: list(_calls(program, kind))
        for kind in ("RadioGroup", "DatePicker", "Checkbox", "TextArea")
    }
    if not all(len(c) == 1 for c in controls.values()):
        check("ux", False, "날짜·방법·후속 확인 및 메모 폼")
        return
    method, day, review, note = [c[0][0] for c in controls.values()]
    updates = [call for call in _calls(program, "@Set") if len(call) == 2]
    note_assignment = [assigned for assigned, value in updates if value == note]
    check(
        "ux",
        len(note_assignment) == 1
        and _has_binding(program, "Text", note_assignment[0])
        and any(
            target.startswith("$")
            and _has_binding(program, "Caption", target)
            and all(control in data(source) for control in (method, day, review))
            for target, source in updates
            if source != note
        ),
        "조사 입력을 저장 변수에 반영하고 미리보기에 함께 표시하는 액션",
    )


def example_checks(i, doc, answer):
    """Return assertion records scoped to saved example state, never a live execution result."""
    if i not in _CASES:
        return []
    checks = []

    def check(axis, condition, proof):
        checks.append(
            {
                "axis": axis,
                "pass": bool(condition),
                "evidence": proof,
                "kind": "example",
            }
        )

    try:
        parts = _reachable(doc.get("program") or "")
        if not parts:
            raise ValueError("루트에 연결된 캔버스 선언 없음")
        program = "\n".join(parts.values())
        saved = doc.get("state") or {}

        def data(name):
            if name.startswith("$") and name in saved:
                return json.dumps(saved[name], ensure_ascii=False)
            return parts[name].split("=", 1)[1].strip()

        if i in (26, 35):
            _waterfall(program, data, check)
        if i == 29:
            _eps(program, data, check)
        elif i == 34:
            _financial_mix(program, data, check)
        elif i == 35:
            _prices(program, data, check)
        elif i == 36:
            _live_prices(program, parts, data, check)
        elif i == 37:
            _live_sources(program, parts, data, check)
        elif i == 38:
            _site_notes(program, data, check)
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        SyntaxError,
        ZeroDivisionError,
        OverflowError,
        StopIteration,
    ):
        check("fulfillment", False, "저장 선언·입력·연결을 해석하거나 검산할 수 없음")
    return checks
