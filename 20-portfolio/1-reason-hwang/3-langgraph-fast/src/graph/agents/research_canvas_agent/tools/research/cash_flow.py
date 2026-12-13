"""Bounded evidence plan for cash-flow quality and relative valuation."""

import asyncio
import json
from pathlib import Path
from graph.shared.prompt_loader import read_prompt
from domains.research_canvas.cash_comparison import windows
from domains.research_canvas.filing_events import filing_events
from .perpetuity import enrich
from .thesis import audit, revise
from .hypothetical_pair import assess_pair
from .hypothetical_thesis import assess_hypothesis, _parse_case, assess_inputs
import re
from datetime import date

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool

from domains.research_canvas.cash_flow import (
    compare,
    continuous,
    duration,
    load_company,
    quality_notes,
    rank_peers,
    scenarios,
    treasury,
)
from domains.research_canvas.data import ResearchCanvasDataError
from domains.research_canvas.flow_reconciliation import disclosure_bridge
from domains.research_canvas.sec_quarters import reconcile_eps

from ...schemas import ClosingPriceQuery
from .hypothetical_recovery import applies as recovery_requested
from .hypothetical_recovery import compare_recovery


def _local(question):
    return bool(
        re.search(
            r"가상|예제|hypothetical|외부.{0,6}(?:금지|없이)|(?:주어진|제공한|이|아래|다음)\s*(?:수치|숫자|정보|자료|데이터)만|^가정\s*[:：]",
            question,
            re.I,
        )
    )


def plan_context(question, canvas, saved):
    if not canvas or canvas.get("quote"):
        return None, None, None
    if not canvas.get("newCanvas"):
        if saved and not _local(question):
            updated = revise(question, saved)
            if updated:
                return "revision", None, updated
        previous = next(
            (
                m["text"]
                for m in reversed(canvas.get("history", []))
                if m.get("role") == "user" and m["text"] != question
            ),
            None,
        )
        if (
            previous
            and intent(previous) == "hypothesis"
            and re.search(
                "바꾸|변경|대신|수정|다시|이라면|라면|재평가|달라|뒤집", question
            )
        ):
            return "hypothesis", previous, None
        if canvas.get("selectedIds") or re.search(
            "삭제|이동|제목|서식|정렬|색상", question
        ):
            return None, None, None
    return intent(question), None, None


@tool
def test_financial_thesis(question: str, previous: str | None = None) -> dict:
    """Check user-provided hypothetical cash quality, distributions, equity and ROE. No external data."""
    if previous:
        from .hypothetical_thesis import assess_followup

        result = assess_followup(previous, question)
    else:
        text = "가상 가정 · " + question
        result = assess_pair(text) or assess_hypothesis(text)
        if not result and (case := _parse_case(text, require_scope=False)):
            result = assess_inputs(case)
    return result or {
        "error": "계산 보류 · 비교 기간별 항목명과 금액 단위, 대체할 수치를 구분해 주세요. 외부 수치는 사용하지 않았습니다."
    }


def intent(question):
    if recovery_requested(question):
        return "hypothetical_recovery"
    if _local(question):
        if re.search("영업현금|OCF|순이익|ROE", question, re.I) and assess_pair(
            "가상 가정 · " + question
        ):
            return "hypothesis"
        if re.search(
            "영구|할인율|저평가|고평가|WACC|시총|시가총액", question, re.I
        ) and bridge(question):
            return "bridge"
        if (
            re.search(
                r"영업현금|OCF|CFO|자사주|희석주|평균자본|순이익|배당총액|주식보상|매입액",
                question,
                re.I,
            )
            and (
                re.search(
                    r"자사주|ROE|환원|반증|가설|일회|전년|전기|직전|현금.{0,6}질|운전자본",
                    question,
                    re.I,
                )
                or not bridge(question)
            )
            and not re.search("DDM|잔여이익|RIM|EPS.{0,10}PER", question, re.I)
        ):
            return "hypothesis"
        if (
            re.search("영업현금|OCF|CFO", question, re.IGNORECASE)
            and re.search("설비투자|capex", question, re.IGNORECASE)
            and re.search("FCF", question, re.IGNORECASE)
        ):
            return "bridge"
        return None
    if (
        re.search(r"EPS|주당순이익", question, re.IGNORECASE)
        and re.search(r"연간|연도|연결산|annual|10-K|FY", question, re.IGNORECASE)
        and re.search(r"분기|quarter", question, re.IGNORECASE)
        and not re.search("기본|basic", question, re.IGNORECASE)
    ):
        return "eps"
    if re.search(
        "저평가|고평가|적정(?:가| 주가)|undervalued|overvalued", question, re.IGNORECASE
    ) or (
        re.search("FCF|잉여현금", question, re.IGNORECASE)
        and re.search("주당가치|시장 내재|시나리오", question)
    ):
        return "value"
    if re.search("영업현금|OCF|FCF|잉여현금", question, re.IGNORECASE) and re.search(
        "비교|반증|가설|지속 가능|훼손|악화|개선|현금흐름의 질|compare",
        question,
        re.IGNORECASE,
    ):
        return "compare"
    return None


