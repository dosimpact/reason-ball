"""Independent checks for the fixed practical variants, with a dated raw-source snapshot."""

import json
import math
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from evidence_checks import tables

from graph.agents.research_canvas_agent.nodes.openui.program import statements
from graph.agents.research_canvas_agent.nodes.turn_execution import _existing_valuations

# 2026-12-11 cutoff. Million USD, December'25 + March/June/September'26.
# Public snapshots: https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK:010d}.json
# and https://data.sec.gov/submissions/CIK{CIK:010d}.json; no answer-derived raw amounts.
# Reproduce: for each CIK, read both public URLs above using the SEC User-Agent
# already configured for the project. Select us-gaap units.USD facts whose filed
# date is at or before the cutoff and whose exact start/end are the target fiscal
# cumulative periods. Prefer the latest filed observation within that cutoff.
# Revenue tag priority for this snapshot: Revenues (GOOGL); otherwise
# RevenueFromContractWithCustomerExcludingAssessedTax. CFO uses
# NetCashProvidedByUsedInOperatingActivities. CapEx uses
# PaymentsToAcquirePropertyPlantAndEquipment except the AMZN proxy specified below.
# Divide raw dollars by 1e6. Read quarterly revenue from the matching standalone
# context where available, otherwise subtract adjacent YTD or annual and 9-month
# totals. Review any standalone/YTD conflict against the linked primary filing.
# Match accession, form, date, and primaryDocument to submissions.filings.recent.
# Each cash tuple contains a prior fiscal cumulative total followed by the four
# closing fiscal cumulative totals. A reset indicates an issuer's fiscal year restart.
_CASH = {
    "CPNG": (
        1834584,
        (1691, 1773, 184, 551, 763),
        (891, 1251, 296, 613, 897),
        (8835, 8504, 8856, 9962),
        ("11-03", "05-05", "08-04", "11-03"),
    ),
    "MSFT": (
        789019,
        (45057, 80815, 127494, 182935, 58000),
        (19394, 49270, 80146, 115948, 39367),
        (81273, 82886, 331839 - 241832, 92279),
        ("01-28", "04-29", "07-29", "10-28"),
    ),
    # Filed earnings table reports 113828 vs rounded FY less 9M of 113829.
    "GOOGL": (
        1652044,
        (112311, 164713, 45790, 84859, 127149),
        (63596, 91447, 35674, 80598, 131953),
        (113828, 109896, 119796, 127577),
        ("10-29", "04-30", "07-23", "10-29"),
    ),
    # META June-quarter direct iXBRL, context c-10, reports 60,801. The YTD
    # subtraction is 60,800; the original direct period was checked separately.
    "META": (
        1326801,
        (79586, 115800, 32226, 64088, 96873),
        (48308, 69691, 18997, 49113, 83055),
        (200966 - 141073, 56311, 60801, 64601),
        ("10-22", "04-30", "07-30", "10-22"),
    ),
    # AMZN reports productive-asset acquisitions, a proxy for comparable CapEx.
    "AMZN": (
        1018724,
        (85055, 139514, 26032, 71419, 113841),
        (92297, 131819, 44203, 98411, 175670),
        (716924 - 503538, 181519, 200606, 201944),
        ("10-30", "04-30", "07-31", "10-30"),
    ),
}
# Independently checked submissions for the primary filing behind each quarter.
_ACCESSIONS = {
    "CPNG": (
        "000183458426000024",
        "000183458426000042",
        "000183458426000073",
        "000183458426000086",
    ),
    "MSFT": (
        "000119312526027207",
        "000119312526191507",
        "000119312526323660",
        "000119312526436133",
    ),
    "GOOGL": (
        "000165204426000018",
        "000165204426000048",
        "000165204426000071",
        "000165204426000084",
    ),
    "META": (
        "000162828026003942",
        "000162828026028526",
        "000162828026050705",
        "000162828026066773",
    ),
    "AMZN": (
        "000101872426000004",
        "000101872426000014",
        "000101872426000026",
        "000101872426000040",
    ),
}
_PERIODS = (
    "2025-10-01 ~ 2025-12-31",
    "2026-01-01 ~ 2026-03-31",
    "2026-04-01 ~ 2026-06-30",
    "2026-07-01 ~ 2026-09-30",
)
# SEC submissions tied to 10-K, 10-Q and Q4 Exhibit 99.1. Same independent-quarter
# metric and time period in the reference, never annual EPS less a YTD EPS.
_EPS = (
    ("연간", "2025-09-28", "2026-09-26", "2026-11-03", 8.98, "000032019326000026"),
    ("10-Q", "2025-09-28", "2025-12-27", "2026-01-30", 2.84, "000032019326000006"),
    ("10-Q", "2025-12-28", "2026-03-28", "2026-05-01", 2.01, "000032019326000013"),
    ("10-Q", "2026-03-29", "2026-06-27", "2026-07-31", 2.02, "000032019326000020"),
    ("8-K", "2026-06-28", "2026-09-26", "2026-11-02", 2.10, "000032019326000024"),
)


