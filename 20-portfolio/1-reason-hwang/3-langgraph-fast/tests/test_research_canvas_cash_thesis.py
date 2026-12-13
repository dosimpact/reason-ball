import re

import pytest

from domains.research_canvas import cash_flow as cash
from domains.research_canvas.valuation import ValuationRequest, value_scenario

_QUARTERS = (
    ("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31")
)


def _cash_company(symbol, *, cfo_prior, cfo_latest, capex_prior, capex_latest):
    rows = []
    for year, cfo, capex in ((2023, cfo_prior, capex_prior), (2024, cfo_latest, capex_latest)):
        for index, (start, end) in enumerate(_QUARTERS, 1):
            fcf = cfo - capex
            rows.append({
                "start": f"{year}-{start}", "end": f"{year}-{end}", "filed": f"{year}-{end}",
                "links": [f"https://www.sec.gov/Archives/edgar/data/1/{year}000{index}/q.htm"],
                "sales": 250_000_000, "cfo": cfo, "capex": capex, "fcf": fcf,
                "sbc": 8_000_000, "margin": fcf / 2_500_000,
            })
    return {
        "symbol": symbol, "sector": "1234", "rows": rows, "shares": 50_000_000,
        "prior_shares": 45_000_000, "short": 0, "debt": 60_000_000, "cash": 20_000_000,
        "audit": {}, "capex_tag": cash.TAGS["capex"][0], "stale": False,
    }


def test_comparison_checks_competing_explanations_and_uses_both_quarter_sources():
    first = _cash_company("SAMPLE", cfo_prior=65e6, cfo_latest=80e6, capex_prior=30e6, capex_latest=55e6)
    second = _cash_company("OTHER", cfo_prior=70e6, cfo_latest=65e6, capex_prior=30e6, capex_latest=29e6)
    highlights = []
    table, notes = cash.compare([first, second], ai=True, highlights=highlights)
    text = " ".join(notes)
    assert len(table) == 8
    assert "SAMPLE 2024-12-31 vs 2023-12-31" in text
    assert "ΔFCF -10.00 = Δ영업현금 15.00 − Δ현금 설비투자 25.00" in text
    assert "영업현금 비율 +6.00%p, 현금 설비투자 비율 +10.00%p" in text
    assert "지출 증가가 영업현금 증가를 웃돌아" in text
    assert "OTHER 영업현금도 감소했습니다" in text
    assert "SAMPLE의" in highlights[0] and "OTHER의" not in highlights[0]
    assert all(link in text for link in (first["rows"][-1]["links"][0], first["rows"][-5]["links"][0]))


def test_does_not_infer_operating_improvement_from_working_capital_only():
    issuer = _cash_company("SAMPLE", cfo_prior=65e6, cfo_latest=80e6, capex_prior=30e6, capex_latest=55e6)
    for row in issuer["rows"]:
        row.update(inventory=0, receivables=0, payables=25e6 if row["end"].startswith("2024") else 0)
    highlights = []
    _, notes = cash.compare([issuer], ai=True, highlights=highlights)
    assert "SAMPLE의 전년 동기" not in highlights[0]
    assert "제거한 영업현금 변화는 -10.00" in " ".join(notes)
    checks = " ".join(cash.quality_notes(issuer))
    assert "항목 기여 변화 100.00" in checks and "영업현금 변화는 -40.00" in checks


def test_mismatched_fiscal_windows_remain_own_observations_only():
    first = _cash_company("SAMPLE", cfo_prior=65e6, cfo_latest=80e6, capex_prior=30e6, capex_latest=55e6)
    second = _cash_company("OTHER", cfo_prior=70e6, cfo_latest=65e6, capex_prior=30e6, capex_latest=29e6)
    second["rows"] = [{**row, "end": row["end"][:-2] + "27"} for row in second["rows"]]
    highlights = []
    table, notes = cash.compare([first, second], highlights=highlights)
    assert len(table) == 8
    assert any("직접 비교를 보류" in note for note in highlights)
    assert "공통 기간 ·" not in " ".join(notes)


def test_recovery_bidirectional_hurdles_keep_accounting_inputs_and_price():
    issuer = _cash_company("SAMPLE", cfo_prior=65e6, cfo_latest=35e6, capex_prior=35e6, capex_latest=55e6)
    price = {"time": "2025-01-10", "close": 15.0}
    summary = []
    models, notes = cash.scenarios(issuer, price, highlights=summary)
    text = " ".join(notes)
    assert len(models) == 4 and all(model["inputs"]["price"] == 15 for model in models)
    assert "기준 가치" in summary[0] and price["time"] in summary[0]
    assert "연 0%" in text and "연 10%" in text and "1년 차 점검 기준" in text
    match = re.search(r"설명할 연매출 성장률은 ([+-]?\d+\.\d+)%입니다", text)
    assert match and match[1] is not None
    # Vary only implied sales growth, preserving the independently observed target margin.
    counterfactual = ValuationRequest(**{
        **models[-1]["inputs"], "growth_pct": float(match[1]),
    })
    assert value_scenario(counterfactual)["rows"][0]["perShare"] == pytest.approx(15, abs=0.012)


def test_sbc_lease_and_share_risk_are_separated_from_standard_cash_flow():
    issuer = _cash_company("SAMPLE", cfo_prior=70e6, cfo_latest=65e6, capex_prior=30e6, capex_latest=29e6)
    for row in issuer["rows"][-4:]:
        row["lease_principal"] = 12e6
    notes = " ".join(cash.quality_notes(issuer))
    assert "금융리스 원금 현금지급 48.00" in notes and "기간 현금잉여는 96.00" in notes
    assert "주식보상 32.00" in notes and "주당가치는 -10.00%" in notes
    issuer["rows"][-1]["lease_principal"] = None
    missing = " ".join(cash.quality_notes(issuer))
    assert "금융리스 원금의 TTM 공시를 모두 확보하지 못했습니다" in missing
    assert "기간 현금잉여는" not in missing


def test_recovery_sales_hurdle_discloses_unbracketed_market_price():
    issuer = _cash_company("SAMPLE", cfo_prior=65e6, cfo_latest=35e6, capex_prior=35e6, capex_latest=55e6)
    models, notes = cash.scenarios(issuer, {"time": "2025-01-10", "close": 10000.0})
    assert len(models) == 4 and "−25%~50%에서 검산 가능한 단일 해를 찾지 못했습니다" in " ".join(notes)
    assert "종가를 설명할 연매출 성장률은" not in " ".join(notes)
