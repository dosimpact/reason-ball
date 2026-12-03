import json

from domains.research_canvas import positioning


def test_report_changes_use_the_prior_week_without_showing_an_extra_week(monkeypatch):
    reports = [
        {"report_date_as_yyyy_mm_dd": f"2026-11-{day:02}",
         **{field: str(day if i == 0 else 9) for pair in positioning.CATEGORIES.values()
            for i, field in enumerate(pair)}}
        for day in (24, 17, 10, 3)
    ]
    monkeypatch.setattr(positioning, "read_source", lambda *args, **kwargs: json.dumps(reports))
    result = positioning.read_positions("silver", 3)
    assert len(result["rows"]) == 3
    assert len(result["gross"]) == 15
    assert result["gross"][0]["net"] == 1
    assert result["windowChanges"][0]["netChange"] == 21
    assert [row["Managed Money"] for row in result["weeklyChanges"]] == [7, 7, 7]
    reports.pop(1)
    result = positioning.read_positions("silver", 2)
    assert result["changes"][0]["변화"] is None
    assert result["windowChanges"] == []