def _number(value):
    return float(str(value).replace(",", "").replace("−", "-").removesuffix("%"))


def _sec(url, cik, accession=None):
    if not isinstance(url, str):
        return False
    site = urlsplit(url)
    accession = re.escape(accession) if accession else r"\d{18}"
    return (
        site.scheme == "https"
        and site.netloc == "www.sec.gov"
        and bool(
            re.fullmatch(
                rf"/Archives/edgar/data/{cik}/{accession}/[\w.-]+\.html?", site.path
            )
        )
    )


def _spans(headers, program):
    return next((r for h, r in tables(program) if list(headers) == h), None)


def _claim(text, pattern, reference, tolerance):
    match = re.search(pattern, text)
    return bool(match) and math.isclose(
        _number(match[1]), reference, rel_tol=0, abs_tol=tolerance
    )


_NUM = r"([+\-−]?\d[\d,]*(?:\.\d+)?)"


def _cash_checks(i, program, answer, check):
    rows = _spans(
        (
            "기업",
            "기간",
            "최종 제출일",
            "매출",
            "영업현금",
            "현금 설비투자",
            "FCF",
            "주식보상",
            "FCF 마진",
            "전년 동기 대비 영업현금 / 마진 변화",
            "원문",
        ),
        program,
    )
    expected = {48: {"CPNG"}, 49: {"MSFT", "GOOGL"}, 53: {"META", "AMZN"}}[i]
    grouped = defaultdict(list)
    for r in rows or []:
        if len(r) == 11:
            grouped[r[0]].append(r)
    check(
        "fulfillment",
        expected <= set(grouped) and len(grouped) == 2,
        "요청 기업과 비교사 공시 표 2개사",
    )
    check(
        "unit",
        "USD 백만 · FCF = 영업현금 − 현금 설비투자" in program,
        "회계 통화·스케일 표시",
    )
    for symbol, observed in grouped.items():
        if symbol not in _CASH:
            continue
        cik, ocf, capex, sales, dates = _CASH[symbol]
        check(
            "period",
            [r[1] for r in observed] == list(_PERIODS),
            [symbol, "공통 연속 분기"],
        )
        values, running_cash = [], 0.0
        for row, period in zip(observed, _PERIODS, strict=False):
            idx = _PERIODS.index(period)
            cf_base = 0 if idx == (3 if symbol == "MSFT" else 1) else ocf[idx]
            cap_base = 0 if idx == (3 if symbol == "MSFT" else 1) else capex[idx]
            operating, spend = ocf[idx + 1] - cf_base, capex[idx + 1] - cap_base
            flow = operating - spend
            margin = 100 * flow / sales[idx]
            target = [sales[idx], operating, spend, flow, margin]
            try:
                amounts = [_number(row[j]) for j in (3, 4, 5, 6, 8)]
            except (TypeError, ValueError):
                amounts = []
            check(
                "number",
                len(amounts) == 5
                and all(
                    abs(x - y) <= 0.00501 for x, y in zip(amounts, target, strict=True)
                ),
                [
                    symbol,
                    period,
                    "SEC 매출·영업현금·설비투자 및 FCF/마진 독립 검산",
                    target,
                    amounts,
                ],
            )
            urls = row[-1] if isinstance(row[-1], list) else [row[-1]]
            accession = _ACCESSIONS[symbol][idx]
            check(
                "provenance",
                all(_sec(url, cik) for url in urls)
                and any(_sec(url, cik, accession) for url in urls),
                [symbol, period, "발행사 CIK와 주 공시의 EDGAR 접수번호", accession],
            )
            check(
                "period",
                row[2] == f"2026-{dates[idx]}",
                [symbol, period, "SEC 제출일", dates[idx]],
            )
            values.append(sales[idx])
            running_cash += flow
        if len(values) == 4:
            ttm = 100 * running_cash / sum(values)
            check(
                "number",
                _claim(answer, rf"{symbol}\s+{_NUM}%", ttm, 0.00501),
                [symbol, "채팅의 TTM 마진", ttm],
            )


