"""Bounded evidence and a single writing pass for a fresh, basic company introduction."""

import asyncio
import json
import re
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from domains.research_canvas.data import ResearchCanvasDataError
from graph.shared.prompt_loader import read_prompt

from .openui.panels.sec_fiscal_views import select_overview_quarter
from .planning import COMPANY_INTRODUCTION

_PROMPT = read_prompt(Path(__file__).parents[1] / "prompts" / "basic-overview.md")


def basic_issuer(request):
    if (
        request.contextMode != "auto"
        or request.workbook
        or request.richTextState
        or request.history
        or request.program
        or request.canvas
        or request.blocks
        or request.reference_ids
        or request.quote
        or set(request.skillIds or []) - {"company-overview"}
    ):
        return None
    match = COMPANY_INTRODUCTION.fullmatch(request.question.strip())
    if match and match["ticker"][0].isalpha():
        return match["ticker"]
    return None


class OverviewText(BaseModel):
    business: str = Field(min_length=1, max_length=420)
    risk: str = Field(min_length=1, max_length=360)
    change: str = Field(min_length=1, max_length=360)


def passages(payload, topics):
    """Select original excerpts by section. Never include the entire filing or duplicate passages."""
    found = []
    seen = set()
    for topic, limit in topics.items():
        count = 0
        for item in payload.get("excerpts", []):
            text = " ".join(item.get("text", "").split())
            if not text or text in seen or item.get("topic") != topic:
                continue
            seen.add(text)
            found.append(
                {"section": topic, "item": item.get("itemCode"), "excerpt": text[:660]}
            )
            count += 1
            if count == limit:
                break
    return found


async def run_overview(ticker, model, filing_tool, annual_tool, edit_tool, guard):
    async def invoke(key, tool, args):
        guard._emit_activity(key, tool.name, "running", "확인 중")
        try:
            result = await tool.ainvoke(args)
        except (TimeoutError, ValueError, OSError, ResearchCanvasDataError):
            result = {"status": "unavailable"}
        ok = result.get("status") in ("ready", "staged")
        guard._emit_activity(
            key,
            tool.name,
            "success" if ok else "error",
            "확인 완료" if ok else "미확인",
        )
        return result

    # Each issuer is already serialized by the shared SEC readers.
    for key, tool, args in (
        ("annual_report", filing_tool, {"form": "10-K"}),
        ("quarter_report", filing_tool, {"form": "10-Q"}),
        ("years", annual_tool, {"annual_years": 3}),
    ):
        params = {"ticker": ticker, **args}
        data = await invoke(key, tool, params)
        if data.get("ticker") == ticker and data.get("status") == "ready":
            guard.observations[key] = {
                "tool": tool.name,
                "args": params,
                "payload": data,
            }
    obs = guard.observations
    if not obs:
        return AIMessage(
            content=f"{ticker}의 미국 SEC 공시를 확인하지 못해 기업 소개를 보류했습니다."
        )
    guard.has_evidence = True
    return await write_overview(ticker, model, obs, edit_tool, invoke)


async def write_overview(ticker, model, obs, edit_tool, invoke):
    annual = obs.get("annual_report", {}).get("payload", {})
    quarter = obs.get("quarter_report", {}).get("payload", {})
    years = obs.get("years", {}).get("payload", {})
    latest = select_overview_quarter(ticker, obs)
    compact = {
        "ticker": ticker,
        "issuer": (annual.get("filing") or quarter.get("filing") or {}).get("issuer"),
        "10-K": passages(
            annual,
            {"business": 3, "segments": 1, "riskFactors": 3, "managementDiscussion": 1},
        ),
        "10-Q": passages(
            quarter,
            {"managementDiscussion": 3, "segments": 1, "materialDevelopments": 1},
        )
        if latest
        else [],
    }
    text = None
    if compact["10-K"] or compact["10-Q"]:
        try:
            async with asyncio.timeout(30):
                writer = model.with_structured_output(
                    OverviewText, method="function_calling", strict=False
                )
                text = OverviewText.model_validate(
                    await writer.ainvoke(
                        [
                            SystemMessage(content=_PROMPT),
                            HumanMessage(
                                content=json.dumps(compact, ensure_ascii=False)
                            ),
                        ]
                    )
                )
        except Exception:  # noqa: BLE001 - a synthesis failure must keep the verified tables
            text = None

    def section(field, source):
        if text and compact[source]:
            value = getattr(text, field).strip()
            if value and not re.search(r"https?://|\]\(", value):
                return value
        matching = {
            "business": ("business", "segments"),
            "risk": ("riskFactors",),
            "change": ("managementDiscussion", "materialDevelopments"),
        }
        for passage in compact[source]:
            if passage["section"] in matching[field]:
                snippet = re.split(r"(?<=[.!?])\s+", passage["excerpt"])[0]
                if not re.search(r"https?://|\]\(", snippet):
                    return f"공시 발췌 · {snippet}"
        return "해당 항목의 공시 근거를 확인하지 못했습니다."

    def cite(data):
        filing = data.get("filing")
        if not filing:
            return ""
        return (
            f" [{filing['form']} · {filing['filingDate']} 제출]({filing['sourceUrl']})"
        )

    title = compact["issuer"] or ticker
    business = section("business", "10-K") + cite(annual)
    risk = section("risk", "10-K") + cite(annual)
    change = "연차보고서 이후의 독립 분기 실적은 확인되지 않았습니다."
    if latest:
        row, _ = latest
        values = " · ".join(
            f"{label} {row[key] / 1e6:,.2f}백만 USD"
            for key, label in (
                ("revenue", "매출"),
                ("operatingIncome", "영업이익"),
                ("netIncome", "순이익"),
            )
            if row.get(key) is not None
        )
        change = (
            f"{row['periodEnd']} 종료 분기 · {values}. "
            + section("change", "10-Q")
            + cite(quarter)
        )
    rows = years.get("rows", [])
    trend = "비교 가능한 연간 수치를 확인하지 못했습니다."
    if rows:

        def annual_values(row):
            operating = row.get("operatingIncomeBillions")
            income = f"{operating:,.3f}" if operating is not None else "미확인"
            return f"[{row['periodEnd']}]({row['filingUrl']}) {row['revenueBillions']:,.3f} / {income}"

        trend = (
            f"확인된 {len(rows)}개 회계연도 매출 / 영업이익(십억 {years['unit']}) · "
            + " → ".join(annual_values(r) for r in rows)
        )
    scope = "조회한 SEC 공시 기준입니다. 이후 제출된 자료는 포함되지 않을 수 있습니다."
    body = f"{business}\n\n### 최근 분기\n{change}\n\n### 주요 위험\n{risk}\n\n{scope}"
    obs["basic_overview"] = {
        "tool": "overview_text",
        "payload": {"title": f"{title} ({ticker})", "body": body},
    }
    edit = await invoke(
        "overview_edit",
        edit_tool,
        {"operations": [{"kind": "create", "instruction": "기업 소개와 공시 실적"}]},
    )
    answer = f"**{title} ({ticker})** · {business}\n\n{change}\n\n{trend}\n\n**주요 위험** · {risk}\n\n{scope}"
    if edit.get("status") != "staged":
        answer += "\n\n검증된 내용을 캔버스에 저장하지 못했습니다."
    return AIMessage(content=answer)
