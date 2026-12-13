"""Select Research Canvas prompt guidance using established request patterns."""

from domains.research_canvas.skill_catalog import validate_skill_ids

from ..schemas import Request
from ..tools.research.cash_flow import intent
from ..tools.research.sec_research import is_sec_pilot_turn
from ..tools.research.verified_observations import verified_observation_request
from .canvas_templates import CANVAS_TEMPLATE_QUESTIONS
from .openui.panels.sec_fiscal_views import (
    requested_quarterly_net_income,
    requested_quarterly_revenue,
    requested_ttm_per,
)
from .planning import (
    _company_introduction_ticker,
    _market_chart_plan,
    _simple_commodity_request,
)


def automatic_skill_ids(request: Request) -> list[str]:
    question = request.question.strip()
    if is_sec_pilot_turn(question):
        return ["sec-filing-pilot"]
    if (
        request.program
        or request.blocks
        or request.canvas
        or request.reference_ids
        or request.contextMode == "answer"
    ):
        return []
    if intent(question):
        return ["review-assumptions","compare-scenarios"]
    if not request.history and question in CANVAS_TEMPLATE_QUESTIONS:
        return ["canvas-templates"]
    if (
        requested_quarterly_revenue(question, request.ticker)
        or requested_quarterly_net_income(question, request.ticker)
        or requested_ttm_per(question)
    ):
        return ["quarterly-financials"]
    if _simple_commodity_request(question) or _market_chart_plan(question, request.ticker):
        return ["market-data"]
    observation = verified_observation_request(question)
    if observation in {"wti", "vix", "positioning", "drawdowns"}:
        return ["market-data"]
    if observation:
        return ["macro-data"]
    if _company_introduction_ticker(question):
        return ["company-overview"]
    return []


def active_skill_ids(request: Request) -> list[str]:
    """Keep explicit selection order and apply automatic guidance in the same turn."""
    explicit_ids = request.skillIds or []
    validate_skill_ids(explicit_ids)
    return list(dict.fromkeys((*explicit_ids, *automatic_skill_ids(request))))
