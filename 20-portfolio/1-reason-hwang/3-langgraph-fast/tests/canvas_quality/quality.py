"""Independent reference checks, capture replay and evidence-bound review aggregation."""

import argparse
import hashlib
import itertools
import json
import re
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from evidence_checks import checks_for, source_urls, tables
from reference_checks import independent
from variant_checks import variant_checks

from domains.research_canvas.sec_revenue import revenue_window
from graph.agents.research_canvas_agent.nodes.canvas_templates import (
    CANVAS_TEMPLATE_QUESTIONS,
    CanvasTemplateId,
)
from graph.agents.research_canvas_agent.nodes.planning import _market_chart_plan
from graph.agents.research_canvas_agent.nodes.skill_selection import active_skill_ids
from graph.agents.research_canvas_agent.nodes.turn_execution import (
    _template_panels,
    _valuation_patch,
)
from graph.agents.research_canvas_agent.prompts.compose import select_prompt_profiles
from graph.agents.research_canvas_agent.schemas import Request
from graph.agents.research_canvas_agent.tools.research.cash_flow import bridge, intent
from graph.agents.research_canvas_agent.tools.research.market_rsi import rsi_evidence
from graph.agents.research_canvas_agent.tools.research.valuation import (
    calculate_valuation,
)
from graph.agents.research_canvas_agent.tools.research.verified_observations import (
    verified_observation_request,
)

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parents[2] / "1-fe-host/llm-e2e/test-assets"
REF = json.loads((HERE / "references.json").read_text())
WEIGHTS = {
    "facts": 25,
    "analysis": 25,
    "sources": 15,
    "fulfillment": 15,
    "ux": 15,
    "efficiency": 5,
}
FIRM = {
    "fcff": 100e6,
    "net_debt": 200e6,
    "shares": 100e6,
    "years": 5,
    "discount_pct": 10,
    "terminal_growth_pct": 2,
}
CASES = {
    39: (dict(FIRM, method="fcff_dcf", growth_pct=5), 12.4621189, "USD/주"),
    40: (dict(FIRM, method="reverse_dcf", price=12), 4.2214537, "%"),
    41: (
        {
            "method": "index_dcf",
            "terminal_mode": "fixed_payout",
            "eps": 200,
            "payout_pct": 50,
            "growth_pct": 5,
            "discount_pct": 9,
            "terminal_growth_pct": 3,
        },
        1871.54164,
        "지수 포인트",
    ),
    42: (
        {
            "method": "rim",
            "book_per_share": 100,
            "roe_pct": 12,
            "discount_pct": 10,
            "payout_pct": 50,
            "terminal_mode": "zero",
        },
        108.45336,
        "USD/주",
    ),
    43: (
        {
            "method": "ddm",
            "dividend_per_share": 3,
            "growth_pct": 4,
            "terminal_growth_pct": 4,
            "discount_pct": 10,
        },
        52,
        "USD/주",
    ),
    44: (
        {
            "method": "ddm",
            "dividend_per_share": 3,
            "growth_pct": 10,
            "terminal_growth_pct": 10,
            "discount_pct": 9,
        },
        None,
        None,
    ),
    46: (
        {
            "method": "fcff_dcf",
            "currency": "KRW",
            "fcff": 8e9,
            "net_debt": -1e10,
            "shares": 1e7,
            "growth_pct": 0,
            "terminal_growth_pct": 0,
            "discount_pct": 8,
        },
        11000,
        "KRW/주",
    ),
}
KINDS = {
    14: "policy_rate",
    15: "global_liquidity",
    16: "liquidity",
    19: "inflation",
    20: "cost_pass_through",
    21: "inflation_expectations",
    22: "positioning",
    24: "wti",
    30: "drawdowns",
    31: "vix",
}


def check(condition, description):
    if not condition:
        raise ValueError(description)


