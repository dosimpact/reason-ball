"""Sourced educational canvases for oil logistics and hedge fund research."""

from ....tools.research.fundsmith_holdings import (
    FUNDSMITH_FILED,
    FUNDSMITH_FILING,
    FUNDSMITH_HOLDINGS,
    FUNDSMITH_INFORMATION_TABLE,
    FUNDSMITH_PERIOD,
)
from ..program import literal

Stages = list[tuple[list[str], list[str]]]


def _table(columns: list[str], rows: list) -> str:
    return f"Table({literal(columns)},{literal(rows)})"


def _card(title: str, *children: str, soft: bool = False) -> str:
    content = ",".join([f"Title({literal(title)})", *children])
    variant = ',"soft"' if soft else ""
    return f"Card([{content}]{variant})"


def _text(value: str) -> str:
    return f"Text({literal(value)})"


def _caption(value: str) -> str:
    return f"Caption({literal(value)})"


def _sources(*links: tuple[str, str]) -> str:
    markdown = "\n".join(f"- [{name}]({url})" for name, url in links)
    return f'Col([Title("출처"),Markdown({literal(markdown)})])'


OIL_PATHS = (
    (
        "원유 · 배관",
        "success",
        ("유정·집하관", "처리·원유 탱크", "원유 간선", "정유소"),
    ),
    (
        "원유 · 유조선",
        "info",
        ("유정·집하", "저장 탱크·선적 터미널", "유조선", "하역 터미널·저장", "배관·정유소"),
    ),
    (
        "정유 제품",
        "info",
        ("정유소", "펌프·제품관", "제품 터미널", "트럭·주유소 또는 공항"),
    ),
    (
        "천연가스",
        "purple",
        ("가스정·집하관", "가스 처리", "압축기·가스 간선", "발전소·도시가스망"),
    ),
    (
        "천연가스액 (NGL)",
        "warning",
        ("가스 처리", "NGL 혼합물 이송", "분별 시설", "에탄·프로판 등 수요처"),
    ),
)


def _flow_lane(product: str, color: str, stages: tuple[str, ...]) -> str:
    chips = [f"Badge({literal(stage)},{literal(color)})" for stage in stages]
    # Keep an arrow and its destination together when a route wraps.
    nodes = [chips[0], *(f'Row([Text("→"),{chip}],1)' for chip in chips[1:])]
    return _card(
        product, f'Row([{",".join(nodes)}],1,"center","start",true)', soft=True
    )


