import os

from llama_index.core.schema import TextNode

from domains.sec_modeling.chunking import item_search_chunks
from domains.sec_modeling.embedding import document_batch_size
from domains.sec_modeling.item_storage import compress_item_body
from domains.sec_modeling.vector import save_document_vectors
from domains.tenk.document_structure import (
    FilingMetadata,
    NoVisibleFilingText,
    parse_filing_document,
)
from infrastructure.neo4j.writer import Neo4jWriter

VECTOR_WRITE_BATCH_SIZE = 32


def build_document(request, generation, store, progress, cancelled):
    meta = request.metadata
    issuer = meta.get("name", meta.get("companyName", request.cik))
    raw = request.sourceHtml.encode()
    filing_metadata = FilingMetadata(
        cik=request.cik,
        name=issuer,
        ticker=meta.get("ticker", ""),
        accession_no=request.accessionNo,
        filing_date=meta.get("filingDate"),
        report_date=meta.get("reportDate"),
        source_url=meta.get("sourceUrl", ""),
        form_type=meta.get("formType", "10-K"),
        accepted_at=meta.get("acceptedAt"),
        file_number=meta.get("fileNumber"),
    )
    try:
        payload = parse_filing_document(raw, filing_metadata)
    except NoVisibleFilingText:
        from domains.sec_modeling.scanned_filing import read_scanned_filing

        payload = read_scanned_filing(raw, filing_metadata, progress, cancelled)
    mapping = {}
    items = []
    for node in payload["nodes"]:
        old = node["key"]["id"]
        label = node["labels"][0]
        new = f"{generation}:{old}" if label == "Item" else old
        mapping[old] = new
        node["key"]["id"] = new
        node["properties"]["id"] = new
        if label == "Item":
            node["properties"].update(
                generationId=generation, filingId=request.filing_id
            )
            items.append(node["properties"])
    for rel in payload["relationships"]:
        for end in ("start", "end"):
            rel[end]["key"]["id"] = mapping.get(
                rel[end]["key"]["id"], rel[end]["key"]["id"]
            )
    pack_items = os.getenv("SEC_MODEL1_CROSS_ITEM_BATCHING") == "1"
    write_batch_size = max(VECTOR_WRITE_BATCH_SIZE, document_batch_size())
    chunk_count = 0
    pending_nodes = []
    pending_progress = []

    def flush():
        if not pending_nodes and not pending_progress:
            return
        if cancelled():
            raise InterruptedError("Execution cancelled")
        if pending_nodes:
            save_document_vectors(
                store, generation, request.filing_id, "chunk", pending_nodes
            )
            pending_nodes.clear()
        # Each queued item has no chunks left outside this completed write.
        for index, item_code in pending_progress:
            progress(completed=index, total=len(items), itemCode=item_code)
        pending_progress.clear()

    for index, item in enumerate(items, start=1):
        if cancelled():
            raise InterruptedError("Execution cancelled")
        chunks = item_search_chunks(item, issuer) or []
        item_code = item["itemCode"]
        item_key = item["id"].removeprefix(f"{generation}:")
        for ordinal, chunk in enumerate(chunks):
            pending_nodes.append(
                TextNode(
                    id_=f"{item_key}:{ordinal}",
                    text=chunk,
                    metadata={"itemId": item["id"], "itemCode": item_code},
                )
            )
            if len(pending_nodes) == write_batch_size:
                flush()
        chunk_count += len(chunks)
        pending_progress.append((index, item_code))
        if not pack_items or not pending_nodes:
            flush()
    flush()

    if os.getenv("SEC_MODELING_COMPRESS_ITEMS") == "1":
        for item in items:
            compress_item_body(item)

    writer = Neo4jWriter()
    try:
        writer.write_graph(payload)
    finally:
        writer.close()
    return {
        "items": len(items),
        "chunks": chunk_count,
        "excludedBeforeFirstItemCharacters": payload["summary"][
            "excludedBeforeFirstItemCharacters"
        ],
        "excludedTrailingCharacters": payload["summary"]["excludedTrailingCharacters"],
    }
