"""SEC Deep Agent reads with turn-local filing scope and canvas evidence."""
import asyncio
import fcntl
import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from domains.sec_modeling.contracts import FactsRequest
from domains.sec_modeling.pilot_filing_context import filing_synthesis_rows
from domains.sec_modeling_agent.tools import build_sec_publication_tools
from domains.sec_tools.modeling import build_sec_modeling_tools
from domains.sec_tools.tools import FilingsInput, SecBffClient, build_sec_tools
from domains.tenk.sec_client import SecClient, SecReadError

_FILING_ID = re.compile(r"filing:([0-9]{10}):([0-9]{10}-[0-9]{2}-[0-9]{6})")
_EVIDENCE_TOOLS = {"get_sec_filing_content", "graph_search_evidence_sec", "graph_query_xbrl_facts_sec"}


class CanvasFilingsRequest(FilingsInput):
    companyName: str | None = Field(default=None, min_length=1, max_length=150,
                                    description="Stored company name to resolve when its ticker and CIK are unknown.")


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
        # TextBlock facts can contain an entire HTML statement. Use the original filing for more context.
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
    image_url = payload.get("sourceImageUrl")
    image_hash = payload.get("sourceImageSha256")
    filing = _FILING_ID.fullmatch(str(payload.get("filingId", "")))
    if (
        payload.get("textOrigin") == "ocr"
        and filing
        and isinstance(image_url, str)
        and isinstance(image_hash, str)
        and re.fullmatch(r"[a-f0-9]{64}", image_hash)
    ):
        cik, accession = filing.groups()
        attachment = rf"/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/"
        if re.fullmatch(
            r"https://(?:www\.)?sec\.gov" + attachment + r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}\.(?i:jpe?g|png)",
            image_url,
        ):
            detail.update(textOrigin="ocr", sourceImageUrl=image_url, sourceImageSha256=image_hash)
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


async def _result(tool: StructuredTool, **args) -> dict:
    visible, artifact = await tool.coroutine(**args)
    payload = json.loads(visible) if tool.name == "get_sec_filing_content" else artifact["result"]
    if not isinstance(payload, dict):
        raise SecReadError("Invalid SEC response.")
    return payload


def _observation(rows: list[dict], payload: dict) -> dict:
    metadata = {key: payload[key] for key in ("total", "offset", "limit", "nextOffset", "scanExhausted", "retrievalMode")
                if key in payload}
    if not rows:
        return {"status": "no_data", **metadata}
    urls = {row["filingId"]: row["sourceUrl"] for row in rows}
    return {
        "status": "ready", "source": "SEC EDGAR", "evidenceKind": "sec_filing_graph",
        "sources": [{"id": filing_id, "url": url} for filing_id, url in urls.items()],
        **({"sourceUrl": next(iter(urls.values()))} if len(urls) == 1 else {}),
        "rows": rows, **metadata,
    }


async def _resolve_company(tool: StructuredTool, args: dict, company_name: str) -> dict:
    criteria = {"q": company_name, "pageSize": 15}
    criteria.update({key: args[key] for key in ("cik", "ticker") if args.get(key)})
    payload = await _result(tool, **criteria)
    candidates = [{key: row.get(key) for key in ("cik", "name", "ticker")}
                  for row in _items(payload) if re.fullmatch(r"[0-9]{10}", str(row.get("cik", "")))]
    if args.get("ticker") or args.get("cik"):
        candidates = [
            row for row in candidates
            if (not args.get("cik") or row["cik"] == args["cik"])
            and (not args.get("ticker") or str(row["ticker"]).upper() == args["ticker"])
            and any(company_name.casefold() in str(value or "").casefold() for value in (row["name"], row["ticker"]))
        ]
    if not candidates:
        return {"status": "no_data", "reason": "No matching issuer was found in the stored SEC directory."}
    pagination = payload.get("pagination") or {}
    if not pagination.get("hasNextPage") and pagination.get("totalItems", payload.get("total", len(candidates))) == len(candidates):
        exact = [row for row in candidates if company_name.casefold() in
                 (str(row.get("name")).casefold(), str(row.get("ticker")).casefold())]
        unique = exact or candidates
        if len(unique) == 1:
            return {"status": "ready", **unique[0]}
    return {"status": "ambiguous", "reason": "Several issuers match. Select a listed ticker or CIK.",
            "candidates": candidates}


