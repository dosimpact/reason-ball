"""Build comparable, sourced standalone revenue observations from SEC Company Facts."""

from datetime import date, timedelta
from math import isfinite
from urllib.parse import urlsplit

from .data import SEC_METRICS, _duration_matches, _filing_url


def _revenue_fact(cik, tag, fact, filings, through):
    """Match the issuer's report, not a comparative column bearing next year's fy/fp."""
    try:
        start, end, filed = (date.fromisoformat(fact[key]) for key in ("start", "end", "filed"))
        value = fact["val"]
        accession = fact["accn"]
        form = fact["form"]
        url = _filing_url(cik, accession)
        year, period = fact.get("fy"), fact.get("fp")
        if (
            not url or (accession, form, end, filed) not in filings
            or filed < end or (through and filed > through)
            or type(value) not in (int, float) or not isfinite(value)
            or type(year) is not int or not 1900 <= year <= 2199
        ):
            return None
    except (TypeError, KeyError, ValueError, OverflowError):
        return None
    if form in {"10-K", "10-K/A"} and period == "FY":
        period = "Q4"
    elif form not in {"10-Q", "10-Q/A"} or period not in ("Q1", "Q2", "Q3"):
        return None
    return {
        "metric": "revenue", "unit": "USD", "value": value, "tag": tag,
        "periodStart": start.isoformat(), "periodEnd": end.isoformat(),
        "fiscalYear": year, "fiscalQuarter": period, "form": form,
        "accession": accession, "filed": filed.isoformat(), "filingUrl": url,
    }


def _version(row):
    return row["filed"], row["form"].endswith("/A"), row.get("accession", "")


def _keep_latest(group, key, row):
    if key not in group or _version(row) > _version(group[key]):
        group[key] = row


def reported_revenue(cik, facts, filings, through):
    reports = {(f["accession"], f["form"], f["end"], f["filed"]) for f in filings}
    direct, annual, nine_month = {}, {}, {}
    for tag in SEC_METRICS["revenue"]:
        for fact in facts.get(tag, {}).get("units", {}).get("USD", []):
            row = _revenue_fact(cik, tag, fact, reports, through)
            if row is None:
                continue
            start, end = date.fromisoformat(row["periodStart"]), date.fromisoformat(row["periodEnd"])
            if _duration_matches(start, end, False):
                _keep_latest(direct, end, row)
            elif row["fiscalQuarter"] == "Q4" and _duration_matches(start, end, True):
                _keep_latest(annual, end, row)
            elif row["fiscalQuarter"] == "Q3" and 255 <= (end - start).days <= 285:
                _keep_latest(nine_month, (tag, row["fiscalYear"], row["periodStart"]), row)

    for end, full in annual.items():
        interim = nine_month.get((full["tag"], full["fiscalYear"], full["periodStart"]))
        if end in direct or not interim:
            continue
        start = date.fromisoformat(interim["periodEnd"]) + timedelta(days=1)
        if not _duration_matches(start, end, False):
            continue
        direct[end] = {
            **full, "periodStart": start.isoformat(), "value": full["value"] - interim["value"],
            "quarterlySource": "annualMinusNineMonths", "annualValue": full["value"],
            "nineMonthValue": interim["value"], "nineMonthUrl": interim["filingUrl"],
            "nineMonthEnd": interim["periodEnd"], "nineMonthFiled": interim["filed"],
        }
    return [direct[end] for end in sorted(direct, reverse=True)]


def _sec_link(url):
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and parsed.netloc == "www.sec.gov" and parsed.path.startswith("/Archives/")
    except (TypeError, ValueError, AttributeError):
        return False


def _revenue_periods(snapshot):
    periods = {}
    for row in snapshot.get("rows", []):
        try:
            start, end, filed = (date.fromisoformat(row[key]) for key in ("periodStart", "periodEnd", "filed"))
            if (row["metric"] != "revenue" or row["unit"] != "USD"
                    or row["form"] not in {"10-K", "10-K/A", "10-Q", "10-Q/A"}
                    or not _duration_matches(start, end, False) or filed < end
                    or type(row["value"]) not in (float, int) or not isfinite(row["value"])
                    or not _sec_link(row["filingUrl"])):
                continue
            if row.get("quarterlySource") == "annualMinusNineMonths" and (
                not _sec_link(row.get("nineMonthUrl")) or row["annualValue"] - row["nineMonthValue"] != row["value"]
            ):
                continue
            _keep_latest(periods, end, row)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return periods


def _with_growth(row, periods):
    year, quarter = row.get("fiscalYear"), row.get("fiscalQuarter")
    end = date.fromisoformat(row["periodEnd"])
    result = {**row, "revenueUsdBillions": row["value"] / 1e9, "yoyPct": None}
    if type(year) is not int or quarter not in ("Q1", "Q2", "Q3", "Q4"):
        return result
    prior = [old for day, old in periods.items() if 350 <= (end - day).days <= 380
             and old.get("fiscalYear") == year - 1 and old.get("fiscalQuarter") == quarter]
    if len(prior) == 1 and prior[0]["value"] > 0:
        base = prior[0]
        result.update(
            yoyPct=round((row["value"] / base["value"] - 1) * 100, 2),
            yoyBaseEnd=base["periodEnd"], yoyBaseValue=base["value"], yoyBaseUrl=base["filingUrl"],
        )
        if base.get("nineMonthUrl"):
            result["yoyBaseNineMonthUrl"] = base["nineMonthUrl"]
    return result


def revenue_window(snapshot, count):
    """Preserve missing fiscal quarters rather than substituting older observations."""
    periods = _revenue_periods(snapshot)
    ends = set(periods)
    for item in [*snapshot.get("quarterlyFilings", []), *snapshot.get("annualFinancials", [])]:
        try:
            end = date.fromisoformat(item["periodEnd"])
            if end <= date.fromisoformat(item["filed"]):
                ends.add(end)
        except (KeyError, ValueError, TypeError):
            continue
    rows, missing = [], []
    for offset in reversed(range(count)):
        expected = max(ends) - timedelta(days=91 * offset) if ends else None
        day = min(ends, key=lambda day: (abs(day - expected), day)) if ends else None
        if not day or abs((day - expected).days) > 14:
            missing.append(f"최근 공시 기준 {offset + 1}번째 분기")
        elif day not in periods:
            missing.append(day.isoformat())
        else:
            rows.append(_with_growth(periods[day], periods))
    return rows, missing
