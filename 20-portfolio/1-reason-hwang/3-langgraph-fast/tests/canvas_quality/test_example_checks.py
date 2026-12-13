from textwrap import dedent

import pytest
from example_checks import example_checks

from graph.agents.research_canvas_agent.nodes.openui import starter_examples


def _program(case):
    if case == 29:
        return (
            'root = Col([Input($eps,"EPS","number"),Input($per,"PER (배)","number"),'
            '$eps != "" && $per > 0 ? Col([Title("기준가 " + @Round($eps*$per,2) + "USD"),'
            'Table(["EPS","가격"],[["−10%",@Round($eps*0.9*$per,2)],'
            '["기준",@Round($eps*$per,2)],["+10%",@Round($eps*1.1*$per,2)]])]) : null])\n'
            "$eps = 5\n$per = 20"
        )
    panels = {
        26: lambda: (starter_examples.sample_valuation_panel(),),
        34: lambda: starter_examples._sample_financials().panels,
        35: lambda: starter_examples._sample_prices().panels,
        36: lambda: starter_examples._technical_analysis().panels,
        37: lambda: starter_examples._source_observations().panels,
        38: lambda: starter_examples._field_notes().panels,
    }[case]()
    return "\n".join(
        [
            "root = Col([" + ",".join(p.name for p in panels) + "])",
            *(dedent(p.declarations).strip() for p in panels),
        ]
    )


@pytest.mark.parametrize("case", (26, 29, 34, 35, 36, 37, 38))
def test_saved_example_binding_baseline(case):
    checks = example_checks(case, {"program": _program(case)}, "")
    assert checks and all(x["pass"] and x["kind"] == "example" for x in checks), checks


@pytest.mark.parametrize(
    ("case", "search", "replacement", "axis"),
    [
        (26, "($sampleRoe - sampleCost)", "($sampleRoe + sampleCost)", "number"),
        (26, "year)}", "1)}", "period"),
        (29, "$eps*1.1*$per", "$eps*1.1*20", "number"),
        (29, "$eps*$per", "$eps+$per", "number"),
        (34, '["클라우드",48,48,32,40]', '["클라우드",48,18,32,40]', "number"),
        (34, 'target:"영업이익",value:28', 'target:"영업이익",value:21', "number"),
        (
            35,
            "ResearchCanvasRsi(sampleSnapshot,$sampleRsiLength)",
            "ResearchCanvasRsi(sampleSnapshot,3)",
            "ux",
        ),
        (36, "@Run(filteredPrices)", "@Run(defaultPrices)", "provenance"),
        (
            36,
            "FinancialChartPlot(filteredPrices",
            "FinancialChartPlot(defaultPrices",
            "provenance",
        ),
        (
            37,
            "https://fred.stlouisfed.org/",
            "https://unrelated.example/",
            "provenance",
        ),
        (
            37,
            'ResearchCanvasData("fred",rateResults)',
            'ResearchCanvasData("fred",filingResults)',
            "ux",
        ),
        (38, "37.5666,126.9783", "97.5666,126.9783", "ux"),
        (
            38,
            "@Set($sampleSavedNote,$sampleNoteInput)",
            "@Set($sampleSavedNote,$sampleSavedVisit)",
            "ux",
        ),
    ],
)
def test_examples_fail_if_value_location_or_controls_are_broken(
    case, search, replacement, axis
):
    program = _program(case)
    assert search in program
    program = program.replace(search, replacement)
    assert any(
        not x["pass"] and x["axis"] == axis
        for x in example_checks(case, {"program": program}, "")
    )


def test_prose_alone_cannot_pass_and_unrelated_questions_are_ignored():
    assert not example_checks(1, {}, "기능이 구현됐습니다.")
    assert not example_checks(
        36, {"program": 'root = Text("기술지표 조회와 버튼")'}, "조회가 맞습니다."
    )[0]["pass"]