def bridge(question):
    values = {}
    for key, pattern in [
        ("매출", "매출"),
        ("영업현금", "영업현금(?:흐름)?|OCF|CFO"),
        ("설비투자", "(?:현금 )?설비투자|capex"),
        ("주식보상", "주식(?:기준)?보상(?:비용|비)?|SBC"),
        ("제시 FCF", "FCF"),
    ]:
        found = re.findall(
            rf"(?:{pattern})(?:이|가|은|는)?\s*[:=]?\s*([+-]?\d[\d,]*(?:\.\d+)?)\s*(조원|억원|만원|원)",
            question,
            re.IGNORECASE,
        )
        if len(found) == 1:
            n, unit = found[0]
            values[key] = (
                float(n.replace(",", ""))
                * {"조원": 1e4, "억원": 1, "만원": 1e-4, "원": 1e-8}[unit]
            )
    if not {"영업현금", "설비투자", "제시 FCF"} <= values.keys():
        return None
    fcf = values["영업현금"] - values["설비투자"]
    gap = values["제시 FCF"] - fcf
    values.update({"표준 FCF": fcf, "제시값 − 표준": gap})
    notes = [
        f"사용자 가정 · 영업현금 − 현금 설비투자 = {fcf:g}억원. 제시값과 차이는 {gap:g}억원.",
        "표준 FCF를 조정 출발점으로 사용합니다. FCFF에는 세후 순이자와 영업 외 항목 조정, FCFE에는 순차입 검증이 필요해 그대로 할인할 수 없습니다.",
    ]
    if values.get("매출", 0) > 0:
        notes.append(f"표준 FCF 마진 {100 * fcf / values['매출']:z.2f}%.")
    if gap and gap == values.get("주식보상"):
        notes.append(
            "차이가 주식보상과 같습니다. 간접법 영업현금에 이미 가산했다면 재가산은 중복입니다. 금액 일치만으로 원인을 확정할 수 없습니다."
        )
    notes.append(
        "현금흐름표의 비현금 조정, 투자활동 현금 지출과 경영진의 비GAAP 조정표를 같은 기간에 대조하고 주식 희석을 별도로 확인하세요."
    )
    enrich(question, values, notes)
    return {
        "headers": ["항목", "억원", "근거"],
        "rows": [
            [k, v if isinstance(v, str) else f"{v:g}", []] for k, v in values.items()
        ],
        "notes": notes,
        "models": [],
        "sources": [],
    }


def fetcher():
    cache = {}
    retried = False

    def fetch(fn, url, **kwargs):
        nonlocal retried
        if url not in cache:
            try:
                cache[url] = fn(url, **kwargs)
            except ResearchCanvasDataError:
                if retried:
                    raise
                retried = True
                cache[url] = fn(url, **kwargs)
        return cache[url]

    return fetch


