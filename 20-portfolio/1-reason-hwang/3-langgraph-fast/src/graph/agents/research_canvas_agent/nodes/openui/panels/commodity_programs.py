"""Build price canvases from identified instruments and observation windows."""

import re

from domains.research_canvas.commodity_prices import COMMODITIES, WTI

from ..program import literal

_WINDOW = re.compile(
    r"최근\s*(\d+)\s*(?:개|거래일|일(?:간|치)?)|"
    r"(?:last|latest|recent)\s+(\d+)\s+(?:common\s+)?(?:observations?|(?:trading\s+)?days?|closes?)",
    re.IGNORECASE,
)
_NON_DAILY = re.compile(
    r"주봉|월봉|주별|월별|weekly|monthly|\b20\d{2}-\d{2}", re.IGNORECASE
)
_NON_PRICE = re.compile(
    r"포지션|보고서|미결제|\bCOT\b|positions?|open interest", re.IGNORECASE
)
_REBASE = re.compile(
    r"(?:첫날|시작일|기준일).{0,15}100|(?:base|rebas\w*|index\w*).{0,15}100",
    re.IGNORECASE,
)


def commodity_request(question: str) -> tuple[list[str], int, bool] | None:
    if _NON_DAILY.search(question) or _NON_PRICE.search(question):
        return None
    codes = [
        code
        for code in COMMODITIES
        if re.search(
            rf"(?<!\w){re.escape(code)}(?![A-Za-z0-9_=])", question, re.IGNORECASE
        )
    ]
    if (
        WTI not in codes
        and re.search(r"(?<![A-Za-z])WTI(?![A-Za-z])", question, re.IGNORECASE)
        and re.search(
            r"현물|\bspot\b|(?<![A-Za-z])EIA(?![A-Za-z])", question, re.IGNORECASE
        )
        and not re.search(
            r"(?<![A-Za-z])FRED(?![A-Za-z])|DCOILWTICO", question, re.IGNORECASE
        )
    ):
        codes.insert(0, WTI)
    if not codes:
        return None
    # Leave prompts with an additional unrecognized futures ticker to general routing.
    if set(re.findall(r"\b[A-Z0-9]+=F\b", question.upper())) - set(codes):
        return None
    window = _WINDOW.search(question)
    count = int(window[1] or window[2]) if window else 20
    if not 2 <= count <= 120:
        return None
    indexed = bool(_REBASE.search(question))
    if len({COMMODITIES[code].unit for code in codes}) > 1 and not indexed:
        return None
    return codes, count, indexed


def commodity_completion(series: list[str], count: int, indexed: bool) -> str:
    title = " · ".join(COMMODITIES[code].label for code in series)
    window = "공통 관측치" if len(series) > 1 else "일별 관측치"
    answer = f"캔버스에 ‘{title}’ 차트와 가격 표를 추가했어요. 최근 {window} {count}개를 조회하도록 구성했어요."
    if indexed:
        answer += " 차트는 첫날을 100으로 환산하고, 표에는 원래 가격과 등락률을 표시해요."
    return answer


def commodity_prices(series: list[str], count: int, indexed: bool):
    instruments = [COMMODITIES[code] for code in series]
    title = " · ".join(item.label for item in instruments)
    basis = "첫 공통 관측일 = 100" if indexed else instruments[0].unit
    window = "공통 관측치" if len(series) > 1 else "일별 관측치"
    caption = f"최신 가용 {window} {count}개 · {basis}"
    links = "\n\n".join(
        f"[{item.label} · {item.provider}]({item.url})" for item in instruments
    )
    return [
        (
            ["commodity"],
            [
                (
                    'commodityData = Query("research_canvas_commodity_prices",'
                    f"{{series:{literal(','.join(series))},count:{count},indexed:{literal(indexed)}}},"
                    "{displayRows:[],displaySummary:[],columns:[],chart:{series:[]}})"
                ),
                (
                    f"commodity = Card([Title({literal(title)}),Caption({literal(caption)}),"
                    "Col([Button(\"데이터 새로고침\",Action([@Run(commodityData)])),commodityPlot,commoditySummary,commodityObservations]),commoditySources])"
                ),
                "commodityPlot = FinancialSeriesChart(commodityData.chart)",
                'commoditySummary = Table(["시계열","단위","첫 날짜","첫 가격","마지막 날짜","마지막 가격","등락률 (%)"],commodityData.displaySummary)',
                'commodityObservations = Col([Title("일별 원래 가격"),Table(commodityData.columns,commodityData.displayRows)])',
                f"commoditySources = Markdown({literal(links)})",
            ],
        )
    ]