def offline(i, question):
    skills = active_skill_ids(Request(question=question))
    profile = select_prompt_profiles(question).primary
    if i in CASES:
        args, expected, unit = CASES[i]
        result = calculate_valuation.invoke(args)
        if expected is None:
            check(result["status"] == "invalid" and not result["rows"], "divergence")
            patch = _valuation_patch(
                {}, {"rejected_ddm": {"tool": "calculate_valuation", "payload": result}}
            )
            check(
                patch
                and "Input(" in patch["program"]
                and "research_canvas_valuation" in patch["program"],
                "editable invalid assumptions",
            )
            return {"gate": "blocked", "editable": True}
        value = result["rows"][0]["value"]
        check(
            abs(value - expected) < 1e-5
            and result["unit"] == unit
            and result["sensitivity"],
            "value/unit/sensitivity",
        )
        patch = _valuation_patch(
            {}, {"x": {"tool": "calculate_valuation", "payload": result}}
        )
        assert patch is not None
        check(
            patch["program"].count('Query("research_canvas_valuation"') == 1,
            "reactive model",
        )
        return {"value": value, "unit": unit}
    if i in (2, 4, 45):
        ref = REF[str(i)]
        if i == 4:
            rows = [r for r in ref["rows"] if r["metric"] == "netIncome"][:4]
            check(
                len(rows) == 4 and len({r["periodEnd"] for r in rows}) == 4,
                "net income",
            )
        else:
            rows, gaps = revenue_window(ref, 8 if i == 2 else 4)
            check(
                not gaps
                and all(
                    abs((r["value"] / r["yoyBaseValue"] - 1) * 100 - r["yoyPct"])
                    <= 0.00501
                    for r in rows
                ),
                "YoY",
            )
        check(
            all(
                r["unit"] == "USD"
                and r["periodEnd"] <= r["filed"]
                and urlsplit(r["filingUrl"]).hostname == "www.sec.gov"
                for r in rows
            ),
            "SEC provenance",
        )
        return {"periods": [r["periodEnd"] for r in rows], "unit": "USD"}
    if i in (10, 47):
        ref = REF[str(i)]
        n = 7 if i == 47 else 14
        x = ref["origin"]["rsiWarmupCloses"] + [b["close"] for b in ref["bars"]]
        changes = [b - a for a, b in itertools.pairwise(x)]

        def smooth(sign):
            v = [max(0, c * sign) for c in changes]
            avg = sum(v[:n]) / n
            for item in v[n:]:
                avg = (avg * (n - 1) + item) / n
            return avg

        gain, loss = smooth(1), smooth(-1)
        result = rsi_evidence(ref, n)
        check(
            result["asOf"] == ref["bars"][-1]["time"]
            and abs(result["value"] - 100 * gain / (gain + loss)) <= 0.00501,
            "Wilder RSI",
        )
        return result
    if i in KINDS:
        check(verified_observation_request(question) == KINDS[i], "observation plan")
    elif question in CANVAS_TEMPLATE_QUESTIONS:
        check(
            _template_panels(
                cast(CanvasTemplateId, CANVAS_TEMPLATE_QUESTIONS[question])
            ),
            "template",
        )
    elif i in (11, 13, 32, 33):
        plan = _market_chart_plan(question, None)
        check(plan and plan.panels[0].count == (52 if i == 11 else 60), "chart window")
        if i == 11:
            assert plan is not None
            bars = REF["11"]["bars"]
            check(
                len(bars) == 52
                and bars[-1]["time"] == "2026-12-07"
                and plan.panels[0].interval == "1wk",
                "weekly",
            )
    elif i in (1, 3, 5, 6, 7, 8, 9):
        check(profile == "filings", "filing profile")
    elif i in (18, 25):
        series = {18: "DGS10", 25: "PCOPPUSDM"}[i]
        from graph.agents.research_canvas_agent.schemas import FredQuery

        check(
            FredQuery(series=series).series == series and series in question,
            "FRED query",
        )
    elif i in (27, 29):
        check(profile == "valuation", "valuation profile")
    elif i in (48, 49, 50, 51, 52, 53):
        check(
            intent(question)
            == {
                48: "value",
                49: "compare",
                50: "bridge",
                51: "eps",
                52: "bridge",
                53: "compare",
            }[i],
            "complex plan",
        )
        if i == 50:
            report = bridge(question)
            assert report is not None
            check(report["rows"][-2][1] == "60", "FCF bridge")
    elif i == 55:
        check(intent(question) == "hypothetical_recovery", "explicit recovery plan")
    elif i == 54:
        result = calculate_valuation.invoke(
            {
                "method": "ddm",
                "dividend_per_share": 2400,
                "discount_pct": 9,
                "growth_pct": 3,
                "terminal_growth_pct": 3,
                "currency": "KRW",
            }
        )
        check(
            abs(result["rows"][0]["value"] - 2400 * 1.03 / (0.09 - 0.03)) < 0.001,
            "DDM units",
        )
    else:
        raise ValueError("no contract")
    return {"skills": skills, "profile": profile}


