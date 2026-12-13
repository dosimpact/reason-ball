"""Recognize stand-alone evidence requests that already have typed readers and views."""

import asyncio
import math
import re
from collections import defaultdict
from datetime import date
from statistics import mean

from domains.research_canvas.data import ResearchCanvasDataError
from domains.research_canvas.positioning import CATEGORIES

from .monthly_comparison import calculate_monthly_index_changes
from .research_metrics import calculate_usd_net_liquidity
from .research_sources import futures_positioning, kospi_drawdowns

_INFLATION_SERIES = ["CPIAUCSL", "CPILFESL", "PCEPI", "PCEPILFE"]
_PASS_THROUGH_SERIES = {
    "DCOILWTICO": "WTI 현물",
    "PPIFIS": "최종수요 PPI",
    "PPCDFSA066MSFRBPHI": "필라델피아 연은 제조업 지불가격 설문",
    "PRCDFSA066MSFRBPHI": "필라델피아 연은 제조업 수취가격 설문",
    "CUSR0000SAC": "상품 CPI",
    "CUSR0000SAS": "서비스 CPI",
    "CES0500000003": "민간 근로자 평균 시간당 임금",
}
_PRICE_SURVEYS = {"PPCDFSA066MSFRBPHI", "PRCDFSA066MSFRBPHI"}
_PASS_THROUGH_INTENT = re.compile(
    r"(?:가격|비용|원가|물가)\s*(?:전가|전달|전파|파급)|"
    r"(?:원가|비용)\s*상승.{0,80}(?:번졌|번지|이어졌|이어지)",
    re.DOTALL,
)
_PASS_THROUGH_SCOPE = (
    r"미국", r"원유|유가|WTI", r"생산자\s*(?:물가|가격)|PPI", r"기업.{0,16}설문|가격\s*설문",
    r"상품|재화", r"서비스", r"임금|시간당\s*급여",
)
_CUSTOM_PASS_THROUGH_SCOPE = re.compile(r"\d+\s*(?:거래일|주|개월|분기|년)|\b\d{4}[-/]\d{1,2}|채팅에만")
_PATTERNS = {
    "global_liquidity": r"(?:글로벌|세계)\s*유동성\s*대시보드(?:를)?\s*(?:만들어|보여)\s*(?:줘|주세요)",
    "policy_rate": r"(?:(?:FRED|프레드)(?:의|에서)?\s*)?미국(?:의)?\s*(?:기준|정책)\s*금리(?:의)?\s*(?:추이|흐름|변화)(?:를|을)?(?:\s*(?:보여|알려|그려)\s*(?:줘|주세요))?",
    "liquidity": r"최근\s*13주(?:의)?\s+연준\s+순유동성\s+변화를\s+보여\s*주고,?\s+"
                 r"어떤\s+항목이\s+변화에\s+가장\s+크게\s+기여했는지\s+비교해\s*(?:줘|주세요)",
    "inflation": r"미국\s+물가\s+모니터를\s+만들어\s*(?:줘|주세요)[.!]?\s*"
                 r"CPI\s*[·,]\s*근원\s+CPI\s*[·,]\s*PCE\s*[·,]\s*근원\s+PCE의\s+최근\s+발표와\s+"
                 r"3년\s+추이를\s+전년동월비와\s+전월비로\s+바꿔\s*보고\s+싶어(?:요)?",
    "positioning": r"CFTC\s+보고서에서\s+금\s*[·,]\s*은\s*[·,]\s*구리\s+선물의\s+최근\s*4주\s+"
                   r"순포지션과\s+참여자별\s+전주\s+대비\s+변화를\s+보여\s*(?:줘|주세요)",
    "drawdowns": r"코스피(?:\s+지수)?의\s+연도별\s+최대\s*낙폭과\s+하락폭이\s+가장\s+컸던\s+"
                 r"10개\s+연도의\s+고점\s*[·,]\s*저점을\s+표로\s+보여\s*(?:줘|주세요)",
}


