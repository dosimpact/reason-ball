"""Check a captured OECD checklist against separately downloaded source artifacts."""

import csv
import json
import math
import re
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from graph.agents.research_canvas_agent.nodes.openui.program import statements

_HEADERS = ["공통 관측월", "OECD 지수", "FRED 지수", "OECD−FRED (포인트)"]
_OECD = (
    "https://data-explorer.oecd.org/vis?df%5Bag%5D=OECD.SDD.STES"
    "&df%5Bds%5D=dsDisseminateFinalDMZ&df%5Bid%5D=DSD_STES%40DF_CLI"
    "&df%5Bvs%5D=4.1&dq=USA.M.LI...AA...H"
)
_FRED = "https://fred.stlouisfed.org/data/USALOLITOAASTSAM"


def _reference_oecd(path):
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        rows = {
            f"{r['TIME_PERIOD']}-01": float(r["OBS_VALUE"])
            for r in csv.DictReader(csv_file)
            if (
                r["REF_AREA"],
                r["FREQ"],
                r["MEASURE"],
                r["UNIT_MEASURE"],
                r["ADJUSTMENT"],
                r["TRANSFORMATION"],
                r["METHODOLOGY"],
                r["UNIT_MULT"],
            )
            == ("USA", "M", "LI", "IX", "AA", "IX", "H", "0")
            and r["OBS_VALUE"]
        }
    return dict(sorted(rows.items()))


def _reference_fred(path):
    page = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    rows = {}
    update = None
    for heading in page.select("tr > th"):
        next_value = heading.find_next_sibling("td")
        if next_value is None:
            continue
        label = heading.get_text(strip=True)
        value = next_value.get_text(strip=True)
        if label == "Last Updated":
            date_match = re.match(r"\d{4}-\d{2}-\d{2}", value)
            update = date_match[0] if date_match else None
        elif re.fullmatch(r"\d{4}-\d{2}-01", label) and re.fullmatch(
            r"-?\d+(\.\d+)?", value
        ):
            rows[label] = float(value)
    return dict(sorted(rows.items())), update


def _bindings(parts):
    snapshot = parts.get("cli", "").partition(" = ")[2]
    comparison = parts.get("cycleComparison", "")
    # Saved OpenUI lifts nested tables into referenced declarations.
    for name, line in parts.items():
        if (
            re.search(r"\b" + re.escape(name) + r"\b", comparison)
            and " = Table(" in line
        ):
            comparison = line
            break
    match = re.search(r"Table\((?=\[)", comparison)
    try:
        chart = json.loads(snapshot)["rows"]
        if not isinstance(chart, list) or not all(isinstance(r, dict) for r in chart):
            return [], [], []
        if not match:
            return chart, [], []
        head, pos = json.JSONDecoder().raw_decode(comparison, match.end())
        tail = comparison[pos:].lstrip(", ")
        table, _ = json.JSONDecoder().raw_decode(tail)
        return chart, head, table if isinstance(table, list) else []
    except (KeyError, TypeError, ValueError):
        return [], [], []


def _matches(actual, expected, tolerance=1e-8):
    return (
        isinstance(actual, int | float)
        and not isinstance(actual, bool)
        and math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance)
    )


def _claims(text):
    return re.findall(
        r"(OECD 원자료|FRED 재배포) (\d{4}-\d{2}) · (\d+(?:\.\d+)?)", text
    )


def cli_checks(document, answer, folder):
    """Leave the reference unassessed until aligned external snapshots exist."""
    if folder is None:
        return []
    folder = Path(folder)
    source_files = (folder / "oecd-cli.csv", folder / "fred-cli.html")
    if any(not f.is_file() or not f.stat().st_size for f in source_files):
        return []
    oecd = _reference_oecd(source_files[0])
    fred, update = _reference_fred(source_files[1])
    if not oecd or not fred:
        return []

    parts = statements(document.get("program") or "")
    chart, header, table = _bindings(parts)
    source_text = parts.get("cycleComparison", "")
    source_evidence = parts.get("cycleCoverage", "")
    screen_claims = _claims(source_text)
    answer_claims = _claims(answer)
    latest_dates = [max(oecd), max(fred)]
    latest_values = [oecd[max(oecd)], fred[max(fred)]]
    chart_dates = [r.get("date") for r in chart]
    table_dates = [r[0] for r in table if isinstance(r, list) and len(r) == 4]
    expected_dates = sorted(oecd.keys() & fred.keys())[-12:]
    fetched = re.search(r"조회일 (\d{4}-\d{2}-\d{2}) UTC", source_evidence)
    try:
        valid_fetch = bool(
            fetched
            and date.fromisoformat(fetched[1]) > date.fromisoformat(latest_dates[0])
        )
    except ValueError:
        valid_fetch = False
    program_claim_dates = [(name, period) for name, period, _ in screen_claims]
    return [
        {
            "axis": "period",
            "pass": bool(
                valid_fetch
                and chart_dates == list(oecd)[-12:]
                and expected_dates == table_dates
                and program_claim_dates
                == [
                    ("OECD 원자료", latest_dates[0][:7]),
                    ("FRED 재배포", latest_dates[1][:7]),
                ]
                and screen_claims == answer_claims
            ),
            "evidence": [
                "공식 관측월 / FRED 관측월",
                latest_dates,
                "공통 월",
                len(expected_dates),
            ],
        },
        {
            "axis": "number",
            "pass": bool(
                chart
                and table
                and len(screen_claims) == 2
                and all(
                    r.get("date") in oecd and _matches(r.get("value"), oecd[r["date"]])
                    for r in chart
                )
                and len(table) == len(table_dates)
                and all(
                    r[0] in oecd
                    and r[0] in fred
                    and _matches(r[1], oecd[r[0]])
                    and _matches(r[2], fred[r[0]])
                    and _matches(r[3], oecd[r[0]] - fred[r[0]], 0.0000051)
                    for r in table
                )
                and all(
                    _matches(float(claim[2]), peak, 0.0000051)
                    for claim, peak in zip(screen_claims, latest_values, strict=True)
                )
                and screen_claims == answer_claims
            ),
            "evidence": ["별도 원자료의 지수·개정 차이", latest_values],
        },
        {
            "axis": "unit",
            "pass": header == _HEADERS
            and "장기 추세 100 기준" in parts.get("cycle", ""),
            "evidence": ["공통 월 표 단위, 경기 추세 기준 100", header],
        },
        {
            "axis": "provenance",
            "pass": bool(
                f"]({_OECD})" in source_text
                and f"]({_FRED})" in source_text
                and "기록 기준 OECD 원자료" in source_evidence
                and update
                and f"FRED 갱신일 {update}" in source_evidence
                and "OECD 관측월별 발표일 미확인" in source_evidence
            ),
            "evidence": ["OECD 직접 조회와 FRED 재배포", _OECD, _FRED, update],
        },
        {
            "axis": "ux",
            "pass": bool(
                "data:@Each(months" in parts.get("cliLine", "")
                and "@Take(cli.rows" in parts.get("months", "")
                and 'chosen = @Find(months,"date",chosenMonth)' == parts.get("chosen")
                and "cli:@Round(chosen.value,2)" in parts.get("assessment", "")
                and "@Set($history," in parts.get("save", "")
                and all(
                    word in parts.get("checklist", "")
                    for word in ("주문·수요", "신용 여건", "고용", "판단 근거")
                )
            ),
            "evidence": "동일 관측월 연결과 체크리스트 저장 선언 검사. 브라우저 동작은 별도.",
        },
    ]
