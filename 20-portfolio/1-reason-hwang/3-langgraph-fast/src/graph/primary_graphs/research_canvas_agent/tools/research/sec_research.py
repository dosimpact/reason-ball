"""SEC Deep Agent reads with turn-local filing scope and canvas evidence."""
import asyncio
import json
import re

from langchain_core.tools import StructuredTool
from pydantic import Field

from domains.sec_modeling.contracts import FactsRequest
from domains.sec_modeling_agent.tools import build_sec_modeling_test_tools
from domains.sec_tools.modeling import build_sec_modeling_tools
from domains.sec_tools.tools import SecBffClient, build_sec_tools
from domains.tenk.sec_client import SecClient, SecReadError

_FILING_ID = re.compile(r"filing:([0-9]{10}):([0-9]{10}-[0-9]{2}-[0-9]{6})")
_EVIDENCE_TOOLS = {
    "get_sec_filing_content", "search_sec_evidence", "query_sec_xbrl_facts",
    "get_sec_evidence", "get_sec_modeling_results",
}


class CanvasFactsRequest(FactsRequest):
    conceptLocalName: str | None = Field(
        default=None, max_length=200,
        description="Find an exact XBRL local name across namespace versions within a bounded scan of published results.",
    )


async def _scan_facts(tool, args: dict, local_name: str) -> dict:
    matches = []
    offset = args["offset"]
    total = None
    for _ in range(4):
        _, artifact = await tool.coroutine(**{**args, "offset": offset, "limit": 100})
        payload = artifact["result"]
        if not isinstance(payload, dict):
            raise SecReadError("Invalid published facts page.")
        total = payload.get("total")
        page = _items(payload)
        for index, row in enumerate(page, start=1):
            if str(row.get("localName", "")).casefold() == local_name.casefold():
                matches.append(row)
            if len(matches) >= args["limit"]:
                offset += index
                break
        else:
            offset += len(page)
        if not page or not isinstance(total, int) or offset >= total or len(matches) >= args["limit"]:
            break
    return {"items": matches, "nextOffset": offset, "scanExhausted": isinstance(total, int) and offset >= total}


def _filing_identity(row: dict) -> dict | None:
    filing_id = f"filing:{row.get('cik')}:{row.get('accessionNo')}"
    match = _FILING_ID.fullmatch(filing_id)
    if not match:
        return None
    cik, accession = match.groups()
    url = row.get("filingUrl")
    if not isinstance(url, str) or not url.startswith("https://www.sec.gov/Archives/"):
        archive = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
        url = f"{archive}/{accession}-index.htm"
    return {
        "filingId": filing_id, "cik": cik, "accessionNo": accession, "sourceUrl": url,
        **{key: row[key] for key in ("formType", "filingDate", "reportDate", "ticker", "status")
           if row.get(key) is not None},
    }


def _items(payload: dict) -> list[dict]:
    rows = payload.get("items")
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _fact_row(row: dict) -> dict:
    context = row.get("context") or {}
    unit = row.get("unit")
    fields = (
        "id", "filingId", "generationId", "evidenceIds", "conceptQName", "localName", "label",
        "normalizedValue", "valueType", "isNil", "decimals", "dimensions",
        "analysisCategory", "selectionReason", "selectionPolicyVersion", "sourceFactId",
        "sourceXPath", "isActive", "duplicateGroup", "conflict", "conflictGroup", "conflictGroupId",
    )
    fact = {key: row[key] for key in fields if key in row}
    if row.get("valueType") == "text":
        # TextBlock facts can contain an entire HTML statement. Original text is
        # available through the filing or evidence-detail tool.
        fact["normalizedValue"] = str(row.get("normalizedValue") or "")[:160] or None
    fact.update({key: context.get(key) for key in ("startDate", "endDate", "instantDate")})
    if isinstance(unit, dict):
        fact["unitDefinition"] = unit
        numerator = " × ".join(measure.rsplit("}", 1)[-1] for measure in unit.get("numerator", []))
        denominator = " × ".join(measure.rsplit("}", 1)[-1] for measure in unit.get("denominator", []))
        fact["unit"] = f"{numerator} / {denominator}" if denominator else numerator
    else:
        fact["unit"] = unit
    fact["period"] = fact["instantDate"] or " ~ ".join(filter(None, (fact["startDate"], fact["endDate"])))
    return fact


