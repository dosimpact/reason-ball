from llama_index.core.schema import TextNode

from domains.sec_modeling.chunking import item_search_chunks
from domains.sec_modeling.vector import save_document_vectors
from domains.tenk.document_structure import ITEM_CODES, FilingMetadata, parse_document
from infrastructure.neo4j.writer import Neo4jWriter


def build_document(request, generation, store, progress, cancelled):
    meta = request.metadata
    issuer = meta.get("name", meta.get("companyName", request.cik))
    payload = parse_document(
        request.sourceHtml.encode(),
        FilingMetadata(
            cik=request.cik,
            name=issuer,
            ticker=meta.get("ticker", ""),
            accession_no=request.accessionNo,
            filing_date=meta["filingDate"],
            report_date=meta["reportDate"],
            source_url=meta.get("sourceUrl", ""),
            form_type=meta.get("formType", "10-K"),
        ),
        expected_codes=ITEM_CODES,
    )
    mapping = {}
    records = []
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
            records.append({"type": "Item", **node["properties"]})
    for rel in payload["relationships"]:
        for end in ("start", "end"):
            rel[end]["key"]["id"] = mapping.get(
                rel[end]["key"]["id"], rel[end]["key"]["id"]
            )
    chunk_count = 0
    for index, item in enumerate(records, start=1):
        if cancelled():
            raise InterruptedError("Execution cancelled")
        chunks = item_search_chunks(item, issuer) or []
        item_key = item["id"].removeprefix(f"{generation}:")
        for offset in range(0, len(chunks), 32):
            if cancelled():
                raise InterruptedError("Execution cancelled")
            nodes = [
                TextNode(
                    id_=f"{item_key}:{ordinal}",
                    text=chunk,
                    metadata={"itemId": item["id"], "itemCode": item["itemCode"]},
                )
                for ordinal, chunk in enumerate(chunks[offset : offset + 32], start=offset)
            ]
            save_document_vectors(store, generation, request.filing_id, "chunk", nodes)
        chunk_count += len(chunks)
        progress(completed=index, total=len(records), itemCode=item["itemCode"])

    writer = Neo4jWriter()
    try:
        writer.write_graph(payload)
    finally:
        writer.close()
    store.save_records(generation, request.filing_id, 1, records)
    return {
        "items": len(records),
        "chunks": chunk_count,
        "excludedBeforeFirstItemCharacters": payload["summary"][
            "excludedBeforeFirstItemCharacters"
        ],
        "excludedTrailingCharacters": payload["summary"]["excludedTrailingCharacters"],
    }
