"""Pinned toolkit extraction/build with SEC structural chunks and isolated tenants."""

import hashlib
import json
import os
import re
import time
from pathlib import Path

from bs4 import BeautifulSoup

from domains.sec_modeling.benchmark_usage import (
    benchmark_preflight,
    metered_client,
    oauth_base,
    usage_enabled,
)
from domains.sec_modeling.chunking import chunk_html
from domains.sec_modeling.classification import (
    OAUTH_PROVIDER,
    classification_provider,
    oauth_key,
)
from domains.sec_modeling.embedding import embedding_credentials
from domains.sec_modeling.model2_policy import (
    ENTITY_CLASSES,
    PROPOSITIONS_PROMPT,
    TOPICS,
    TOPICS_PROMPT,
    UNRESOLVED_FACT_POLICY,
    extraction_policy_hash,
    model2_preserves_unresolved_statements,
    runtime_policy_hash,
)


def is_reserved_item(chunks):
    lines = [line.strip() for chunk in chunks for line in chunk.splitlines() if line.strip()]
    if len(lines) not in (1, 3):
        return False
    heading = re.fullmatch(
        r"Item\s+[0-9]+[A-Z]?\s*[.:]?\s*(?:\(\s*Reserved\s*\)|\[\s*Reserved\s*\])\.?",
        lines[0],
        re.IGNORECASE,
    )
    return bool(heading) and (
        len(lines) == 1
        or (
            bool(re.fullmatch(r"[0-9]{1,4}", lines[1]))
            and lines[2].casefold() == "table of contents"
        )
    )


def is_item_heading(chunk, item):
    title = " ".join((item.get("title") or "").split()).rstrip(".")
    text = " ".join(chunk.split()).rstrip(".")
    item_code = re.escape(item["itemCode"])
    return bool(title and re.fullmatch(
        rf"Item\s+{item_code}\s*[.:]?\s+{re.escape(title)}", text, re.IGNORECASE
    ))


def source_lines(chunk):
    return [" ".join(line.split()) for line in chunk.splitlines() if line.strip()]


def navigation_line(line):
    return bool(re.fullmatch(
        r"(?:Table of Contents|Part [IVX]+|[0-9]{1,4}(?:\s*\|\s*[0-9]{4} 10-K)?)",
        line,
        re.IGNORECASE,
    ))


def issuer_page_label(line, issuer):
    footer = re.fullmatch(r"(.+?) [0-9]{4} 10-K [0-9]{1,4}", line, re.IGNORECASE)
    if not footer or not issuer:
        return False

    def issuer_stem(name):
        return re.sub(
            r",?\s+(?:corp(?:oration)?|inc(?:orporated)?|ltd|limited)\.?$",
            "",
            " ".join(name.casefold().split()),
        )

    return issuer_stem(footer[1]) == issuer_stem(issuer)


def navigation_only(lines, issuer=""):
    return bool(lines) and all(
        navigation_line(line) or issuer_page_label(line, issuer) for line in lines
    ) and any(
        re.fullmatch(r"Table of Contents|Part [IVX]+", line, re.IGNORECASE)
        for line in lines
    )


def is_empty_summary_chunk(chunk, item, issuer=""):
    if item["itemCode"] != "16" or (item.get("title") or "").casefold().rstrip(".") != "form 10-k summary":
        return False
    lines = source_lines(chunk)
    if lines and is_item_heading(lines[0], item):
        lines = lines[1:]
    return bool(lines and re.fullmatch(
        r"(?:None|Not applicable)\.?(?: [0-9]{1,4}(?:\s*\|\s*[0-9]{4} 10-K)?)?",
        lines[0],
        re.IGNORECASE,
    ) and (
        len(lines) == 1 or navigation_only(lines[1:], issuer)
    ))


def model2_chunks(item, issuer=""):
    chunks = chunk_html(item["displayHtml"])
    if is_reserved_item(chunks):
        return None
    eligible = []
    for index, chunk in enumerate(chunks):
        lines = source_lines(chunk)
        if index == 0 and lines and is_item_heading(lines[0], item) and (
            len(lines) == 1 or navigation_only(lines[1:], issuer)
        ):
            continue
        if is_empty_summary_chunk(chunk, item, issuer):
            continue
        if navigation_only(lines, issuer):
            continue
        eligible.append(chunk)
    return eligible if eligible or not chunks else None


