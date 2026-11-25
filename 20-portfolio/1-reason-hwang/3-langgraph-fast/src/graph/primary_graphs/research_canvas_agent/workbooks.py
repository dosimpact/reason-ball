"""Select a reference workbook on a new canvas and compose its editable sections."""

import re
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Literal

from .industry_programs import oil_industry_overview, tiger_cub_overview
from .kospi_mdd import kospi_overview
from .market_programs import business_cycle, metal_positions, volume_levels

Workbook = Literal["liquidity", "volume", "positions", "oil", "tiger", "cycle", "mdd"]


METHOD_DESCRIPTIONS: dict[Workbook, str] = {
    "liquidity": "정책 유동성과 변화 기여도, 금융 여건, 자산 간 금리·수익률 지표, 역외 달러 신용을 비교할 수 있습니다. 지표마다 공표 주기가 달라 각 블록에 표시한 기준일을 따릅니다.",
    "volume": "선택 기간의 가격·거래량을 기준으로 거래가 집중된 지지·저항 구간을 비교할 수 있습니다.",
    "positions": "COMEX 금·은·구리별로 최근 네 주간의 CFTC 참여자 순포지션과 전주 대비 변화를 확인할 수 있습니다.",
    "oil": "원유가 생산지에서 정유·유통을 거쳐 소비자에게 도달하는 과정과 비용이 전달되는 경로를 정리했습니다.",
    "tiger": "Tiger Cub 투자자와 퀄리티 투자 원칙을 비교하고, Fundsmith의 보유 내역은 표시된 13F 공시 시점으로 구분했습니다.",
    "cycle": "미국 OECD CLI의 월별 수준과 방향을 비교하고 주문·신용·고용에 대한 판단을 기록할 수 있습니다.",
    "mdd": "코스피 연도별 고점에서 이후 저점까지의 낙폭을 비교하고, 낙폭이 컸던 해와 해당 날짜를 확인할 수 있습니다.",
}


async def workbook_stages(
    name: Workbook,
    question: str,
    ticker: str | None,
    *,
    extended_charts: bool,
    read_tool: Callable[[str, Callable[[], Awaitable[dict]]], Awaitable[dict]],
):
    if name == "liquidity":
        from domains.research_canvas.liquidity import load_liquidity_sources

        from .liquidity_program import liquidity_stages

        today = date.today()
        sources = await read_tool(
            "글로벌 유동성 데이터 조회", lambda: load_liquidity_sources(today)
        )
        return liquidity_stages(sources, today, extended_charts=extended_charts)
    if name == "volume":
        symbol = re.search(r"\b(?:\d{6}\.(?:KS|KQ)|[A-Z]{1,5})\b", question)
        return volume_levels(ticker or (symbol[0] if symbol else "005930.KS"))
    builders = {
        "positions": metal_positions,
        "cycle": business_cycle,
        "oil": oil_industry_overview,
        "tiger": tiger_cub_overview,
        "mdd": kospi_overview,
    }
    return builders[name]()
