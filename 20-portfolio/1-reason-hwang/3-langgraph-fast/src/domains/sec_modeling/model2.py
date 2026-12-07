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
from domains.sec_modeling.chunking import item_search_chunks
from domains.sec_modeling.classification import (
    OAUTH_PROVIDER,
    classification_provider,
    oauth_key,
)
from domains.sec_modeling.embedding import (
    DIMENSIONS,
    INPUT_VERSION,
    MODEL,
    SecEmbedding,
)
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


def extraction_threads():
    setting = os.getenv("SEC_MODEL2_EXTRACTION_THREADS", "8")
    if setting not in {"1", "2", "3", "4", "5", "6", "7", "8"}:
        raise ValueError("SEC_MODEL2_EXTRACTION_THREADS must be between 1 and 8")
    return int(setting)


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


def _check_source_generation(request, store):
    active = store.active(request.filing_id, 1)
    if not active or active["id"] != request.inputGenerationId:
        raise ValueError("inputGenerationId must identify active model 1")
    if request.sourceHash and request.sourceHash != active.get("sourceHash"):
        raise ValueError("Input generation sourceHash mismatch")
    request.sourceHash = active.get("sourceHash")


def _extraction_config(request, benchmark_client=None, *, cache_warm=False):
    from urllib.parse import urlsplit

    from graphrag_toolkit.lexical_graph import GraphRAGConfig
    from graphrag_toolkit.lexical_graph.lexical_graph_index import ExtractionConfig

    from domains.sec_modeling.llm import (
        BenchmarkExtractionLLM,
        OAuthExtractionLLM,
        extraction_api_key,
    )
    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache

    oauth_classification = classification_provider() == OAUTH_PROVIDER
    extraction_type = BenchmarkExtractionLLM if benchmark_client else OAuthExtractionLLM
    base = oauth_base() if oauth_classification else os.getenv(
        "SEC_EXTRACTION_BASE_URL",
        os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:2890/v1"),
    )
    if cache_warm:
        endpoint = urlsplit(base)
        if (
            endpoint.scheme not in {"http", "https"}
            or endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}
            or endpoint.username is not None
            or endpoint.password is not None
            or endpoint.query
            or endpoint.fragment
            or endpoint.path.rstrip("/") != "/v1"
        ):
            raise ValueError("Cache warmup requires the local SEC OAuth extraction endpoint")
    GraphRAGConfig.extraction_llm = extraction_type(
        model=request.extractionModel,
        api_base=base,
        api_key=oauth_key() if oauth_classification else extraction_api_key(),
        is_chat_model=True,
        is_function_calling_model=False,
        context_window=128000,
        max_tokens=12000,
        max_retries=0 if benchmark_client else 1,
        timeout=180,
        http_client=benchmark_client,
    )
    GraphRAGConfig.enable_cache = True
    GraphRAGConfig.extraction_num_workers = 1
    GraphRAGConfig.extraction_batch_size = 32
    threads = extraction_threads()
    GraphRAGConfig.extraction_num_threads_per_worker = min(threads, 4) if cache_warm else threads
    return ExtractionConfig(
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


def _item_chunks(request, store):
    for item in store.records(request.inputGenerationId, "Item"):
        chunks = item_search_chunks(item, request.metadata.get("companyName", ""))
        if chunks is not None:
            yield item, chunks


def _previous_item_ids(request, store, items):
    previous = store.active(request.filing_id, 2) or {}
    generation = previous.get("inputGenerationId")
    if (
        not generation
        or generation == request.inputGenerationId
        or previous.get("sourceHash") != request.sourceHash
    ):
        return {}
    previous_prefix = f"{generation}:"
    current_prefix = f"{request.inputGenerationId}:"
    previous_items = {
        item["id"].removeprefix(previous_prefix): item
        for item in store.records(generation, "Item")
        if item["id"].startswith(previous_prefix)
    }
    aliases = {}
    for item, _ in items:
        if not item["id"].startswith(current_prefix):
            continue
        prior = previous_items.get(item["id"].removeprefix(current_prefix))
        if prior and all(
            key in prior and key in item and prior[key] == item[key]
            for key in ("itemCode", "title", "contentHash", "text", "displayHtml")
        ):
            aliases[item["id"]] = prior["id"]
    return aliases


def _item_nodes(request, item, chunks):
    from llama_index.core.schema import (
        Document,
        NodeRelationship,
        RelatedNodeInfo,
        TextNode,
    )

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
    return nodes


def warm_lexical_extraction(request, store):
    """Populate the shared extraction cache without classifying or building a graph."""
    from graphrag_toolkit.lexical_graph.lexical_graph_index import (
        IndexingConfig,
        LexicalGraphIndex,
    )
    from graphrag_toolkit.lexical_graph.storage.graph.dummy_graph_store import (
        DummyGraphStore,
    )
    from graphrag_toolkit.lexical_graph.storage.vector.vector_store import VectorStore

    from domains.sec_modeling.model2_topics import SecPropositionTopicExtractor

    if usage_enabled():
        raise ValueError("Cache warmup uses the production extraction cache")
    _check_source_generation(request, store)
    index = LexicalGraphIndex(
        graph_store=DummyGraphStore(),
        vector_store=VectorStore(),
        indexing_config=IndexingConfig(
            chunking=None, extraction=_extraction_config(request, cache_warm=True)
        ),
    )
    SecPropositionTopicExtractor.replace_configured(index.extraction_components)
    chunks_warmed = 0
    for item, chunks in _item_chunks(request, store):
        _check_source_generation(request, store)
        if chunks:
            index.extract(_item_nodes(request, item, chunks), show_progress=False)
            chunks_warmed += len(chunks)
    _check_source_generation(request, store)
    if not chunks_warmed:
        raise ValueError("No model 2 chunks were available to warm")
    return chunks_warmed


def _build_lexical(request, generation, store, progress, cancelled, benchmark_client=None):
    from graphrag_toolkit.lexical_graph import GraphRAGConfig, TenantId
    from graphrag_toolkit.lexical_graph.lexical_graph_index import (
        IndexingConfig,
        LexicalGraphIndex,
    )
    from graphrag_toolkit.lexical_graph.storage.graph.neo4j_graph_store import (
        Neo4jDatabaseClient,
    )
    from graphrag_toolkit.lexical_graph.storage.vector.vector_store import VectorStore

    from domains.sec_modeling.vector import Neo4jVectorIndex
    from settings import get_settings

    _check_source_generation(request, store)
    extraction = _extraction_config(request, benchmark_client)
    GraphRAGConfig.embed_model = SecEmbedding(model_name=MODEL)
    GraphRAGConfig.chunk_external_properties = {"itemId": "itemId"}
    GraphRAGConfig.build_num_workers = 1
    GraphRAGConfig.build_batch_size = 16
    GraphRAGConfig.build_batch_write_size = 128
    from domains.sec_modeling.model2_topics import (
        DecisionsTopicReclassifier,
        SecPropositionTopicExtractor,
        topic_classification_workers,
    )

    classification_workers = topic_classification_workers()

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
    counts = {}
    items = list(_item_chunks(request, store))
    expected_chunks = sum(len(chunks) for _, chunks in items)
    validation_started = None
    try:
        SecPropositionTopicExtractor.replace_configured(index.extraction_components)
        index.extraction_components.append(
            DecisionsTopicReclassifier(
                evidence_dir=str(evidence_dir),
                tenant_id_value=tenant.value,
                classification_workers=classification_workers,
                previous_item_ids=_previous_item_ids(request, store, items),
            )
        )
        for item, chunks in items:
            if benchmark_client:
                progress(benchmarkItem=item["itemCode"])
            if cancelled():
                raise InterruptedError("Execution cancelled")
            nodes = _item_nodes(request, item, chunks)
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
                "MATCH (v:SecVector {generationId:$g,gemmaInputVersion:$version}) WHERE size(v.gemmaEmbedding)=$dimensions RETURN v.kind AS kind,count(v) AS n",
                version=INPUT_VERSION, dimensions=DIMENSIONS,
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
