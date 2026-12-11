from graph.primary_graphs.research_canvas_agent.prompts.research import load_research_prompt


def test_main_and_ordered_defaults_are_loaded_without_catalog_bodies(tmp_path):
    (tmp_path / "research.md").write_text("main\n")
    defaults = tmp_path / "defaults"
    defaults.mkdir()
    (defaults / "20-later.md").write_text("second\n")
    (defaults / "10-first.md").write_text("first\n")
    (defaults / "notes.txt").write_text("not a rule")
    catalog = tmp_path / "catalog" / "filings"
    catalog.mkdir(parents=True)
    (catalog / "specialist.md").write_text("discover using the tool")
    assert load_research_prompt(tmp_path) == "main\n\nfirst\n\nsecond"


def test_company_analysis_activates_the_filing_tools_profile():
    from graph.primary_graphs.research_canvas_agent.prompts.compose import (
        PromptSelection,
        select_prompt_profiles,
    )

    for question in ("AAPL 회사 분석", "Company analysis of AAPL", "NVIDIA의 기본 회사 분석과 매출·영업이익 추이를 보여줘.",
                     "Company analysis of AAPL with a revenue chart"):
        assert select_prompt_profiles(question) == PromptSelection("filings", "broad")
    assert select_prompt_profiles("AAPL 회사 분석에서 매출 추이만 보여줘.") == PromptSelection("filings", "focused")
