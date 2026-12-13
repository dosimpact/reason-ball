"""Verified point-in-time common stock counts from SEC inline XBRL."""

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup

_TAGS = {
    "dei:EntityCommonStockSharesOutstanding": "cover",
    "us-gaap:CommonStockSharesOutstanding": "balanceSheet",
}
_STOCK_AXIS = {"us-gaap:StatementClassOfStockAxis", "dei:StatementClassOfStockAxis"}
_NON_COMMON = re.compile(r"preferred|preference|treasury|noncontrolling|warrant|redeemable", re.IGNORECASE)
_COMMON_CLASS = re.compile(r"common|ordinary|^Class[A-Z0-9]+(?:Stock|Shares)?Member$", re.IGNORECASE)


def _member(context):
    dimensions = context.find_all(["xbrldi:explicitmember", "xbrldi:typedmember"])
    if not dimensions:
        return ""
    if len(dimensions) != 1 or dimensions[0].name != "xbrldi:explicitmember":
        return None
    dim = dimensions[0]
    if dim.get("dimension") not in _STOCK_AXIS:
        return None
    member = dim.get_text(strip=True).rpartition(":")[2]
    if _NON_COMMON.search(member) or not _COMMON_CLASS.search(member):
        return None
    return member


def _context_index(soup, entity_cik: str, reporting_end: date, filed: date):
    contexts = {}
    for context in soup.find_all("xbrli:context"):
        identifiers = context.find_all("xbrli:identifier")
        instants = context.find_all("xbrli:instant")
        if len(identifiers) != 1 or len(instants) != 1:
            continue
        identity = identifiers[0]
        if identity.get("scheme") != "http://www.sec.gov/CIK" or identity.get_text(strip=True).lstrip("0") != entity_cik.lstrip("0"):
            continue
        try:
            observed = date.fromisoformat(instants[0].get_text(strip=True))
        except ValueError:
            continue
        if member := _member(context):
            contexts[context.get("id")] = (observed, member)
        elif member == "":
            contexts[context.get("id")] = (observed, "")
    return {
        key: value for key, value in contexts.items()
        if key and reporting_end <= value[0] <= filed
    }


def _shares(tag):
    if tag.get("sign") == "-" or tag.get("xsi:nil") in {"true", "1"}:
        return None
    raw = re.sub(r"[,\s]", "", tag.get_text())
    if not re.fullmatch(r"\d+(?:\.\d+)?", raw):
        return None
    try:
        scale = int(str(tag.get("scale") or "0"))
        if not 0 <= scale <= 12:
            return None
        value = Decimal(raw) * 10**scale
        if not 0 <= value <= 10**16 or value != value.to_integral_value():
            return None
    except (ValueError, InvalidOperation, OverflowError):
        return None
    return int(value)


def _stock_facts(soup, contexts):
    units = {
        u.get("id") for u in soup.find_all("xbrli:unit")
        if len(meta := u.find_all("xbrli:measure")) == 1
        and meta[0].get_text(strip=True) == "xbrli:shares"
        and not u.find("xbrli:divide")
    }
    found = defaultdict(lambda: defaultdict(set))
    for fact in soup.find_all("ix:nonfraction"):
        tag = _TAGS.get(str(fact.get("name")))
        context = contexts.get(fact.get("contextref"))
        if not tag or not context or fact.get("unitref") not in units:
            continue
        if (amount := _shares(fact)) is not None:
            observed, member = context
            found[(tag, observed)][member].add(amount)
    return found


def select_share_basis(raw: str, *, cik: str, reporting_end: str, filed: str, cutoff: str) -> dict | None:
    """Select the latest same-date aggregate or a reconciled common-class sum."""
    end, submitted, through = map(date.fromisoformat, (reporting_end, filed, cutoff))
    if not end <= submitted <= through:
        return None
    # SEC HTML is inline XBRL. Strip the XML declaration and keep namespaced tags.
    soup = BeautifulSoup(re.sub(r"^\s*<\?xml[^>]+\?>", "", raw), "lxml")
    contexts = _context_index(soup, cik, end, submitted)
    buckets = _stock_facts(soup, contexts)
    known_active = {
        member for (tag, observed), group in buckets.items() if tag == "balanceSheet" and observed == end
        for member, figures in group.items() if member and any(figures)
    }
    for (tag, observed), group in sorted(
        buckets.items(), key=lambda item: (item[0][0] == "cover", item[0][1]), reverse=True
    ):
        if any(len(values) != 1 for values in group.values()):
            continue
        amounts = {label: next(iter(values)) for label, values in group.items()}
        aggregate = amounts.pop("", None)
        if aggregate:
            if amounts and (known_active <= amounts.keys()) and sum(amounts.values()) != aggregate:
                continue
            return {
                "shares": aggregate, "asOf": observed.isoformat(), "basis": tag,
                "classes": amounts if sum(amounts.values()) == aggregate else {},
            }
        if tag == "cover" and len(amounts) >= 2 and known_active <= amounts.keys() and sum(amounts.values()) > 0:
            return {
                "shares": sum(amounts.values()), "asOf": observed.isoformat(),
                "basis": "coverClassSum", "classes": dict(sorted(amounts.items())),
            }
    return None
