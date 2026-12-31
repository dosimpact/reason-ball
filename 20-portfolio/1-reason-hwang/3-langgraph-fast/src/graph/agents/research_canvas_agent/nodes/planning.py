"""Choose the Research Canvas plan from the question and available evidence."""

from __future__ import annotations

import re
from typing import Literal

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from domains.research_canvas.data import FRED_CATALOG
from domains.technical_analysis.catalog import NAMES

from ..prompts.compose import PromptSelection, compose_prompt, select_prompt_profiles
from ..prompts.planning import PLAN_PROMPT
from ..schemas import PanelPlan, Plan
from .openui.panels.commodity_programs import commodity_request
from .openui.panels.observation_panel import zscore_panel_error, zscore_requested
from .openui.panels.switchable_observation import comparison_available
from .openui.program import literal as _literal
from .plan_views import monthly_index_views, reconcile_views

MARKET_CHART = re.compile(r"차트|그래프|캔들|\b(?:chart|graph|candlesticks?)\b", re.IGNORECASE)
MARKET_PRICE = re.compile(r"주가|가격|일봉|주봉|\b(?:prices?|ohlcv|candlesticks?)\b", re.IGNORECASE)
MARKET_TICKER = re.compile(
    r"\(((?=[A-Z0-9.^=_-]*[A-Z])[A-Z0-9.^=_-]{1,40})\)|"
    r"\b([A-Z][A-Z0-9.^=_-]{0,39})\s+ETF(?![A-Za-z])"
)
MARKET_INDICATOR = re.compile(r"\b(MACD|RSI|ATR)\b", re.IGNORECASE | re.ASCII)
OTHER_MARKET_INDICATOR = re.compile(
    r"\b(?:" + "|".join(name for name in NAMES if name not in {"MACD", "RSI"}) + r")\b",
    re.IGNORECASE | re.ASCII,
)
MARKET_HORIZON = re.compile(
    r"(\d{1,3}|한|두|세)\s*(거래일|개월|달|년|trading\s+days?|months?|years?)", re.IGNORECASE
)
MARKET_COMPLETED_WEEKS = re.compile(r"(\d{1,3})\s*개\s*(?:완료\s*)?주봉")
MARKET_LEADING_TICKER = re.compile(r"^([A-Z]{1,6}(?:[.-][A-Z])?)(?:의)?\s+(?:최근|지난)\s*")
MARKET_BOLLINGER = re.compile(
    r"([A-Z]{1,6})의\s+최근\s+(\d{1,3})\s*거래일\s+일봉과\s+(\d{1,3})\s*일\s+"
    r"볼린저\s*밴드\s*\(표준편차\s*(\d+(?:\.\d+)?)\s*배\)를\s+보여\s*(?:줘|주세요)[.?!]?"
)
COMPANY_INTRODUCTION = re.compile(
    r"(?P<ticker>[A-Z]{1,6}(?:[.-][A-Z])?|\d{6}\.K[SQ])"
    r"(?:에\s*대해(?:서)?|의|을|를)?\s+(?:기업\s*)?(?:소개|개요)"
    r"(?:하는|를\s*담은)?\s*캔버스(?:를)?\s*(?:만들어|생성해)\s*(?:주(?:세)?요|줘)?[.?!]?"
)
COMPANY_FISCAL_INTRODUCTION = re.compile(
    r"(?P<ticker>[A-Z]{1,6}(?:[.-][A-Z])?)의\s+주요\s+사업과\s+최근\s+"
    r"(?:3\s*개|세)\s+회계연도\s+매출\s*(?:·|과)\s*영업이익률을\s+담은\s+"
    r"기업\s+소개\s+캔버스(?:를)?\s*(?:만들어|생성해)\s*(?:주(?:세)?요|줘)?[.?!]?"
)


def _company_introduction_ticker(question: str) -> str | None:
    match = COMPANY_INTRODUCTION.fullmatch(question.strip()) or COMPANY_FISCAL_INTRODUCTION.fullmatch(question.strip())
    return match["ticker"] if match else None