def oil_industry_overview() -> Stages:
    """Map physical routes, tanker classes and price transmission in order."""
    intro = _card(
        "석유 산업 학습 지도 · 시추부터 소비자물가까지",
        _text(
            "유정에서 나온 원유는 저장과 수송을 거쳐 정유소로 들어갑니다. 정유 제품은 다시 유통망을 지나 소비자에게 도달합니다."
        ),
        "Grid([drilling,transport,refining,retail],4,140,2)",
        soft=True,
    )
    steps = (
        (
            "drilling",
            "탐사·시추",
            "매장층을 찾고 유정을 개발합니다. 생산량과 유정당 비용을 봅니다.",
        ),
        (
            "transport",
            "집하·수송",
            "유전의 물량을 모아 저장시설과 정유소를 연결합니다.",
        ),
        (
            "refining",
            "정유",
            "원유를 분리·전환·혼합해 휘발유, 경유, 항공유 등을 만듭니다.",
        ),
        (
            "retail",
            "유통·소비",
            "터미널에서 출하한 연료가 소비처로 가고, 소매가격에 반영됩니다.",
        ),
    )
    flow_lanes = [_flow_lane(*path) for path in OIL_PATHS]
    lines = _card(
        "배관은 무엇을 어디로 옮기나",
        _caption("화살표는 이동 순서를 표시합니다."),
        f"Col([{','.join(flow_lanes)}],2)",
        _table(
            ["시설", "기능", "운영 시 확인할 항목"],
            [
                ["집하관", "여러 유정의 생산물을 모음", "유체 성상, 집하 거점"],
                [
                    "원유 간선",
                    "저장시설·정유소로 장거리 수송",
                    "펌프, 접속 지점, 처리 용량",
                ],
                [
                    "제품관",
                    "규격별 제품을 터미널로 수송",
                    "분리 배치, 제품 사양, 터미널 재고",
                ],
                [
                    "가스관",
                    "처리된 가스를 압축해 공급",
                    "압력, 압축기, 도시·산업 연결망",
                ],
            ],
        ),
        _text(
            "운송비를 비교할 때에는 수송량, 운송 거리, 예약 용량과 계약의 최소 지급 조건을 함께 확인합니다."
        ),
        _sources(
            (
                "미국 PHMSA · 배관의 기능과 용도",
                "https://www.phmsa.dot.gov/faqs/general-pipeline-faqs",
            ),
            (
                "미국 EIA · 석유와 탄화수소 흐름",
                "https://www.eia.gov/pressroom/presentations/2024-11-13%20EIA-MITei-presentation-final-Joseph-DeCarolis.pdf",
            ),
        ),
    )
    tankers = _card(
        "유조선과 제품선",
        _caption(
            "Scorpio Tankers 2024년 공시의 업계 분류 기준 · DWT는 재화중량톤수입니다. 분류 기관별 범위는 다를 수 있습니다."
        ),
        _table(
            ["선종", "DWT", "주로 나르는 화물", "운항 제약"],
            [
                ["ULCC", "VLCC보다 큰 등급", "대량 원유", "수심·접안 설비"],
                ["VLCC", "200,000 이상", "장거리 원유", "깊은 흘수와 적·양하항 조건"],
                ["Suezmax", "120,000–199,999", "원유", "적재 상태에 따른 통항 제한"],
                ["Aframax", "80,000–119,999", "지역 간 원유", "항만 접근과 환적"],
                [
                    "LR3",
                    "120,000–199,999",
                    "대형 정유 제품 화물",
                    "항만 수심과 탱크 구성",
                ],
                [
                    "LR2",
                    "80,000–119,999",
                    "장거리 정유 제품",
                    "원유 수송 후 세정과 탱크 검사",
                ],
                [
                    "LR1",
                    "60,000–79,999",
                    "중대형 정유 제품 화물",
                    "탱크 구획과 제품 규격",
                ],
                [
                    "MR2",
                    "40,000–59,999",
                    "휘발유·경유·항공유",
                    "화물별 적재 이력과 세정",
                ],
                ["MR1", "27,500–39,999", "지역 간 정유 제품", "항만과 화물 크기"],
                [
                    "Handy",
                    "10,000–27,499",
                    "소형 항만·연안 배송",
                    "선박 규모와 운항 거리",
                ],
                [
                    "셔틀탱커",
                    "해상 생산시설에서 하역",
                    "해상 생산 원유",
                    "위치 유지와 해상 하역 설비",
                ],
                [
                    "가스·케미컬 운반선",
                    "화물별 전용 설계",
                    "LPG·LNG·액체 화학제품",
                    "압력·냉각·탱크 재질",
                ],
            ],
        ),
        _text(
            "수송 능력은 선박의 크기뿐 아니라 항차에 드는 시간에도 좌우됩니다. 같은 양을 더 멀리 운반하면 선박이 더 오래 묶입니다."
        ),
        _sources(
            (
                "Scorpio Tankers · 2024년 20-F",
                "https://www.sec.gov/Archives/edgar/data/1483934/000148393425000021/stng-20241231.htm",
            ),
            (
                "미국 EIA · AFRA 유조선 분류",
                "https://www.eia.gov/todayinenergy/detail.php?id=17991",
            ),
        ),
    )
    prices = _card(
        "유가 변동은 어떻게 소비자물가에 반영되나",
        _text(
            "원유는 정유 원가 중 하나입니다. 정유 설비 가동률, 제품 재고, 유통 비용, 세금이 더해져 지역별 소매가격이 달라집니다."
        ),
        _table(
            ["관찰 단계", "확인할 지표", "해석"],
            [
                [
                    "원유",
                    "Brent·WTI, 생산·재고",
                    "공급 차질과 원유 조달 비용을 확인합니다.",
                ],
                [
                    "정유",
                    "휘발유·경유 크랙 스프레드",
                    "제품 도매가격과 원유가격 격차로 정유 수급을 가늠합니다.",
                ],
                [
                    "소매",
                    "주유소 휘발유 가격",
                    "제조·수송·유통 비용과 세금을 함께 반영합니다.",
                ],
                [
                    "CPI",
                    "미국 BLS 자동차 연료 지수",
                    "연료 가격은 해당 지수에 직접 반영되고, 운송비를 통해 다른 품목에도 영향을 줄 수 있습니다.",
                ],
            ],
        ),
        _sources(
            (
                "미국 EIA · 원유 가격 결정 요인",
                "https://www.eia.gov/finance/markets/crudeoil/",
            ),
            (
                "미국 EIA · 석유제품 가격과 크랙 스프레드",
                "https://www.eia.gov/finance/markets/products/prices.php",
            ),
            (
                "미국 BLS · 자동차 연료 CPI 산정",
                "https://www.bls.gov/cpi/factsheets/motor-fuel.htm",
            ),
        ),
    )
    return [
        (
            ["oilOverview"],
            [f"oilOverview = {intro}"]
            + [
                f"{name} = {_card(title, _caption(body))}"
                for name, title, body in steps
            ],
        ),
        (["oilPipelines"], [f"oilPipelines = {lines}"]),
        (["oilTankers"], [f"oilTankers = {tankers}"]),
        (["oilPrices"], [f"oilPrices = {prices}"]),
    ]