def verified_note_headings(html, chunks):
    candidates = {
        " ".join(chunk.split())
        for chunk in chunks
        if re.fullmatch(
            r"Note\s+[0-9]{1,3}[A-Z]?\s*[.:–—-]\s*[^.!?\n]{1,100}\.?",
            chunk.strip(),
            re.IGNORECASE,
        )
    }
    if not candidates:
        return set()
    soup = BeautifulSoup(html, "html.parser")
    bold = r"(?:^|;)\s*font-weight\s*:\s*(?:bold|[6-9]00)\s*(?:;|$)"
    return {
        " ".join(tag.get_text(" ", strip=True).split())
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "b", "strong", "span", "div"])
        if (
            tag.name in {"h1", "h2", "h3", "h4", "b", "strong"}
            or re.search(bold, tag.get("style", ""), re.IGNORECASE)
        )
        and " ".join(tag.get_text(" ", strip=True).split()) in candidates
    }


def build_lexical(request, generation, store, progress, cancelled):
    benchmark_preflight()
    if not usage_enabled():
        return _build_lexical(request, generation, store, progress, cancelled)
    with metered_client(
        "extraction", timeout=180, follow_redirects=False, trust_env=False
    ) as client:
        return _build_lexical(request, generation, store, progress, cancelled, client)