def _recovery_checks(program, models, answer, check):
    recovery = [m for m in models if m["method"] == "fcff_recovery"]
    immediate = [m for m in models if m["method"] == "fcff_dcf"]
    check(
        "ux",
        len(recovery) == 1
        and len(immediate) == 3
        and program.count('Button("재계산"') >= 4
        and program.count(".sensitivity") >= 4,
        "지연·즉시 회복 편집 및 민감도",
    )
    prior = [30268 - 22303 + 25699, 1886 - 1210 + 1691, 879 - 665 + 891]
    _, ocf, capex, sales, _ = _CASH["CPNG"]
    now_cfo, now_capex = ocf[1] - ocf[0] + ocf[-1], capex[1] - capex[0] + capex[-1]
    current_fcf = now_cfo - now_capex
    check(
        "number",
        _claim(answer, rf"TTM FCF\s+{_NUM}백만 USD", current_fcf, 0.005),
        ["최근 표준 현금흐름", now_cfo, now_capex],
    )
    release = "https://www.sec.gov/Archives/edgar/data/1834584/000183458426000084/cpng-09302026ex991.htm"
    check("provenance", release in program, "회사 발표 정의 출처")
    check(
        "number",
        _claim(answer, rf"회사 발표\s+{_NUM}", current_fcf + 3, 0.005),
        [release, "설비 처분대금 +3백만 USD 조정"],
    )
    if not recovery:
        return
    r = recovery[0]
    debt = (654 + 119 + 988 - 5444) * 1e6
    shares = 1_634_494_648 + 157_802_990
    check(
        "unit",
        r["currency"] == "USD"
        and r["revenue"] == sum(sales) * 1e6
        and r["shares"] == shares,
        "USD·미환산 매출·표지 기준일 두 클래스 합산",
    )
    for m in immediate:
        w = m["discount_pct"] / 100
        growth = m["growth_pct"] / 100
        terminal = m["terminal_growth_pct"] / 100
        horizon = m["years"]
        flux = [
            (prior[1] - prior[2]) * 1e6 * (1 + growth) ** j
            for j in range(1, horizon + 1)
        ]
        ev = (
            sum(v / (1 + w) ** j for j, v in enumerate(flux, 1))
            + flux[-1] * (1 + terminal) / (w - terminal) / (1 + w) ** horizon
        )
        expected = (ev - debt) / shares
        label = {-5: "약세", 5: "기준", 15: "강세"}.get(round(growth * 100))
        check(
            "number",
            label
            and m["net_debt"] == debt
            and m["shares"] == shares
            and _claim(answer, rf"{label}\s+{_NUM}", expected, 0.00501),
            ["시점 주식수·유동부채 포함", label, expected],
        )
    old_margin = (prior[1] - prior[2]) / prior[0]
    new_margin = current_fcf / sum(sales)
    check(
        "number",
        math.isclose(r["starting_margin_pct"], 100 * new_margin)
        and math.isclose(r["target_margin_pct"], 100 * old_margin)
        and r["net_debt"] == debt
        and all(m["fcff"] == (prior[1] - prior[2]) * 1e6 for m in immediate),
        "관측된 전후 마진·순부채·즉시 정상화 기준",
    )
    n = r["years"]
    wacc, term, growth = [
        r[k] / 100 for k in ("discount_pct", "terminal_growth_pct", "growth_pct")
    ]
    if wacc <= term or n < 1:
        check("number", False, "유효 할인율과 예측 기간")
        return
    annual = [
        sum(sales)
        * 1e6
        * (1 + growth) ** k
        * (new_margin + (old_margin - new_margin) * k / n)
        for k in range(1, n + 1)
    ]
    pv = sum(value / (1 + wacc) ** k for k, value in enumerate(annual, 1))
    continuing = annual[-1] * (1 + term) / (wacc - term) / (1 + wacc) ** n
    target = (pv + continuing - debt) / shares
    delayed = answer.split("지연 회복 가정", 1)[-1].split("\n\n", 1)[0]
    check(
        "number",
        _claim(delayed, rf"{_NUM}\s+USD/주", target, 0.00501),
        ["음수 마진 출발 후 선형 회복 FCFF 대용치 할인", target],
    )
    check(
        "ux",
        ("다음 공시 점검" in program and "1년 차 가정" in program)
        or (
            len(re.findall(r"Text\(\w+\.monitor\)", program)) >= 4
            and program.count(".projectionTable") >= 4
            and program.count(".appliedInputs.") >= 4
            and _claim(
                program,
                rf"1년 차 점검 기준 · TTM 매출 {_NUM}",
                sum(sales) * (1 + growth),
                0.00501,
            )
            and _claim(
                program,
                rf"1년 차 점검 기준.{{1,80}}?FCF 마진 {_NUM}",
                100 * (new_margin + (old_margin - new_margin) / n),
                0.00501,
            )
        ),
        "다음 실적 반증 지표와 1년 차 기준",
    )


