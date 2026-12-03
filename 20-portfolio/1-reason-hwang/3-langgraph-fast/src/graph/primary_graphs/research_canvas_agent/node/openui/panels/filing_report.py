"""Render the verified filing chart separately from model-written interpretation."""

import re
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Annotated

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from graph.shared.prompt_loader import read_prompt

from ....prompts.compose import PromptSelection, compose_prompt
from ..program import literal

_PROMPT = read_prompt(Path(__file__).parents[3] / "prompts" / "filing-brief.md")
_TABLE_REQUEST = re.compile(r"\btable\b|표\s*(?:로|와|과|를|도|및|형태)", re.IGNORECASE)
_OPERATING_RESULT = re.compile(
    r"영업\s*(?:이익|손실|손익)(?!률)|\boperating\s+(?:income|loss|profit)\b",
    re.IGNORECASE,
)


class FilingFinding(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=100)]
    body: Annotated[str, Field(min_length=1, max_length=620)]


class FilingBrief(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=120)]
    lead: Annotated[str, Field(min_length=1, max_length=480)]
    findings: list[FilingFinding] = Field(default_factory=list, max_length=4)
    judgment: Annotated[str, Field(max_length=560)] = ""


async def write_filing_brief(
    model, question: str, payload: dict, selection: PromptSelection
) -> FilingBrief:
    writer = model.with_structured_output(
        FilingBrief, method="function_calling", strict=False
    )
    return FilingBrief.model_validate(
        await writer.ainvoke(
            [
                SystemMessage(
                    content=compose_prompt(
                        _PROMPT, phase="planning", selection=selection
                    )
                ),
                HumanMessage(
                    content=literal({"question": question, "evidence": payload})
                ),
            ]
        )
    )


def _number(value: object) -> bool:
    return type(value) in (int, float) and isfinite(value)


def select_filing_evidence(question: str, observations: dict) -> dict | None:
    by_accession = {
        item["payload"]["filing"]["accession"]: item["payload"]
        for item in observations.values()
        if item["tool"] == "read_filing_report"
    }
    if len(by_accession) == 1:
        return next(iter(by_accession.values()))
    if (
        len(
            {
                (part["filing"]["cik"], part["filing"]["form"])
                for part in by_accession.values()
            }
        )
        != 1
    ):
        return None
    exact = [
        part
        for part in by_accession.values()
        if part["filing"]["reportDate"] in question
    ]
    return exact[0] if len(exact) == 1 else None


def _named_revenue(payload: dict, question: str) -> tuple[str, dict] | None:
    groups: dict[tuple[str, str], dict] = {}
    for row in payload.get("segmentRevenue", []):
        label = row["segment"]
        acronym = "".join(word[0] for word in label.split())
        named = re.search(
            rf"(?<![A-Za-z]){re.escape(label)}s?(?![A-Za-z])", question, re.IGNORECASE
        )
        abbreviated = len(acronym) >= 2 and re.search(
            rf"(?<![A-Za-z]){acronym}(?![A-Za-z])", question
        )
        if not (named or abbreviated) or row["unit"] != payload.get("unit"):
            continue
        groups.setdefault((row["axis"], label), {})[row["periodEnd"]] = row["revenue"]
    if groups:
        (_, label), values = next(iter(groups.items()))
        if all(
            candidate == label and found == values
            for (_, candidate), found in groups.items()
        ):
            return label, values
    return None


def _comparison(
    payload: dict, question: str
) -> tuple[list[str], list[tuple[str, bool, list[float | None]]]]:
    unit = payload.get("unit")
    rows = {row["periodEnd"]: row for row in payload.get("rows", [])}
    dates = sorted(rows)
    if not unit:
        return dates, []
    requested = _named_revenue(payload, question)
    metrics = [("revenue", "매출", 1_000_000)]
    if requested:
        metrics.append(
            ("categoryRevenue", f"{requested[0]} 매출", 1_000_000)
        )
    elif _OPERATING_RESULT.search(question):
        metrics.append(("operatingIncome", "영업손익", 1_000_000))
    else:
        metrics.append(("operatingMarginPct", "영업이익률", 1))
    if not any(_number(row.get("revenue")) for row in rows.values()):
        key, label = (
            ("operatingIncome", "영업이익")
            if any(_number(row.get("operatingIncome")) for row in rows.values())
            else ("netIncome", "순이익")
        )
        metrics = [(key, label, 1_000_000)]

    series = []
    for key, label, divisor in metrics:
        values = (
            requested[1]
            if key == "categoryRevenue" and requested
            else {day: rows[day].get(key) for day in dates}
        )
        data = [
            values[day] / divisor if _number(values.get(day)) else None
            for day in dates
        ]
        if any(value is not None for value in data):
            percent = divisor == 1
            label_unit = "%" if percent else f"백만 {unit}"
            series.append((f"{label} ({label_unit})", percent, data))
    return dates, series


@dataclass(frozen=True)
class FilingPanel:
    title: str
    body: str
    is_narrative: bool = False


def filing_report_blocks(
    payload: dict, brief: FilingBrief | None, question: str
) -> list[FilingPanel]:
    filing = payload["filing"]
    title = brief.title if brief else f"{filing['issuer']} {filing['form']} 실적"
    period = f"{filing['form']} · 결산일 {filing['reportDate']} · 제출일 {filing['filingDate']}"
    dates, series = _comparison(payload, question)
    notes = payload.get("limitations", []) if not series else []
    if brief:
        blocks = [FilingPanel(title, "\n\n".join([period, brief.lead, *notes]), is_narrative=True)]
    else:
        captions = ",".join(f"Caption({literal(note)})" for note in [period, *notes])
        blocks = [FilingPanel(title, captions)]
    if series:
        chart_title = (
            "과거 같은 기간과 실적 비교" if len(dates) > 1 else "공시 기간 실적"
        )
        labels = [label for label, _, _ in series]
        caption = " / ".join(dates) + " · " + " · ".join(labels)
        chart_rows = [
            {"date": day, **{label: values[index] for label, _, values in series}}
            for index, day in enumerate(dates)
        ]
        chart = f'Chart("bar",{literal(chart_rows)},"date",{literal(labels)}'
        if len(labels) > 1:
            chart += f',"number","",false,240,{literal(labels[1:])},false'
            percent_labels = [label for label, percent, _ in series if percent]
            if percent_labels:
                chart += "," + literal({"series": percent_labels, "format": "percent"})
        chart = f"Caption({literal(caption)}),{chart})"
        blocks.append(FilingPanel(chart_title, chart))
        if _TABLE_REQUEST.search(question):
            cells = [
                [label, *(round(value, 2) if value is not None else None for value in values)]
                for label, _, values in series
            ]
            blocks.append(
                FilingPanel("비교 수치", f"Table({literal(['지표', *dates])},{literal(cells)})")
            )
    if brief:
        blocks.extend(FilingPanel(finding.title, finding.body, is_narrative=True) for finding in brief.findings)
        if brief.judgment:
            blocks.append(FilingPanel("판단과 다음 확인 지표", brief.judgment, is_narrative=True))
    source = f"[SEC EDGAR {filing['form']} 원문]({filing['sourceUrl']})"
    blocks.append(FilingPanel("공시 출처", f"Markdown({literal(source)})"))
    return blocks
