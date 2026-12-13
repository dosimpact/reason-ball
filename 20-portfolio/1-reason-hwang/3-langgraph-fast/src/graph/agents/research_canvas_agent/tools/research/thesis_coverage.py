"""Reconcile issuer count and requested dimensions before accepting a shortcut."""

import asyncio
import json
import re
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from domains.research_canvas.hypothesis import (
    HypothesisInputs,
    HypothesisPeriod,
    assess_inputs,
)
from graph.shared.prompt_loader import read_prompt

from .hypothetical_pair import assess_pair_inputs, multiple_subjects

_REQUIRED = (
    (r"영업(?:활동)?\s*현금|OCF|CFO", "ocf"),
    (r"설비\s*투자|CAPEX", "capex"),
    (r"매출", "revenue"),
    (r"순이익", "net_income"),
    (r"평균\s*총?\s*자산", "avg_assets"),
    (r"평균\s*(?:자기)?자본", "avg_equity"),
    (r"운전\s*자본.{0,10}(?:현금|효과|기여)", "working_capital_ocf_effect"),
)


def missing(question, payload):
    calc = payload.get("calculations", {})
    if multiple_subjects(question) and len(calc.get("firms", {})) != 2:
        return True
    rows = (
        str(payload.get("rows", []))
        .replace("주당순익", "EPS")
        .replace("주당순이익", "EPS")
    )
    for pattern, label in [
        (r"EPS|주당순이익", "EPS"),
        (r"ROA|총자산이익률", "ROA"),
        ("영업현금|OCF", "영업현금"),
        ("설비투자|CAPEX", "설비투자"),
        ("운전자본", "운전자본"),
    ]:
        if (
            re.search(pattern, question, re.IGNORECASE)
            and label.lower() not in rows.lower()
        ):
            return True
    return not payload.get("rows") or "같은 기간에 서로 다른" in str(
        payload.get("notes")
    )


def extract(question, data):
    cases = {}
    numbers = {
        float(n.replace(",", ""))
        for n in re.findall(r"[+-]?\d[\d,]*(?:\.\d+)?", question.replace("−", "-"))
    }
    for firm in data["companies"]:
        name = firm.get("name", "")
        if name not in question or name in cases or len(name) > 35:
            raise ValueError("unverified name")
        for key in ("amount_unit", "shares_unit"):
            if key in firm and firm[key] not in question:
                raise ValueError("unverified units")
        for period in ("prior", "current"):
            fields = firm.get(period, {})
            if any(
                type(v) not in (int, float) or v not in numbers for v in fields.values()
            ):
                raise ValueError("unverified amount")
            if fields.get("working_capital_ocf_effect") is not None and not re.search(
                r"포함|반영|기여", question
            ):
                raise ValueError("unverified cash effect")
            if fields.get("recurring_ocf_adjustment") is not None and not re.search(
                "일회|비반복", question
            ):
                raise ValueError("unverified one-off")
        if not firm.get("current"):
            raise ValueError("no recent observations")
        if any(
            re.search(pattern, question, re.IGNORECASE) and k not in firm["current"]
            for pattern, k in _REQUIRED
        ):
            raise ValueError("incomplete mapping")
        cases[name] = HypothesisInputs.model_validate(
            {
                k: v
                for k, v in firm.items()
                if k in {"amount_unit", "shares_unit", "prior", "current"}
            }
        )
    if len(cases) == 2 and all(cases):
        return assess_pair_inputs(cases)
    if len(cases) == 1 and not multiple_subjects(question):
        return assess_inputs(next(iter(cases.values())), question)
    return None


async def recover(question, payload, model, skills):
    if not missing(question, payload):
        return payload
    try:
        async with asyncio.timeout(14):
            result = await model.ainvoke(
                [
                    SystemMessage(
                        content=read_prompt(
                            Path(__file__).parents[2]
                            / "prompts/profiles/input_recovery.research.md"
                        )
                        + "\nAllowed keys: "
                        + ", ".join(
                            sorted(set(HypothesisPeriod.model_fields) - {"label"})
                        )
                    ),
                    *skills,
                    HumanMessage(content=question),
                ]
            )
            repaired = extract(question, json.loads(result.text))
        if repaired and not missing(question, repaired):
            repaired["notes"].append(
                "원문에서 기간·회사별 입력을 재분류해 계산했습니다. 금액과 주식 수의 단위는 입력 기준입니다."
            )
            return repaired
    except Exception:  # noqa: BLE001 - keep only scoped, verified evidence on model failure
        payload = {**payload, "mappingIncomplete": True}
    if multiple_subjects(question) and not payload.get("calculations", {}).get("firms"):
        return {
            "error": "회사별 기간과 금액을 분리하지 못해 합산하지 않았습니다. 공통값과 각 회사의 전년·올해 입력을 구분해 주세요."
        }
    if payload.get("rows"):
        note = "일부 입력의 기간·단위 또는 계산 근거를 검증하지 못했습니다. 확인된 항목만 비교합니다."
        payload["notes"] = [note, *payload["notes"]]
        payload["summary"] = [note, *payload["summary"]]
    return payload