def _eps_checks(program, answer, check):
    rows = _spans(("구분", "시작일", "종료일", "제출일", "USD/주", "공시"), program)
    check("fulfillment", rows and len(rows) == len(_EPS), "연간 1건과 독립 분기 4건")
    for row, reference in zip(rows or [], _EPS, strict=False):
        check("period", tuple(row[:4]) == reference[:4], reference[:4])
        check(
            "number",
            _claim(str(row[4]), rf"^{_NUM}$", reference[4], 0.00001),
            [reference[2], "희석 EPS", reference[4]],
        )
        url = row[5][0] if len(row[5]) == 1 else ""
        detail = (
            "a8-kex991q4202609262026.htm" if reference[0] == "8-K" else "-index.htm"
        )
        check(
            "provenance",
            _sec(url, 320193, reference[5]) and url.endswith(detail),
            [reference[5], "연간·독립 분기 접수번호 및 4분기 첨부"],
        )

    check("unit", rows and all(len(r) == 6 for r in rows), "USD/주 및 기간·양식 열")
    price = (
        338.6499938964844  # Yahoo AAPL unadjusted completed daily close, 2026-12-11.
    )
    annual = _EPS[0][4]
    four = sum(r[4] for r in _EPS[1:])
    first, second = price / annual, price / four
    check("period", "2026-12-11 미조정 완료 종가" in answer, "공통 미조정 종가 기준일")
    check(
        "provenance",
        "https://finance.yahoo.com/quote/AAPL/history/" in program,
        "종가 원본",
    )
    check(
        "number",
        _claim(answer, rf"종가\s+{_NUM}\s+USD", price, 0.005)
        and _claim(answer, rf"분기 합계\s+{_NUM}\s+USD/주", four, 0.005)
        and _claim(answer, rf"연간 EPS 기준\s+{_NUM}배", first, 0.000051)
        and _claim(answer, rf"분기합 기준\s+{_NUM}배", second, 0.000051)
        and _claim(
            answer, rf"분기합 기준이\s+{_NUM}배 높습니다", second - first, 0.000051
        ),
        ["같은 종가의 연간 EPS와 분기합 PER 차이", first, second],
    )


def _prompt(i):
    path = (
        Path(__file__).resolve().parents[3]
        / "1-fe-host/llm-e2e/test-assets/variants.json"
    )
    return json.loads(path.read_text())[i - 48]