RUBRIC = {
    "facts": [
        "주요 값과 부호 검산",
        "단위 일치",
        "기간·기준일 일치",
        "가정·실측 구별",
        "채팅과 패널 일치",
    ],
    "analysis": [
        "질문에 맞는 결론",
        "자료와 결론의 연결",
        "비교 또는 계산 근거",
        "한계 또는 적용 범위",
        "반증 또는 단순 조회에 맞는 간결성",
    ],
    "sources": ["근거 식별", "수치와 근거의 연결", "기준 시점 검증"],
    "fulfillment": ["핵심 질문", "세부 조건", "요청 형식"],
    "ux": ["작업본 복원", "표시·조작 확인", "가독성"],
    "efficiency": ["합성 시간 예산", "조회 예산", "오류 없는 실행"],
}


def replay(i, capture, review, sources=None):
    data = json.loads(capture.read_text())
    draft = capture.with_name("draft.json")
    doc = json.loads(draft.read_text()).get("document", {}) if draft.exists() else {}
    program = doc.get("program") or ""
    digest = hashlib.sha256(
        capture.read_bytes() + (draft.read_bytes() if draft.exists() else b"")
    ).hexdigest()
    blocks = data.get("blocks", [])
    links = source_urls(data, doc)
    automatic = checks_for(
        i, doc, data.get("answer") or data.get("chat") or "", REF, CASES
    )
    if i in (18, 21, 24, 25, 30, 31) and "renderedRows" in data:
        expected = sorted(len(rows) for _, rows in tables(program))
        observed = sorted(data["renderedRows"])
        automatic.append(
            {
                "axis": "ux",
                "pass": bool(expected) and expected == observed,
                "evidence": {"stored": expected, "rendered": observed},
            }
        )
        if "lineCharts" in data:
            automatic.append(
                {
                    "axis": "ux",
                    "pass": data["lineCharts"] == program.count('Chart("line"'),
                    "evidence": ["rendered lines", data["lineCharts"]],
                }
            )
    baseline = len(automatic)
    answer = data.get("answer") or data.get("chat") or ""
    automatic.extend(independent(i, doc, answer, sources))
    automatic.extend(variant_checks(i, doc, answer))
    failures = [item["axis"] for item in automatic if item["pass"] is False]
    if data.get("runnerError") or data.get("alerts"):
        failures.append("capture")
    if not blocks:
        failures.append("empty canvas")
    if not data.get("chat") or ("answer" in data and not data["answer"]):
        failures.append("empty conversation")
    if i in CASES and program:
        count = program.count('Query("research_canvas_valuation"')
        if count != 1:
            failures.append("calculator count")
    if (
        i in (2, 4, 45)
        and blocks
        and not any(b.get("tables") for b in blocks)
        and "Table(" not in program
    ):
        failures.append("missing table")
    if any(urlsplit(u).scheme not in {"https", "http"} for u in links):
        failures.append("invalid citation")
    metrics = {
        k: data[k]
        for k in (
            "elapsedMs",
            "toolCalls",
            "modelResponses",
            "inputTokens",
            "outputTokens",
            "tokens",
            "cacheHits",
            "cachedTokens",
        )
        if type(data.get(k)) in (float, int) and data[k] >= 0
    }
    scores = {}
    # Each dimension requires all of its predeclared review decisions, including contrary evidence.
    # Mechanical checks can veto a dimension, never supply missing semantic judgments.

    review = review.get(digest, {})
    reference_hash = hashlib.sha256(
        json.dumps(automatic[baseline:], sort_keys=True).encode()
    ).hexdigest()
    if review.get("referenceHash") and review["referenceHash"] != reference_hash:
        review = {}

    for name, weight in WEIGHTS.items():
        checks = review.get(name, [])
        if (
            len(checks) == len(RUBRIC[name])
            and all(c.get("evidence") and type(c.get("pass")) is bool for c in checks)
            and (name != "efficiency" or metrics)
        ):
            scores[name] = weight * sum(c["pass"] for c in checks) / len(checks)
    gates = {
        k: review.get("gates", {}).get(k)
        for k in ("number", "unit", "period", "provenance")
    }
    for key, g in gates.items():
        if g and g.get("evidence") and g.get("pass") is False:
            failures.append(key)
    if i in CASES:
        expected = CASES[i][1]
        for b in blocks:
            for table in b.get("tables", []):
                for v in re.findall(
                    r"주당가치\s+([-\d,.]+)\s+(?:USD|KRW)/주", table["text"]
                ):
                    if expected is None or (
                        i != 40 and abs(float(v.replace(",", "")) - expected) > 0.00501
                    ):
                        failures.append("number")
    if "number" in failures or "unit" in failures or "period" in failures:
        scores["facts"] = 0
    if "provenance" in failures:
        scores["sources"] = 0
    if "empty canvas" in failures or "ux" in failures:
        scores["ux"] = 0
    if set(failures) & {
        "capture",
        "empty conversation",
        "fulfillment",
        "calculator count",
        "missing table",
    }:
        scores["fulfillment"] = 0
    if metrics.get("elapsedMs") is not None and metrics.get("toolCalls") is not None:
        scores["efficiency"] = (
            5
            * sum(
                [
                    metrics["elapsedMs"] <= 90000,
                    metrics["toolCalls"] <= 16,
                    not any(
                        a.get("status") == "error" for a in data.get("activities", [])
                    ),
                ]
            )
            / 3
            if "activities" in data
            else scores.get("efficiency")
        )
        if scores["efficiency"] is None:
            del scores["efficiency"]
    verified = all(
        g and g.get("evidence") and g.get("pass") is True for g in gates.values()
    )
    score = (
        sum(scores.values())
        if len(scores) == 6
        and all(
            g and g.get("evidence") and type(g.get("pass")) is bool
            for g in gates.values()
        )
        else None
    )
    return {
        "hash": digest,
        "run": capture.parents[2].name,
        "panels": len(blocks),
        "links": links,
        "metrics": metrics,
        "checks": automatic,
        "legacyChecks": baseline,
        "referenceHash": reference_hash,
        "gates": gates,
        "assessedWeight": sum(WEIGHTS[k] for k in scores),
        "points": round(sum(scores.values()), 2),
        "failures": failures,
        "dimensions": scores,
        "unassessed": [name for name in WEIGHTS if name not in scores],
        "score": score,
        "critical": True
        if "number" in failures
        else False
        if verified and not failures and all(c["pass"] is True for c in automatic)
        else None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sources",
        type=Path,
        help="Frozen independent observation directory from collect_sources.py",
    )
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument(
        "--rerun",
        type=Path,
        help="Keep earlier attempts and select the explicit rerun as current",
    )
    parser.add_argument(
        "--suite", choices=["fixed", "transfer", "variants"], default="fixed"
    )
    parser.add_argument("--only", type=int, nargs="+")
    args = parser.parse_args()
    review = json.loads(args.review.read_text()) if args.review else {}
    questions = json.loads((ASSETS / (args.suite + ".json")).read_text())
    check(
        len(set(questions)) == {"fixed": 47, "transfer": 3, "variants": 8}[args.suite],
        "corpus size",
    )
    by_input = {}
    if args.capture:
        for path in sorted(args.capture.rglob("evidence.json")):
            d = json.loads(path.read_text())
            by_input.setdefault(d["input"], []).append(path)
    repeated = {}
    if args.rerun:
        for path in sorted(args.rerun.rglob("evidence.json")):
            prompt = json.loads(path.read_text())["input"]
            check(prompt not in repeated and prompt in by_input, "unmatched rerun")
            repeated[prompt] = path
    results = []
    for i, q in enumerate(questions, 1 if args.suite == "fixed" else 48):
        if args.only and i not in args.only:
            continue
        row = {"id": i, "input": q}
        try:
            row["contract"] = offline(i, q)
        except Exception as exc:  # noqa: BLE001 - report every case
            row["error"] = str(exc)
        if args.capture:
            row["runs"] = []
            for path in by_input.get(q, []):
                try:
                    row["runs"].append(replay(i, path, review, args.sources))
                except Exception as exc:  # noqa: BLE001 - report every case
                    row["runs"].append({"failures": [str(exc)]})
        if q in repeated:
            row["previousRuns"] = row["runs"]
            try:
                row["runs"] = [replay(i, repeated[q], review, args.sources)]
            except Exception as exc:  # noqa: BLE001 - failed retries remain in the report
                row["runs"] = [{"failures": [str(exc)]}]
        results.append(row)
    runs = [r for row in results for r in row.get("runs", [])]
    complete = (
        bool(results)
        and all(
            len(row.get("runs", [])) == 1 and not row.get("error") for row in results
        )
        and all(r.get("score") is not None for r in runs)
    )
    mean = sum(r["score"] for r in runs) / len(runs) if complete else None
    scopes = {
        "qualitative": {5, 8, 9, 23},
        "assumptions": {26, 29, 34, 35, 38},
        "liveTutorial": {36, 37},
    }
    groups = {}
    for row in results:
        label = next(
            (key for key, ids in scopes.items() if row["id"] in ids),
            "numeric" if args.suite == "fixed" else "variant",
        )
        row["scope"] = label
        bucket = groups.setdefault(
            label, {"failed": [], "partial": [], "verified": [], "unassessed": []}
        )
        attempt = row.get("runs", [])
        state = "unassessed"
        if row.get("error") or any(r["failures"] for r in attempt):
            state = "failed"
        elif len(attempt) == 1:
            a = attempt[0]
            if label == "numeric":
                state = "verified" if a.get("critical") is False else "partial"
            else:
                state = "partial" if a.get("checks") else "unassessed"
                judgment = review.get(a.get("hash"), {})
                criterion = judgment.get("scopeReview", {})
                if (
                    criterion.get("evidence")
                    and judgment.get("referenceHash") == a.get("referenceHash")
                    and a.get("checks")
                    and all(v["pass"] is True for v in a["checks"])
                ):
                    row["scopeReview"] = criterion
                    if criterion.get("pass") is True:
                        state = "verified"
                    elif criterion.get("pass") is False:
                        state = "failed"
        bucket[state].append(row["id"])
    summary = {
        "scopes": groups,
        "mode": "replay" if args.capture else "offline",
        "cases": len(results),
        "errors": sum("error" in r for r in results),
        "captures": len(runs),
        "failed": sum(bool(r["failures"]) for r in runs),
        "checks": sum(len(r.get("checks", [])) for r in runs),
        "legacyChecks": sum(r.get("legacyChecks", 0) for r in runs),
        "passedChecks": sum(
            c["pass"] is True for r in runs for c in r.get("checks", [])
        ),
        "pendingChecks": sum(
            c["pass"] is None for r in runs for c in r.get("checks", [])
        ),
        "pendingIds": [
            row["id"]
            for row in results
            if args.capture
            and (
                not row.get("runs")
                or any(r.get("critical") is None for r in row["runs"])
            )
        ],
        "failedIds": [
            row["id"]
            for row in results
            if row.get("error") or any(r["failures"] for r in row.get("runs", []))
        ],
        "criticalUnassessed": sum(r.get("critical") is None for r in runs),
        "priorFailures": sum(
            bool(r["failures"]) for row in results for r in row.get("previousRuns", [])
        ),
        "criticalObserved": sum(r.get("critical") is True for r in runs),
        "unassessed": sum(
            not row.get("runs") or any(r.get("score") is None for r in row["runs"])
            for row in results
        ),
        "assessedWeight": sum(r.get("assessedWeight", 0) for r in runs),
        "points": round(sum(r.get("points", 0) for r in runs), 2),
        "mean": mean,
        "target": (
            mean >= 90
            and not any(r["failures"] or r["critical"] is not False for r in runs)
            if mean is not None and len(results) == 47
            else None
        ),
    }
    print(
        json.dumps(
            {"summary": summary, "results": results}, ensure_ascii=False, indent=2
        )
    )
    return int(
        bool(
            summary["failed"]
            or summary["errors"]
            or not results
            or (
                args.capture
                and (
                    not complete
                    or mean is None
                    or mean < 90
                    or summary["criticalUnassessed"]
                )
            )
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
