"""Check values at their actual bindings. No score for response size or word choice."""

import itertools
import json
import math
import re

from domains.research_canvas.valuation import ValuationRequest, value_scenario
from graph.agents.research_canvas_agent.nodes.openui.program import statements
from graph.agents.research_canvas_agent.nodes.turn_execution import _existing_valuations


def tables(program):
    for line in program.splitlines():
        if " = Table([" not in line:
            continue
        content = line.split(" = Table(", 1)[1]
        try:
            headers, idx = json.JSONDecoder().raw_decode(content)
            rows = content[idx:].lstrip(", ")
            # Static SEC tables permit trailing link and link column expressions.
            rows = re.sub(r'Link\("(?:[^"\\]|\\.)*",\s*"([^"]+)"\)', r'"\1"', rows)
            rows = re.sub(r'Col\((\[\s*"https://[^\]]+\])\)', r"\1", rows)
            yield headers, json.JSONDecoder().raw_decode(rows)[0]
        except ValueError:
            continue


def checks_for(i, document, answer, refs, cases):
    program = document.get("program") or ""
    blocks = document.get("blocks", [])
    queries = [b["query"] for b in blocks if b.get("query")]
    checks = []

    def check(axis, condition, proof):
        checks.append({"axis": axis, "pass": bool(condition), "evidence": proof})

    if i in cases and i != 44 and program:
        args, target, unit = cases[i]
        valuations = _existing_valuations(
            statements(program), document.get("state") or {}
        )
        check("fulfillment", len(valuations) == 1, "모형 쿼리 " + str(len(valuations)))
        for inputs in valuations:
            result = value_scenario(ValuationRequest.model_validate(inputs))
            check("unit", result["unit"] == unit, result["unit"])
            check(
                "period", inputs["years"] == args.get("years", 5), str(inputs["years"])
            )
            check(
                "provenance", all(inputs.get(k) == v for k, v in args.items()), inputs
            )
            value = result["rows"][0]["value"] if result["rows"] else None
            check(
                "number",
                value is not None and math.isclose(value, target, abs_tol=0.00001),
                [value, target],
            )
            check(
                "ux",
                bool(
                    result["sensitivity"]
                    and ".sensitivity" in program
                    and "Input(" in program
                ),
                "민감도 배열 및 입력 바인딩",
            )
            first = answer.split("\n", 1)[0].replace("*", "").replace(",", "")
            claims = re.findall(
                r"(?<![\d.])(-?\d+(?:\.\d+)?)\s*(USD|KRW|달러|원|포인트|점|%)", first
            )
            aliases = {
                "USD/주": {"달러", "USD"},
                "KRW/주": {"원", "KRW"},
                "지수 포인트": {"포인트", "점"},
                "%": {"%"},
            }
            candidates = [
                (float(v), label) for v, label in claims if label in aliases[unit]
            ]
            if candidates:
                check(
                    "number",
                    any(abs(v - target) < 0.0051 for v, _ in candidates),
                    ["answer", target, candidates],
                )
            elif claims:
                check("unit", False, ["answer", unit, claims])
            else:
                check("fulfillment", False, "채팅 첫 줄의 단위 포함 결론 미확인")
    if i == 25 and program:
        check(
            "ux",
            any(
                "PCOPPUSDM" in b.get("title", "")
                and "USD/톤" in b["title"]
                and "구리" in b["title"]
                for b in blocks
            ),
            "월별 구리 가격 제목과 단위",
        )
    if i == 44:
        models = (
            _existing_valuations(statements(program), document.get("state") or {})
            if program
            else []
        )
        check(
            "ux",
            len(models) == 1
            and "Input(" in program
            and '.status == "ready"' in program,
            "invalid DDM controls",
        )
        for inputs in models:
            result = value_scenario(ValuationRequest.model_validate(inputs))
            check(
                "provenance",
                all(inputs.get(k) == v for k, v in cases[i][0].items()),
                inputs,
            )
            check(
                "number",
                result["status"] == "invalid"
                and not result["rows"]
                and not result["sensitivity"],
                "divergent DDM",
            )
        check(
            "number",
            not re.search(r"[-\d,.]+\s*(?:USD/주|달러/주)", answer),
            "발산 모형 가격 노출 검사",
        )
    if i in (2, 4, 45) and program:
        ref = refs[str(i)]
        n = 8 if i == 2 else 4
        expected = [
            r
            for r in ref["rows"]
            if r["metric"] == ("netIncome" if i == 4 else "revenue")
        ][:n]
        for headers, rows in tables(program):
            if not rows or not any(r["periodEnd"] in rows[0] for r in expected):
                continue
            check(
                "period",
                len(rows) == n
                and all(any(r["periodEnd"] in row for row in rows) for r in expected),
                [r["periodEnd"] for r in expected],
            )
            for fact in expected:
                row = next((r for r in rows if fact["periodEnd"] in r), None)
                if not row:
                    continue
                if i == 4 and "form" in headers and "filed" in headers:
                    check(
                        "provenance",
                        row[headers.index("form")] == fact["form"]
                        and row[headers.index("filed")] == fact["filed"],
                        [fact["accession"], fact["form"], fact["filed"]],
                    )
                if "value" in headers and "unit" in headers:
                    value = row[headers.index("value")]
                    unit = row[headers.index("unit")]
                elif "매출 (십억 USD)" in headers:
                    value = row[headers.index("매출 (십억 USD)")] * 1e9
                    unit = "USD"
                else:
                    continue
                check("unit", unit == fact["unit"], unit)
                check(
                    "number",
                    math.isclose(value, fact["value"], abs_tol=0.5),
                    [fact["periodEnd"], value, fact["value"]],
                )
                check(
                    "provenance",
                    fact["filingUrl"] in str(row)
                    and (
                        not fact.get("nineMonthUrl") or fact["nineMonthUrl"] in str(row)
                    ),
                    fact["filingUrl"],
                )
                if "전년 동기 대비" in headers:
                    base = next(
                        (
                            b
                            for b in ref["rows"]
                            if b["fiscalYear"] == fact["fiscalYear"] - 1
                            and b["fiscalQuarter"] == fact["fiscalQuarter"]
                        ),
                        None,
                    )
                    if base:
                        delta = 100 * (value / base["value"] - 1)
                        observed = float(
                            row[headers.index("전년 동기 대비")].rstrip("%")
                        )
                        check(
                            "number", abs(observed - delta) <= 0.0051, [observed, delta]
                        )
            break
    if i in (10, 11, 13, 32, 33, 47) and queries:
        expected = {
            10: ("NVDA", "1d", 63),
            11: ("SPY", "1wk", 52),
            13: ("AAPL", "1d", 60),
            32: ("QQQ", "1d", 60),
            33: ("SPY", "1d", 60),
            47: ("AMD", "1d", 63),
        }[i]
        prices = {
            (q["ticker"], q["interval"], q["count"])
            for q in queries
            if q["type"] == "price"
        }
        check("period", prices == {expected}, sorted(prices))
        if i in (10, 47):
            n = 7 if i == 47 else 14
            periods = {
                ind["timeperiod"]
                for q in queries
                for ind in json.loads(q.get("instances", "[]"))
                if ind["name"] == "RSI"
            }
            check("period", periods == {n}, sorted(periods))
            sliders = re.findall(r"ResearchCanvasRsi\(\w+,\s*(\$\w+)\)", program)
            for ref in sliders:
                found = re.search(
                    rf"^{re.escape(ref)}\s*=\s*(\d+)", program, re.MULTILINE
                )
                if found:
                    check("ux", int(found[1]) == n, found[0])
    series = {
        14: {"DFEDTARL", "DFEDTARU", "DFF"},
        15: {"WALCL", "ECBASSETSW", "JPNASSETS"},
        18: {"DGS10"},
        24: {"DCOILWTICO"},
        25: {"PCOPPUSDM"},
        31: {"VIXCLS"},
    }
    if i in series and program:
        found = set(
            re.findall(
                r'Query\("research_canvas_fred",\s*\{series:\s*"([A-Z0-9]+)"', program
            )
        )
        if found:
            check("provenance", series[i] <= found, sorted(found))
    if i == 16:
        for header, rows in tables(program):
            if header == ["date", "순유동성"]:
                check(
                    "period",
                    len(rows) == 14 and len({r[0] for r in rows}) == 14,
                    [len(rows), rows[0][0], rows[-1][0]],
                )
                change = rows[-1][1] - rows[0][1]
                check("number", f"{change:.3f}" in answer, change)
            if header == ["date", "Fed", "TGA", "RRP", "순유동성 변화"]:
                check(
                    "number",
                    all(abs(sum(r[1:4]) - r[4]) <= 0.002 for r in rows),
                    "항목별 기여 합산",
                )
    if i in (10, 47):
        from graph.agents.research_canvas_agent.tools.research.market_rsi import (
            rsi_evidence,
        )

        ref = refs[str(i)]
        n = 7 if i == 47 else 14
        refday = ref["bars"][-1]["time"]
        if any(b.get("asOf") == refday for b in blocks):
            value = rsi_evidence(ref, n)["value"]
            check("fulfillment", f"{value:.2f}" in answer, [refday, value])
    if i == 3:
        sales = {}
        for header, rows in tables(program):
            if header == ["periodEnd", "revenueBillions", "operatingIncomeBillions"]:
                sales = {day: 100 * inc / rev for day, rev, inc in rows}
            if header == ["periodEnd", "operatingMarginPct"] and sales:
                check("period", len(sales) == 3 and len(rows) == 3, sorted(sales))
                check(
                    "number",
                    all(abs(sales[day] - margin) < 0.00501 for day, margin in rows),
                    sales,
                )
    if i == 19 and program:
        metrics = {}
        for line in program.splitlines():
            # The card uses the latest observation per series. A later tick is valid only as an explicit gap for that series.
            item = re.search(r"관측월 (\d{4}-\d\d) · ([A-Z]+)", line)
            pair = re.search(
                r'Title\([^?]+\?\s*"([-+\d.]+)%"\s*:\s*"([-+\d.]+)%"', line
            )
            if item and pair:
                day, code = item.groups()
                metrics[code] = day
                claim = re.search(
                    rf"{code}\s+(\d{{4}}-\d\d)\s+([-+\d.]+)%\s*·\s*전월비\s*([-+\d.]+)%",
                    answer,
                )
                check("fulfillment", claim is not None, code)
                if claim:
                    check("period", claim[1] == day, [code, claim[1], day])
                    check(
                        "number",
                        list(map(float, claim.groups()[1:]))
                        == list(map(float, pair.groups())),
                        [code, *pair.groups()],
                    )
        check(
            "fulfillment",
            set(metrics) == {"CPIAUCSL", "CPILFESL", "PCEPI", "PCEPILFE"},
            metrics,
        )
        for line in program.splitlines():
            if ' = Chart("line",[' in line and metrics:
                rows, _ = json.JSONDecoder().raw_decode(
                    line.split(' = Chart("line",')[1]
                )
                check(
                    "period",
                    all(
                        all(
                            k in row and (row[k] is None or row["date"] <= month)
                            for k, month in metrics.items()
                        )
                        for row in rows
                    ),
                    [rows[0]["date"], rows[-1]["date"]],
                )
    if i == 27:
        for header, rows in tables(program):
            if "희석 EPS (USD/주)" not in header:
                continue
            quarterly = [r for r in rows if re.fullmatch(r"\d{4}-\d\d-\d\d", r[0])]
            check(
                "period", len({r[0] for r in quarterly}) == 4, [r[0] for r in quarterly]
            )
            if len(quarterly) == 4:
                total = sum(float(r[1]) for r in quarterly)
                check("fulfillment", f"{total:.2f}" in answer, ["EPS", total])
    if i == 29:
        check(
            "ux",
            program.count("Input(") == 2 and program.count("기준 평가액") == 1,
            "공통 EPS·PER 입력 두 개와 단일 기준값",
        )
    targets = {
        18: ["DGS10"],
        21: ["T10YIE", "STLPPM"],
        24: ["DCOILWTICO"],
        25: ["PCOPPUSDM"],
        31: ["VIXCLS"],
    }
    if i in targets:
        charts = []
        for match in re.finditer(r'Chart\("line",\s*(?=\[)', program):
            rows, end = json.JSONDecoder().raw_decode(program, match.end())
            charts.append((rows, program[end : end + 40]))
        check("ux", len(charts) == len(targets[i]), ["line charts", len(charts)])
        for code in targets[i]:
            candidates = [
                (h, r) for h, r in tables(program) if any(code in str(k) for k in h)
            ]
            check(
                "fulfillment", len(candidates) == 1, [code, "tables", len(candidates)]
            )
            conflict = re.search(
                rf"{code}[^.\n\"]{{0,65}}(?:자료|관측값|데이터)(?:가|이|는)?\s*(?:없|미제공|제공되지|확인되지)",
                program + "\n" + answer,
            )
            check(
                "provenance",
                not conflict and f"fred.stlouisfed.org/series/{code}" in program,
                [code, conflict[0] if conflict else "source"],
            )
            if len(candidates) != 1:
                continue
            header, rows = candidates[0]
            points = [{"date": r[0], "value": r[1]} for r in rows]
            matched = [fmt for data, fmt in charts if data == points and len(data) > 1]
            check("ux", len(matched) == 1, [code, "identical table/line", len(rows)])
            if not rows:
                continue
            days = [r[0] for r in rows]
            count, start, end, raw = refs["coverage"][code]
            scope = f"{days[0]}~{days[-1]} · {len(rows)}건"
            check(
                "period",
                days == sorted(set(days))
                and scope in answer
                and scope in program
                and (
                    days[-1] > end
                    or (len(days), days[0], days[-1]) == (count, start, end)
                ),
                [code, scope],
            )
            unit = {
                "DCOILWTICO": "USD/배럴",
                "PCOPPUSDM": "USD/톤",
                "VIXCLS": "포인트",
            }.get(code, "%")
            check(
                "unit",
                unit in header[-1]
                and unit in answer
                and bool(matched)
                and ('"percent"' in matched[0]) == (unit == "%"),
                [code, unit],
            )
            latest = rows[-1][1]
            claim = (
                f"{days[-1]} {latest:.{3 if code == 'STLPPM' else 2}f}%"
                if i == 21
                else f"{days[-1]} {latest:,.6g} {unit}"
            )
            check(
                "number",
                claim in answer
                and claim in program
                and (
                    days[-1] != end
                    or math.isclose(
                        latest, raw * (100 if code == "STLPPM" else 1), abs_tol=1e-7
                    )
                ),
                [code, claim],
            )
    if i == 30:
        data = [rows for h, rows in tables(program) if h and h[0] == "연도"]
        check("ux", len(data) == 2, [len(x) for x in data])
        if len(data) == 2:
            annual, ranked = sorted(data, key=len, reverse=True)
            n, start, end = refs["coverage"]["KOSPI"]
            years = {int(row[0][:4]) for row in annual}
            check(
                "period",
                len(years) == len(annual) >= n
                and set(range(int(start[:4]), int(end[:4]) + 1)) <= years
                and f"{len(years)}개 연도" in answer,
                sorted(years),
            )
            check(
                "number",
                sorted(annual, key=lambda r: r[1])[:10] == ranked
                and all(abs((r[5] / r[3] - 1) * 100 - r[1]) < 0.0051 for r in annual),
                ["rank and MDD", len(ranked)],
            )
    if i in (18, 21):
        for header, rows in tables(program):
            if header == ["date", "value"] and rows:
                check(
                    "period",
                    all(a[0] < b[0] for a, b in itertools.pairwise(rows)),
                    [rows[0][0], rows[-1][0]],
                )
    return checks


def source_urls(data, document):
    links = [
        link["href"]
        for b in data.get("blocks", [])
        for link in b.get("links", [])
        if link.get("href")
    ]
    links.extend(data.get("sourceUrls", []))
    links.extend(
        b["sourceUrl"] for b in document.get("blocks", []) if b.get("sourceUrl")
    )
    return sorted(set(links))