def _market_chart_plan(question: str, ticker: str | None) -> Plan | None:
    """Use typed queries for an unambiguous single-symbol price chart."""
    bands = MARKET_BOLLINGER.fullmatch(question.strip())
    if bands and 2 <= (count := int(bands[2])) <= 200 and 2 <= (period := int(bands[3])) <= 200:
        symbol, multiplier = bands[1], float(bands[4])
        if 0 < multiplier <= 10:
            return Plan(panels=[PanelPlan(
                title=f"{symbol} 최근 {count}거래일 가격과 볼린저 밴드 ({period}일, {multiplier:g}배)",
                type="price", ticker=symbol, interval="1d", count=count,
                indicators=[{"name": "BBANDS", "parameters": {
                    "timeperiod": period, "nbdevup": multiplier, "nbdevdn": multiplier, "matype": 0,
                }}],
            )])
    indicator_names = list(dict.fromkeys(MARKET_INDICATOR.findall(question.upper())))
    leading = MARKET_LEADING_TICKER.match(question.strip())
    implicit_chart = leading and indicator_names and re.search(r"보여\s*(?:줘|주세요)[.?!]?$", question.strip())
    if not (MARKET_CHART.search(question) or implicit_chart) or re.search(
        r"비교|공시|실적|시가총액|사업부|개요|날의|거래량.*(?:상위|가장)|초과|이탈|"
        r"\b(?:compare|versus|filings?|revenue|threshold|breaches?|top.+volume)\b",
        question,
        re.IGNORECASE,
    ):
        return None
    if OTHER_MARKET_INDICATOR.search(question):
        return None
    if not indicator_names and not MARKET_PRICE.search(question):
        return None
    tickers = {match[1] or match[2] for match in MARKET_TICKER.finditer(question)}
    if leading:
        tickers.add(leading[1])
    if len(tickers) > 1:
        return None
    symbol = next(iter(tickers), ticker)
    if not symbol:
        return None
    horizon = MARKET_HORIZON.search(question)
    weeks = MARKET_COMPLETED_WEEKS.search(question)
    if horizon is None and weeks is None and not indicator_names:
        return None
    interval = "1d"
    count = 120
    if weeks:
        interval, count = "1wk", int(weeks[1])
    elif horizon:
        amount = int({"한": "1", "두": "2", "세": "3"}.get(horizon[1], horizon[1]))
        unit = horizon[2].lower()
        if unit == "거래일" or unit.startswith("trading"):
            count = amount
        elif unit in {"개월", "달"} or unit.startswith("month"):
            count = round(amount * 21)
        else:
            interval, count = "1wk", amount * 52

    if re.search(r"주봉|\bweekly\b", question, re.IGNORECASE) and interval == "1d":
        interval, count = "1wk", round(count / 5)
    if interval == "1wk" and re.search(r"일봉|\bdaily\b", question, re.IGNORECASE):
        return None
    if not 2 <= count <= 200:
        return None

    window = f"{count}주" if interval == "1wk" else f"{count}거래일"
    panels = []
    if MARKET_PRICE.search(question):
        panels.append(
            PanelPlan(title=f"{symbol} 최근 {window} 가격", type="price",
                      ticker=symbol, interval=interval, count=count)
        )
    for name in indicator_names:
        if name == "MACD":
            match = re.search(r"\bMACD\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", question, re.IGNORECASE)
            fast, slow, signal = map(int, match.groups()) if match else (12, 26, 9)
            parameters = {"fastperiod": fast, "slowperiod": slow, "signalperiod": signal}
        else:
            match = re.search(rf"(\d+)\s*(?:일|[- ]day)\s*{name}\b|\b{name}\s*\(\s*(\d+)\s*\)", question, re.IGNORECASE | re.ASCII)
            period = int(match[1] or match[2]) if match else 14
            parameters = {"timeperiod": period}
        try:
            panels.append(
                PanelPlan(title=f"{symbol} {name}({','.join(map(str, parameters.values()))})",
                          type="price", ticker=symbol, interval=interval, count=count,
                          indicator_only=True,
                          indicators=[{"name": name, "parameters": parameters}])
            )
        except ValidationError:
            return None
    return Plan(panels=panels)


def _simple_commodity_request(question: str) -> tuple[list[str], int, bool] | None:
    if re.search(r"월평균|주평균|분기|[0-9한두세]+\s*(?:개월|년)|연간|전년|year|months?|monthly", question, re.IGNORECASE):
        return None
    return commodity_request(question)


