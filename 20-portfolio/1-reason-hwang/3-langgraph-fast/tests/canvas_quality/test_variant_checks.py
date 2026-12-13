import json

import pytest
from variant_checks import variant_checks


def eps_snapshot():
    keys = ["구분", "시작일", "종료일", "제출일", "USD/주", "공시"]
    rows: list[list] = [
        ["연간", "2025-09-28", "2026-09-26", "2026-11-03", "8.98", "000026-index.htm"],
        ["10-Q", "2025-09-28", "2025-12-27", "2026-01-30", "2.84", "000006-index.htm"],
        ["10-Q", "2025-12-28", "2026-03-28", "2026-05-01", "2.01", "000013-index.htm"],
        ["10-Q", "2026-03-29", "2026-06-27", "2026-07-31", "2.02", "000020-index.htm"],
        [
            "8-K",
            "2026-06-28",
            "2026-09-26",
            "2026-11-02",
            "2.10",
            "000024-a8-kex991q4202609262026.htm",
        ],
    ]
    for row in rows:
        seq, rest = row[-1].split("-", 1)
        prefix = f"https://www.sec.gov/Archives/edgar/data/320193/000032019326{seq}/"
        filename = rest if row[0] == "8-K" else f"0000320193-26-{seq}-{rest}"
        row[-1] = [prefix + filename]
    return {
        "program": (
            f"root = Table({json.dumps(keys, ensure_ascii=False)},{json.dumps(rows, ensure_ascii=False)})"
            '\nprice = Link("종가","https://finance.yahoo.com/quote/AAPL/history/")'
        )
    }


_ANSWER = (
    "분기 합계 8.97 USD/주. 2026-12-11 미조정 완료 종가 338.65 USD. "
    "연간 EPS 기준 37.7116배, 동일 회계연도 분기합 기준 37.7536배. 분기합 기준이 0.0420배 높습니다."
)


def test_eps_expected_variation_uses_same_completed_price():
    assert all(x["pass"] for x in variant_checks(51, eps_snapshot(), _ANSWER))


@pytest.mark.parametrize(
    ("old", "new", "axis"),
    [
        ('"8.98"', '"8.89"', "number"),
        ('"2026-11-02"', '"2026-11-03"', "period"),
        ("/000032019326000024/", "/000032019326000026/", "provenance"),
        ("a8-kex991q4202609262026.htm", "different-exhibit.htm", "provenance"),
        (
            "https://www.sec.gov/Archives",
            "https://www.sec.gov.example/Archives",
            "provenance",
        ),
        ('"USD/주"', '"KRW/주"', "unit"),
    ],
)
def test_wrong_numbers_dates_units_and_sources_fail(old, new, axis):
    doc = eps_snapshot()
    doc["program"] = doc["program"].replace(old, new)
    assert any(
        not x["pass"] and x["axis"] == axis for x in variant_checks(51, doc, _ANSWER)
    )


def test_missing_panels_and_mutated_chat_do_not_pass():
    assert variant_checks(49, {}, "자료 확인 완료")[0]["pass"] is False
    altered = _ANSWER.replace("37.7536", "3.77536")
    assert any(
        not x["pass"] and x["axis"] == "number"
        for x in variant_checks(51, eps_snapshot(), altered)
    )
