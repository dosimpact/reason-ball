"""Fixed OpenUI templates that the research agent can stage by ID."""

from typing import Literal

from .openui.panels.industry_programs import oil_industry_overview, tiger_cub_overview
from .openui.panels.market_programs import business_cycle, volume_levels
from .openui.starter_examples import STARTER_DEFINITIONS, sample_valuation_panel

CanvasTemplateId = Literal[
    "sample-financials",
    "sample-prices",
    "technical-analysis",
    "source-observations",
    "field-notes",
    "volume-levels",
    "business-cycle",
    "oil-industry-overview",
    "valuation-waterfall",
    "tiger-cub-overview",
]


def _valuation_waterfall():
    panel = sample_valuation_panel()
    return [([panel.name], [panel.declarations])]


_WORKBOOK_DEFINITIONS = {
    "volume-levels": (
        "삼성전자에서 거래량이 몰린 지지·저항 가격대를 찾고 주봉으로도 확인할 수 있게 해 줘.",
        lambda: volume_levels("005930.KS"),
        "삼성전자의 거래량 가중 지지·저항을 한 패널에 정리했어요. 6개월은 일봉, 1년과 3년은 주봉으로 바꿔 볼 수 있어요.",
    ),
    "business-cycle": (
        "미국 OECD 경기선행지수와 내가 매달 기록하는 경기 판단을 비교할 체크리스트를 만들어 줘.",
        business_cycle,
        "미국 OECD CLI 추이와 같은 관측월의 사용자 경기 판단을 기록할 체크리스트를 추가했어요.",
    ),
    "oil-industry-overview": (
        "원유가 시추 현장에서 정유소와 소비자까지 어떻게 이동하는지 배관과 유조선별로 정리해 줘.",
        oil_industry_overview,
        "유정부터 정유소와 소비처까지 배관·유조선 경로를 출처와 함께 정리했어요.",
    ),
    "valuation-waterfall": (
        "밸류에이션 가정을 바꾸는 폭포 차트를 만들어 줘",
        _valuation_waterfall,
        "가상 장부가치와 ROE 가정을 변경해 평가액을 비교하는 폭포 차트를 추가했어요.",
    ),
    "tiger-cub-overview": (
        "Tiger Cub의 투자 방식과 퀄리티 투자 원칙을 비교하고 Fundsmith의 공시 보유 종목도 보여줘.",
        tiger_cub_overview,
        "Tiger Cub과 퀄리티 투자 원칙을 비교하고 Fundsmith의 기준일이 표시된 13F 스냅샷을 추가했어요.",
    ),
}

STARTER_TEMPLATES = {template_id: example for template_id, (_, example) in STARTER_DEFINITIONS.items()}
WORKBOOK_TEMPLATES = {
    template_id: (builder, answer)
    for template_id, (_, builder, answer) in _WORKBOOK_DEFINITIONS.items()
}
CANVAS_TEMPLATE_QUESTIONS = {
    definition[0]: template_id
    for template_id, definition in {**STARTER_DEFINITIONS, **_WORKBOOK_DEFINITIONS}.items()
}