def cash_tool(read):
    @tool
    async def research_cash_flows(
        symbols: list[str],
        valuation: bool = False,
        auto_peers: bool = False,
        ai: bool = False,
    ) -> dict:
        """Compare up to three US SEC issuers by exact common periods and USD cash flows. Optional valuation for the first issuer only."""
        symbols = list(dict.fromkeys(s.upper() for s in symbols))
        if not 1 <= len(symbols) <= (4 if auto_peers else 3) or not all(
            re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}", s) for s in symbols
        ):
            return {"status": "invalid", "error": "미국 상장 티커 1~3개 필요"}
        today = date.today().isoformat()
        bar = None
        sources = []
        notes = []
        companies = []
        models = []
        if valuation:
            try:
                data = await asyncio.wait_for(
                    read(ClosingPriceQuery(ticker=symbols[0], count=2)), 8
                )
                candidate = data["bars"][-1]
                if (
                    data["currency"] == "USD"
                    and data["auto_adjust"] is False
                    and candidate["close"] > 0
                    and 1 <= duration(candidate["time"], today) <= 8
                    and data["symbol"].upper() == symbols[0]
                ):
                    bar = candidate
                    notes.append(
                        f"{symbols[0]} 최근 완료 미조정 종가 {bar['time']} · {bar['close']:.2f} USD/주. 공시 기준은 종가일 당일 포함(장후 공시 유의)."
                    )
                    sources.append(
                        [
                            "종가",
                            f"https://finance.yahoo.com/quote/{symbols[0]}/history/",
                        ]
                    )
            except (
                KeyError,
                TimeoutError,
                IndexError,
                ValueError,
                TypeError,
                ResearchCanvasDataError,
            ):
                pass
            if not bar:
                notes.append("최근 USD 미조정 종가 미확인 · 가격 기반 역산 생략")
        cutoff = bar["time"] if bar else today
        fetch = fetcher()
        pending = list(symbols)
        while pending:
            symbol = pending.pop(0)
            try:
                company = await asyncio.wait_for(
                    asyncio.to_thread(load_company, symbol, cutoff, fetch), 10
                )
                company, corrections = audit(company, symbol, cutoff)
                notes.extend(corrections)
                if auto_peers and companies:
                    own = {(r["start"], r["end"]) for r in companies[0]["rows"][-4:]}
                    aligned = [
                        r for r in company["rows"] if (r["start"], r["end"]) in own
                    ]
                    if (
                        company["stale"]
                        or "충돌" in company["audit"].values()
                        or not continuous(aligned)
                        or not all(r["sales"] for r in aligned)
                    ):
                        continue
                companies.append(company)
                sources.append([symbol + " Companyfacts", company["link"]])
                if auto_peers and len(companies) == 2:
                    break
                if auto_peers and pending:
                    try:
                        pending = await asyncio.wait_for(
                            asyncio.to_thread(
                                rank_peers, pending, company, cutoff, fetch
                            ),
                            7,
                        )
                    except (TimeoutError, ResearchCanvasDataError):
                        pending = pending[:1]
            except (
                TimeoutError,
                ResearchCanvasDataError,
                KeyError,
                ValueError,
                TypeError,
                IndexError,
            ):
                notes.append(symbol + " · SEC 동일 기간 현금흐름 확인 불가")
                if auto_peers and not companies:
                    break
        summary = []
        gaps = [note for note in notes if "불가" in note or "미확인" in note]
        if valuation and companies and companies[0]["symbol"] == symbols[0]:
            models, details = scenarios(companies[0], bar, highlights=summary)
            try:
                events, links = await asyncio.wait_for(
                    asyncio.to_thread(filing_events, companies[0], cutoff), 10
                )
            except (
                TimeoutError,
                ResearchCanvasDataError,
                KeyError,
                IndexError,
                ValueError,
                TypeError,
            ):
                events, links = [], []
            sources.extend(links)
            if events:
                notes.extend(events)
                summary.append(events[0])
            else:
                notes.append(
                    "분기·연간 보고서와 실적발표 부속서에서 손익 요인 원문을 확인하지 못했습니다. 일회성 비용을 임의 조정하지 않습니다."
                )
            quality = quality_notes(companies[0])
            notes = details[:1] + notes + details[1:] + quality
            summary.extend(
                n.split(" · [")[0]
                for n in quality
                if n.startswith(("직전 TTM 대비", "FCF 감소액 분해"))
            )
            summary.extend(
                n
                for n in details
                if n.startswith(("기준 가정에서 종가", "지연 회복으로 종가"))
            )
            if not models:
                summary.insert(0, details[-1] + ".")
            adjustments = []
            if len(companies[0]["rows"]) >= 8:
                try:
                    adjustments, press = await asyncio.wait_for(
                        asyncio.to_thread(disclosure_bridge, companies[0]), 6
                    )
                    if press:
                        sources.append(["실적 발표 조정표", press])
                except (TimeoutError, ResearchCanvasDataError, ValueError, IndexError):
                    adjustments = []
            notes.extend(
                adjustments
                or [
                    "회사 발표 기준과의 차이 미확인 · 처분대금 등 조정 항목은 표준 FCF에서 제외했습니다."
                ]
            )
            summary.append(adjustments[0] if adjustments else notes[-1])
            try:
                day, rate, url = await asyncio.wait_for(
                    asyncio.to_thread(treasury, cutoff), 5
                )
                notes.append(
                    f"미 재무부 10년물 {day} · {rate:g}% (비교용, WACC와 구분)"
                )
                sources.append(["미 재무부", url])
            except (ValueError, TimeoutError, SyntaxError, ResearchCanvasDataError):
                notes.append("미 재무부 금리 미확인")
        if len(companies) < 2 and (auto_peers or len(symbols) > 1):
            notes.append("비교 가능한 동종사 자료 미확보")
        comparison = []
        rows, details = (
            compare(companies, ai=ai, highlights=comparison, peer_only=valuation)
            if companies
            else ([], [])
        )
        comparison.sort(key=lambda n: n.startswith("마진 손익분기"))
        if valuation:
            summary.extend(
                comparison
                if len(companies) > 1
                else ["비교 가능한 동종사 자료를 확보하지 못했습니다."]
            )
            summary.append(
                "다음 실적에서 영업현금 증가가 설비투자를 밑돌거나 희석이 커지면 회복 가설을 재검토하세요."
            )
        else:
            summary = comparison + [
                "다음 실적에서 운전자본 반전과 투자 이후 마진 회복을 확인하세요."
            ]
        summary.extend(note + "." for note in gaps)
        if not valuation and rows:
            notes.insert(
                0,
                " · ".join(item for item in details if "TTM FCF 마진" in item)
                or "일부 기간만 확인되어 직접 비교를 보류합니다.",
            )
            details = [line for line in details if "TTM FCF 마진" not in line]
        aligned_notes = windows(companies)
        details.extend(aligned_notes)
        if not valuation:
            summary.extend(n for n in aligned_notes if "TTM 변화" in n)
        if rows and summary:
            lead = "잠정 판단 · " + summary[0]
            if not valuation and len(summary) > 1 and "TTM" not in lead:
                lead += " " + summary[1]
            lead += " 공시 범위의 조건부 해석이며 개별 투자 효과는 분리되지 않습니다."
            notes = [lead] + [note for note in notes if note not in lead]
        return {
            "status": "ready" if rows else "no_data",
            "rows": rows,
            "models": models,
            "sources": sources,
            "headers": [
                "기업",
                "기간",
                "최종 제출일",
                "매출",
                "영업현금",
                "현금 설비투자",
                "FCF",
                "주식보상",
                "FCF 마진",
                "전년 동기 대비 영업현금 / 마진 변화",
                "원문",
            ],
            "summary": summary,
            "notes": notes
            + [
                "USD 백만 · FCF = 영업현금 − 현금 설비투자. 누적 공시는 같은 회계연도 직전 누적값 차감."
            ]
            + details,
        }

    return research_cash_flows