def _publication_status(stages: dict, stage: int) -> str:
    published = stages.get(str(stage)) or {}
    if not published.get("generationId"):
        return "unpublished"
    if stage == 2:
        first = stages.get("1") or {}
        if not first.get("generationId") or first["generationId"] != published.get("inputGenerationId"):
            return "stale"
    return "published"


def build_canvas_sec_tools(
    on_listing: Callable[[dict, str | None, bool], None] | None = None,
) -> tuple[list[StructuredTool], set[str]]:
    client = SecBffClient(base_url=SecClient().base_url)
    shared = {tool.name: tool for tool in [
        *build_sec_tools(client, allow_sync=False), *build_sec_modeling_tools(client), *build_sec_publication_tools(client),
    ]}
    filings: dict[str, dict] = {}

    async def list_sec_filings(args: dict) -> dict:
        replay_args = CanvasFilingsRequest(**args).model_dump(exclude_defaults=True, exclude_none=True)
        company_name = (args.pop("companyName", "") or "").strip()
        if args["includeContent"] or not (args.get("cik") or args.get("ticker") or company_name):
            return {"status": "invalid", "reason": "Provide companyName, ticker or CIK and omit includeContent."}
        if args.get("ticker"):
            args["ticker"] = args["ticker"].strip().upper()
        if company_name:
            issuer = await _resolve_company(shared["search_sec_companies"], args, company_name)
            if issuer["status"] != "ready":
                return issuer
            args["cik"] = issuer["cik"]
            if issuer.get("ticker"):
                args["ticker"] = issuer["ticker"]
        args["pageSize"] = min(args["pageSize"], 20)
        payload = await _result(shared["list_sec_filings"], **args)
        items = []
        for row in _items(payload):
            different_cik = args.get("cik") and row.get("cik") != args["cik"]
            if different_cik and not args["includeFormerRegistrants"]:
                continue
            if args.get("ticker") and row.get("ticker") and row["ticker"].upper() != args["ticker"]:
                continue
            ticker = row.get("ticker") or (None if different_cik else args.get("ticker"))
            identity = _filing_identity({**row, "ticker": ticker})
            if identity:
                filings[identity["filingId"]] = identity
                items.append(identity)
        result = {"status": "ready" if items else "no_data", "items": items, "pagination": payload.get("pagination")}
        if on_listing:
            pagination = payload.get("pagination") or {}
            missing = (
                payload.get("items") == [] and pagination.get("totalItems", payload.get("total", 0)) == 0
                and not pagination.get("hasNextPage") and args["page"] == 1 and bool(args.get("formType"))
                and not any(args.get(key) for key in ("status", "parserStatus", "includeFormerRegistrants"))
            )
            issuer_ticker = args.get("ticker")
            if missing and args.get("cik") and not company_name:
                directory = await _result(shared["search_sec_companies"], cik=args["cik"], pageSize=2)
                matches = _items(directory)
                candidate = matches[0] if len(matches) == 1 else {}
                if candidate.get("cik") != args["cik"] or (issuer_ticker and candidate.get("ticker") != issuer_ticker):
                    issuer_ticker = None
                else:
                    issuer_ticker = candidate.get("ticker")
            on_listing(replay_args, issuer_ticker, missing)
            if missing and issuer_ticker:
                result.update(localMissing=True, ticker=issuer_ticker)
        return result

    def scoped_rows(rows: list[dict], requested: list[str]) -> list[dict]:
        return [{**row, **filings[row["filingId"]]} for row in rows
                if row.get("filingId") in requested and row.get("isActive") is not False]

    async def get_sec_filing_content(args: dict) -> dict:
        filing_id = f"filing:{args['cik']}:{args['accessionNo']}"
        args["limit"] = min(args["limit"], 4500)
        payload = await _result(shared["get_sec_filing_content"], **args)
        if not payload.get("text") or not payload.get("queryFound"):
            return {"status": "no_data", "reason": "The original filing did not return a matching excerpt."}
        return _observation([{**payload, **filings[filing_id]}], {})

    async def with_citation(row: dict) -> dict | None:
        identity = row.get("evidenceId") or row.get("id")
        if not identity:
            return None
        try:
            detail = await _result(shared["graph_get_evidence_sec"], evidenceId=identity)
        except SecReadError:
            return None
        if (detail.get("isActive") is not True or detail.get("id") != identity
                or detail.get("filingId") != row["filingId"] or not row.get("generationId")
                or detail.get("generationId") != row["generationId"]):
            return None
        citation = {**row, **_processed_detail(detail)}
        if str(row.get("type", "")).lower() == "statement" and not citation.get("supportingText"):
            citation["statementText"] = citation.pop("text", "")
            citation["citationStatus"] = "original_text_required"
        else:
            citation["citationStatus"] = "verified"
        return citation

    async def graph_search_evidence_sec(args: dict) -> dict:
        args["topK"] = min(args["topK"], 6)
        payload = await _result(shared["graph_search_evidence_sec"], **args)
        hits = scoped_rows(_items(payload), args["filingIds"])[:args["topK"]]
        for hit in hits:
            hit["text"] = str(hit.get("text") or "")[:2100]
        hydrated = await asyncio.gather(*(with_citation(hit) for hit in hits))
        result = _observation([row for row in hydrated if row], payload)
        missing = sum(row is None for row in hydrated)
        if missing:
            result["unverifiedHitCount"] = missing
            result["reason"] = "One or more hits could not be verified against the active filing generation; consult the original filing."
            if missing == len(hits):
                result["status"] = "source_unavailable"
        if payload.get("retrievalMode") == "keyword":
            result["scopeNote"] = "Keyword search. Use terms in the filing's language and check supporting excerpts for quotations."
        return result

    async def graph_query_xbrl_facts_sec(args: dict) -> dict:
        tool = shared["graph_query_xbrl_facts_sec"]
        local_name = args.pop("conceptLocalName", None)
        args["limit"] = min(args["limit"], 12)
        payload = await _scan_facts(tool, args, local_name) if local_name else await _result(tool, **args)
        return _observation(scoped_rows([_fact_row(row) for row in _items(payload)], args["filingIds"]), payload)

    async def publication(filing_id: str, stage: int) -> dict:
        filing = filings[filing_id]
        try:
            data = await _result(shared["graph_get_modeling_status_sec"], cik=filing["cik"], accessionNo=filing["accessionNo"])
            stages = data.get("stages")
            status = _publication_status(stages, stage) if isinstance(stages, dict) else "unavailable"
            if stage == 2 and status in {"unpublished", "stale"}:
                first = stages.get("1") or {}
                if first.get("generationId") and (first.get("searchableChunks") or 0) > 0:
                    stage, status = 1, "published"
        except SecReadError:
            status = "unavailable"
        return {"filingId": filing_id, "stage": stage, "publicationStatus": status}

    def register(operation, *, schema=None, description=None, stage=None):
        tool = shared[operation.__name__]
        schema = schema or tool.args_schema

        async def read(**kwargs):
            args = schema(**kwargs).model_dump(exclude_none=True)
            requested = args.get("filingIds", [])
            if operation is get_sec_filing_content:
                requested = [f"filing:{args['cik']}:{args['accessionNo']}"]
            if any(filing_id not in filings for filing_id in requested):
                return {"status": "invalid", "reason": "Verify each filing with list_sec_filings first."}
            try:
                async with asyncio.timeout(15):
                    result = await operation(args)
                    if stage and result["status"] == "no_data":
                        result["modeling"] = await asyncio.gather(*(publication(filing_id, stage) for filing_id in dict.fromkeys(requested)))
                    return result
            except (SecReadError, TimeoutError):
                return {"status": "source_unavailable", "reason": "The SEC BFF did not return this result."}

        return StructuredTool.from_function(
            coroutine=read, name=operation.__name__, args_schema=schema, description=description or tool.description,
        )

    return [
        register(list_sec_filings, schema=CanvasFilingsRequest, description=(
            "List stored SEC filings by ticker, ten-digit CIK or companyName. Resolve names internally. "
            "If several issuers match, use the returned candidates to disambiguate. Returns verified filing IDs and SEC links."
        )),
        register(get_sec_filing_content),
        register(graph_search_evidence_sec, stage=2, description=(
            "Search published filing passages for verified filingIds. Uses Model 2 chunks and statements when current, "
            "or Model 1 source chunks when available. Returns filing links and supporting text "
            "for citations; use get_sec_filing_content for more original context. Empty results include publication status."
        )),
        register(graph_query_xbrl_facts_sec, schema=CanvasFactsRequest, stage=3),
    ], _EVIDENCE_TOOLS



