"""Expose the existing SEC Item evidence selection as a read tool."""

import json
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.sec_chat.answer import evidence_for_question, evidence_packets
from domains.sec_tools.preparation import prepare_filing

SEC_ITEM_TOOL = "read_latest_sec_filing_items"


def build_sec_item_tool(client=None):
    @tool(SEC_ITEM_TOOL, response_format="content_and_artifact")
    async def read_latest_sec_filing_items(
        cik: Annotated[str, Field(pattern=r"^\d{10}$")],
        items: Annotated[
            list[Literal["1", "1A", "3", "7", "8"]], Field(min_length=1, max_length=5)
        ],
        question: Annotated[str, Field(min_length=1, max_length=4000)],
    ):
        """Extract exact Item quotations from the latest stored original 10-K for a verified CIK. Use for Item-based filing questions. For a specifically dated filing, amendment, or 10-Q use list_sec_filings and get_sec_filing_content."""
        source = await prepare_filing(cik, False, None, client=client)
        evidence = evidence_for_question(
            source, list(dict.fromkeys(items)), question, budget=16000
        )
        filing = source["filing"]
        result = {
            "filing": {
                key: filing.get(key)
                for key in (
                    "cik",
                    "accessionNo",
                    "formType",
                    "filingDate",
                    "reportDate",
                )
            },
            "sourceUrl": source["sourceUrl"],
            "issuerNote": source.get("issuerNote"),
            "missingItems": [item for item in items if item not in evidence],
            "evidence": evidence_packets(evidence),
            "limitations": "저장된 최신 원본 10-K의 발췌이며 SEC 최신성은 재확인하지 않았습니다.",
        }
        return json.dumps(result, ensure_ascii=False), {
            "tool": SEC_ITEM_TOOL,
            "result": result,
        }

    return read_latest_sec_filing_items
