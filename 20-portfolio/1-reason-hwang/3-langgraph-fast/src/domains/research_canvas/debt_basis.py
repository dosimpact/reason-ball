"""Resolve debt scope from the face of the balance sheet, not a tag name alone."""

import re
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup


def classified_debt(raw, end, current, total):
    doc = BeautifulSoup(re.sub(r"^\s*<\?xml.*?\?>", "", raw), "lxml")
    contexts = {
        str(node.get("id"))
        for node in doc.find_all("xbrli:context")
        if not node.find(["xbrldi:explicitmember", "xbrldi:typedmember"])
        and (day := node.find("xbrli:instant"))
        and day.get_text(strip=True) == end
    }
    units = {
        str(u.get("id"))
        for u in doc.find_all("xbrli:unit")
        if u.get_text(strip=True).split(":")[-1] == "USD"
    }
    for table in doc.find_all("table"):
        rows = [
            row for row in table.find_all("tr") if row.find_parent("table") is table
        ]
        tags = {}
        for index, row in enumerate(rows):
            for cell in row.find_all("ix:nonfraction"):
                if (
                    cell.get("contextref") not in contexts
                    or cell.get("unitref") not in units
                ):
                    continue
                tag = str(cell.get("name", "")).removeprefix("us-gaap:")
                if tag not in (
                    "LongTermDebtCurrent",
                    "LongTermDebt",
                    "LiabilitiesCurrent",
                    "Liabilities",
                ):
                    continue
                try:
                    value = Decimal(
                        cell.get_text(strip=True).replace(",", "")
                    ) * 10 ** int(str(cell.get("scale", "0")))
                except (InvalidOperation, ValueError):
                    continue
                if tag not in tags:
                    tags[tag] = (index, value)
        if len(tags) == 4:
            a, x = tags["LongTermDebtCurrent"]
            b, y = tags["LongTermDebt"]
            if (
                a < tags["LiabilitiesCurrent"][0] < b < tags["Liabilities"][0]
                and x == current
                and y == total
            ):
                return True
    return False


def reconcile_debt(latest, end, read):
    current = latest("LongTermDebtCurrent")
    noncurrent = latest("LongTermDebtNoncurrent")
    total = latest("LongTermDebt")
    if current is not None and noncurrent is not None:
        if total is not None and total not in (noncurrent, current + noncurrent):
            return None, "장기부채 합계와 유동·비유동 합계 충돌로 평가 보류."
        debt = current + noncurrent
    elif total is None:
        return None, "장기부채 범위 미확인."
    elif not current:
        return (
            total,
            "장기부채 보고액을 사용했습니다. 별도 유동분이 확인되지 않으면 포함 여부는 미확인입니다.",
        )
    elif classified_debt(read(), end, current, total):
        noncurrent = total
        debt = current + total
    else:
        return (
            None,
            "장기부채 유동분이 합계에 포함되는지 원문에서 구별하지 못해 평가를 보류합니다.",
        )
    return debt, (
        f"{end} 장기부채 분류(백만 USD) · 유동분 {current / 1e6:,.2f} + 비유동분 {noncurrent / 1e6:,.2f} = {debt / 1e6:,.2f}. 합계를 별도 가산하지 않았습니다."
    )
