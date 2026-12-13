"""Refresh a prior hypothetical valuation in place, without touching unrelated panels."""

import json
import re

from .rich_text import editable_bindings, rich_text_document


def owner_revision(document, parts, report, card, table_expression, selected):
    if not report.get("ownerRevision") or not report.get("decision"):
        return None
    statements, ids, updates = [], [], {}
    state = document.get("state") or {}
    table = ["| 항목 | 값·단위 |", "| --- | --- |"]
    table.extend(f"| {row[0]} | {row[1]} |" for row in report["rows"])
    decision = "\n\n".join(report["decision"])
    memo = "영업현금에서 현금 설비투자와 일시 유입을 빼고 FCFF의 대용치로 할인했습니다. 운전자본 유입이 사라진다는 가정에서 전액 반복안은 비교용입니다. 다음 실적에서 지급 시점 변화와 반복 영업현금을 분리하고 유지 투자가 줄지 않았는지 확인하세요."
    by_name = {
        block.get("declaration"): block["id"] for block in document.get("blocks", [])
    }
    for block in document.get("blocks", []):
        name = block.get("declaration")
        if name in by_name and by_name[name] in ids:
            continue
        if name not in parts or (selected and block["id"] not in selected):
            continue
        line = parts[name]
        bindings = editable_bindings(parts, {name})
        ref = next(iter(bindings)) if len(bindings) == 1 else None
        if ref:
            text = (
                json.dumps(state.get(ref), ensure_ascii=False)
                if ref in state
                else parts[ref]
            )
        else:
            text = line
        if 'Title("반복 현금 영구가치")' in line and report["models"]:
            line = line.replace(
                'Title("반복 현금 영구가치")', 'Title("이전 가정 · 수정 전 계산기")'
            )
        elif name.startswith("cash") and "현금흐름 검증" in line and "반복 FCF" in line:
            children = [
                k
                for k in by_name
                if k
                and k in parts
                and re.search(r"=\s*Table\(", parts[k])
                and re.search(rf"\b{re.escape(k)}\b", line)
            ]
            if len(children) != 1:
                continue
            child = children[0]
            statements.append(child + " = " + table_expression)
            ids.append(by_name[child])
            line = name + " = " + card.replace(table_expression, child)
        elif all(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in (
                "순부채|순현금",
                "FCF|영업현금",
                "주당|주가|현재가|시세",
                "일시|일회성|반복",
            )
        ):
            if ref:
                body = memo if statements else "\n".join(table)
                updates[ref] = rich_text_document(
                    "### " + block["title"] + "\n\n" + decision + "\n\n" + body
                )
            elif re.search(r"=\s*Table\(", line):
                line = name + " = " + table_expression
            elif re.search(r"=\s*(Card|Table|Markdown)\(", line) and not re.search(
                r"Link\(|Query\(|Input\(|\$", line
            ):
                line = name + " = " + card
            else:
                continue
        else:
            continue
        statements.append(line)
        ids.append(block["id"])
    if not ids or len(ids) > 8:
        return None
    return {
        "type": "patch",
        "program": "\n".join(statements),
        "selectedIds": ids,
        **({"state": updates} if updates else {}),
    }
