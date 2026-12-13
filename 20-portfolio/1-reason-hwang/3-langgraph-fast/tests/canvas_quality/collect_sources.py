"""Opt-in reference acquisition. Never read an answer or a saved draft."""

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from domains.research_canvas.data import (
    read_fred_observations,
    read_sec_json,
    read_source,
    sec_symbols,
)
from domains.research_canvas.positioning import CFTC_URL, MARKETS
from graph.shared.tools.yahoo_finance import fetch_historical_prices


def collect(folder):
    folder.mkdir(exist_ok=True, parents=True)

    def save(name, url, reader):
        path = folder / (name + ".json")
        if path.exists():
            return
        try:
            obj = reader()
            path.write_text(
                json.dumps(
                    {
                        "source": url,
                        "observedAt": datetime.now(UTC).isoformat(),
                        "data": obj,
                    },
                    ensure_ascii=False,
                    allow_nan=False,
                )
            )
            print(name, len(obj), flush=True)
        except Exception as exc:  # noqa: BLE001 - isolate unavailable providers
            print(name, type(exc).__name__, flush=True)

    for ticker, interval, n, adjust in [
        ("SPY", "1d", 60, True),
        ("QQQ", "1d", 60, True),
        ("AAPL", "1d", 60, True),
        ("AAPL", "1d", 60, False),
        ("SPY", "1wk", 52, True),
    ]:

        def prices(ticker=ticker, interval=interval, n=n, adjust=adjust):
            bars = fetch_historical_prices(ticker, interval, n + 251, adjust).prices
            return [
                {
                    "date": p.trading_date.isoformat(),
                    "high": float(p.high),
                    "low": float(p.low),
                    "close": float(p.close),
                    "volume": p.volume,
                    "adjusted": adjust,
                    "currency": p.currency,
                    "partial": p.is_partial,
                }
                for p in bars
            ]

        save(
            f"{ticker}-{interval}-{int(adjust)}",
            f"https://finance.yahoo.com/quote/{ticker}/history/",
            prices,
        )
    for series in [
        "T10YIE",
        "STLPPM",
        "DFEDTARL",
        "DFEDTARU",
        "DFF",
        "WALCL",
        "WDTGAL",
        "RRPONTSYD",
        "ECBASSETSW",
        "JPNASSETS",
        "CPIAUCSL",
        "CPILFESL",
        "PCEPI",
        "PCEPILFE",
        "DCOILWTICO",
        "PPIFIS",
        "PPCDFSA066MSFRBPHI",
        "PRCDFSA066MSFRBPHI",
        "CUSR0000SAC",
        "CUSR0000SAS",
        "CES0500000003",
        "USALOLITOAASTSAM",
    ]:
        save(
            series,
            "https://fred.stlouisfed.org/series/" + series,
            lambda series=series: read_fred_observations(
                series, date.today() - timedelta(days=365 * 5)
            ),
        )
    for market, code in MARKETS.items():
        save(
            market,
            CFTC_URL,
            lambda code=code: json.loads(
                read_source(
                    CFTC_URL,
                    params={
                        "cftc_contract_market_code": code,
                        "$order": "report_date_as_yyyy_mm_dd DESC",
                        "$limit": 5,
                    },
                )
            ),
        )
    for company in sec_symbols():
        if company["ticker"] not in ("NVDA", "MSFT", "AAPL"):
            continue
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{company['cik']}.json"

        def facts(url=url):
            raw = read_sec_json(url)["facts"]["us-gaap"]
            return {
                k: [
                    r
                    for r in raw[k]["units"].get("USD", [])
                    if r.get("start", "") >= "2022-01-01"
                ]
                for k in (
                    "RevenueFromContractWithCustomerExcludingAssessedTax",
                    "Revenues",
                    "OperatingIncomeLoss",
                    "NetIncomeLoss",
                )
                if k in raw
            }

        save(company["ticker"], url, facts)

    from domains.research_canvas.oecd_cli import FRED_TABLE, OECD_DATA

    archive = "https://www.sec.gov/Archives/edgar/data/1569205/000156920526000014/"
    for file, url, params in [
        (
            "oecd-cli.csv",
            OECD_DATA,
            {"startPeriod": f"{date.today().year - 3}-01", "format": "csvfile"},
        ),
        ("fred-cli.html", FRED_TABLE, {}),
        *((name, archive + name, {}) for name in ("primary_doc.xml", "FLLPq32026.xml")),
    ]:
        path = folder / file
        if not path.exists():
            raw = read_source(url, params=params, sec=url.startswith(archive))
            path.write_text(raw)
    from filing_sources import filing_sources
    from transport_checks import FLEET, collect_fleet

    save("fleet", FLEET, collect_fleet)
    filing_sources(save)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    collect(parser.parse_args().folder)