def single_fred_series(question):
    """Only standalone chart requests. Keep transformations and custom windows in research."""
    if not (re.search("FRED", question, re.I) and re.search(r"그래프|차트|추이", question)):
        return None
    if re.search(r"비교|상관|전년|전월|변화율|이동평균|분석|최근\s*\d|\d{4}년|\d+개|부터|대비", question):
        return None
    codes = re.findall(r"(?<![A-Z0-9_])[A-Z][A-Z0-9_]{1,79}(?![A-Z0-9_])", question)
    ids = set(codes) - {"FRED", "WTI", "VIX", "USD", "CBOE"}
    return ids.pop() if len(ids) == 1 else None


def verified_observation_request(question):
    compact = re.sub(r"\s+", "", question.upper())
    if (re.search(r"T10YIE|기대인플레|10년손익분기", compact)
            and ("STLPPM" in compact or ("PCE" in compact and re.search(r"2\.5%[를을]?(넘|초과|상회)", compact)
                                       and "확률" in compact))
            and not re.search(r"(?<!\d)5년|근원|CPI|상관|회귀|[0-9]년간", compact)):
        return "inflation_expectations"
    if code := single_fred_series(question):
        return {"DCOILWTICO": "wti", "VIXCLS": "vix"}.get(code, "fred_single")
    if (_PASS_THROUGH_INTENT.search(question)
            and not _CUSTOM_PASS_THROUGH_SCOPE.search(question)
            and all(re.search(pattern, question, re.IGNORECASE | re.DOTALL) for pattern in _PASS_THROUGH_SCOPE)):
        return "cost_pass_through"
    return next(
        (kind for kind, pattern in _PATTERNS.items()
         if re.fullmatch(pattern + r"[.!?]?", question.strip(), re.IGNORECASE)),
        None,
    )


FRED_CHART_SERIES = {
    "global_liquidity": {
        "WALCL": "미국 연준 총자산", "ECBASSETSW": "유로시스템 총자산", "JPNASSETS": "일본은행 총자산",
    },
    "policy_rate": {
        "DFEDTARL": "연준 목표 금리 하한",
        "DFEDTARU": "연준 목표 금리 상한",
        "DFF": "실효 연방기금금리",
    },
    "wti": {"DCOILWTICO": "WTI 현물 가격"},
    "vix": {"VIXCLS": "CBOE VIX 지수"},
    "cost_pass_through": _PASS_THROUGH_SERIES,
    "inflation_expectations": {
        "T10YIE": "미국 시장 10년 기대인플레이션",
        "STLPPM": "향후 12개월 PCE 상승률 2.5% 초과 확률",
    },
}


def fred_points(series, snapshot):
    """Normalize the FRED fraction once. Keep the actual observation dates."""
    if snapshot.get("series", series) != series or snapshot.get("error"):
        return []
    points = {}
    for row in snapshot.get("rows") or []:
        try:
            day = date.fromisoformat(row["date"]).isoformat()
            value = row["value"]
        except (TypeError, ValueError, KeyError):
            continue
        if type(value) not in (int, float) or not math.isfinite(value):
            continue
        if series == "STLPPM":
            if not 0 <= value <= 1:
                continue
            value = round(value * 100, 10)
        points[day] = value
    return [{"date": day, "value": points[day]} for day in sorted(points)]


def fred_unit(series, snapshot):
    return {"STLPPM": "%", "T10YIE": "%", "DGS10": "%", "VIXCLS": "포인트",
            "DCOILWTICO": "USD/배럴", "PCOPPUSDM": "USD/톤"}.get(series, snapshot.get("unit") or "단위 미확인")