def _bridge_checks(i, program, answer, check):
    # Corpus records the hypothetical raw inputs in sales, CFO, CapEx, SBC, reported-FCF order.
    sales, cfo, capex, sbc, reported = map(
        _number, re.findall(rf"{_NUM}억원", _prompt(i))
    )
    standard = cfo - capex
    gap = reported - standard
    reference = {
        "매출": sales,
        "영업현금": cfo,
        "설비투자": capex,
        "주식보상": sbc,
        "제시 FCF": reported,
        "표준 FCF": standard,
        "제시값 − 표준": gap,
    }
    rows = _spans(("항목", "억원", "근거"), program)
    check(
        "unit",
        rows and all(r[-1] == "사용자 입력·계산" for r in rows),
        "가상 입력·계산을 표시하는 억원 표",
    )
    values = {row[0]: row[1] for row in rows or []}
    check(
        "number",
        all(
            _claim(str(values.get(k)), rf"^{_NUM}$", v, 0.00001)
            for k, v in reference.items()
        ),
        ["사용자 입력 재대조 및 FCF 차액", standard, gap],
    )
    check(
        "number",
        _claim(answer, rf"=\s+{_NUM}억원", standard, 0.00001)
        and _claim(answer, rf"차이는\s+{_NUM}억원", gap, 0.00001)
        and _claim(
            answer, rf"표준 FCF 마진\s+{_NUM}%", 100 * standard / sales, 0.00501
        ),
        ["채팅과 표의 표준 FCF·차이·마진 일관성", standard, gap],
    )
    check(
        "provenance",
        bool(rows) and "http://" not in program and "https://" not in program,
        "사용자 가정의 값에 외부 공시를 귀속하지 않음",
    )


def _ddm_checks(program, models, answer, check):
    prompt = _prompt(54)
    match = re.search(rf"{_NUM}원", prompt)
    if match is None:
        raise ValueError("missing dividend")
    dividend = _number(match[1])
    terminal_pct, discount_pct = map(_number, re.findall(rf"{_NUM}%", prompt))
    check(
        "ux",
        len(models) == 1 and 'Button("재계산"' in program and ".sensitivity" in program,
        "편집 가능한 배당할인 입력과 민감도",
    )
    if len(models) != 1:
        return
    model = models[0]
    check("unit", model["currency"] == "KRW", "원화 주당가치")
    check(
        "provenance",
        model["method"] == "ddm"
        and model["dividend_per_share"] == dividend
        and model["growth_pct"] == model["terminal_growth_pct"] == terminal_pct
        and model["discount_pct"] == discount_pct,
        "질문의 가상 입력과 영구 성장 가정",
    )
    annual = dividend * (1 + terminal_pct / 100)
    expected = annual / ((discount_pct - terminal_pct) / 100)
    first = answer.split("\n", 1)[0].replace("*", "")
    check(
        "number",
        _claim(first, rf"{_NUM}\s*원", expected, 0.5),
        ["한 해 앞 배당을 자본비용·성장률 차로 할인", expected],
    )
    rates = [discount_pct + shift for shift in (-1, 0, 1)]
    sensitivity = [annual / ((rate - terminal_pct) / 100) for rate in rates]
    check(
        "number",
        all(
            _claim(answer, rf"\|\s*{rate:g}%\s*\|\s*{_NUM}원", value, 0.5)
            for rate, value in zip(rates, sensitivity, strict=True)
        ),
        ["할인율 ±1%p 독립 검산", sensitivity],
    )


def variant_checks(i, document, answer):
    if i not in range(48, 55):
        return []
    program = document.get("program") or ""
    if not program:
        return [{"axis": "fulfillment", "pass": False, "evidence": "저장된 패널 없음"}]
    checks = []

    def check(axis, condition, proof):
        checks.append({"axis": axis, "pass": bool(condition), "evidence": proof})

    if i in (48, 49, 53):
        _cash_checks(i, program, answer, check)
    if i in (48, 54):
        models = _existing_valuations(statements(program), document.get("state") or {})
        (_recovery_checks if i == 48 else _ddm_checks)(program, models, answer, check)
    if i in (50, 52):
        _bridge_checks(i, program, answer, check)
    if i == 51:
        _eps_checks(program, answer, check)
    return checks