async def run_plan(
    question,
    ticker,
    model,
    tool,
    guard,
    skills,
    read=None,
    previous=None,
    revision=None,
):
    from langchain_core.messages import AIMessage

    mode = "revision" if revision else "hypothesis" if previous else intent(question)
    payload = revision or (bridge(question) if mode == "bridge" else None)
    if mode == "hypothesis":
        guard._emit_activity(
            "local-thesis",
            test_financial_thesis.name,
            "running",
            "입력 가정과 반증 조건 검산",
        )
        payload = await test_financial_thesis.ainvoke(
            {"question": question, "previous": previous}
        )
        guard._emit_activity(
            "local-thesis",
            test_financial_thesis.name,
            "success" if payload.get("rows") else "error",
            "가정 검산 종료",
        )
    if payload and payload.get("error"):
        return AIMessage(content=payload["error"])
    if mode == "bridge" and not payload:
        return AIMessage(
            content="통화와 기간별 영업현금·현금 설비투자·FCF를 구분해 주세요."
        )
    if mode == "hypothetical_recovery":
        payload = compare_recovery(question)
        if payload["status"] != "ready":
            return AIMessage(
                content="가상 DCF 계산 보류 · "
                + (payload.get("error") or "가정을 확인해 주세요.")
            )
    if payload is None:
        explicit = re.findall(r"(?<![A-Za-z0-9])[A-Z]{2,6}(?![A-Za-z0-9])", question)
        symbols = list(
            dict.fromkeys(
                s
                for s in explicit
                if s
                not in {
                    "FCF",
                    "FCFF",
                    "FCFE",
                    "DCF",
                    "OCF",
                    "CFO",
                    "CAPEX",
                    "AI",
                    "USD",
                    "TTM",
                    "SEC",
                    "WACC",
                    "SBC",
                    "PER",
                    "EPS",
                    "ROE",
                    "EBITDA",
                    "CEO",
                    "FY",
                    "US",
                    "GAAP",
                    "XBRL",
                    "YOY",
                }
            )
        )
        if not symbols and ticker:
            symbols = [ticker]
        auto_peers = len(symbols) <= 1 and bool(
            re.search("동종|유사기업|peer", question, re.IGNORECASE)
        )
        if not symbols or (
            len(symbols) == 1
            and re.search("동종|유사기업|peer", question, re.IGNORECASE)
        ):
            try:
                async with asyncio.timeout(12):
                    proposal = await model.ainvoke(
                        [
                            SystemMessage(
                                content="Return only a JSON array of US SEC issuer symbols. Target first, followed by three closest operating peers if requested in order of business model similarity. Prefer same SIC domestic US-GAAP 10-Q filers, exclude foreign issuers with only 20-F. No funds. [] if uncertain."
                            ),
                            HumanMessage(content=question),
                        ]
                    )
                    candidates = json.loads(proposal.text)
                    if isinstance(candidates, list):
                        symbols = list(
                            dict.fromkeys(
                                symbols
                                + [
                                    s
                                    for s in candidates
                                    if isinstance(s, str)
                                    and re.fullmatch("[A-Z]{1,6}", s)
                                ]
                            )
                        )
            except Exception:  # noqa: BLE001 - planner is optional
                guard.status("비교 후보 추천 실패 · 입력된 티커만 확인합니다.")
        if mode == "eps" and len(symbols) == 1:
            years = set(re.findall(r"(?<!\d)20\d{2}(?!\d)", question))
            year = int(next(iter(years))) if len(years) == 1 else None
            guard._emit_activity(
                "annual-eps", "reconcile_eps", "running", "독립 분기와 연간 EPS 대조 중"
            )
            try:
                async with asyncio.timeout(35):
                    report = await asyncio.to_thread(reconcile_eps, symbols[0], year)
            except (
                TimeoutError,
                ResearchCanvasDataError,
                KeyError,
                ValueError,
                TypeError,
            ):
                guard._emit_activity(
                    "annual-eps", "reconcile_eps", "error", "확인 불가"
                )
                return AIMessage(
                    content="SEC 연간 희석 EPS 미확인. 분기 차감이나 추정으로 보완하지 않았습니다."
                )
            if read and re.search(r"PER|P/E|주가수익", question, re.IGNORECASE):
                try:
                    price = await asyncio.wait_for(
                        read(ClosingPriceQuery(ticker=symbols[0], count=2)), 8
                    )
                    add_multiples(report, symbols[0], price, date.today().isoformat())
                except (
                    TimeoutError,
                    ValueError,
                    KeyError,
                    IndexError,
                    TypeError,
                    ResearchCanvasDataError,
                ):
                    report["notes"].append(
                        "완료 종가·공시 시점 또는 독립 4분기 미확인으로 PER 비교 보류."
                    )
            guard.observations["cash"] = {"tool": "reconcile_eps", "payload": report}
            guard.has_evidence = True
            guard._emit_activity("annual-eps", "reconcile_eps", "success", "대조 완료")
            return AIMessage(content="\n\n".join(report["notes"]))
        if mode == "eps":
            return AIMessage(
                content="연간 희석 EPS 대조에는 한 발행사의 티커가 필요합니다."
            )
        guard._emit_activity(
            "cash-comparison", tool.name, "running", "기간·통화·공시 원문 대조 중"
        )
        payload = await tool.ainvoke(
            {
                "symbols": symbols[: 4 if auto_peers else 3],
                "valuation": mode == "value",
                "auto_peers": auto_peers,
                "ai": bool(re.search("AI|인공지능", question, re.IGNORECASE)),
            }
        )
        guard._emit_activity(
            "cash-comparison",
            tool.name,
            "success" if payload.get("rows") else "error",
            "검증 종료",
        )
        if not payload.get("rows"):
            return AIMessage(
                content="\n".join(
                    payload.get("notes")
                    or [
                        "미국 SEC 발행사와 해당 기간을 확인할 수 없어 평가를 보류합니다."
                    ]
                )
            )
    guard.observations["cash"] = {"tool": "research_cash_flows", "payload": payload}
    guard.has_evidence = True
    for i, scenario in enumerate(payload["models"]):
        guard.observations[f"case{i}"] = {
            "tool": "calculate_valuation",
            "payload": scenario,
        }
    if mode in ("compare", "value"):
        try:
            evidence = payload["notes"][1:]
            async with asyncio.timeout(12):
                response = await model.ainvoke(
                    [
                        SystemMessage(
                            content=read_prompt(
                                Path(__file__).parents[2]
                                / "prompts/profiles/thesis.research.md"
                            )
                        ),
                        *skills,
                        HumanMessage(
                            content=json.dumps(
                                {
                                    "question": question,
                                    "evidence": dict(enumerate(evidence)),
                                },
                                ensure_ascii=False,
                            )
                        ),
                    ]
                )
                selected = json.loads(response.text)
                pair = [selected.get(k) for k in ("support", "challenge")]
                if (
                    all(type(i) is int and 0 <= i < len(evidence) for i in pair)
                    and pair[0] != pair[1]
                ):
                    chosen = [evidence[i] for i in pair]
                    payload["notes"] = [
                        payload["notes"][0],
                        *chosen,
                        *[n for n in evidence if n not in chosen],
                    ]
                    for n in chosen:
                        if n not in payload["summary"] and len(n) <= 240 and "Δ" in n:
                            payload["summary"].append(n)
        except Exception:  # noqa: BLE001 - retain verified tool data
            payload["notes"].append("추가 해석 실패 · 검산한 근거만 표시합니다.")
    return AIMessage(content="\n\n".join(payload.get("summary") or payload["notes"]))