def fred_note(series, snapshot):
    points = fred_points(series, snapshot)
    title = FRED_CHART_SERIES["inflation_expectations"].get(series, "FRED")
    if not points:
        return f"답변 생성 시점에 {title}({series}) 관측값을 불러오지 못했습니다."
    coverage = f"{points[0]['date']}~{points[-1]['date']} · {len(points)}건"
    if title == "FRED":
        last = points[-1]
        label = {"DCOILWTICO": "WTI 현물", "VIXCLS": "CBOE VIX 지수", "DGS10": "미국 10년물 국채 수익률",
                 "PCOPPUSDM": "월별 구리 가격"}.get(series, snapshot.get("frequency") or "관측값")
        return (f"FRED {series} {label} · {coverage}. 마지막 관측일 {last['date']} "
                f"{last['value']:,.6g} {fred_unit(series, snapshot)}.")
    definition = ("월별 세인트루이스 연은 모형 추정치 · 향후 12개월 전체 PCE 물가상승률의 "
                  "2.5% 초과 확률 · SPF 설문은 해당 연도 4분기/전년 4분기 근원 PCE를 다뤄 직접 비교할 수 없음"
                  if series == "STLPPM" else
                  "일별 명목 국채와 물가연동 국채의 수익률 차이 · 10년 CPI 시장 지표")
    digits = 3 if series == "STLPPM" else 2
    if len(points) > 1 and points[-1]["value"] != points[-2]["value"]:
        while digits < 10 and round(points[-1]["value"], digits) == round(points[-2]["value"], digits):
            digits += 1
    values = " → ".join(f"{row['date']} {row['value']:z.{digits}f}%" for row in points[-2:])
    change = ""
    if len(points) > 1:
        delta = round(points[-1]["value"], digits) - round(points[-2]["value"], digits)
        change = f" (직전 대비 {delta:+z.{digits}f}%p)"
    return f"{title}({series}) · {definition} · {coverage} · {values}{change}."


def _cost_pass_through_summary(snapshots):
    monthly = {}
    this_month = date.today().isoformat()[:7]
    for series, snapshot in snapshots.items():
        by_month = defaultdict(list)
        for row in snapshot.get("rows") or []:
            month = row["date"][:7]
            if month < this_month and row.get("value") is not None:
                by_month[month].append(row["value"])
        monthly[series] = {month: mean(values) for month, values in by_month.items()}

    available = [set(values) for values in monthly.values() if values]
    overlap = set.intersection(*available) if available else set()
    missing = [title for series, title in _PASS_THROUGH_SERIES.items() if not monthly.get(series)]
    if not overlap:
        lead = "완료된 공통 관측월을 확인하지 못해 원가와 소비자 가격·임금의 동시 변화를 비교할 수 없습니다."
    else:
        latest = max(overlap)
        year, month = map(int, latest.split("-"))
        prior = f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"
        previous_year = f"{year - 1}-{month:02d}"
        previous_prior = f"{year - 2}-12" if month == 1 else f"{year - 1}-{month - 1:02d}"
        findings = []
        for series, title in _PASS_THROUGH_SERIES.items():
            values = monthly.get(series, {})
            if latest not in values:
                continue
            value = values[latest]
            if series == "DCOILWTICO" or series in _PRICE_SURVEYS:
                unit = " USD/배럴" if series == "DCOILWTICO" else "p"
                step = f" (전월 대비 {value - values[prior]:+.2f}{unit})" if prior in values else ""
                findings.append(f"{title} {value:,.2f}{unit}{step}")
            elif base := values.get(previous_year):
                rate = (value / base - 1) * 100
                prior_value, prior_base = values.get(prior), values.get(previous_prior)
                change = round(rate - (prior_value / prior_base - 1) * 100, 2) if prior_value is not None and prior_base else None
                trend = ""
                if change is not None:
                    direction = "확대" if change > 0 else "둔화" if change < 0 else "보합"
                    trend = f" (전월 대비 {change:+.2f}%p, {direction})"
                mom = f"전월비 {(value / prior_value - 1) * 100:+.2f}%" if prior_value else "전월비 자료 없음"
                findings.append(f"{title} 전년동월비 {rate:+.2f}%{trend}, {mom}")
            elif values.get(prior):
                change = (value / values[prior] - 1) * 100
                findings.append(f"{title} 전월비 {change:+.2f}% (전년 동월 자료 없음)")
            else:
                findings.append(f"{title} 전년 동월·전월 비교 자료 없음")
        lead = f"{latest} 공통 관측월 기준으로 " + ", ".join(findings) + "입니다."
    if missing:
        lead += " 답변 생성 시점에 조회하지 못한 계열: " + ", ".join(missing) + "."
    lead += (
        " 일별 WTI는 월 관측일 평균, 지역 제조업 설문은 0 기준 확산지수입니다. "
        "월별 물가·임금의 전년동월비와 비연율 전월비는 기준 기간이 달라 크기를 직접 비교할 수 없습니다."
    )
    lead += " 동행이나 시차만으로 가격·임금 전가의 인과나 전가율을 판단할 수 없습니다."
    return (
        lead + "\n\n일별 WTI는 완료된 월의 관측일 평균 USD/배럴로 맞췄고, PPI·CPI·임금은 월별 원자료에서 "
        "전년동월비와 달력상 직전 월 대비 변화율(MoM)을 계산했습니다. 임금은 민간 근로자 평균 "
        "시간당 명목 임금입니다. 필라델피아 연은의 지역 제조업 "
        "설문은 가격 상승 응답 비중에서 하락 응답 비중을 뺀 확산지수입니다. 0보다 크면 상승 응답이 더 많았다는 뜻입니다. "
        "설문을 전국 기업의 가격 상승률로 읽을 수 없고, 지표별 단위와 비교 기간이 달라 변화 폭을 그대로 대조할 수 없습니다."
    )