def holdings_summary(holdings, period, filed, filing):
    """Format one reporting currency and scale directly from the plotted snapshot."""
    ranked = sorted(holdings, key=lambda row: row[3], reverse=True)
    total = sum(row[3] for row in ranked)
    if total <= 0:
        raise ValueError("공시 보유가치 합계를 확인할 수 없습니다.")
    leaders = "\n".join(
        f"| {ticker} | {value:,} | {value / total:.2%} |"
        for ticker, _, _, value in ranked[:5]
    )
    return (
        f"[13F 신고서]({filing}) · 보유 기준일 {period} · 제출일 {filed}\n\n"
        f"신고 대상 {len(ranked)}개 항목의 합계는 **USD {total:,}**입니다. "
        "전체 운용자산이나 분기 이후 수익률을 뜻하지 않습니다.\n\n"
        "| 종목 | 보유가치 (USD) | 신고액 비중 |\n|---|---:|---:|\n" + leaders
    )


def investment_summary():
    return (
        "Tiger Cub은 Tiger Management 출신 운용자의 계보로, 운용사별 투자 대상과 전략이 다릅니다. "
        "퀄리티 투자는 기업의 자본수익성과 경쟁우위를 분석해 적정 가격에 매수하고 장기 보유하는 접근입니다. "
        "두 관점은 기업 분석을 중시한다는 점에서 겹칠 수 있습니다.\n\n"
        + holdings_summary(FUNDSMITH_HOLDINGS, FUNDSMITH_PERIOD, FUNDSMITH_FILED, FUNDSMITH_FILING)
    )


def _fundsmith_portfolio() -> list[str]:
    holdings = sorted(FUNDSMITH_HOLDINGS, key=lambda row: row[3], reverse=True)
    total = sum(value for _, _, _, value in holdings)
    concentration = sum(value for _, _, _, value in holdings[:10]) / total
    stats = (
        ("분기 말 공시 보유액", f"${total / 1_000_000_000:.2f}B", f"USD {total:,}"),
        ("보유 항목 수", str(len(holdings)), "Form 13F 정보표 행 수"),
        ("분기 말 이후 수익률", "산출 불가", "13F에 수익률 미공시"),
        (
            "상위 10개 비중",
            f"{concentration:.1%}",
            "상위 10행 공시가치 ÷ 전체 공시가치",
        ),
    )
    metrics = ",".join(
        _card(value, _caption(label), _caption(note), soft=True)
        for label, value, note in stats
    )
    treemap_items = [
        {"label": ticker, "value": value / total * 100}
        for ticker, _, _, value in holdings
    ]
    top_holdings = [
        [ticker, issuer, f"{value:,}", f"{value / total:.2%}"]
        for ticker, issuer, _, value in holdings[:10]
    ]
    card = _card(
        "Fundsmith LLP · 거장 포트폴리오",
        _caption(
            f"Form 13F-HR 고정 스냅샷 · 보유 기준일 {FUNDSMITH_PERIOD} · 접수일 {FUNDSMITH_FILED}"
        ),
        f"Grid([{metrics}],4,145,2)",
        "fundsmithTreemap",
        _caption("타일 면적은 SEC에 신고한 보유가치 비중(%)에 비례합니다."),
        "fundsmithTopHoldings",
        _text(
            "13F는 보고 대상 증권의 분기 말 보유 내역만 포함합니다. Fundsmith Equity Fund의 전체 자산과 운용 성과를 보려면 개별 펀드 보고서를 확인하세요."
        ),
        _sources(
            ("SEC EDGAR · Fundsmith LLP 신고서", FUNDSMITH_FILING),
            ("SEC EDGAR · Fundsmith LLP 보유종목 정보표", FUNDSMITH_INFORMATION_TABLE),
            (
                "SEC · Form 13F 안내",
                "https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f",
            ),
        ),
    )
    return [
        f"fundsmithPortfolio = {card}",
        f'fundsmithTreemap = Treemap("Fundsmith 공시 보유 구성",{literal(treemap_items)},"%")',
        "fundsmithTopHoldings = "
        + _card(
            "상위 10개 공시 보유 종목",
            _table(["티커", "공시 발행사", "보유가치 (USD)", "비중"], top_holdings),
        ),
    ]


