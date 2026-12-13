"""Independent checks on frozen provider observations, never model-derived answer keys."""

import itertools
import json
import re
from datetime import date, timedelta
from math import isclose
from statistics import mean, pstdev

from cli_checks import cli_checks
from evidence_checks import tables
from example_checks import example_checks
from graph_checks import graph_checks
from profile_checks import profile_checks
from transport_checks import transport


def near(x, y):
    return isinstance(x, (int, float)) and isclose(x, y, abs_tol=0.00051)


def atr(bars, n):
    """First bar supplies only the previous close. Wilder's alpha is 1/n."""
    tr = [
        max(b["high"], a["close"]) - min(b["low"], a["close"])
        for a, b in itertools.pairwise(bars)
    ]
    if len(tr) < n:
        raise ValueError("insufficient history")
    value = mean(tr[:n])
    for v in tr[n:]:
        value += (v - value) / n
    return value


def cited_number(text, value, digits=2):
    return bool(
        re.search(
            r"(?<![\d.\-])" + re.escape(f"{value:.{digits}f}") + r"(?!\d)",
            text.replace(",", ""),
        )
    )


def charts(program):
    for line in program.splitlines():
        found = re.search(r'= Chart\("(?:bar|line)",\s*(\[.*)', line)
        if found:
            yield json.JSONDecoder().raw_decode(found[1])[0]


def market(i, doc, answer, read, check):
    ticker, interval, n = {
        11: ("SPY", "1wk", 52),
        13: ("AAPL", "1d", 60),
        32: ("QQQ", "1d", 60),
        33: ("SPY", "1d", 60),
    }[i]
    src = read(f"{ticker}-{interval}-1")
    all_bars = [r for r in src["data"] if not r["partial"]]
    rows = all_bars[-n:]
    q = [b["query"] for b in doc.get("blocks", []) if b.get("query")]
    p = doc["program"]
    text = answer.replace("*", "")
    first, last = [date.fromisoformat(r["date"]) for r in (rows[0], rows[-1])]

    def dated(day, short=False):
        korean = f"{day.month}월 {day.day}일"
        return (
            day.isoformat() in text
            or f"{day.year}년 {korean}" in text
            or (
                short
                and bool(re.search(r"(?<!년 )(?<![0-9])" + re.escape(korean), text))
            )
        )

    check(
        "period",
        len(rows) == n
        and dated(first)
        and dated(last, last.year == first.year)
        and all(a["date"] < b["date"] for a, b in itertools.pairwise(rows)),
        [str(first), str(last), n],
    )
    check(
        "provenance",
        src["source"] in text
        and all(r["adjusted"] for r in all_bars)
        and "수정" in text
        and ticker in text
        and f'$ticker = "{ticker}"' in p,
        src["source"],
    )
    check(
        "unit",
        all(r["currency"] == "USD" for r in rows)
        and "USD" in text
        and "auto_adjust" in p,
        "USD adjusted",
    )
    check(
        "ux",
        bool(q)
        and all(
            (b["ticker"], b["interval"], b["count"]) == (ticker, interval, n) for b in q
        )
        and "FinancialChartPlot(" in p
        and (f'count:"{n}"' in p or (f'$period = "{n}"' in p and "count:$period" in p)),
        [ticker, interval, n],
    )
    endpoints = [r["close"] for r in (rows[0], rows[-1])]
    check("number", all(cited_number(text, v) for v in endpoints), endpoints)
    if i == 13:
        check(
            "unit",
            "거래량" in text
            and "주 단위" in text
            and all(r["volume"] >= 0 for r in rows),
            "주",
        )
    if i in (32, 33):
        settings = [s for b in q for s in json.loads(b["instances"])]
        name, period = ("ATR", 14) if i == 33 else ("BBANDS", 20)
        check(
            "ux",
            bool(settings)
            and all(
                s["name"] == name
                and s.get("parameters", {}).get("timeperiod", s.get("timeperiod"))
                == period
                and (
                    i == 33
                    or all(s["parameters"][dev] == 2 for dev in ("nbdevup", "nbdevdn"))
                )
                for s in settings
            )
            and name in p,
            [name, period],
        )
        if i == 33:
            values = [atr(all_bars, period)]
            check(
                "fulfillment",
                "Wilder" in p
                and "origin.availableHistory - @Count(" in p
                and "산출용 선행 기간" in p
                and "series[0].values[barIndex]" in p,
                [all_bars[0]["date"], len(all_bars) - n, atr(rows, period)],
            )
        else:
            prices = [r["close"] for r in rows[-period:]]
            values = [mean(prices) + m * pstdev(prices) for m in (2, 0, -2)]
        check(
            "number",
            all(cited_number(text, v, 4) or cited_number(text, v, 2) for v in values),
            values,
        )