def _policy_rate_summary(snapshots):
    def observations(code):
        snapshot = snapshots.get(code, {})
        if snapshot.get("series", code) != code or snapshot.get("frequency", "daily") != "daily":
            return {}
        return {row["date"]: row["value"] for row in snapshot.get("rows", [])
                if row.get("value") is not None and row["date"] <= date.today().isoformat()}

    lower, upper, effective = map(observations, ("DFEDTARL", "DFEDTARU", "DFF"))
    days = sorted(lower.keys() & upper.keys())
    notes = []
    if days and lower[days[-1]] <= upper[days[-1]]:
        day = days[-1]
        notes.append(f"{day} 연준 기준금리 목표 범위는 {lower[day]:.2f}~{upper[day]:.2f}%입니다.")
        if day != max(lower) or day != max(upper):
            notes.append("상·하한의 최신일이 달라 마지막 공통 관측일을 사용했습니다.")
        if len(days) > 1:
            first = days[0]
            notes.append(f"{first} 대비 하한 {lower[day]-lower[first]:+.2f}%p, 상한 {upper[day]-upper[first]:+.2f}%p입니다.")
    else:
        notes.append("동일 관측일의 유효한 상·하한을 확인하지 못해 목표 범위를 표시할 수 없습니다.")
    if effective:
        day = max(effective)
        rate = effective[day]
        notes.append(f"{day} 실효 연방기금금리(DFF)는 {rate:.2f}%입니다.")
        if day in lower and day in upper and lower[day] <= upper[day]:
            location = "안" if lower[day] <= rate <= upper[day] else "밖"
            notes.append(f"같은 날 목표 범위 {location}에 있습니다.")
    else:
        notes.append("일별 실효금리 관측값은 확인하지 못했습니다.")
    notes.append("목표 범위는 정책 기준이고 실효금리는 실제 거래를 반영합니다. 일별 관측일은 서로 다를 수 있으며 FEDFUNDS는 월평균입니다.")
    notes.append(" · ".join(f"[FRED {code}](https://fred.stlouisfed.org/series/{code})"
                            for code in FRED_CHART_SERIES["policy_rate"]))
    return " ".join(notes)


def verified_fred_summary(kind, snapshots):
    if kind == "global_liquidity":
        notes = ["주요 중앙은행 총자산을 유동성 대용 지표로 비교합니다. 각국 통화별 독립 축이며 환산·합산하지 않았습니다."]
        for code, title in FRED_CHART_SERIES[kind].items():
            data = snapshots.get(code, {})
            rows = [r for r in data.get("rows", []) if r.get("value") is not None]
            if not rows:
                notes.append(f"{title}({code}) 조회 불가.")
                continue
            last = rows[-1]
            change = ""
            if len(rows) >= 2 and rows[-2]["value"]:
                change = f" (직전 관측 대비 {(last['value']/rows[-2]['value']-1)*100:+.2f}%)"
            notes.append(f"{title} {last['date']} {last['value']:,.1f} {data.get('unit') or ''}{change}.")
        return " ".join(notes) + " 주간·월간 관측 주기가 달라 변동률은 같은 기간의 순위가 아닙니다."
    if kind == "policy_rate":
        return _policy_rate_summary(snapshots)
    if kind == "cost_pass_through":
        return _cost_pass_through_summary(snapshots)
    findings = [fred_note(series, data) for series, data in snapshots.items()]
    if kind == "inflation_expectations":
        findings.extend([
            "T10YIE에는 인플레이션 위험 및 채권 유동성 요인도 반영됩니다.",
            "필라델피아 연은 SPF의 연도별 4분기/전년 4분기 근원 PCE 설문과 STLPPM은 "
            "대상 물가지수와 예측 기간, 산출 방식이 달라 확률을 직접 비교할 수 없습니다.",
            "[FRED T10YIE](https://fred.stlouisfed.org/series/T10YIE) · "
            "[FRED STLPPM 산출 기준](https://fred.stlouisfed.org/series/STLPPM) · "
            "[필라델피아 연은 SPF 정의](https://www.philadelphiafed.org/surveys-and-data/prcpce)",
        ])
    return " ".join(findings)


