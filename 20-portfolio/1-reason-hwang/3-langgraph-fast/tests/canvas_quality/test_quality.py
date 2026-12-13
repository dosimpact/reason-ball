import json

from quality import replay


def test_missing_probability_despite_chat_claim(tmp_path):
    capture = tmp_path / "evidence.json"
    capture.write_text(
        json.dumps({"blocks": [{}], "chat": "STLPPM 99.96%와 T10YIE 2.09%"})
    )
    draft = tmp_path / "draft.json"
    draft.write_text(
        json.dumps(
            {
                "document": {
                    "program": 'a = Chart("line",[],"date",["value"])\nb = Caption("STLPPM 자료가 없는 만큼 최근 PCE 상방 위험의 수준이나 변화도 결론낼 수 없습니다")'
                }
            }
        )
    )
    run = replay(21, capture, {})
    assert {"ux", "fulfillment", "provenance"} <= set(run["failures"])
    assert run["score"] is None
    assert run["dimensions"]["sources"] == 0


def test_review_does_not_survive_changed_evidence(tmp_path):
    capture = tmp_path / "evidence.json"
    capture.write_text(json.dumps({"blocks": [{}], "chat": "first"}))
    result = replay(1, capture, {})
    review = {result["hash"]: {"analysis": [{"pass": True, "evidence": "first"}] * 5}}
    assert replay(1, capture, review)["dimensions"]["analysis"] == 25
    capture.write_text(json.dumps({"blocks": [{}], "chat": "changed"}))
    assert "analysis" in replay(1, capture, review)["unassessed"]


def test_truncated_annual_table_and_repeated_rank(tmp_path):
    capture = tmp_path / "evidence.json"
    capture.write_text(json.dumps({"blocks": [{}], "chat": "37개 연도"}))
    table = ' = Table(["연도"],[["2001"]])'
    (tmp_path / "draft.json").write_text(
        json.dumps({"document": {"program": "\n".join(k + table for k in "abc")}})
    )
    assert "ux" in replay(30, capture, {})["failures"]


def test_truncated_render_does_not_pass_with_full_draft(tmp_path):
    capture = tmp_path / "evidence.json"
    capture.write_text(
        json.dumps(
            {"chat": "240건", "blocks": [{}], "renderedRows": [16], "lineCharts": 0}
        )
    )
    rows = [[str(i), i] for i in range(240)]
    program = f'values = Table(["관측일","가격"],{json.dumps(rows)})'
    (tmp_path / "draft.json").write_text(json.dumps({"document": {"program": program}}))
    result = replay(24, capture, {})
    assert any(
        c["evidence"] == {"stored": [240], "rendered": [16]} and not c["pass"]
        for c in result["checks"]
    )
