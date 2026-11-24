"""Latest four Disaggregated Futures Only reports for the three COMEX metals."""

import json

from .data import ResearchCanvasDataError, read_source

CFTC_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
MARKETS = {"gold": "088691", "silver": "084691", "copper": "085692"}
CATEGORIES = {
    "Managed Money": ("m_money_positions_long_all", "m_money_positions_short_all"),
    "Other Reportables": ("other_rept_positions_long", "other_rept_positions_short"),
    "Nonreportables": ("nonrept_positions_long_all", "nonrept_positions_short_all"),
    "Producer/Merchant": ("prod_merc_positions_long", "prod_merc_positions_short"),
    "Swap Dealers": ("swap_positions_long_all", "swap__positions_short_all"),
}


def read_positions(metal: str) -> dict:
    columns = [field for pair in CATEGORIES.values() for field in pair]
    raw = read_source(
        CFTC_URL,
        params={
            "cftc_contract_market_code": MARKETS[metal],
            "$order": "report_date_as_yyyy_mm_dd DESC",
            "$limit": 4,
            "$select": ",".join(["report_date_as_yyyy_mm_dd", *columns]),
        },
    )
    try:
        reports = json.loads(raw)
        rows = [
            {
                "date": report["report_date_as_yyyy_mm_dd"][:10],
                **{
                    label: int(report[long]) - int(report[short])
                    for label, (long, short) in CATEGORIES.items()
                },
            }
            for report in reversed(reports)
        ]
        if len(rows) < 2:
            raise ValueError("not enough reports")
    except (KeyError, TypeError, ValueError) as error:
        raise ResearchCanvasDataError(
            "CFTC 주간 보고서에서 비교할 관측값을 찾지 못했습니다."
        ) from error
    changes = [
        {"category": label, "변화": rows[-1][label] - rows[-2][label]}
        for label in CATEGORIES
    ]
    return {
        "source": "CFTC · Disaggregated Futures Only",
        "asOf": rows[-1]["date"],
        "rows": rows,
        "changes": changes,
        "columns": ["참여자", *(row["date"] for row in rows), "전주 대비"],
        "table": [
            [label, *(row[label] for row in rows), change["변화"]]
            for label, change in zip(CATEGORIES, changes, strict=True)
        ],
    }
