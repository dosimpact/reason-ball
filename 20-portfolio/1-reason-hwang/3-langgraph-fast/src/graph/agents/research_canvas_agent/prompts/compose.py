"""Select and compose scoped Research Canvas instructions."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from graph.shared.prompt_loader import read_prompt

Profile = Literal["general", "filings", "macro", "valuation"]
Scope = Literal["broad", "focused"]
Phase = Literal["research", "planning"]

_PROFILE_DIR = Path(__file__).with_name("profiles")
_GUIDES = {
    (phase, profile): read_prompt(_PROFILE_DIR / f"{profile}.{phase}.md")
    for phase in ("research", "planning")
    for profile in ("filings", "macro", "valuation")
}
_FILING_TERMS = re.compile(
    r"(?<![A-Za-z0-9])(?:sec|edgar|dart|10-[kq]|20-f|6-k|8-k|13f|i?xbrl)"
    r"(?![A-Za-z0-9])|\b(?:filings?|fiscal|"
    r"(?:annual|quarterly|earnings|business)\s+reports?|"
    r"earnings (?:release|results|call)|financial statements?|"
    r"(?:annual|quarterly)\s+(?:revenue|earnings|results|net income)|"
    r"operating margin|company (?:profile|overview|introduction|analysis)|business analysis|"
    r"suppliers?|supply[- ]chain|customer concentration|major customers?|key customers?|"
    r"introduce\s+[\w.-]+)\b|"
    r"공시|공급업체|공급사|고객사|거래\s*관계|공급망.{0,14}(?:의존|위험)|"
    r"(?:사업|반기|분기)\s*보고서|재무\s*제표|회계\s*(?:분기|연도)|"
    r"실적|분기.{0,10}(?:매출|이익|eps)|영업\s*이익률|기업\s*(?:개요|소개|분석)|"
    r"회사\s*(?:개요|소개|분석)|주요\s*사업|비즈니스\s*모델|에\s*(?:대해|대한).{0,20}소개",
    re.IGNORECASE,
)
_MACRO_TERMS = re.compile(
    r"\b(?:fred|cpi\w*|pce\w*|ppi\w*|oecd|inflation|macroeconomic|"
    r"fed(?:eral reserve)?|monetary policy|(?:net|global|offshore) liquidity|"
    r"gdp|unemployment|business cycle|yield curve|treasury yields?|offshore (?:usd|dollar) credit|"
    r"buffett\s*indicator|market\s*cap(?:italization)?\s*(?:to|/)\s*gdp)\b|"
    r"인플레이션|물가|거시\s*경제|유동성|경기\s*선행|연준|통화\s*정책|"
    r"금리|국채\s*수익률|실업률|해외\s*달러\s*신용|"
    r"버핏\s*지수|시가총액.{0,16}(?:gdp|국내총생산)|z[-_ ]?score|표준화\s*점수",
    re.IGNORECASE,
)
_VALUATION_TERMS = re.compile(
    r"현금흐름.{0,30}(?:질|비교|반증)|(?:FCF|ROE|자사주|설비투자).{0,45}(?:가설|반증|정상화|과대|지속|비교)|"
    r"\b(?:valuation|dcf|fcff|rim(?![a-z])|ddm|residual income|dividend discount|discounted cash flow|wacc|ev/ebitda|p/e|"
    r"target (?:price|multiple)|implied eps|(?:ttm|ntm)\s+per|"
    r"per\s*(?:을|를|은|이|가|과|와|의|[0-9]))|"
    r"잔여이익|초과이익모형|배당할인|밸류에이션|가치\s*평가|내재\s*가치|적정\s*(?:주가|가치)|목표\s*(?:주가|per)|"
    r"역산\s*(?:eps|주당\s*순이익)|민감도\s*분석",
    re.IGNORECASE,
)
_REPORTED_EARNINGS = re.compile(
    r"\b(?:ttm|reported eps|reported earnings|reported financials)\b|"
    r"보고된|공시",
    re.IGNORECASE,
)
_BROAD_TERMS = re.compile(
    r"\b(?:summari[sz]e|summary|overview|introduction|introduce|report|"
    r"analyse|analyze|analysis|review|assessment|dashboard|drivers|outlook|risks)\b|"
    r"요약|정리해|개요|소개|분석|검토|대시보드|브리핑|모니터|전망|"
    r"동향|현황|핵심|주요\s*사업|보고서|리스크|위험\s*요인",
    re.IGNORECASE,
)
_NARROW_TERMS = re.compile(
    r"\b(?:table|chart|plot|graph|trend|metric|compare)\b|"
    r"표로|차트|그래프|수치|추이|비교|계산|얼마",
    re.IGNORECASE,
)
_EXPLICIT_FOCUS = re.compile(
    r"\b(?:only|just)\b|만\s*(?:알려|보여|표시|그려|정리|비교|계산|요약)",
    re.IGNORECASE,
)
_BUSINESS_REPORT_TERMS = re.compile(
    r"\b(?:overview|introduction|introduce|dashboard|drivers|outlook|risks|(?:company|business) analysis)\b|"
    r"(?:회사|기업)\s*분석|개요|소개|대시보드|브리핑|모니터|전망|핵심|주요\s*사업|리스크|위험\s*요인",
    re.IGNORECASE,
)
_SUMMARY_TERMS = re.compile(r"요약|\b(?:summari[sz]e|summary)\b", re.IGNORECASE)


@dataclass(frozen=True)
class PromptSelection:
    """Domain guides and request scope shared by research and planning."""

    primary: Profile
    scope: Scope
    supporting: tuple[Profile, ...] = ()


_GRAPH_SOURCE = re.compile(
    r"(?<![A-Za-z0-9])i?xbrl(?![A-Za-z0-9])|knowledge graph|graph\s*(?:db|database)|"
    r"(?:sec|10-[kq]|공시|모델링)\s*(?:공시\s*)?(?:지식\s*)?그래프(?:에서|로|를?\s*(?:검색|조회|기반))|"
    r"(?:from|in|using|search|query)\s+(?:the\s+)?(?:sec|10-[kq]|filing)\s+graph",
    re.IGNORECASE,
)


def focused_sec_graph(question: str, selection: PromptSelection) -> bool:
    return (
        selection.primary == "filings" and selection.scope == "focused" and not selection.supporting
        and bool(_GRAPH_SOURCE.search(question))
        and not re.search(r"원문\s*보고서.{0,12}요약|보고서.{0,8}(?:요약|개요)|"
                          r"(?:filing|annual report)\s+(?:summary|overview)|fundsmith|13f", question, re.I)
    )


def select_prompt_profiles(question: str) -> PromptSelection:
    """Select domain guidance from the latest user request."""
    filings = bool(_FILING_TERMS.search(question))
    macro = bool(_MACRO_TERMS.search(question))
    scope: Scope = "focused"
    if (
        not _EXPLICIT_FOCUS.search(question)
        and _BROAD_TERMS.search(question)
        and (
            not _NARROW_TERMS.search(question)
            or _BUSINESS_REPORT_TERMS.search(question)
            or (filings and _SUMMARY_TERMS.search(question))
        )
    ):
        scope = "broad"

    if _VALUATION_TERMS.search(question):
        supporting: tuple[Profile, ...] = (
            ("filings",) if filings or _REPORTED_EARNINGS.search(question) else ()
        )
        return PromptSelection("valuation", scope, supporting)
    if filings:
        return PromptSelection("filings", scope, ("macro",) if macro else ())
    if macro:
        return PromptSelection("macro", scope)
    return PromptSelection("general", scope)


def compose_prompt(base: str, *, phase: Phase, selection: PromptSelection) -> str:
    """Append primary and supporting guidance in a stable order."""
    if selection.primary == "general":
        return base

    sections = [
        base,
        (
            f"Selected request guidance: primary={selection.primary}; scope={selection.scope}. "
            "Use supporting guidance only for evidence required by the primary analysis."
        ),
        _GUIDES[phase, selection.primary],
        *(_GUIDES[phase, profile] for profile in selection.supporting),
    ]
    return "\n\n".join(sections)
