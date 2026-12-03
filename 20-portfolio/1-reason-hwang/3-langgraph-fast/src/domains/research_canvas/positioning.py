"""Latest four Disaggregated Futures Only reports for the three COMEX metals."""

from datetime import date, timedelta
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


def read_positions(metal: str, weeks: int = 4) -> dict:
    if not 2 <= weeks <= 52:
        raise ValueError("조회 기간은 2~52주입니다.")
    columns = [field for pair in CATEGORIES.values() for field in pair]
    raw = read_source(
        CFTC_URL,
        params={
            "cftc_contract_market_code": MARKETS[metal],
            "$order": "report_date_as_yyyy_mm_dd DESC",
            "$limit": weeks + 1,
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
    weekly = []
    gross = []
    for before, after in zip(rows, rows[1:]):
        if date.fromisoformat(after["date"]) - date.fromisoformat(before["date"]) == timedelta(days=7):
            weekly.append({"date": after["date"], "previousDate": before["date"],
                           **{label: after[label] - before[label] for label in CATEGORIES}})
    for report in reversed(reports[:weeks]):
        for label, (long_field, short_field) in CATEGORIES.items():
            long_count, short_count = int(report[long_field]), int(report[short_field])
            gross.append({"date": report["report_date_as_yyyy_mm_dd"][:10], "category": label,
                          "long": long_count, "short": short_count, "net": long_count - short_count})
    prior = rows[-weeks-1] if len(rows) > weeks else None
    rows = rows[-weeks:]
    latest_week = weekly[-1] if weekly and weekly[-1]["date"] == rows[-1]["date"] else {}
    changes = [
        {"category": label, "변화": latest_week.get(label)}
        for label in CATEGORIES
    ]
    return {
        "source": "CFTC · Disaggregated Futures Only",
        "asOf": rows[-1]["date"],
        "rows": rows,
        "changes": changes, "weeklyChanges": weekly[-weeks:], "gross": gross,
        "windowChanges": [
            {"category": label, "startDate": prior["date"], "endDate": rows[-1]["date"],
             "netChange": rows[-1][label] - prior[label]}
            for label in CATEGORIES
        ] if prior and date.fromisoformat(rows[-1]["date"]) - date.fromisoformat(prior["date"]) == timedelta(weeks=weeks) else [],
        "columns": ["참여자", *(row["date"] for row in rows), "전주 대비"],
        "table": [
            [label, *(row[label] for row in rows), change["변화"]]
            for label, change in zip(CATEGORIES, changes, strict=True)
        ],
    }