def add_multiples(report, symbol, price, as_of):
    bar = price["bars"][-1]
    rows = report["rows"]
    if not (
        report["complete"]
        and price["symbol"].upper() == symbol
        and price["currency"] == "USD"
        and price["auto_adjust"] is False
        and 1 <= duration(bar["time"], as_of) <= 8
        and bar["close"] > 0
        and all(r[3] <= bar["time"] for r in rows)
    ):
        raise ValueError("inconsistent date or share basis")
    annual = float(rows[0][4])
    total = sum(float(r[4]) for r in rows[1:])
    if min(annual, total) <= 0:
        report["notes"].append("EPS가 0 이하라 두 PER 비교는 의미가 없습니다.")
        return
    a, b = bar["close"] / annual, bar["close"] / total
    report["notes"].insert(
        1,
        f"{symbol} {bar['time']} 미조정 완료 종가 {bar['close']:.2f} USD 적용 · 연간 EPS 기준 {a:.4f}배, 동일 회계연도 분기합 기준 {b:.4f}배. 분기합 기준이 {abs(b - a):.4f}배 "
        + ("높습니다." if b > a else "낮습니다." if b < a else "차이로 같습니다.")
        + " 해당 연도 말 TTM 기준이며 이후 분기는 미포함.",
    )
    report["sources"].append(
        ["종가", f"https://finance.yahoo.com/quote/{symbol}/history/"]
    )