def is_sec_pilot_turn(question: str) -> bool:
    return os.getenv("SEC_LEXICAL_PILOT_ONLY") == "1" or bool(
        re.search(r"SEC\s+(?:어휘 그래프 파일럿|lexical graph pilot)", question, re.IGNORECASE)
    )


def build_canvas_sec_pilot_tool(generation, mode):
    """Expose only the configured isolated generation and variant to a pilot turn."""
    from typing import Literal

    from langchain_core.tools import tool
    from pydantic import Field

    from domains.sec_modeling.lexical_pilot import PilotQuery, PilotUnavailable, search
    from domains.sec_modeling.store import GraphStore

    class CanvasPilotQuery(BaseModel):
        query: str = Field(min_length=1, max_length=1000)
        asOf: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
        forms: list[Literal["10-K", "10-Q", "20-F"]] = Field(default_factory=list, max_length=3)
        topK: Literal[10] = 10

    def read_pilot(args):
        store = GraphStore()
        try:
            return search(store, PilotQuery(generationId=generation, mode=mode, **args))
        finally:
            store.close()

    @tool(args_schema=CanvasPilotQuery)
    async def search_sec_lexical_pilot(query, asOf, config: RunnableConfig, forms=(), topK=10):
        """Discover issuers in the isolated SEC corpus by English terms without an issuer filter."""
        args = {"query": query, "asOf": asOf, "forms": list(forms), "topK": topK}
        started_at = datetime.now(UTC).isoformat()
        started = monotonic()
        thread = config.get("configurable", {}).get("thread_id")
        usage_dir = os.getenv("SEC_BENCHMARK_USAGE_DIR") if os.getenv("SEC_LEXICAL_PILOT_ONLY") == "1" else None
        payload = None
        failure = None
        try:
            async with asyncio.timeout(20):
                payload = await asyncio.to_thread(read_pilot, args)
        except (PilotUnavailable, ValueError, TimeoutError) as error:
            failure = type(error).__name__
        except Exception as error:
            failure = type(error).__name__
            raise
        finally:
            if usage_dir:
                _append_pilot_trace(Path(usage_dir), {
                    **args, "generationId": generation, "mode": mode, "threadId": thread,
                    "startedAt": started_at, "endedAt": datetime.now(UTC).isoformat(),
                    "elapsedMs": round((monotonic() - started) * 1000),
                    "errorType": failure, "result": payload,
                })
        if payload is None:
            return {"status": "source_unavailable", "reason": "The SEC lexical pilot query was unavailable."}
        use_filing_context = (
            os.getenv("SEC_LEXICAL_PILOT_ONLY") == "1"
            and os.getenv("SEC_PILOT_FILING_CONTEXT") == "1"
        )
        return _pilot_model_evidence(
            payload, generation, mode, use_filing_context=use_filing_context
        )

    return search_sec_lexical_pilot



def _pilot_model_evidence(payload, generation, mode, *, use_filing_context=False):
    rows = []
    for item in payload["items"]:
        paths = {}
        for path in item["paths"]:
            paths.setdefault(path["direction"], path)
        trace = []
        if directed := paths.get("directed"):
            trace.append({
                **{key: directed[key] for key in ("direction", "source", "target", "relation")},
                "quote": directed["quote"][:450],
            })
        if shared := paths.get("undirected"):
            trace.append({key: shared[key] for key in (
                "direction", "entity", "seedFilingId", "seedSourceUrl",
            )})
        rows.append({
            **{key: item[key] for key in (
                "ticker", "filingId", "form", "filingDate", "itemCode", "evidenceUrl", "sourceUrl",
            )},
            "excerpt": item.get("excerpt", item["text"])[:560], "paths": trace,
        })
    result = {
        **_observation(rows, {}), "mode": mode,
        "generationId": generation, "trace": payload["trace"],
    }
    if use_filing_context:
        result["filingSynthesis"] = filing_synthesis_rows(rows, payload["items"])
    return result


def _append_pilot_trace(directory: Path, record: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "canvas-retrieval.jsonl").open("a", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        stream.flush()