def tiger_cub_overview() -> Stages:
    """Compare quality investing with Tiger-rooted fundamental managers."""
    quality = _card(
        "퀄리티 거장 · Terry Smith",
        _text(
            "Fundsmith의 투자 과정은 우량 기업 발굴, 매수 가격 검토, 장기 보유의 세 단계입니다."
        ),
        _table(
            ["질문", "검토 항목"],
            [
                [
                    "사업이 자본비용 이상을 벌고 있는가?",
                    "투하자본수익률, 잉여현금흐름, 경쟁우위",
                ],
                [
                    "재투자로 높은 수익률을 이어갈 수 있는가?",
                    "재투자 여력, 가격결정력, 고객 유지율",
                ],
                ["기대가 이미 가격에 반영됐는가?", "잉여현금흐름 수익률과 성장 가정"],
                ["장기 보유 근거가 약해졌는가?", "현금 전환율, 부채, 경쟁 구조의 변화"],
            ],
        ),
        _sources(
            (
                "Fundsmith · 2023년 주주 서한",
                "https://www.fundsmith.co.uk/media/31plodnq/2023-fef-annual-letter-to-shareholders.pdf",
            )
        ),
    )
    managers = _card(
        "Tiger Cub · Tiger Management 출신 운용사",
        _text(
            "Julian Robertson이 공동 설립한 Tiger Management에서 기업을 조사하고 투자했던 여러 운용자가 독립 운용사를 세웠습니다."
        ),
        _table(
            ["설립자", "운용사", "공개 자료에서 보는 리서치 관점"],
            [
                [
                    "Chase Coleman",
                    "Tiger Global",
                    "상장 성장주와 비상장 혁신 기업 연구",
                ],
                ["Philippe Laffont", "Coatue", "기술과 혁신 관련 상장·비상장 투자"],
                [
                    "Andreas Halvorsen",
                    "Viking Global",
                    "장기 기업 분석과 포트폴리오 위험 관리",
                ],
                [
                    "Steve Mandel",
                    "Lone Pine Capital",
                    "기업이 제품·유통·사업모델을 바꾸는 방식",
                ],
            ],
        ),
        _text(
            "운용사를 비교할 때에는 동일한 분기 말의 13F를 사용합니다. 공매도, 현금, 보고 대상에 포함되지 않는 비상장 자산은 각 운용사의 별도 자료가 필요합니다."
        ),
        _sources(
            (
                "FIA · Julian Robertson",
                "https://www.fia.org/hall-fame/articles/julian-h-robertson-jr",
            ),
            (
                "Tiger Global · Chase Coleman",
                "https://www.tigerglobal.com/chase-coleman",
            ),
            ("Coatue · Philippe Laffont", "https://www.coatue.com/ctek/why-ctek"),
            (
                "Viking Global · Andreas Halvorsen",
                "https://vikingglobal.com/ourteams/andreas-halvorsen/",
            ),
            (
                "Lone Pine Capital · Steve Mandel",
                "https://www.lonepinecapital.com/team/steve-mandel/",
            ),
            (
                "Lone Pine Capital · 투자 접근법",
                "https://www.lonepinecapital.com/approach/",
            ),
        ),
    )
    comparison = _table(
        ["비교 기준", "Tiger Cub 공개 사례", "Fundsmith의 퀄리티 원칙"],
        [
            ["공통 출발점", "기업과 사업모델을 직접 조사", "기업의 수익성·경쟁우위·재투자를 조사"],
            ["투자 대상", "운용사별로 상장 성장주, 비상장 혁신 기업, 장기 기업 분석 등 강조점이 다름", "수익성과 현금창출력이 높은 기업을 합리적 가격에 매수"],
            ["운용 기준", "운용사별 전략·위험 관리와 보유 기간을 각 자료에서 확인", "장기 보유를 전제로 가격과 사업의 질을 검토"],
        ],
    )
    return [
        (
            ["investmentFranchise"],
            [
                '$franchiseView = "quality"',
                'investmentFranchise = Card([Title("펀더멘탈 헤지펀드 프랜차이즈 · Tiger Cub"),investmentComparison,franchiseTabs,franchiseContent],"soft")',
                f"investmentComparison = {comparison}",
                'franchiseTabs = SegmentedControl($franchiseView,[{value:"quality",label:"퀄리티 거장"},{value:"tiger",label:"Tiger Cub"}])',
                "franchiseContent = franchiseViews[$franchiseView]",
                "franchiseViews = {quality:qualityInvestor,tiger:tigerManagers}",
                f"qualityInvestor = {quality}",
                f"tigerManagers = {managers}",
            ],
        ),
        (["fundsmithPortfolio"], _fundsmith_portfolio()),
    ]