def _view_errors(plan, observations, question=""):
    issues = []
    for panel in plan.panels:
        if panel.type == "comparison":
            if panel.plot not in ("line", "bar", "table") or not comparison_available(observations, panel):
                issues.append(f"{panel.title}: comparison needs two compatible observations and exact field names.")
        elif panel.type in ("observation", "volume_profile"):
            if panel.type == "observation" and panel.plot == "table" and panel.observation_ids:
                selected = [observations.get(key, {}).get("payload", {}) for key in panel.observation_ids]
                if any(item.get("evidenceKind") == "sec_filing_graph" for item in selected):
                    if panel.dataset != "rows" or any(
                        item.get("evidenceKind") != "sec_filing_graph" or not item.get("rows") for item in selected
                    ):
                        issues.append(f"{panel.title}: choose SEC graph observations with verified rows.")
                    continue
            item = observations.get(panel.observation_id)
            if not item and panel.type == "volume_profile" and panel.ticker:
                continue
            if not item:
                issues.append(f"{panel.title}: select an existing observation_id.")
                continue
            if panel.type == "volume_profile":
                if item["tool"] != "calculate_volume_profile":
                    issues.append(f"{panel.title}: volume_profile requires observed volume levels.")
                continue
            rows = item["payload"].get(panel.dataset, [])
            fields = {k for row in rows for k in row}
            if panel.plot == "composition" and (
                not panel.value_fields or panel.value_fields[0] not in item["payload"].get("additiveFields", {}).get(panel.dataset, [])
            ):
                issues.append(f"{panel.title}: composition requires a source-declared additive measure.")
            if panel.plot in ("selection", "heatmap") and item["tool"] != "kospi_drawdowns":
                issues.append(f"{panel.title}: this interactive view requires the KOSPI drawdown data.")
            if panel.plot in ("ranking", "relationship") and (not panel.category or not panel.value_fields):
                issues.append(f"{panel.title}: select the category and measure or relationship endpoints.")
            if panel.plot == "contribution" and panel.dataset not in item["payload"].get("contributionFields", {}):
                issues.append(f"{panel.title}: use a declared decomposition or choose line/bar/table.")
            if not rows or any(k not in fields for k in [panel.category, *panel.value_fields] if k):
                issues.append(f"{panel.title}: choose fields from the specified evidence dataset.")
            elif zscore_error := zscore_panel_error(panel, item["payload"]):
                issues.append(f"{panel.title}: {zscore_error}")
    if zscore_requested(question) and plan.panels and not any(
        panel.type == "observation" and panel.plot == "line"
        and panel.value_fields == ["zScore"]
        and (item := observations.get(panel.observation_id, {})).get("tool") == "analyze_derived_series"
        and item["payload"].get("fieldUnits", {}).get("zScore") == "σ"
        and sum(row.get("zScore") is not None for row in item["payload"].get(panel.dataset, [])) >= 2
        for panel in plan.panels
    ):
        issues.append("Add a line chart of verified zScore values from analyze_derived_series.")
    return issues