async def read_verified_observations(kind, read_tool):
    readers = {
        "liquidity": [(calculate_usd_net_liquidity, {"lookback_weeks": 13})],
        "inflation": [(calculate_monthly_index_changes, {"series_ids": _INFLATION_SERIES, "months": 36})],
        "positioning": [(futures_positioning, {"metal": metal, "weeks": 4})
                        for metal in ("gold", "silver", "copper")],
        "drawdowns": [(kospi_drawdowns, {})],
    }[kind]

    async def observe(tool, arguments):
        try:
            payload = await read_tool(tool.name, lambda: tool.ainvoke(arguments))
        except ResearchCanvasDataError as error:
            payload = {"status": "source_unavailable", "error": str(error)}
        return {"tool": tool.name, "args": arguments, "payload": payload}

    results = await asyncio.gather(*(observe(tool, arguments) for tool, arguments in readers))
    return {f"observation_{index}": result for index, result in enumerate(results, 1)}


def verified_observation_views(kind, observations, make_panel):
    ready = {key: item for key, item in observations.items() if item["payload"].get("status") == "ready"}
    if not ready:
        return []
    key, item = next(iter(ready.items()))
    payload = item["payload"]

    def panel(title, **kwargs):
        return make_panel(type="observation", observation_id=key, title=title, **kwargs)

    if kind == "liquidity":
        panels = []
        if payload.get("changes"):
            panels.append(panel("연준 순유동성 주간 변화와 기여", dataset="changes", plot="contribution", category="date"))
        if payload.get("rows"):
            panels.append(panel("연준 순유동성 관측값", plot="line", category="date", value_fields=["순유동성"]))
        if any(row["기간"] == "13주" for row in payload.get("horizons", [])):
            panels.append(panel("연준 순유동성 누적 기여", dataset="horizons", category="기간", value_fields=[
                "시작일", "종료일", "Fed 기여", "TGA 기여", "RRP 기여", "순유동성 변화",
            ]))
        return panels
    if kind == "inflation":
        if payload.get("latest"):
            return [panel("미국 CPI · 근원 CPI · PCE · 근원 PCE", dataset="rows" if payload["rows"] else "changes",
                          plot="line", category="date")]
        return []
    if kind == "positioning":
        if len(ready) == 1:
            return [
                panel(f"CFTC {item['args']['metal']} 순포지션", category="date", value_fields=list(CATEGORIES)),
                panel("최근 보고일 전주 대비 변화", dataset="changes", category="category", value_fields=["변화"]),
            ]
        return [make_panel(type="comparison", title="금속 선물 순포지션과 전주 대비 변화",
                           observation_ids=list(ready), category="date", value_fields=list(CATEGORIES),
                           change_category="category", change_fields=["변화"])]
    fields = ["drawdownPct", "peakDate", "peakHigh", "troughDate", "troughLow", "points"]
    return [
        panel("코스피 전체 연도별 최대낙폭", category="period", value_fields=fields),
        panel("코스피 최대낙폭 상위 10개 연도", plot="ranking", category="period",
              value_fields=fields, sort_direction="asc", limit=10),
    ]


