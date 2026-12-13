from datetime import date

import pytest

from domains.research_canvas import oecd_cli
from domains.research_canvas.data import ResearchCanvasDataError

HEADER = (
    "REF_AREA,FREQ,MEASURE,UNIT_MEASURE,ACTIVITY,ADJUSTMENT,TRANSFORMATION,"
    "TIME_HORIZ,METHODOLOGY,TIME_PERIOD,OBS_VALUE,OBS_STATUS,UNIT_MULT\n"
)
GOOD = "USA,M,LI,IX,_Z,AA,IX,_Z,H,2024-07,101.07,A,0\n"


@pytest.mark.parametrize("row", [
    GOOD.replace("USA", "CAN"),
    GOOD.replace(",AA,", ",TR,"),
    GOOD.replace("2024-07", "2024-08"),
    GOOD.replace(",A,0", ",A,1"),
    GOOD.replace(",A,0", ",M,0"),
    GOOD.replace("101.07", "NaN"),
])
def test_oecd_csv_drops_wrong_dimensions_future_observations_and_missing_values(row):
    assert oecd_cli._oecd_rows(
        HEADER + row, date(2024, 1, 1), date(2024, 7, 31)
    ) == []


def test_oecd_csv_does_not_arbitrarily_select_conflicting_duplicate_values():
    with pytest.raises(ResearchCanvasDataError, match="서로 다릅니다"):
        oecd_cli._oecd_rows(
            HEADER + GOOD + GOOD.replace("101.07", "103.25"),
            date(2024, 1, 1), date(2024, 7, 31),
        )


@pytest.mark.asyncio
async def test_official_rows_and_fred_redistribution_keep_different_observation_dates(monkeypatch):
    class FixedDate(date):
        @classmethod
        def fromordinal(cls, ordinal):
            # The date window can end in the 2024-07 observation below.
            return date(2024, 7, 31)

    def read(url, **kwargs):
        if url == oecd_cli.OECD_DATA:
            assert kwargs["params"]["endPeriod"] == "2024-07"
            return HEADER + GOOD + GOOD.replace("2024-07", "2024-06")
        assert url == oecd_cli.FRED_TABLE
        return """<table><tr><th>Last Updated</th><td>2024-07-15 CST</td></tr>
        <tr><th>2024-06-01</th><td>100.05</td></tr></table>"""

    monkeypatch.setattr(oecd_cli, "date", FixedDate)
    monkeypatch.setattr(oecd_cli, "read_source", read)
    snapshot = await oecd_cli.cli_comparison()

    assert snapshot["oecd"][-1] == {"date": "2024-07-01", "value": 101.07}
    assert snapshot["fred"][-1] == {"date": "2024-06-01", "value": 100.05}
    assert snapshot["fredUpdated"] == "2024-07-15"
    assert snapshot["common"] == [["2024-06-01", 101.07, 100.05, 1.02]]