async def _plan_turn(
    model, normalized: dict, observations=None, *, selection: PromptSelection | None = None,
    panel_destination: Literal["canvas", "inline"] | None = None,
) -> Plan:
    selection = selection or select_prompt_profiles(normalized["question"])
    prompt = compose_prompt(PLAN_PROMPT, phase="planning", selection=selection)
    if panel_destination:
        prompt += (
            f"\nThe edit tool has already resolved the action: create new panels for the {panel_destination} destination. "
            "The question field is the instruction for this single creation operation. Return at least one panel "
            "for that instruction. The original request in turnContext and the selected references provide context only. "
            "Do not plan other operations from the request, update existing panels, or return a chat-only answer."
        )

    turn_context = normalized.get("turnContext") or ""
    overview_ticker = _company_introduction_ticker(turn_context)
    annual_evidence = {
        key: item["payload"]["rows"] for key, item in (observations or {}).items()
        if item["payload"].get("evidenceKind") == "annual_company_financials"
        and item["payload"].get("ticker") == overview_ticker.upper()
        and item["payload"].get("rows")
    } if panel_destination == "canvas" and overview_ticker else {}

    def issues_for(plan: Plan) -> list[str]:
        issues = _view_errors(plan, observations or {}, normalized["question"])
        if annual_evidence:
            if not any(panel.type == "prose" for panel in plan.panels):
                issues.append("Add an editable business introduction with its SEC source.")
            annual_panels = [
                panel for panel in plan.panels
                if panel.type == "observation" and panel.observation_id in annual_evidence
                and panel.dataset == "rows" and panel.category == "periodEnd"
            ]
            chart_fields = {
                field for panel in annual_panels if panel.plot in {"bar", "line"} for field in panel.value_fields
            }
            if "revenueBillions" not in chart_fields:
                issues.append("Add a chart of revenueBillions by periodEnd from the verified annual observation.")
            if "operatingIncomeBillions" not in chart_fields and COMPANY_INTRODUCTION.fullmatch(turn_context.strip()) and any(
                row.get("operatingIncomeBillions") is not None
                for rows in annual_evidence.values() for row in rows
            ):
                issues.append("Chart verified operatingIncomeBillions by periodEnd alongside annual revenue.")
            if not any(panel.plot == "table" and {"revenueBillions", "filingUrl"}.issubset(panel.value_fields) for panel in annual_panels):
                issues.append("Add a visible table from the same annual observation with filingUrl.")
        if panel_destination and not plan.panels:
            issues.append("Return at least one new panel for the current creation instruction in question.")
        return issues
    def prepare_plan(raw: dict) -> Plan:
        plan = Plan.model_validate(raw)
        if observations:
            plan.panels = reconcile_views(normalized["question"], plan.panels, observations)
            plan = monthly_index_views(plan, observations, PanelPlan, new_canvas=normalized.get("newCanvas"))
        filing_overview = panel_destination == "canvas" and any(
            item["tool"] == "read_filing_report" for item in (observations or {}).values()
        ) and any(
            item["payload"].get("evidenceKind") == "annual_company_financials"
            for item in (observations or {}).values()
        )
        if (annual_evidence or filing_overview) and any(panel.type == "prose" for panel in plan.panels):
            # Authored prose already interprets both the filing excerpts and the annual observations.
            plan.synthesize_evidence = False
        return plan

    messages = [
        SystemMessage(content=prompt + "\nFRED catalog (ID: description): " + _literal(FRED_CATALOG)),
        HumanMessage(content=_literal(normalized)),
    ]
    planner = model.with_structured_output(
        Plan, method="function_calling", strict=False
    )
    try:
        first = prepare_plan(await planner.ainvoke(messages))
        issues = issues_for(first)
        if not issues:
            return first
        messages.append(HumanMessage(content=_literal({"repair": issues, "plan": first.model_dump(exclude_none=True, mode="json")})))
    except (OutputParserException, ValidationError):
        messages.append(
            HumanMessage(
                content=(
                    "Repair the plan to match the declared schema. Omit optional fields that do not apply, "
                    "use only the panel, source and interval values from the schema, and put FRED IDs in series."
                )
            )
        )
    try:
        repaired = prepare_plan(await planner.ainvoke(messages))
        if not issues_for(repaired):
            return repaired
    except (OutputParserException, ValidationError):
        pass
    if panel_destination:
        raise ValueError("요청한 추가 패널의 구성을 검증하지 못했습니다.")
    if normalized.get("hasProgram"):
        return Plan(explain_canvas=True)
    panels = []
    for key, item in (observations or {}).items():
        payload = item["payload"]
        rows = payload.get("rows") or []
        if not rows or not isinstance(rows[0], dict):
            continue
        basis = payload.get("rankingBasis") or {}
        fields = list(rows[0])[:8]
        category = basis.get("category") or fields[0]
        title = payload.get("title") or normalized["question"]
        panels.append(PanelPlan(type="observation", title=title[:160], observation_id=key,
                                plot="table", category=category, value_fields=[k for k in fields if k != category]))
        if len(panels) >= 4:
            break
    fallback = monthly_index_views(
        Plan(panels=panels, synthesize_evidence=True), observations or {}, PanelPlan,
        new_canvas=normalized.get("newCanvas"),
    )
    if fallback.panels:
        return fallback
    return Plan(answer=normalized.get("researchBrief", "")[:1400] or "조회한 자료로 표시할 항목을 확인하지 못했습니다.")
