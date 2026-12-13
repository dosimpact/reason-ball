"""Independent EDGAR filing and iXBRL reference acquisition for the fixed QA sample."""

import re
from datetime import date

from lxml import html

from domains.research_canvas.data import read_sec_json, read_source
from domains.research_canvas.sec_quarters import _exhibit


def filing_sources(save):
    for ticker, issuer in [("AAPL", 320193), ("NVDA", 1045810)]:
        url = f"https://data.sec.gov/submissions/CIK{issuer:010d}.json"
        data = read_sec_json(url)["filings"]["recent"]
        rows = [
            dict(zip(data, vals, strict=True))
            for vals in zip(*data.values(), strict=True)
        ]
        filing = next(t for t in rows if t["form"] == "10-K")

        def base(row, issuer=issuer):
            return f"https://www.sec.gov/Archives/edgar/data/{issuer}/{row['accessionNumber'].replace('-', '')}"

        report = base(filing) + "/" + filing["primaryDocument"]

        def extract(report=report, filing=filing):
            doc = html.fromstring(
                read_source(report, sec=True, max_bytes=24000000).encode()
            )
            facts = []
            for x in doc.xpath("//*[@name and @contextref]"):
                if not x.get("name").endswith(
                    (
                        "NumberOfSignificantVendors",
                        "ExcessInventoryPurchaseObligationsCurrent",
                    )
                ):
                    continue
                when = doc.get_element_by_id(x.get("contextref")).text_content()[-10:]
                raw = x.text_content().strip().replace(",", "")
                if when == filing["reportDate"]:
                    words = [
                        "zero",
                        "one",
                        "two",
                        "three",
                        "four",
                        "five",
                        "six",
                        "seven",
                        "eight",
                        "nine",
                        "ten",
                    ]
                    value = int(raw) if raw.isdecimal() else words.index(raw.lower())
                    facts.append(
                        {
                            "metric": x.get("name"),
                            "date": when,
                            "unit": x.get("unitref"),
                            "value": value * 10 ** int(x.get("scale", "0")),
                        }
                    )
            return {
                "facts": facts,
                "text": " ".join(doc.text_content().split()),
                "date": filing["reportDate"],
                "filed": filing["filingDate"],
            }

        save(ticker + "-annual", report, extract)
        if ticker != "AAPL":
            continue
        earnings = next(
            t
            for t in rows
            if t["form"] == "8-K"
            and "2.02" in t["items"]
            and t["filingDate"] <= filing["filingDate"]
        )
        exhibit = _exhibit(base(earnings), earnings["primaryDocument"])
        if not exhibit:
            raise ValueError("Missing SEC exhibit")

        def eps(
            exhibit=exhibit, issuer=issuer, earnings=earnings, filing=filing, base=base
        ):
            gaap = read_sec_json(
                f"https://data.sec.gov/api/xbrl/companyfacts/CIK{issuer:010d}.json"
            )["facts"]["us-gaap"]
            facts = gaap["EarningsPerShareDiluted"]["units"]["USD/shares"]
            values = {}
            for r in facts:
                if (
                    r["form"] != "10-Q"
                    or r["filed"] > earnings["filingDate"]
                    or not 80
                    <= (
                        date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])
                    ).days
                    <= 100
                ):
                    continue
                values.setdefault(
                    r["end"],
                    [
                        r["val"],
                        r["filed"],
                        base({"accessionNumber": r["accn"]})
                        + "/"
                        + r["accn"]
                        + "-index.htm",
                    ],
                )
            doc = html.fromstring(read_source(exhibit, sec=True))
            table = next(
                x
                for x in doc.xpath("//table")
                if "Three Months Ended" in x.text_content()
                and "Diluted" in x.text_content()
            )
            end = date.fromisoformat(filing["reportDate"])
            assert end.strftime("%B %-d, %Y") in re.sub(
                r",\s*", ", ", " ".join(table.text_content().split())
            )
            row = next(
                x
                for x in table.xpath(".//tr")
                if x.text_content().strip().startswith("Diluted")
            )
            amount = re.search(r"Diluted\s*\$\s*([0-9.]+)", row.text_content())
            if not amount:
                raise ValueError("Missing diluted EPS")
            values[end.isoformat()] = [
                float(amount[1]),
                earnings["filingDate"],
                exhibit,
            ]
            return {k: values[k] for k in sorted(values)[-4:]}

        save("eps", exhibit, eps)