def _liquidity_summary(payload):
    lead = "FRED 기준 순유동성은 연준 총자산(WALCL)에서 TGA(WDTGAL)와 ON RRP(RRPONTSYD)를 뺀 값입니다."
    horizon = next((row for row in payload.get("horizons", []) if row["기간"] == "13주"), None)
    if not horizon:
        return lead + " 13주 전과 종료일의 공통 관측값이 부족해 누적 기여를 계산하지 못했습니다."
    components = ("Fed 기여", "TGA 기여", "RRP 기여")
    driver = max(components, key=lambda name: abs(horizon[name]))
    contributions = " · ".join(f"{name} {horizon[name]:+,.3f}" for name in components)
    return (
        f"{horizon['시작일']}~{horizon['종료일']} 순유동성 변화는 {horizon['순유동성 변화']:+,.3f}십억 USD입니다. "
        f"절댓값이 가장 큰 항목은 {driver}({horizon[driver]:+,.3f}십억 USD)입니다. "
        f"항목별 기여(십억 USD)는 {contributions}입니다. {lead}"
    )


def _positioning_summary(observations):
    labels = {"gold": "금", "silver": "은", "copper": "구리"}
    findings = []
    for item in observations.values():
        label = labels[item["args"]["metal"]]
        payload = item["payload"]
        rows = payload.get("rows") or []
        if not rows:
            findings.append(f"{label}의 관측값은 확보하지 못했습니다.")
            continue
        change = next((row["변화"] for row in payload["changes"] if row["category"] == "Managed Money"), None)
        coverage = f"{rows[0]['date']}~{rows[-1]['date']} {len(rows)}개 보고일"
        direction = f", 최근 Managed Money 순포지션 전주 대비 {change:+,}계약" if change is not None else ""
        findings.append(f"{label}({coverage}{direction}).")
    return "CFTC Disaggregated Futures Only 기준으로 순포지션은 롱 계약에서 숏 계약을 뺀 값입니다. " + " ".join(findings)


def verified_observation_summary(kind, observations):
    ready = [item["payload"] for item in observations.values() if item["payload"].get("status") == "ready"]
    if not ready:
        return "원자료를 조회하지 못해 요청한 관측값을 확인할 수 없습니다."
    payload = ready[0]
    if kind == "liquidity":
        return _liquidity_summary(payload)
    if kind == "positioning":
        return _positioning_summary(observations)
    if kind == "inflation":
        rates = [
            f"{item['seriesId']} {item['date'][:7]} "
            + (f"{item['yearOverYear']:+.2f}%" if item.get("yearOverYear") is not None else "전년동월비 자료 없음")
            + (f" · 전월비 {item['monthOverMonth']:+.2f}%" if item.get("monthOverMonth") is not None else " · 전월비 자료 없음")
            for item in payload["latest"] if item.get("date")
        ]
        missing = set(_INFLATION_SERIES) - {item["seriesId"] for item in payload["latest"]}
        gap = " 조회 불가 " + ", ".join(sorted(missing)) if missing else ""
        months = payload.get("calendarMonths")
        window = (
            f" 차트와 표는 {months[0]}~{months[-1]}의 {len(months)}개월입니다. "
            "공표 시차나 관측 공백이 있으면 해당 계열의 비교 불가 값만 비워 둡니다."
            if months else ""
        )
        return "FRED 지표별 관측월과 전년동월비, 전월비(비연율)입니다. " + " · ".join(rates) + gap + window
    deepest = payload["top"][0]
    coverage = (
        f"Npay 증권의 {payload['firstDate']}~{payload['asOf']} 일봉에서 최대낙폭을 계산할 수 있는 "
        f"{len(payload['rows'])}개 연도를 확인했습니다."
    )
    if not deepest["peakDate"] or not deepest["troughDate"]:
        return coverage + " 확인된 일봉에서는 고점 이후 하락 구간이 없었습니다."
    return (
        coverage + " 하락률 기준으로 가장 큰 낙폭은 "
        f"{deepest['period']} {deepest['drawdownPct']:.2f}%로, "
        f"{deepest['peakDate']} {deepest['peakHigh']:,.2f}pt에서 "
        f"{deepest['troughDate']} {deepest['troughLow']:,.2f}pt까지 하락했습니다."
    )
