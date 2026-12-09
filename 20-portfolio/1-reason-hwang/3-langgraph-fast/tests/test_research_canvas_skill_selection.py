import pytest

from domains.research_canvas.skill_catalog import (
    pin_prepared_skills,
    prepare_pinned_skills,
)
from graph.primary_graphs.research_canvas_agent.node.canvas_templates import (
    CANVAS_TEMPLATE_QUESTIONS,
)
from graph.primary_graphs.research_canvas_agent.node.skill_selection import (
    active_skill_ids,
    automatic_skill_ids,
)
from graph.primary_graphs.research_canvas_agent.schemas import Request


@pytest.fixture(autouse=True)
def isolated_pilot_mode(monkeypatch):
    monkeypatch.delenv("SEC_LEXICAL_PILOT_ONLY", raising=False)


@pytest.mark.parametrize(
    ("question", "skill_id"),
    [
        ("AAPL의 최근 세 분기 매출을 표와 차트로 보여줘", "quarterly-financials"),
        ("AAPL의 최근 4개 공시 분기 순이익을 표로 보여줘", "quarterly-financials"),
        (
            "AAPL의 최근 완료 종가와 SEC에 보고된 최근 4개 연속 분기 희석 EPS를 사용해 TTM PER을 보여줘.",
            "quarterly-financials",
        ),
        ("AAPL의 최근 30거래일 일봉 차트 보여줘.", "market-data"),
        ("GC=F와 SI=F 최근 20일 가격을 첫날 100으로 비교해 줘.", "market-data"),
        ("FRED 미국 기준금리 추이를 보여줘.", "macro-data"),
        ("AAPL 기업 소개 캔버스를 만들어 줘.", "company-overview"),
        ("SEC 어휘 그래프 파일럿에서 NVIDIA 고객 집중도를 조사해 줘.", "sec-filing-pilot"),
        ("고객 집중도는 어떤 위험이 있어?", None),
    ],
)
def test_recognized_typed_questions_select_the_matching_skill(question, skill_id):
    assert automatic_skill_ids(Request(question=question)) == ([skill_id] if skill_id else [])


def test_template_guidance_is_limited_to_fresh_template_requests():
    for question in CANVAS_TEMPLATE_QUESTIONS:
        assert automatic_skill_ids(Request(question=f" {question} ")) == ["canvas-templates"]
        assert automatic_skill_ids(Request(question=question, contextMode="answer")) == []
        assert automatic_skill_ids(Request(question=question, program="root = Card([])")) == []


@pytest.mark.asyncio
async def test_automatic_skill_is_additive_to_three_pinned_explicit_skills():
    explicit = ["compare-scenarios", "evidence-brief", "review-assumptions"]
    request = Request(
        question="AAPL의 최근 4개 공시 분기 순이익을 표로 보여줘",
        skillIds=explicit,
    )

    ids = active_skill_ids(request)
    assert ids == [*explicit, "quarterly-financials"]
    assert len(await pin_prepared_skills(prepare_pinned_skills(ids))) == 4
    request.skillIds = ["quarterly-financials", *explicit[:2]]
    assert active_skill_ids(request) == request.skillIds
