"""Guarded evidence reconciliation and scoped revisions of saved assumptions."""

import math
import re
from datetime import date
from urllib.parse import urlsplit

from domains.research_canvas.valuation import ValuationRequest, value_scenario


def audit(company: dict, symbol, cutoff) -> tuple[dict, list[str]]:
    if company["symbol"] != symbol:
        raise ValueError("issuer mismatch")
    valid, warnings = [], []
    for row in company["rows"]:
        start, end, filed = map(
            date.fromisoformat, (row["start"], row["end"], row["filed"])
        )
        if not (
            start < end <= filed <= date.fromisoformat(cutoff)
            and row["links"]
            and all(
                urlsplit(u).scheme == "https"
                and urlsplit(u).hostname in {"www.sec.gov", "data.sec.gov", "sec.gov"}
                for u in row["links"]
            )
            and (not valid or valid[-1]["end"] < row["start"])
            and all(math.isfinite(row[k]) for k in ("cfo", "capex"))
            and row["capex"] >= 0
        ):
            raise ValueError("inconsistent SEC evidence")
        fcf = row["cfo"] - row["capex"]
        margin = 100 * fcf / row["sales"] if row["sales"] and row["sales"] > 0 else None
        if row.get("fcf") != fcf or row.get("margin") != margin:
            warnings.append(
                f"{symbol} {end} · 영업현금·현금 설비투자·매출로 파생값을 재검산해 교정했습니다."
            )
        valid.append(dict(row, fcf=fcf, margin=margin))
    return dict(company, rows=valid), warnings


_RATE = re.compile(
    r"(영구\s*성장률?|매출\s*성장률?|목표\s*마진|할인율|WACC|성장률)(?:을|를|은|는|만)?\s*[:=]?\s*(?:[+-]?[\d.]+\s*%\s*(?:에서|→|->)\s*)?([+-]?\d+(?:\.\d+)?)\s*%(?!\s*(?:p|포인트))",
    re.I,
)


def revise(question, saved):
    matches = list(_RATE.finditer(question))
    if not matches or not saved:
        return None
    if re.search(r"새로운|새 기업|다른 기업|신규|이전 기업 대신", question):
        return None
    changes = {}
    error = "가정 변경 보류 · 대상 시나리오와 각 항목의 변경 후 비율(%)을 하나씩 명시해 주세요."
    if (
        re.search(r"\d", _RATE.sub("", question))
        or re.search(r"올리|높이|인상|내리|낮추|인하", question)
        and not re.search(r"%(?:로|으로)", question)
    ):
        return {"error": error}
    for m in matches:
        label = m[1]
        key = (
            "terminal_growth_pct"
            if "영구" in label
            else "target_margin_pct"
            if "마진" in label
            else "growth_pct"
            if "성장" in label
            else "discount_pct"
        )
        if key in changes:
            return {"error": error}
        changes[key] = float(m[2])
    targets = [s for s in saved if s["method"] in ("fcff_recovery", "fcff_dcf")]
    if not targets:
        return None
    scopes = re.findall("약세|강세|기준안|기준 시나리오|지연|즉시", question)
    if not scopes and ("매출" in question or "target_margin_pct" in changes):
        scopes = ["지연"]
    if scopes:
        targets = [
            s
            for s in targets
            if any(
                (k == "지연" and s["method"] == "fcff_recovery")
                or (k == "즉시" and s["method"] == "fcff_dcf")
                or k[:2] in (s.get("title") or "")
                for k in scopes
            )
        ]
    if not targets or len({(s.get("title"), s["method"]) for s in targets}) != len(
        targets
    ):
        return {"error": error}
    rows, models, notes = [], [], []
    for saved_case in targets:
        old = saved_case.copy()
        title = old.pop("title", None)
        if not changes.keys() <= old.keys():
            return {"error": error}
        try:
            base = value_scenario(ValuationRequest.model_validate(old))
            new = value_scenario(ValuationRequest.model_validate({**old, **changes}))
        except ValueError:
            return {
                "error": "유효 범위를 확인하세요. 할인율은 영구성장률을 초과해야 합니다."
            }
        if new["status"] != "ready" or base["status"] != "ready":
            return {"error": new.get("error") or error}
        name = title or old["method"]
        new.update(
            inputs={**old, **changes},
            title="변경 · " + name,
            source="저장 가정 + 사용자 변경",
        )
        rows.append([name, base["summary"], new["summary"], new["comparison"], []])
        models.append(new)
        notes.append(
            f"{name} · {base['summary']} → {new['summary']}. {new['comparison']} {new['monitor']}"
        )
    return dict(
        title="가정 변경 · 기존 시점과 동일한 기준가",
        models=models,
        notes=notes
        + [
            "원래 시나리오는 비교용으로 보존합니다. 새 시세나 공시 조회 없이 기존 입력을 재계산했습니다."
        ],
        headers=["가정", "변경 전", "변경 후", "가격 판단", "근거"],
        rows=rows,
        sources=[],
        local=True,
    )