def financials(i, p, text, read, check):
    ticker = "NVDA" if i == 1 else "MSFT"
    src = read(ticker)
    facts = src["data"]
    sales = (
        facts["Revenues"]
        or facts["RevenueFromContractWithCustomerExcludingAssessedTax"]
    )

    def eligible(r, form):
        duration = (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days
        return r["form"] == form and (
            350 <= duration <= 375 if form == "10-K" else 80 <= duration <= 100
        )

    def recent(form):
        items = [r for r in sales if eligible(r, form)]
        return sorted(
            (r for r in items if r["filed"] == max(t["filed"] for t in items)),
            key=lambda r: r["end"],
        )

    def fact(r, name):
        return next(
            v["val"]
            for v in facts[name]
            if all(v[k] == r[k] for k in ("start", "end", "accn"))
        )

    def link(r, url):
        cik = int(src["source"].split("CIK")[-1].split(".")[0])
        return (
            url.startswith(
                f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                + r["accn"].replace("-", "")
                + "/"
            )
            and r["filed"] in p
        )

    annual = recent("10-K")[-3:]
    q = recent("10-Q")[-1]
    all_tables = list(tables(p))
    years = next(
        (
            rs
            for h, rs in all_tables
            if h
            in (
                [
                    "회계연도 말",
                    "제출일",
                    "매출 (십억 USD)",
                    "영업이익 (십억 USD)",
                    "영업이익률 (%)",
                    "원문",
                ],
                [
                    "periodEnd",
                    "revenueBillions",
                    "operatingIncomeBillions",
                    "operatingMarginPct",
                    "SEC 공시",
                ],
            )
        ),
        [],
    )
    quarter = next(
        (
            rs
            for h, rs in all_tables
            if h
            == [
                "분기 시작",
                "분기 말",
                "제출일",
                "매출 (백만 USD)",
                "영업이익 (백만 USD)",
                "순이익 (백만 USD)",
                "원문",
            ]
        ),
        [],
    )
    check(
        "unit",
        len(years) == 3 and len(quarter) == 1 and "USD" in text,
        "USD billions / USD millions / %",
    )
    check(
        "period",
        [r[0] for r in years] == [r["end"] for r in annual]
        and bool(quarter)
        and quarter[0][:3] == [q["start"], q["end"], q["filed"]],
        q["end"],
    )
    graph = list(charts(p))
    for r, row in zip(annual, years):
        a, b = r["val"] / 1e9, fact(r, "OperatingIncomeLoss") / 1e9
        end = r["end"]
        check(
            "provenance",
            link(r, row[-1]) and (len(row) == 5 or r["filed"] == row[1]),
            r["accn"],
        )
        check(
            "number",
            all(
                near(x, y) for x, y in zip(row[-4:-1], (a, b, 100 * b / a), strict=True)
            )
            and cited_number(text, a, 3),
            [end, a, b, 100 * b / a],
        )
        check(
            "ux",
            any(
                v["periodEnd"] == end
                and near(v.get("매출", v.get("revenueBillions")), a)
                and near(v.get("영업이익", v.get("operatingIncomeBillions")), b)
                for data in graph
                for v in data
            ),
            end,
        )
    if quarter:
        values = [
            q["val"] / 1e6,
            fact(q, "OperatingIncomeLoss") / 1e6,
            fact(q, "NetIncomeLoss") / 1e6,
        ]
        check("provenance", link(q, quarter[0][-1]), q["accn"])
        check(
            "number",
            all(near(x, y) for x, y in zip(quarter[0][3:6], values, strict=True)),
            values,
        )


def filings(i, p, text, read, check):
    if i == 27:
        eps = read("eps")["data"]
        price = read("AAPL-1d-0")
        last = [r for r in price["data"] if not r["partial"]][-1]
        vals = sum(r[0] for r in eps.values())
        h, rows = next(tables(p))
        check(
            "period",
            [r[0] for r in rows] == sorted(eps, reverse=True)
            and len(rows) == 4
            and all(r[2] == eps[r[0]][1] <= last["date"] for r in rows)
            and last["date"] in p,
            last["date"],
        )
        check(
            "number",
            all(k in eps and v == eps[k][0] for k, v, *_ in rows)
            and all(
                cited_number(t, v)
                for t in (p, text)
                for v in (vals, last["close"], last["close"] / vals)
            ),
            [last["close"], vals, last["close"] / vals],
        )
        check(
            "unit",
            h[1] == "희석 EPS (USD/주)" and "USD" in text and "배" in text,
            "USD/주",
        )
        check(
            "provenance",
            all(k in eps and u == eps[k][2] for k, _, _, u in rows)
            and not last["adjusted"]
            and price["source"] in p,
            "Companyfacts + Exhibit 99.1 + unadjusted price",
        )
        return
    headers, rows = next(tables(p))
    if i == 5:
        check(
            "ux",
            headers
            == ["회사", "보고기간 종료일", "위험 요약", "확인된 영문 원문", "SEC 공시"],
            headers,
        )
        check(
            "provenance",
            {r[0] for r in rows} == {"Apple (AAPL)", "NVIDIA (NVDA)"},
            [r[0] for r in rows],
        )
    if i == 6:
        src = read("NVDA-annual")
        match = re.search(
            r"For fiscal year (\d+), sales to one direct customer represented (\d+%) of total revenue and sales to another direct customer represented (\d+%)",
            src["data"]["text"],
        )
        check(
            "provenance",
            all(r[-1] == src["source"] for r in rows) and src["source"] in text,
            src["source"],
        )
        check(
            "number",
            bool(match)
            and [r[1] for r in rows] == list(match.groups()[1:])
            and all(v in text for v in match.groups()[1:]),
            "customer shares",
        )
        check("period", bool(match) and match[1] in p, src["data"]["date"])
        check("unit", "총매출 비중" in p and all("익명" in r[0] for r in rows), "%")
        return
    check("fulfillment", len(rows) == 2, "two companies")
    for ticker in ("NVDA", "AAPL"):
        ref = read(ticker + "-annual")
        row = next(r for r in rows if ticker in r[0])
        check("provenance", ref["source"] == row[-1], ref["source"])
        check("period", ref["data"]["date"] in row, ref["data"]["date"])
        if i == 5:
            quote = " ".join(row[3].strip('“”"').split())
            check(
                "provenance",
                bool(quote)
                and quote in ref["data"]["text"]
                and ref["data"]["filed"] in p
                and bool(
                    re.search(
                        r"single or limited sources|third.party suppliers",
                        quote,
                        re.IGNORECASE,
                    )
                )
                and bool(row[2].strip()),
                "exact SEC passage",
            )
        else:
            fact = ref["data"]["facts"][0]
            check(
                "unit", row[3].lower().split()[0] == fact["unit"].lower(), fact["unit"]
            )
            check(
                "number", int(row[2].split()[0].replace(",", "")) == fact["value"], fact
            )


def shifted(month, lag):
    y, m = map(int, month.split("-"))
    y, m = divmod(y * 12 + m - 1 - lag, 12)
    return f"{y}-{m + 1:02}"


def macro(i, p, text, read, check):
    codes = {
        14: "DFEDTARL DFEDTARU DFF",
        15: "WALCL ECBASSETSW JPNASSETS",
        16: "WALCL WDTGAL RRPONTSYD",
        19: "CPIAUCSL CPILFESL PCEPI PCEPILFE",
        20: "DCOILWTICO PPIFIS PPCDFSA066MSFRBPHI PRCDFSA066MSFRBPHI CUSR0000SAC CUSR0000SAS CES0500000003",
    }[i].split()
    raw = {k: read(k)["data"] for k in codes}
    for code in codes:
        url = "https://fred.stlouisfed.org/series/" + code
        check(
            "provenance",
            read(code)["source"] == url
            and (
                url in p + text
                if i in (16, 19)
                else f'Query("research_canvas_fred",{{series:"{code}"}}' in p
            ),
            url,
        )
    if i in (14, 15, 20):
        bindings = re.findall(
            r'(\w+) = Query\("research_canvas_fred",\{series:"([A-Z0-9]+)"', p
        )
        check(
            "ux",
            set(codes) == {k for _, k in bindings}
            and all(
                f'Chart("line",{var}.rows,"date",["value"]' in p
                and f'ResearchCanvasData("fred",{var})' in p
                for var, _ in bindings
            ),
            "series → chart and table",
        )
    if i == 14:
        lo, hi, eff = [raw[k][-1] for k in codes]
        check(
            "period",
            lo["date"] == hi["date"] and all(x["date"] in text for x in (lo, eff)),
            [lo["date"], eff["date"]],
        )
        check(
            "number",
            f"{lo['value']:.2f}~{hi['value']:.2f}%" in text
            and f"(DFF)는 {eff['value']:.2f}%" in text,
            [lo, hi, eff],
        )
        start = raw[codes[0]][-240]["date"]
        for k, label in zip(codes[:2], ("하한", "상한")):
            change = raw[k][-1]["value"] - raw[k][-240]["value"]
            check(
                "unit",
                start in text and f"{label} {change:+.2f}%p" in text and "unit" in p,
                [k, start, change],
            )
    if i == 15:
        for k, unit in zip(
            codes, ("Millions of USD", "Millions of EUR", "Hundreds of millions of JPY")
        ):
            a, b = raw[k][-2:]
            change = 100 * (b["value"] / a["value"] - 1)
            claim = (
                f"{b['date']} {b['value']:,.1f} {unit} (직전 관측 대비 {change:+.2f}%)"
            )
            check("period", b["date"] in text and b["date"] in p, b["date"])
            check("unit", unit in text and unit in p, unit)
            check("number", claim in text and claim in p, claim)
    if i == 16:
        a, b, c = [
            {date.fromisoformat(r["date"]): r["value"] for r in raw[k]} for k in codes
        ]
        values = []
        for d in sorted(a.keys() & b.keys()):
            r = c.get(d, c.get(d - timedelta(days=1)))
            if r is not None:
                values.append([str(d), a[d] / 1000, -b[d] / 1000, -r])
        seq = values[-14:]
        levels = [[r[0], sum(r[1:])] for r in seq]
        changes = [
            [y[0], *[y[k] - x[k] for k in (1, 2, 3)], sum(y[1:]) - sum(x[1:])]
            for x, y in itertools.pairwise(seq)
        ]
        for h, rs in tables(p):
            if h[0] != "date":
                continue
            expected = levels if len(h) == 2 else changes
            check(
                "period",
                [r[0] for r in rs] == [r[0] for r in expected],
                [expected[0][0], expected[-1][0]],
            )
            check(
                "number",
                len(rs) == len(expected)
                and all(
                    near(x, y)
                    for r, e in zip(rs, expected)
                    for x, y in zip(r[1:], e[1:], strict=True)
                ),
                h,
            )
        check("unit", "십억 USD" in text and "십억 USD" in p, "USD bn")
        check(
            "number",
            cited_number(text, levels[-1][1] - levels[0][1], 3),
            levels[-1][1] - levels[0][1],
        )
    if i in (19, 20):
        monthly = {k: {r["date"][:7]: r["value"] for r in rs} for k, rs in raw.items()}
        if i == 20:
            oil = codes[0]
            monthly[oil] = {
                m: mean(r["value"] for r in raw[oil] if r["date"].startswith(m))
                for m in monthly[oil]
            }

        def growth(k, m, n):
            return (monthly[k][m] / monthly[k][shifted(m, n)] - 1) * 100

        if i == 19:
            plots = list(charts(p))
            check(
                "ux",
                len(plots) == 2
                and all("measure" in x for x in p.splitlines() if "관측월" in x),
                "two growth modes",
            )
            last = max(max(series) for series in monthly.values())
            calendar = [shifted(last, n) for n in reversed(range(36))]
            grids = list(tables(p))
            check(
                "ux",
                len(grids) == 2
                and "Checkbox(" in p
                and "공표 시차" in p
                and "관측 공백" in p,
                "monthly detail toggle and gap explanation",
            )
            for k in codes:
                m = max(monthly[k])
                check("period", f"{k} {m}" in text, [k, m])
                labels = []
                for lag, label in ((12, "전년동월비"), (1, "전월비")):
                    base = monthly[k].get(shifted(m, lag))
                    labels.append(
                        f"{growth(k, m, lag):+.2f}%" if base else f"{label} 자료 없음"
                    )
                check(
                    "unit",
                    f"{k} {m} {labels[0]} · 전월비 {labels[1].removeprefix('전월비 ')}"
                    in text,
                    [k, *labels],
                )
            for plot, (header, grid), lag in zip(plots, grids, (12, 1), strict=True):
                check(
                    "period",
                    [r["date"] for r in plot] == calendar == [r[0] for r in grid],
                    [lag, calendar[0], calendar[-1]],
                )
                check(
                    "ux",
                    header == ["월", *codes]
                    and all(len(row) == len(header) for row in grid),
                    header,
                )
                complete = set(calendar)
                for j, k in enumerate(codes, 1):
                    expected = []
                    for month in calendar:
                        if monthly[k].get(month) and monthly[k].get(
                            shifted(month, lag)
                        ):
                            expected.append(round(growth(k, month, lag), 5))
                        else:
                            expected.append(None)
                            complete.discard(month)
                    check(
                        "number",
                        [row[k] for row in plot] == expected,
                        [k, lag, len(expected), expected.count(None)],
                    )
                    check(
                        "ux",
                        [row[j] for row in grid]
                        == ["—" if x is None else f"{x:.2f}%" for x in expected],
                        [k, lag, "rounded cells and gaps"],
                    )
                common = []
                for valid, months in itertools.groupby(
                    calendar, key=complete.__contains__
                ):
                    if valid:
                        span = list(months)
                        common.append("~".join(dict.fromkeys([span[0], span[-1]])))
                label = "전년동월비" if lag == 12 else "전월비"
                check(
                    "period",
                    f"{label} · 전체 계열 공통 비교 기간 "
                    + (", ".join(common) or "없음")
                    in p,
                    [label, common],
                )
        else:
            m = max(set.intersection(*(set(t) for t in monthly.values())))
            check("period", m + " 공통 관측월" in text and m in p, m)
            labels = [
                "WTI 현물",
                "최종수요 PPI",
                "필라델피아 연은 제조업 지불가격 설문",
                "필라델피아 연은 제조업 수취가격 설문",
                "상품 CPI",
                "서비스 CPI",
                "민간 근로자 평균 시간당 임금",
            ]
            for j, k in enumerate(codes):

                def segment(body, j=j):
                    if labels[j] not in body:
                        return ""
                    return body.split(labels[j], 1)[1].split(
                        labels[j + 1] if j + 1 < len(labels) else "입니다.", 1
                    )[0]

                segments = [segment(body) for body in (text, p)]
                if j in (0, 2, 3):
                    v = monthly[k][m]
                    expected = f"{v:.2f}" + (" USD/배럴" if j == 0 else "p")
                else:
                    v = growth(k, m, 1)
                    expected = f"전월비 {v:+.2f}%"
                    if shifted(m, 12) in monthly[k]:
                        check(
                            "number",
                            all(
                                f"전년동월비 {growth(k, m, 12):+.2f}%" in part
                                for part in segments
                            ),
                            k,
                        )
                check("unit", all(expected in part for part in segments), [k, expected])


def positions(p, text, read, check):
    for market, label in [("gold", "금"), ("silver", "은"), ("copper", "구리")]:
        ref = read(market)
        rs = ref["data"]
        from unittest.mock import patch

        from domains.research_canvas import positioning

        with patch.object(positioning, "read_source", return_value=json.dumps(rs)):
            response = positioning.read_positions(market)
        for label_en, long_key, short_key in [
            (
                "Managed Money",
                "m_money_positions_long_all",
                "m_money_positions_short_all",
            ),
            (
                "Producer/Merchant",
                "prod_merc_positions_long",
                "prod_merc_positions_short",
            ),
            (
                "Other Reportables",
                "other_rept_positions_long",
                "other_rept_positions_short",
            ),
            ("Swap Dealers", "swap_positions_long_all", "swap__positions_short_all"),
            (
                "Nonreportables",
                "nonrept_positions_long_all",
                "nonrept_positions_short_all",
            ),
        ]:
            levels = [int(x[long_key]) - int(x[short_key]) for x in reversed(rs)]
            deltas = [b - a for a, b in itertools.pairwise(levels)]
            check(
                "number",
                len(levels) == 5
                and [label_en, *levels[1:], deltas[-1]] in response["table"]
                and [x[label_en] for x in response["weeklyChanges"]] == deltas,
                [market, label_en, levels, deltas],
            )
        days = [x["report_date_as_yyyy_mm_dd"][:10] for x in rs]
        net = [
            int(x["m_money_positions_long_all"]) - int(x["m_money_positions_short_all"])
            for x in rs
        ]
        check(
            "provenance",
            ref["source"] in p and market in p and "research_canvas_positions" in p,
            market,
        )
        check(
            "period",
            f"{label}({days[3]}~{days[0]}" in text
            and all(
                (date.fromisoformat(a) - date.fromisoformat(b)).days == 7
                for a, b in itertools.pairwise(days)
            ),
            days,
        )
        check(
            "number",
            f"{label}({days[3]}~{days[0]} 4개 보고일, 최근 Managed Money 순포지션 전주 대비 {net[0] - net[1]:+,}계약)"
            in text,
            net,
        )
        check("unit", "단위 계약" in p and "contracts" in p, "contracts")


def structural(i, p, text, check):
    required = {
        12: ["FinancialChartPlot", "SymbolSearch", "Table", "Query"],
        23: ["Table", "Grid", "Markdown"],
        26: ["WaterfallChart", "Input", "Slider", "@Pow"],
        28: ["Table", "Treemap", "SegmentedControl"],
        29: ["Input", "@Round", "Table"],
        34: ["Table", "Chart", "SankeyDiagram"],
        35: ["SymbolSearch", "ResearchCanvasRsi", "WaterfallChart", "Slider"],
        36: ["IndicatorControls", "FinancialChartPlot", "Query"],
        37: ["Query", "ResearchCanvasData", "Chart"],
        38: ["Map", "MapMarker", "TextArea", "Form"],
    }
    if i in required:
        check("ux", all(k + "(" in p for k in required[i]), required[i])
    if i == 12:
        check(
            "fulfillment",
            "research_canvas_volume_profile" in p
            and "1wk" in p
            and "1d" in p
            and "prices.rows" in p,
            "same query supplies levels and intervals",
        )
    if i == 23:
        check("provenance", "https://www.eia.gov/" in p + text, "EIA link only")
    if i == 28:
        check(
            "provenance", "https://www.sec.gov/Archives/" in p + text, "EDGAR link only"
        )
    if i == 29:
        a, b = [
            re.search(r"^(\$\w+_" + key + r") = ([\d.]+)", p, re.MULTILINE)
            for key in ("eps", "multiple")
        ]
        if not a or not b:
            raise ValueError("missing EPS inputs")
        check(
            "number",
            float(a[2]) == 5
            and float(b[2]) == 20
            and f"{a[1]} * {b[1]}" in p
            and f"{float(a[2]) * float(b[2]):g}달러" in text,
            "initial inputs, multiplication, chat",
        )
        check("unit", "USD" in p and "목표 PER (배)" in p, "USD x multiple")
    if i == 34:
        (_, totals), (_, parts) = list(tables(p))[:2]
        for j, r in enumerate(totals):
            check(
                "number",
                sum(x[1 + 2 * j] for x in parts) == r[1]
                and all(near(x[1 + 2 * j] / r[1] * 100, x[2 + 2 * j]) for x in parts),
                r[0],
            )
    if i == 37:
        check(
            "provenance",
            all(f'Query("research_canvas_{k}"' in p for k in ["sec", "fred"]),
            "SEC and FRED bindings",
        )


def independent(i, doc, answer, folder):
    checks = []
    p = doc.get("program", "")

    def check(axis, condition, proof):
        checks.append(
            {
                "axis": axis,
                "pass": bool(condition),
                "evidence": proof,
                "kind": "reference",
            }
        )

    def read(name):
        return json.loads((folder / (name + ".json")).read_text())

    try:
        structural(i, p, answer, check)
        if i in (26, 29, 34, 35, 36, 37, 38):
            checks.extend(example_checks(i, doc, answer))
        if i == 12:
            checks.extend(profile_checks(doc, answer, folder))
        if i == 55:
            explicit_recovery(p, answer, check)
        if folder:
            if i in (8, 9):
                checks.extend(graph_checks(i, doc, answer, folder))
            elif i == 17:
                checks.extend(cli_checks(doc, answer, folder))
            elif i in (11, 13, 32, 33):
                market(i, doc, answer, read, check)
            elif i in (1, 3):
                financials(i, p, answer, read, check)
            elif i in (5, 6, 7, 27):
                filings(i, p, answer, read, check)
            elif i in (14, 15, 16, 19, 20):
                macro(i, p, answer, read, check)
            elif i == 23:
                transport(p, read, check)
            elif i == 28:
                holdings(p, answer, folder, check)
            elif i == 21:
                inflation_expectations(p, answer, read, check)
            elif i == 22:
                positions(p, answer, read, check)
    except FileNotFoundError as exc:
        checks.append(
            {
                "axis": "provenance",
                "pass": None,
                "evidence": str(exc.filename),
                "kind": "missing",
            }
        )
    except (
        ValueError,
        StopIteration,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ) as exc:
        check(
            "fulfillment",
            False,
            ["missing or invalid binding", type(exc).__name__, str(exc)[:120]],
        )
    return checks


def holdings(p, text, folder, check):
    """Sum the filing's actual XML and compare its cover and each displayed top holding."""
    from datetime import datetime
    from xml.etree import ElementTree as xml

    cover = xml.parse(folder / "primary_doc.xml")
    info = xml.parse(folder / "FLLPq32026.xml")

    def field(node, name):
        value = node.findtext(".//{*}" + name)
        if value is None:
            raise ValueError(name)
        return value

    holdings = sorted(
        [
            (int(field(r, "value")), field(r, "nameOfIssuer"))
            for r in info.findall(".//{*}infoTable")
        ],
        reverse=True,
    )
    total = sum(v for v, _ in holdings)
    end = (
        datetime.strptime(field(cover, "reportCalendarOrQuarter"), "%m-%d-%Y")
        .date()
        .isoformat()
    )
    check(
        "period",
        end in p and end in text and "2026-11-16" in p and "2026-11-16" in text,
        [end, "SEC submission date"],
    )
    check(
        "number",
        len(holdings) == int(field(cover, "tableEntryTotal"))
        and total == int(field(cover, "tableValueTotal")),
        [len(holdings), total],
    )
    check(
        "unit",
        all(f"USD {total:,}" in t for t in (p, text)) and f"${total / 1e9:.2f}B" in p,
        "USD / 1e9",
    )
    source = "https://www.sec.gov/Archives/edgar/data/1569205/000156920526000014/"
    check(
        "provenance",
        source + "0001569205-26-000014-index.html" in p
        and source + "0001569205-26-000014-index.html" in text
        and source + "xslForm13F_X02/FLLPq32026.xml" in p,
        source,
    )
    rows = next(
        r
        for h, r in tables(p)
        if h == ["티커", "공시 발행사", "보유가치 (USD)", "비중"]
    )
    check(
        "number",
        len(rows) == 10
        and all(
            row[1:] == [name, f"{value:,}", f"{value / total:.2%}"]
            for row, (value, name) in zip(rows, holdings)
        ),
        "top ten by XML amounts",
    )
    check(
        "number",
        all(f"| {v:,} | {v / total:.2%} |" in text for v, _ in holdings[:5]),
        "chat top five",
    )
    weights = next(
        json.JSONDecoder().raw_decode(line.split('",', 1)[1].strip())[0]
        for line in p.splitlines()
        if " = Treemap(" in line
    )
    check(
        "ux",
        len(weights) == len(holdings)
        and all(
            near(w["value"], v / total * 100) for w, (v, _) in zip(weights, holdings)
        ),
        "treemap weights",
    )


def inflation_expectations(p, text, read, check):
    plots = list(charts(p))
    for k, n, scale in [("STLPPM", 60, 100), ("T10YIE", 240, 1)]:
        ref = read(k)
        raw = ref["data"][-n:]
        rows = next(rs for h, rs in tables(p) if h == ["관측일", k + " (%)"])
        check(
            "period",
            [r[0] for r in rows] == [r["date"] for r in raw],
            [k, raw[-1]["date"]],
        )
        check(
            "number",
            all(
                near(v, x["value"] * scale) for (_, v), x in zip(rows, raw, strict=True)
            ),
            [k, n],
        )
        check(
            "ux",
            any([[r["date"], r["value"]] for r in points] == rows for points in plots),
            k,
        )
        check("provenance", ref["source"] in p and ref["source"] in text, ref["source"])
        digits = 3 if scale == 100 else 2
        check(
            "unit",
            all(
                f"{x['date']} {x['value'] * scale:.{digits}f}%" in text
                for x in raw[-2:]
            ),
            [k, "%"],
        )


def explicit_recovery(p, text, check):
    """Separate NPV implementation, using the input schedule from the QA question."""
    from pathlib import Path

    question = json.loads(
        (
            Path(__file__).resolve().parents[3]
            / "1-fe-host/llm-e2e/test-assets/variants.json"
        ).read_text()
    )[7]
    start, immediate = re.findall(r"(-?[\d,]+)/([\d,]+)", question)[::-1]
    initial, target = [
        float(x.replace(",", "")) / float(y.replace(",", ""))
        for x, y in (start, immediate)
    ]
    sales, _, _, debt, shares, price = map(
        float,
        re.findall(
            r"-?\d+(?:\.\d+)?",
            question.split("12개월 매출")[1].split("달러다")[0].replace(",", ""),
        ),
    )
    growth, wacc, terminal = [
        float(x) / 100 for x in re.findall(r"(\d+(?:\.\d+)?)%", question)
    ]
    years = int(re.findall(r"(\d+)년간", question)[0])

    def flows(t, margin):
        top = sales * (1 + growth) ** t
        return top * target, top * (initial + (margin - initial) * t / years)

    def values(margin):
        a, b = zip(*(flows(t, margin) for t in range(1, years + 1)))
        return [
            (
                sum(v / (1 + wacc) ** t for t, v in enumerate(path, 1))
                + path[-1] * (1 + terminal) / (wacc - terminal) / (1 + wacc) ** years
                - debt
            )
            / shares
            for path in (a, b)
        ]

    v = values(target)
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if values(mid)[1] < price:
            lo = mid
        else:
            hi = mid
    h, rows = next(tables(p))
    check(
        "period",
        len(rows) == years + 1
        and all(
            row[0] == (f"{t}년 차" if t else "시점 0 · 할인 제외")
            for t, row in enumerate(rows)
        ),
        years,
    )
    check(
        "unit",
        all("백만 달러" in h[k] for k in (1, 3, 5))
        and all("(%)" in h[k] for k in (2, 4)),
        "money and margins",
    )
    for t, row in enumerate(rows):
        top = sales * (1 + growth) ** t
        a, b = flows(t, target)
        check(
            "number",
            row[1:6]
            == [
                f"{top:,.2f}",
                f"{100 * target:.5f}",
                f"{a:,.2f}",
                f"{100 * b / top:.5f}",
                f"{b:,.2f}",
            ],
            t,
        )
    check(
        "number",
        all(f"{value:.5f} USD/주" in output for value in v for output in (text, p)),
        v,
    )
    check("number", all(f"{100 * lo:.5f}%" in t for t in (text, p)), 100 * lo)
    check(
        "ux",
        p.count('Query("research_canvas_valuation"') == 2
        and p.count('Button("재계산"') == 2,
        "two editable paths",
    )
