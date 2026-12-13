"""One valuation tool shared by the research loop and the CLI's MCP surface."""

from typing import Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas.valuation import METHODS, ValuationRequest, value_scenario


class ValuationInput(ValuationRequest):
    basis: Literal["hypothetical", "user", "mixed"] = "hypothetical"
    source_note: str | None = Field(default=None, max_length=500)


@tool(args_schema=ValuationInput)
def calculate_valuation(**kwargs) -> dict:
    """Calculate a valuation scenario with sensitivity. Use percent points (10 = 10%).
    Required: method, discount_pct (> terminal_growth_pct), terminal_growth_pct except for RIM zero mode.
    terminal_mode defaults to standard. If future residual income vanishes after the forecast horizon,
    use rim with terminal_mode=zero and omit terminal_growth_pct. For Index DCF with constant total
    shareholder payout, use terminal_mode=fixed_payout and omit roe_pct. Keep terminal_growth_pct.
    years defaults to 5. All amounts and shares in individual units, not millions.
    index_dcf: eps (index points), growth_pct, payout_pct (dividends plus net buybacks), roe_pct.
    fcff_dcf: positive annual fcff, net_debt (debt minus cash), shares, growth_pct, WACC as discount.
    fcff_recovery: revenue, growth_pct (sales), starting_margin_pct (can be negative),
        target_margin_pct (positive), net_debt, shares and WACC. Optional price for implied final margin.
    reverse_dcf: same as fcff_dcf but price per share instead of growth_pct, solve annual FCFF growth.
    rim: book_per_share, roe_pct, payout_pct (dividends). ddm: dividend_per_share (annual), growth_pct.
    For constant-growth DDM use the same growth_pct and terminal_growth_pct. Submit the actual
    assumptions even if divergent. Explain the invalid result without a price or replacement inputs.
    For equity models use cost of equity. Set basis=user for user inputs, mixed for sourced base
    figures with assumptions (source_note must identify the inputs, sources and dates).
    Otherwise use hypothetical. Use the returned observationId for an editable observation panel.
    """
    request = ValuationInput.model_validate(kwargs)
    if request.basis == "mixed" and not (request.source_note or "").strip():
        return {"status": "invalid", "error": "출처를 사용한 기초값, 기준일과 출처를 입력하세요."}
    scenario = ValuationRequest.model_validate(request.model_dump(exclude={"basis", "source_note"}))
    basis = {"user": "사용자 입력", "mixed": "출처가 명시된 기초값과 가정", "hypothetical": "가상 가정"}
    source = basis[request.basis]
    if request.source_note:
        source += " · " + " ".join(request.source_note.split())
    return {
        **value_scenario(scenario), "title": METHODS[request.method][0],
        "inputs": scenario.model_dump(exclude_none=True), "source": source,
        "evidenceKind": "valuation_scenario",
    }