def _build_lexical(request, generation, store, progress, cancelled, benchmark_client=None):
    from graphrag_toolkit.lexical_graph import GraphRAGConfig, TenantId
    from graphrag_toolkit.lexical_graph.lexical_graph_index import (
        ExtractionConfig,
        IndexingConfig,
        LexicalGraphIndex,
    )
    from graphrag_toolkit.lexical_graph.storage.graph.neo4j_graph_store import (
        Neo4jDatabaseClient,
    )
    from graphrag_toolkit.lexical_graph.storage.vector.vector_store import VectorStore
    from llama_index.core.schema import (
        Document,
        NodeRelationship,
        RelatedNodeInfo,
        TextNode,
    )
    from llama_index.embeddings.openai import OpenAIEmbedding

    from domains.sec_modeling.llm import (
        BenchmarkExtractionLLM,
        OAuthExtractionLLM,
        extraction_api_key,
    )
    from domains.sec_modeling.vector import Neo4jVectorIndex
    from settings import get_settings

    active = store.active(request.filing_id, 1)
    if not active or active["id"] != request.inputGenerationId:
        raise ValueError("inputGenerationId must identify active model 1")
    if request.sourceHash and request.sourceHash != active.get("sourceHash"):
        raise ValueError("Input generation sourceHash mismatch")
    request.sourceHash = active.get("sourceHash")
    key, base = embedding_credentials()
    oauth_classification = classification_provider() == OAUTH_PROVIDER
    extraction_type = BenchmarkExtractionLLM if benchmark_client else OAuthExtractionLLM
    GraphRAGConfig.extraction_llm = extraction_type(
        model=request.extractionModel,
        api_base=oauth_base() if oauth_classification else os.getenv(
            "SEC_EXTRACTION_BASE_URL",
            os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:2890/v1"),
        ),
        api_key=oauth_key() if oauth_classification else extraction_api_key(),
        is_chat_model=True,
        is_function_calling_model=False,
        context_window=128000,
        max_tokens=12000,
        max_retries=0 if benchmark_client else 1,
        timeout=180,
        http_client=benchmark_client,
    )
    if benchmark_client:
        from domains.sec_modeling.embedding import BenchmarkEmbedding

        GraphRAGConfig.embed_model = BenchmarkEmbedding(model_name="text-embedding-3-small")
    else:
        GraphRAGConfig.embed_model = OpenAIEmbedding(
            model="text-embedding-3-small", api_key=key, api_base=base, dimensions=1536
        )
    GraphRAGConfig.chunk_external_properties = {"itemId": "itemId"}
    GraphRAGConfig.enable_cache = True
    GraphRAGConfig.extraction_num_workers = 1
    GraphRAGConfig.extraction_batch_size = 32
    GraphRAGConfig.extraction_num_threads_per_worker = 8
    GraphRAGConfig.build_num_workers = 1
    GraphRAGConfig.build_batch_size = 16
    GraphRAGConfig.build_batch_write_size = 128
    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache
    from domains.sec_modeling.model2_topics import (
        DecisionsTopicReclassifier,
        benchmark_topic_workers,
    )

    extraction = ExtractionConfig(
        extraction_llm=LegacyValidatedPromptCache(
            llm=GraphRAGConfig.extraction_llm, enable_cache=True
        ),
        preferred_entity_classifications=list(ENTITY_CLASSES),
        preferred_topics=list(TOPICS),
        extract_propositions_prompt_template="Policy: "
        + extraction_policy_hash()
        + "\n"
        + PROPOSITIONS_PROMPT,
        extract_topics_prompt_template="Policy: "
        + extraction_policy_hash()
        + "\n"
        + TOPICS_PROMPT,
    )
    tenant = TenantId(hashlib.sha256(generation.encode()).hexdigest()[:24])
    s = get_settings()
    graph = Neo4jDatabaseClient(
        endpoint_url=s.neo4j_uri,
        database=s.neo4j_database,
        username=s.neo4j_user,
        password=s.neo4j_password,
    )
    indexes = {
        name: Neo4jVectorIndex(
            index_name=name, generation_id=generation, filing_id=request.filing_id
        )
        for name in ("chunk", "statement")
    }
    index = LexicalGraphIndex(
        graph_store=graph,
        vector_store=VectorStore(
            indexes={name: adapter for name, adapter in indexes.items()}
        ),
        tenant_id=tenant,
        indexing_config=IndexingConfig(chunking=None, extraction=extraction),
        extraction_dir=str(Path(".tmp/sec-modeling") / generation),
    )
    evidence_dir = Path(".tmp/sec-modeling") / generation / "topic-decisions"
    index.extraction_components.append(
        DecisionsTopicReclassifier(
            evidence_dir=str(evidence_dir),
            tenant_id_value=tenant.value,
            classification_workers=benchmark_topic_workers(),
        )
    )
    counts = {}
    items = []
    for item in store.records(request.inputGenerationId, "Item"):
        chunks = model2_chunks(item, request.metadata.get("companyName", ""))
        if chunks is not None:
            items.append((item, chunks))
    expected_chunks = sum(len(chunks) for _, chunks in items)
    validation_started = None
    try:
        for item, chunks in items:
            if benchmark_client:
                progress(benchmarkItem=item["itemCode"])
            if cancelled():
                raise InterruptedError("Execution cancelled")
            metadata = {
                "itemId": item["id"],
                "filingId": request.filing_id,
                "itemCode": item["itemCode"],
                "itemTitle": item.get("title"),
                "inputGenerationId": request.inputGenerationId,
                "contentHash": item["contentHash"],
                "extractionPolicyHash": runtime_policy_hash(),
            }
            doc = Document(text=item["text"], metadata=metadata, id_=item["id"])
            note_headings = verified_note_headings(item["displayHtml"], chunks)
            nodes = [
                TextNode(
                    text=text,
                    metadata={
                        **metadata,
                        "chunkOrder": ordinal,
                        "chunkContentHash": hashlib.sha256(text.encode()).hexdigest(),
                        **({"secNoPropositionsReason": "standalone-note-heading"}
                           if " ".join(text.split()) in note_headings else {}),
                    },
                    relationships={
                        NodeRelationship.SOURCE: RelatedNodeInfo(
                            node_id=doc.id_, metadata=metadata
                        )
                    },
                )
                for ordinal, text in enumerate(chunks)
            ]
            started = time.monotonic()
            for ordinal, node in enumerate(nodes):
                progress(workUnitId=f"{item['id']}:chunk:{ordinal}", status="RUNNING")
            index.extract_and_build(list(nodes), show_progress=False)
            for ordinal, node in enumerate(nodes):
                progress(workUnitId=f"{item['id']}:chunk:{ordinal}", status="SUCCEEDED")
            progress(
                workUnitId=item["id"],
                status="SUCCEEDED",
                message=f"Item {item['itemCode']} extracted in {time.monotonic() - started:.1f}s",
            )
        if benchmark_client:
            validation_started = time.monotonic_ns()
        source_label = tenant.format_label("__Source__")
        store.query(
            f"MATCH (s:{source_label}) MATCH (i:Item {{id:s.itemId}}) MERGE (i)-[:HAS_SOURCE]->(s)"
        )
        from domains.sec_modeling.model2_support import reconcile_statement_support

        support = reconcile_statement_support(store, generation, evidence_dir)
        progress(
            status="RUNNING",
            message=f"Verified {support['verifiedSupportEdges']} statement-to-chunk supports; restored {support['createdSupportEdges']} duplicate occurrences",
        )
        records = []
        unresolved_chunks = unresolved_statements = 0
        for kind in ("Source", "Chunk", "Topic", "Statement", "Fact", "Entity"):
            label = tenant.format_label(f"__{kind}__")
            rows = store.query(f"MATCH (n:{label}) RETURN properties(n) AS props")
            counts[kind] = len(rows)
            for row in rows:
                props = row["props"]
                if kind == "Chunk":
                    content_hash = hashlib.sha256(props["chunkId"].encode()).hexdigest()
                    evidence_path = evidence_dir / (content_hash + ".json")
                    if not evidence_path.is_file():
                        raise ValueError("Missing Chunk topic Decisions evidence")
                    props["topicDecisions"] = json.loads(evidence_path.read_text())
                    if unresolved := props["topicDecisions"].get("unresolvedFactAlignment"):
                        unresolved_chunks += 1
                        unresolved_statements += unresolved["affectedStatements"]
                    props["extractionPolicyHash"] = runtime_policy_hash()
                rid = (
                    props.get(kind.lower() + "Id")
                    or hashlib.sha256(str(sorted(props.items())).encode()).hexdigest()
                )
                records.append(
                    {
                        "id": f"{generation}:{kind}:{rid}",
                        "type": kind,
                        **props,
                        "filingId": request.filing_id,
                        "generationId": generation,
                    }
                )
        if any(counts[k] == 0 for k in ("Source", "Chunk", "Topic", "Statement")):
            raise ValueError(f"Lexical graph incomplete: {counts}")
        if counts["Source"] != len(items) or counts["Chunk"] != expected_chunks:
            raise ValueError(
                f"Incomplete lexical coverage: expected {len(items)} Sources/{expected_chunks} Chunks, got {counts}"
            )
        bindings = store.query(
            f"MATCH (i:Item)-[:HAS_SOURCE]->(s:{source_label}) RETURN count(DISTINCT s) AS n"
        )[0]["n"]
        if bindings != len(items):
            raise ValueError("Missing Item to Source binding")
        statement_label = tenant.format_label("__Statement__")
        chunk_label = tenant.format_label("__Chunk__")
        missing = store.query(
            f"MATCH (s:{statement_label}) WHERE NOT (s)-[:__MENTIONED_IN__]->(:{chunk_label}) RETURN count(s) AS n"
        )[0]["n"]
        if missing:
            raise ValueError("Statements without supporting chunks")
        embedded = {
            row["kind"]: row["n"]
            for row in store.query(
                "MATCH (v:SecVector {generationId:$g}) RETURN v.kind AS kind,count(v) AS n",
                g=generation,
            )
        }
        if (
            embedded.get("chunk", 0) != counts["Chunk"]
            or embedded.get("statement", 0) != counts["Statement"]
        ):
            raise ValueError("Missing Chunk/Statement embeddings")
        store.save_records(generation, request.filing_id, 2, records)
        progress(generationQuality={
            "extractionPolicyHash": extraction_policy_hash(),
            "lexicalPolicyHash": runtime_policy_hash(),
            "unresolvedFactPolicy": (
                UNRESOLVED_FACT_POLICY if model2_preserves_unresolved_statements() else "strict"
            ),
            "unresolvedFactChunks": unresolved_chunks,
            "unresolvedFactStatements": unresolved_statements,
        })
        return counts
    finally:
        if validation_started is not None:
            progress(
                benchmarkPhase="validationAndPublication",
                benchmarkStartedNs=validation_started,
                benchmarkFinishedNs=time.monotonic_ns(),
            )
        graph.client.close()
        for adapter in indexes.values():
            adapter.close()