def _processed_detail(payload: dict) -> dict:
    detail = {
        key: payload[key] for key in (
            "id", "factId", "filingId", "generationId", "itemId", "sourceFactId", "sourceXPath",
            "title", "name", "type", "itemCode", "subject", "predicate", "object",
        ) if key in payload
    }
    for key in ("text", "excerpt", "quote", "rawValue"):
        if isinstance(value := payload.get(key), str):
            detail[key] = value[:3500]
    chunks = payload.get("supportingChunks")
    if isinstance(chunks, list):
        detail["supportingChunks"] = [
            {**chunk, "text": str(chunk.get("text", ""))[:2500]}
            for chunk in chunks[:2] if isinstance(chunk, dict)
            and chunk.get("filingId") == payload.get("filingId")
            and chunk.get("generationId") == payload.get("generationId")
        ]
        if detail["supportingChunks"]:
            detail["supportingText"] = detail["supportingChunks"][0]["text"]
    return detail


def build_canvas_sec_tools() -> tuple[list[StructuredTool], set[str]]:
    client = SecBffClient(base_url=SecClient().base_url)
    shared = [
        *(item for item in build_sec_tools(client, allow_sync=False) if item.name in {
            "search_sec_companies", "list_sec_filings", "get_sec_filing_content",
        }),
        *build_sec_modeling_tools(client),
        *(item for item in build_sec_modeling_test_tools(client) if item.name in {
            "get_sec_modeling_status", "get_sec_modeling_results",
        }),
    ]
    filings: dict[str, dict] = {}
    evidence_filings: dict[str, set[str]] = {}
    issuers: dict[str, dict] = {}

    def scoped_rows(rows: list[dict], requested: list[str]) -> list[dict]:
        return [
            {**row, **filings[row["filingId"]]}
            for row in rows if row.get("filingId") in requested and row.get("isActive") is not False
        ]

    def remember_evidence(rows: list[dict]) -> None:
        for row in rows:
            for key in ("evidenceId", "id"):
                if isinstance(evidence_id := row.get(key), str):
                    evidence_filings.setdefault(evidence_id, set()).add(row["filingId"])
            for evidence_id in row.get("evidenceIds") or []:
                if isinstance(evidence_id, str):
                    evidence_filings.setdefault(evidence_id, set()).add(row["filingId"])

    def wrap(shared_tool: StructuredTool) -> StructuredTool:
        name = shared_tool.name
        schema = CanvasFactsRequest if name == "query_sec_xbrl_facts" else shared_tool.args_schema

        async def read(**kwargs):
            args = schema(**kwargs).model_dump(exclude_none=True)
            local_name = args.pop("conceptLocalName", None)
            requested_ids: list[str] = []
            if name == "search_sec_companies":
                args["pageSize"] = min(args["pageSize"], 15)
            elif name == "list_sec_filings":
                if not (args.get("ticker") or args.get("cik")) or args["includeContent"]:
                    return {"status": "invalid", "reason": "Provide a CIK or ticker and omit includeContent."}
                args["pageSize"] = min(args["pageSize"], 20)
            elif name in {"get_sec_filing_content", "get_sec_modeling_status", "get_sec_modeling_results"}:
                requested_ids = [f"filing:{args['cik']}:{args['accessionNo']}"]
                if name == "get_sec_filing_content":
                    args["limit"] = min(args["limit"], 4500)
                if name == "get_sec_modeling_results":
                    args["limit"] = min(args["limit"], 10)
            elif name == "get_sec_evidence":
                matches = evidence_filings.get(args["evidenceId"], set())
                if len(matches) != 1:
                    return {"status": "invalid", "reason": "Use an unambiguous evidence ID returned by search or facts this turn."}
                requested_ids = list(matches)
            else:
                requested_ids = args["filingIds"]
                if name == "search_sec_evidence":
                    args["topK"] = min(args["topK"], 6)
                else:
                    args["limit"] = min(args["limit"], 12)

            if any(filing_id not in filings for filing_id in requested_ids):
                return {"status": "invalid", "reason": "Verify each filing with list_sec_filings first."}

            try:
                async with asyncio.timeout(15):
                    if local_name:
                        payload = await _scan_facts(shared_tool, args, local_name)
                    else:
                        visible, artifact = await shared_tool.coroutine(**args)
                        payload = json.loads(visible) if name == "get_sec_filing_content" else artifact["result"]
            except (SecReadError, TimeoutError):
                return {"status": "source_unavailable", "reason": "The SEC BFF did not return this result."}
            if not isinstance(payload, dict):
                return {"status": "source_unavailable", "reason": "Invalid SEC result."}

            if name == "search_sec_companies":
                items = _items(payload)
                issuers.update({row["cik"]: row for row in items if isinstance(row.get("cik"), str)})
                return {**payload, "status": "ready" if items else "no_data"}
            if name == "list_sec_filings":
                items = []
                for row in _items(payload):
                    cik = row.get("cik")
                    if args.get("cik") and cik != args["cik"] and not args["includeFormerRegistrants"]:
                        continue
                    if args.get("ticker") and row.get("ticker") and row["ticker"].upper() != args["ticker"].upper():
                        continue
                    issuer = issuers.get(cik, {})
                    identity = _filing_identity({
                        **row, "ticker": row.get("ticker") or issuer.get("ticker") or args.get("ticker"),
                    })
                    if identity:
                        filings[identity["filingId"]] = identity
                        items.append(identity)
                return {"status": "ready" if items else "no_data", "items": items,
                        "pagination": payload.get("pagination")}
            if name == "get_sec_modeling_status":
                stages = payload.get("stages", {})
                return {"status": "ready", "modeling": {
                    stage: {key: row[key] for key in ("generationId", "inputGenerationId", "publishedAt")
                            if key in row}
                    for stage, row in stages.items() if isinstance(row, dict)
                }}
            if name == "get_sec_filing_content":
                rows = scoped_rows(
                    [{**payload, "filingId": requested_ids[0]}]
                    if payload.get("text") and payload.get("queryFound") else [],
                    requested_ids,
                )
            elif name == "get_sec_evidence":
                rows = scoped_rows([_processed_detail(payload)] if payload.get("isActive") is True else [],
                                   requested_ids)
            elif name == "search_sec_evidence":
                rows = scoped_rows([
                    {**row, "text": str(row.get("text", ""))[:2100]} for row in _items(payload)
                ], requested_ids)
            elif name == "query_sec_xbrl_facts":
                rows = scoped_rows([_fact_row(row) for row in _items(payload)], requested_ids)
            else:
                rows = scoped_rows([
                    {**(_fact_row(row) if args["stage"] == 3 else _processed_detail(row)),
                     "filingId": row.get("filingId", requested_ids[0]),
                     "generationId": row.get("generationId") or payload.get("generationId"),
                     "evidenceId": row.get("id")}
                    for row in _items(payload)
                ], requested_ids) if payload.get("generationId") else []
            if not rows:
                note = (
                    "The original filing did not return a matching excerpt."
                    if name == "get_sec_filing_content"
                    else "Published data did not return matching active evidence. Check modeling status and the original filing."
                )
                return {"status": "no_data", "reason": note,
                        **{key: payload[key] for key in ("total", "offset", "limit", "nextOffset", "scanExhausted", "retrievalMode") if key in payload}}
            if name in {"search_sec_evidence", "query_sec_xbrl_facts", "get_sec_modeling_results"}:
                remember_evidence(rows)
            urls = {row["filingId"]: row["sourceUrl"] for row in rows}
            result = {
                "status": "ready", "source": "SEC EDGAR", "evidenceKind": "sec_filing_graph",
                "sources": [{"id": filing_id, "url": url} for filing_id, url in urls.items()],
                "rows": rows,
                **{key: payload[key] for key in ("total", "offset", "limit", "nextOffset", "scanExhausted", "retrievalMode") if key in payload},
            }
            if len(urls) == 1:
                result["sourceUrl"] = next(iter(urls.values()))
            if name == "search_sec_evidence":
                result["scopeNote"] = "Graph matches locate evidence. Verify citations against supporting chunks and original text."
                if payload.get("retrievalMode") == "keyword":
                    result["retrievalMode"] = "keyword"
                    result["scopeNote"] = (
                        "Keyword matching was used. Use a short phrase in the filing's language and verify original wording."
                    )
            return result

        return StructuredTool.from_function(
            coroutine=read, name=name, args_schema=schema, description=shared_tool.description,
        )

    return [wrap(item) for item in shared], _EVIDENCE_TOOLS
