"""Regression checks for SEC Decisions regrouping and coverage invariants."""

import copy
from pathlib import Path

import pytest

from domains.sec_modeling.model2_policy import (
    DECISIONS_MODEL,
    TOPICS,
    runtime_policy_hash,
)
from domains.sec_modeling.model2_topics import (
    regroup_topics,
    restore_exact_fact_free_details,
    retry_topic_extraction,
    select_topics,
    validate_extraction,
    validate_topic_answers,
    validated_collection,
)


def distribution(index):
    return {topic: float(i == index) for i, topic in enumerate(TOPICS)}


def collection():
    return {
        "topics": [
            {
                "value": TOPICS[0],
                "entities": [],
                "statements": [
                    {"value": "Statement.", "details": ["Statement."], "facts": []}
                ],
            }
        ]
    }


def test_pair_selection_and_tie_order():
    assert select_topics([distribution(0), distribution(2)]) == (TOPICS[0], TOPICS[2])
    assert select_topics([{topic: 0.125 for topic in TOPICS}]) == (TOPICS[0],)


def test_extraction_threads_share_default_budget_between_workers(monkeypatch):
    from domains.sec_modeling.model2 import extraction_threads

    monkeypatch.delenv("SEC_MODEL2_EXTRACTION_THREADS", raising=False)
    assert extraction_threads() == 8
    monkeypatch.setenv("SEC_MODEL2_EXTRACTION_THREADS", "4")
    assert extraction_threads() == 4
    monkeypatch.setenv("SEC_MODEL2_EXTRACTION_THREADS", "9")
    with pytest.raises(ValueError, match="between 1 and 8"):
        extraction_threads()


def test_regroup_keeps_fact_free_statement_without_mutating_input():
    original = collection()
    before = copy.deepcopy(original)
    result = regroup_topics(original, ["Statement."], [distribution(4)])
    assert result["topics"][0]["value"] == TOPICS[4]
    assert result["topics"][0]["statements"] == original["topics"][0]["statements"]
    assert original == before


def test_coverage_and_unknown_classes_fail_closed():
    with pytest.raises(ValueError, match="every proposition"):
        validate_extraction(collection(), ["Lost statement."])
    value = collection()
    value["topics"][0]["entities"] = [{"value": "thing", "classification": "Metric"}]
    with pytest.raises(ValueError, match="entity class"):
        validate_extraction(value, ["Statement."])


def test_fact_free_parser_repair():
    value = collection()
    value["topics"][0]["statements"][0]["value"] = ""
    assert validate_extraction(value, ["Statement."])[0]["value"] == "Statement."


def answer():
    return {
        "model": DECISIONS_MODEL,
        "answers": [
            {
                "name": "p0",
                "type": "choice",
                "choice": TOPICS[0],
                "confidence": 1.0,
                "probabilities": [
                    {"value": topic, "probability": value}
                    for topic, value in distribution(0).items()
                ],
            }
        ],
    }


def test_decisions_answer_requires_exact_coverage_and_probabilities():
    assert validate_topic_answers(answer(), 1) == [distribution(0)]
    value = answer()
    value["answers"].append(copy.deepcopy(value["answers"][0]))
    with pytest.raises(ValueError, match="duplicate"):
        validate_topic_answers(value, 1)
    value = answer()
    value["answers"][0]["probabilities"][0]["probability"] = float("nan")
    with pytest.raises(ValueError, match="probability"):
        validate_topic_answers(value, 1)
    with pytest.raises(ValueError, match="Every proposition"):
        validate_topic_answers({"model": DECISIONS_MODEL, "answers": []}, 1)


def test_policy_hash_is_stable_and_sha256():
    assert runtime_policy_hash() == runtime_policy_hash()
    assert len(runtime_policy_hash()) == 64


def test_decision_cache_includes_policy_and_context(tmp_path, monkeypatch):
    from contextlib import nullcontext

    from domains.sec_modeling import model2_topics

    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(
        model2_topics, "decisions_http_client", lambda: nullcontext(object())
    )

    def request(client, body):
        calls.append(body)
        return answer()

    monkeypatch.setattr(model2_topics, "request_decisions", request)
    model2_topics.classify_propositions(["Statement."], {"chunk": "first"})
    model2_topics.classify_propositions(["Statement."], {"chunk": "first"})
    assert len(calls) == 1
    model2_topics.classify_propositions(["Statement."], {"chunk": "second"})
    assert len(calls) == 2
    monkeypatch.setattr(model2_topics, "topic_answer_policy_hash", lambda: "changed-policy")
    model2_topics.classify_propositions(["Statement."], {"chunk": "first"})
    assert len(calls) == 3


def test_previous_item_lookup_requires_same_filing_source_and_item_content():
    from types import SimpleNamespace

    from domains.sec_modeling.model2 import _previous_item_ids

    fields = {
        "itemCode": "1", "title": "Business", "text": "Text", "contentHash": "same",
        "displayHtml": "<p>Text</p>",
    }
    old_item = {"id": "old:filing:item:1", **fields}
    current = {"id": "new:filing:item:1", **fields}
    request = SimpleNamespace(filing_id="filing", sourceHash="source", inputGenerationId="new")
    previous = {"inputGenerationId": "old", "sourceHash": "source"}
    store = SimpleNamespace(active=lambda *_: previous, records=lambda *_: [old_item])
    assert _previous_item_ids(request, store, [(current, [])]) == {current["id"]: old_item["id"]}
    for changed in (
        {**current, "title": "Changed"},
        {**current, "displayHtml": "Different"},
        {**current, "id": "new:other-filing:item:1"},
    ):
        assert _previous_item_ids(request, store, [(changed, [])]) == {}
    previous["sourceHash"] = "different"
    assert _previous_item_ids(request, store, [(current, [])]) == {}


@pytest.mark.parametrize("workers", [1, 2])
def test_equivalent_previous_item_reuses_only_valid_exact_decisions(tmp_path, monkeypatch, workers):
    import json

    from graphrag_toolkit.lexical_graph.indexing.constants import (
        PROPOSITIONS_KEY,
        TOPICS_KEY,
    )
    from llama_index.core.schema import TextNode

    from domains.sec_modeling import model2_topics

    monkeypatch.chdir(tmp_path)
    calls = []

    def classify(propositions, context):
        calls.append(context["chunk"])
        return [distribution(2)]

    monkeypatch.setattr(model2_topics, "classify_propositions", classify)
    source = {"itemId": "current", "filingId": "filing", "itemCode": "1", "contentHash": "hash"}

    def save(chunk, item, raw):
        context = {"chunk": chunk, "source": {**source, "itemId": item}}
        path = model2_topics.topic_cache_path(["Statement."], context)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(raw))

    save("same", "previous", answer())
    save("invalid", "previous", {"model": "untrusted"})
    save("current-first", "previous", answer())
    save("current-first", "current", answer())
    nodes = [
        TextNode(text=text, metadata={**source, PROPOSITIONS_KEY: ["Statement."], TOPICS_KEY: collection()})
        for text in ("same", "changed", "invalid", "current-first")
    ]
    model2_topics.DecisionsTopicReclassifier(
        classification_workers=workers, previous_item_ids={"current": "previous"},
    )(nodes)
    assert sorted(calls) == ["changed", "current-first", "invalid"]
    assert nodes[0].metadata["itemId"] == "current"
    assert nodes[0].metadata["secTopicDecisions"]["classificationSourceItemId"] == "previous"
    assert nodes[0].metadata["secTopicDecisions"]["selectedTopics"] == [TOPICS[0]]
    assert all("classificationSourceItemId" not in n.metadata["secTopicDecisions"] for n in nodes[1:])


def test_component_records_selected_topic_confidence(tmp_path, monkeypatch):
    from graphrag_toolkit.lexical_graph.indexing.constants import (
        PROPOSITIONS_KEY,
        TOPICS_KEY,
    )
    from llama_index.core.schema import TextNode

    from domains.sec_modeling import model2_topics

    monkeypatch.setattr(
        model2_topics,
        "classify_propositions",
        lambda propositions, context: [distribution(2)],
    )
    node = TextNode(
        text="Source",
        metadata={PROPOSITIONS_KEY: ["Statement."], TOPICS_KEY: collection()},
    )
    model2_topics.DecisionsTopicReclassifier(evidence_dir=str(tmp_path))([node])
    evidence = node.metadata["secTopicDecisions"]
    assert evidence["selectedTopics"] == [TOPICS[2]]
    assert evidence["assignments"] == [
        {"proposition": "Statement.", "topic": TOPICS[2], "confidence": 1.0}
    ]
    assert evidence["policyHash"] == runtime_policy_hash()
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_reconstruction_merges_exact_fragments_and_preserves_facts():
    from domains.sec_modeling.model2_topics import reconstruct_statements

    value = collection()
    value["topics"][0]["statements"] = [
        {"value": "First part.", "facts": [], "details": ["First part."]},
        {"value": "Second part.", "facts": [], "details": ["Second part."]},
    ]
    fixed = reconstruct_statements(value, ["First part. Second part."])
    assert fixed["topics"][0]["statements"][0]["value"] == "First part. Second part."
    with pytest.raises(ValueError, match="missing"):
        reconstruct_statements(
            value, ["First part. Missing qualification. Second part."]
        )


def test_reconstruction_restores_only_parser_colon_loss():
    from domains.sec_modeling.model2_topics import reconstruct_statements

    value = collection()
    value["topics"][0]["statements"][0]["value"] = "See https//example.com."
    fixed = reconstruct_statements(value, ["See https://example.com."])
    assert fixed["topics"][0]["statements"][0]["value"] == "See https://example.com."


def test_reconstruction_restores_form_blanks_without_accepting_missing_words():
    from domains.sec_modeling.model2_topics import reconstruct_statements

    source = "Filed on __________ with the commission ______."
    value = collection()
    statements = value["topics"][0]["statements"]
    statements[0]["value"] = "Filed on          with the commission."
    fixed = reconstruct_statements(value, [source])
    assert fixed["topics"][0]["statements"][0]["value"] == source
    assert statements[0]["value"] != source

    statements.append(statements[0].copy())
    with pytest.raises(ValueError, match="duplicate"):
        reconstruct_statements(value, [source])
    statements.pop()
    statements[0]["value"] = "Filed on with the agency."
    with pytest.raises(ValueError, match="unambiguously"):
        reconstruct_statements(value, [source])


@pytest.mark.parametrize("omit_singleton", [False, True])
def test_topic_repair_splits_invalid_batches_and_still_requires_full_coverage(
    tmp_path, monkeypatch, omit_singleton
):
    from types import SimpleNamespace

    from graphrag_toolkit.lexical_graph import GraphRAGConfig

    first = "Issuer depends on memory components."
    second = "One exposure remains: demand may decline."
    calls = []

    def predict(prompt, *, text):
        calls.append(text)
        topic = f"topic: {TOPICS[2]}\nentities:\n"
        first_block = (
            f"proposition: {first}\n"
            "entity-entity relationships:\nIssuer|DEPENDS_ON|memory components\n"
        )
        if text == first or "\n" in text:
            return topic + "Issuer|Company\nmemory components|Resource\n" + first_block
        if omit_singleton:
            return topic
        return topic + f"proposition: {second}"

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(GraphRAGConfig, "_extraction_llm", SimpleNamespace(
        predict=predict, to_json=lambda: "extraction-model", api_base="http://127.0.0.1:2890/v1",
    ))
    if omit_singleton:
        with pytest.raises(ValueError, match="missing proposition content"):
            retry_topic_extraction([first, second])
        assert not list(tmp_path.glob("cache/sec-model2-topic-repair/*.json"))
    else:
        result = retry_topic_extraction([first, second])
        statements = validate_extraction(result, [first, second])
        assert [statement["value"] for statement in statements] == [first, second]
        assert statements[0]["facts"][0]["object"]["value"] == "memory components"
        assert statements[1]["facts"] == []
        assert retry_topic_extraction([first, second]) == result
    assert calls == [f"{first}\n{second}", first, second]


def test_strict_repair_cache_rejects_corruption_and_tracks_model_identity(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from graphrag_toolkit.lexical_graph import GraphRAGConfig

    from domains.sec_modeling import model2_topics

    monkeypatch.chdir(tmp_path)
    calls = []

    def predict(prompt, *, text):
        calls.append(text)
        return f"topic: {TOPICS[2]}\nentities:\nproposition: {text}"

    llm = SimpleNamespace(predict=predict, to_json=lambda: "first-model", api_base="http://127.0.0.1:2890/v1")
    monkeypatch.setattr(GraphRAGConfig, "_extraction_llm", llm)
    propositions = ["A fact-free statement."]
    expected = retry_topic_extraction(propositions)
    path, = tmp_path.glob("cache/sec-model2-topic-repair/*.json")
    path.write_text("{}")
    assert retry_topic_extraction(propositions) == expected
    assert retry_topic_extraction(propositions) == expected
    assert calls == propositions * 2
    llm.to_json = lambda: "second-model"
    assert retry_topic_extraction(propositions) == expected
    assert len(list(tmp_path.glob("cache/sec-model2-topic-repair/*.json"))) == 2
    monkeypatch.setattr(model2_topics, "usage_enabled", lambda: True)
    assert retry_topic_extraction(propositions) == expected
    assert calls == propositions * 4


def test_exact_fact_free_proposition_survives_toolkit_without_changing_other_facts():
    from graphrag_toolkit.lexical_graph.indexing.utils.topic_utils import (
        parse_extracted_topics,
    )

    second = "Hormel depends on packaging."
    exact = (
        "No family relationships exist among the executive officers, and no arrangements "
        "or understandings exist between any executive officer and any other person "
        "regarding the executive officer’s selection."
    )
    raw = (
        f"topic: {TOPICS[5]}\nentities:\nproposition: {exact}\n\n"
        f"topic: {TOPICS[2]}\nentities:\nHormel|Company\npackaging|Resource\n"
        f"proposition: {second}\n"
        "entity-entity relationships:\nHormel|DEPENDS_ON|packaging"
    )
    parsed, _ = parse_extracted_topics(restore_exact_fact_free_details(raw, [exact, second]))
    result = validated_collection(parsed.model_dump(), [exact, second])
    statement, factful = validate_extraction(result, [exact, second])
    assert statement["value"] == exact
    assert statement["details"] == [exact]
    assert statement["facts"] == []
    assert factful["facts"][0]["object"]["value"] == "packaging"


def test_fact_free_header_normalization_does_not_hide_duplicates():
    from graphrag_toolkit.lexical_graph.indexing.utils.topic_utils import (
        parse_extracted_topics,
    )

    statement = "An executive was appointed."
    raw = f"topic: {TOPICS[5]}\nentities:\nproposition: {statement}\nproposition: {statement}"
    parsed, _ = parse_extracted_topics(restore_exact_fact_free_details(raw, [statement]))
    with pytest.raises(ValueError, match="duplicate proposition"):
        validated_collection(parsed.model_dump(), [statement])


@pytest.mark.parametrize(
    ("topic", "proposition", "source", "body"),
    [
        (TOPICS[5], "Changed statement.", "Source statement.", ""),
        ("Invented topic", "Source statement.", "Source statement.", ""),
        (TOPICS[5], "Company|REL|Role", "Company|REL|Role", ""),
        (TOPICS[5], "entities: disclosed", "entities: disclosed", ""),
        (TOPICS[5], "Source statement.", "Source statement.", "\nentity-attributes:"),
    ],
)
def test_fact_free_header_normalization_leaves_nonmatching_or_nonempty_blocks(
    topic, proposition, source, body
):
    raw = f"topic: {topic}\nentities:\nproposition: {proposition}{body}"
    assert restore_exact_fact_free_details(raw, [source]) == raw


def test_legacy_application_marker_removed_only_when_fact_free_and_not_input():
    from domains.sec_modeling.model2_policy import extraction_policy_hash
    from domains.sec_modeling.model2_topics import validated_collection

    marker = "Policy " + extraction_policy_hash()
    value = collection()
    value["topics"][0]["statements"].append(
        {"value": marker, "facts": [], "details": [marker]}
    )
    fixed = validated_collection(value, ["Statement."])
    assert len(fixed["topics"][0]["statements"]) == 1
    # An actual supplied statement is never discarded as application metadata.
    fixed = validated_collection(value, ["Statement.", marker])
    assert len(fixed["topics"][0]["statements"]) == 2
    value["topics"][0]["statements"][-1]["value"] = "Policy changed by issuer"
    with pytest.raises(ValueError):
        validated_collection(value, ["Statement."])


@pytest.mark.parametrize("bodyless", [False, True])
def test_legacy_cache_reuses_only_identical_semantic_prompt(tmp_path, monkeypatch, bodyless):
    import hashlib

    from llama_index.core import PromptTemplate
    from llama_index.core.llms import MockLLM

    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache
    from domains.sec_modeling.model2_policy import TOPICS_PROMPT, extraction_policy_hash

    monkeypatch.chdir(tmp_path)
    llm = MockLLM()
    marker = "Policy: " + extraction_policy_hash()
    args = {"text": "Source statement."}
    legacy = PromptTemplate(TOPICS_PROMPT + "\n" + marker)
    key = hashlib.sha256(
        f"{llm.to_json()},{legacy.format(**args)}".encode()
    ).hexdigest()
    path = tmp_path / "cache" / "llm" / (key + ".txt")
    path.parent.mkdir(parents=True)
    header = f"topic: {TOPICS[0]}\nentities:\nproposition: Source statement."
    expected = header + "\nSource statement."
    path.write_text(header if bodyless else expected)
    cache = LegacyValidatedPromptCache(llm=llm, enable_cache=True)
    assert cache.predict(PromptTemplate(marker + "\n" + TOPICS_PROMPT), **args) == expected
    assert (
        cache.predict(
            PromptTemplate(marker + "\n" + TOPICS_PROMPT + "\nChanged instructions"),
            **args,
        )
        != path.read_text()
    )


def test_current_topic_cache_normalizes_the_toolkit_response(tmp_path, monkeypatch):
    import hashlib

    from llama_index.core import PromptTemplate
    from llama_index.core.llms import MockLLM

    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache
    from domains.sec_modeling.model2_policy import TOPICS_PROMPT, extraction_policy_hash

    monkeypatch.chdir(tmp_path)
    llm = MockLLM()
    prompt = PromptTemplate("Policy: " + extraction_policy_hash() + "\n" + TOPICS_PROMPT)
    args = {"text": "Source statement."}
    key = hashlib.sha256(f"{llm.to_json()},{prompt.format(**args)}".encode()).hexdigest()
    path = tmp_path / "cache" / "llm" / (key + ".txt")
    path.parent.mkdir(parents=True)
    raw = f"topic: {TOPICS[0]}\nentities:\nproposition: Source statement."
    path.write_text(raw)

    cache = LegacyValidatedPromptCache(llm=llm, enable_cache=True)
    assert cache.predict(prompt, **args) == raw + "\nSource statement."
    assert path.read_text() == raw


def test_empty_preamble_chunk_skips_topic_fallback_and_keeps_evidence(
    tmp_path, monkeypatch
):
    import asyncio
    import hashlib

    from graphrag_toolkit.lexical_graph.indexing.constants import (
        PROPOSITIONS_KEY,
        TOPICS_KEY,
    )
    from graphrag_toolkit.lexical_graph.indexing.extract.topic_extractor import (
        TopicExtractor,
    )
    from graphrag_toolkit.lexical_graph.lexical_graph_index import (
        ExtractionConfig,
        IndexingConfig,
        LexicalGraphIndex,
    )
    from graphrag_toolkit.lexical_graph.utils import LLMCache
    from llama_index.core import PromptTemplate
    from llama_index.core.llms import MockLLM
    from llama_index.core.schema import TextNode
    from llama_index.core.utils import globals_helper

    from domains.sec_modeling import model2_topics
    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache
    from domains.sec_modeling.model2_policy import TOPICS_PROMPT, extraction_policy_hash

    def unexpected_request(*_args, **_kwargs):
        pytest.fail("The Toolkit fixture must not call a model")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(LLMCache, "predict", unexpected_request)
    monkeypatch.setattr(globals_helper, "_stopwords", [])
    llm = MockLLM()
    template = "Policy: " + extraction_policy_hash() + "\n" + TOPICS_PROMPT
    cache_dir = tmp_path / "cache" / "llm"
    cache_dir.mkdir(parents=True)

    def cache_raw(text, statement):
        prompt = PromptTemplate(template).format(text=text)
        key = hashlib.sha256(f"{llm.to_json()},{prompt}".encode()).hexdigest()
        raw = "\n".join(("topic: Regulation and Legal", f"proposition: {statement}", statement))
        (cache_dir / (key + ".txt")).write_text(raw)

    preamble = (
        "Check the appropriate box below if the Form 8-K filing is intended to "
        "simultaneously satisfy the filing obligation of the registrant under any "
        "of the following provisions (see General Instruction A.2. below):"
    )
    cache_raw(preamble, preamble)
    cache_raw("Statement.", "Statement.")
    index = LexicalGraphIndex(
        graph_store="dummy://",
        vector_store="dummy://",
        extraction_dir=str(tmp_path),
        indexing_config=IndexingConfig(
            chunking=None,
            extraction=ExtractionConfig(
                extract_topics_prompt_template=template,
                extraction_llm=LegacyValidatedPromptCache(llm=llm, enable_cache=True),
            ),
        ),
    )
    configured = next(
        component for component in index.extraction_components
        if isinstance(component, TopicExtractor)
    )
    node = TextNode(text=preamble, metadata={PROPOSITIONS_KEY: []})
    substantive = TextNode(text="Document.", metadata={PROPOSITIONS_KEY: ["Statement."]})
    fallback, original_nonempty = asyncio.run(configured.aextract([node, substantive]))
    with pytest.raises(ValueError, match="unambiguously"):
        validated_collection(fallback[TOPICS_KEY], [])

    model2_topics.SecPropositionTopicExtractor.replace_configured(index.extraction_components)
    extractor = next(
        component for component in index.extraction_components
        if isinstance(component, model2_topics.SecPropositionTopicExtractor)
    )
    template_calls = []
    base_predict = LegacyValidatedPromptCache.predict

    def record_predict(self, prompt, **kwargs):
        template_calls.append(kwargs["text"])
        return base_predict(self, prompt, **kwargs)

    monkeypatch.setattr(LegacyValidatedPromptCache, "predict", record_predict)
    empty, nonempty = asyncio.run(extractor.aextract([node, substantive]))
    assert empty == {TOPICS_KEY: {"topics": []}}
    assert nonempty == original_nonempty
    assert template_calls == ["Statement."]

    def unexpected_repair(_propositions):
        pytest.fail("An explicit empty proposition list needs no model repair")

    monkeypatch.setattr(model2_topics, "retry_topic_extraction", unexpected_repair)
    # Even a previously obtained raw-body fallback cannot repopulate the list.
    node.metadata.update(fallback)
    model2_topics.DecisionsTopicReclassifier(evidence_dir=str(tmp_path))([node])
    assert node.text == preamble
    assert node.metadata[TOPICS_KEY] == {"topics": []}
    assert node.metadata["secTopicDecisions"]["noPropositionsReason"] == (
        "empty-proposition-extraction"
    )
    assert node.metadata["secTopicDecisions"]["propositions"] == []
    assert node.metadata["secTopicDecisions"]["assignments"] == []
    assert len(list(tmp_path.glob("*.json"))) == 1


@pytest.mark.parametrize(
    ("marker", "reason", "disclosure"),
    [
        ("  ________________\n", "standalone-underscore-divider", "___ Revenue fell 8%."),
        (
            "* Incorporated by reference.\n\t\n\t",
            "standalone-incorporation-reference",
            "* Incorporated by reference. Revenue fell 8%.",
        ),
        (
            "* INCORPORATED BY REFERENCE.",
            "standalone-incorporation-reference",
            "* The loan agreement is incorporated by reference.",
        ),
    ],
)
def test_standalone_marker_keeps_chunk_and_skips_topic_processing(
    monkeypatch, marker, reason, disclosure
):
    import asyncio

    from graphrag_toolkit.lexical_graph.indexing.constants import (
        PROPOSITIONS_KEY,
        TOPICS_KEY,
    )
    from llama_index.core.schema import TextNode

    from domains.sec_modeling import model2_topics as topics

    async def extract_topic(_, node):
        assert node.text == disclosure
        return {TOPICS_KEY: collection()}

    def fail_model_call(*args):
        pytest.fail("A standalone marker needs no repair or classification")

    monkeypatch.setattr(topics.TopicExtractor, "_extract_for_node", extract_topic)
    monkeypatch.setattr(topics, "retry_topic_extraction", fail_model_call)
    monkeypatch.setattr(topics, "_fetch_topic_response", fail_model_call)
    extractor = topics.SecPropositionTopicExtractor.model_construct()
    marker_node = TextNode(text=marker, metadata={PROPOSITIONS_KEY: [marker.strip()]})
    disclosure_node = TextNode(
        text=disclosure, metadata={PROPOSITIONS_KEY: ["Revenue fell 8%."]}
    )

    marker_node.metadata.update(asyncio.run(extractor._extract_for_node(marker_node)))
    assert asyncio.run(extractor._extract_for_node(disclosure_node)) == {
        TOPICS_KEY: collection()
    }
    topics.DecisionsTopicReclassifier()([marker_node])

    assert marker_node.text == marker
    assert marker_node.metadata[PROPOSITIONS_KEY] == []
    assert marker_node.metadata[TOPICS_KEY] == {"topics": []}
    evidence = marker_node.metadata["secTopicDecisions"]
    assert evidence["noPropositionsReason"] == reason
    assert evidence["assignments"] == []


@pytest.mark.parametrize("malformed", [None, "not a list", [None], [" "]])
def test_missing_or_malformed_propositions_cannot_be_accepted_as_empty(malformed):
    from graphrag_toolkit.lexical_graph.indexing.constants import PROPOSITIONS_KEY
    from llama_index.core.schema import TextNode

    from domains.sec_modeling.model2_topics import DecisionsTopicReclassifier

    metadata = {} if malformed is None else {PROPOSITIONS_KEY: malformed}
    node = TextNode(text="Required source content.", metadata=metadata)
    with pytest.raises(ValueError, match="explicit extracted proposition list"):
        DecisionsTopicReclassifier()([node])


def test_identical_source_text_same_item_has_unique_chunk_evidence(
    tmp_path, monkeypatch
):
    import json

    from graphrag_toolkit.lexical_graph.indexing.constants import (
        PROPOSITIONS_KEY,
        TOPICS_KEY,
    )
    from llama_index.core.schema import TextNode

    from domains.sec_modeling import model2_topics

    monkeypatch.setattr(
        model2_topics,
        "classify_propositions",
        lambda propositions, context: [distribution(2)],
    )
    nodes = [
        TextNode(
            id_=f"chunk-{order}",
            text="Identical source",
            metadata={
                "itemId": "same-item",
                "chunkOrder": order,
                PROPOSITIONS_KEY: ["Statement."],
                TOPICS_KEY: collection(),
            },
        )
        for order in (0, 1)
    ]
    model2_topics.DecisionsTopicReclassifier(evidence_dir=str(tmp_path))(nodes)
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 2
    assert {json.loads(path.read_text())["chunkId"] for path in files} == {
        "chunk-0",
        "chunk-1",
    }


def test_evidence_key_matches_real_toolkit_extraction_and_build_rewrite(
    tmp_path, monkeypatch
):
    import hashlib
    import json

    from graphrag_toolkit.lexical_graph import TenantId
    from graphrag_toolkit.lexical_graph.indexing import IdGenerator
    from graphrag_toolkit.lexical_graph.indexing.build.node_builders import NodeBuilders
    from graphrag_toolkit.lexical_graph.indexing.constants import (
        PROPOSITIONS_KEY,
        TOPICS_KEY,
    )
    from graphrag_toolkit.lexical_graph.indexing.extract.id_rewriter import IdRewriter
    from llama_index.core.schema import NodeRelationship, RelatedNodeInfo, TextNode

    from domains.sec_modeling import model2_topics

    monkeypatch.setattr(
        model2_topics,
        "classify_propositions",
        lambda propositions, context: [distribution(2)],
    )
    nodes = [
        TextNode(
            text="Identical source",
            metadata={"itemId": "item", "chunkOrder": order},
            relationships={
                NodeRelationship.SOURCE: RelatedNodeInfo(
                    node_id="source::filing:item", metadata={"itemId": "item"}
                )
            },
        )
        for order in (0, 1)
    ]
    nodes = IdRewriter(id_generator=IdGenerator())._parse_nodes(nodes)
    assert nodes[0].node_id != nodes[1].node_id
    for node in nodes:
        node.metadata.update(
            {PROPOSITIONS_KEY: ["Statement."], TOPICS_KEY: collection()}
        )
    tenant = TenantId("generationtenant")
    model2_topics.DecisionsTopicReclassifier(
        evidence_dir=str(tmp_path), tenant_id_value=tenant.value
    )(nodes)
    NodeBuilders(id_generator=IdGenerator(tenant_id=tenant)).get_nodes_from_metadata(
        nodes
    )
    for node in nodes:
        path = tmp_path / (hashlib.sha256(node.node_id.encode()).hexdigest() + ".json")
        assert json.loads(path.read_text())["chunkId"] == node.node_id
    assert len(list(tmp_path.glob("*.json"))) == 2


def test_topic_workers_keep_order_and_match_serial(monkeypatch):
    from threading import Barrier

    from domains.sec_modeling import model2_topics

    chunks = [([f"Statement {index}"], {"index": index}) for index in range(4)]

    def serial(propositions, context):
        return [distribution(context["index"])]

    monkeypatch.setattr(model2_topics, "classify_propositions", serial)
    expected = list(model2_topics.score_chunks(chunks, 1))
    barrier = Barrier(4, timeout=2)

    def concurrent(propositions, context):
        barrier.wait()
        return serial(propositions, context)

    monkeypatch.setattr(model2_topics, "classify_propositions", concurrent)
    assert list(model2_topics.score_chunks(chunks, 4)) == expected


def test_parallel_topic_workers_share_inflight_requests_for_identical_chunks(monkeypatch):
    from threading import Barrier

    from domains.sec_modeling import model2_topics

    first = (["Repeated statement"], {"chunk": "first"})
    second = (["Repeated statement"], {"chunk": "second"})
    barrier = Barrier(2, timeout=2)
    calls = []

    def classify(propositions, context):
        calls.append((propositions, context))
        barrier.wait()
        return [context["chunk"]]

    monkeypatch.setattr(model2_topics, "classify_propositions", classify)
    assert list(model2_topics.score_chunks([first, ([], {}), second, first], 2)) == [
        ["first"], [], ["second"], ["first"],
    ]
    assert sorted(context["chunk"] for _, context in calls) == ["first", "second"]


def test_topic_worker_settings_are_independent_of_benchmark_instrumentation(monkeypatch):
    from domains.sec_modeling import model2_topics

    monkeypatch.delenv("SEC_BENCHMARK_USAGE_DIR", raising=False)
    monkeypatch.delenv("SEC_MODEL2_TOPIC_WORKERS", raising=False)
    monkeypatch.setenv("SEC_BENCHMARK_TOPIC_WORKERS", "4")
    assert model2_topics.topic_classification_workers() == 1
    monkeypatch.setenv("SEC_MODEL2_TOPIC_WORKERS", "2")
    assert model2_topics.topic_classification_workers() == 2
    monkeypatch.setenv("SEC_BENCHMARK_USAGE_DIR", "/owned/scratch")
    assert model2_topics.topic_classification_workers() == 4
    monkeypatch.delenv("SEC_BENCHMARK_TOPIC_WORKERS")
    assert model2_topics.topic_classification_workers() == 1


@pytest.mark.parametrize(
    ("instrumented", "setting"),
    [(False, "SEC_MODEL2_TOPIC_WORKERS"), (True, "SEC_BENCHMARK_TOPIC_WORKERS")],
)
def test_topic_workers_reject_out_of_range_parallelism(monkeypatch, instrumented, setting):
    from domains.sec_modeling import model2_topics

    monkeypatch.setenv("SEC_BENCHMARK_USAGE_DIR", "/owned/scratch" if instrumented else "")
    monkeypatch.setenv(setting, "5")
    with pytest.raises(ValueError, match=f"{setting} must be between 1 and 4"):
        model2_topics.topic_classification_workers()


def test_model2_omits_only_a_heading_only_reserved_item():
    from domains.sec_modeling.chunking import chunk_html, is_reserved_item

    assert is_reserved_item(chunk_html("<h2>Item 6. (Reserved)</h2>"))
    assert is_reserved_item(chunk_html("<h2>Item 6: [Reserved]</h2>"))
    assert is_reserved_item(["ITEM 6. [RESERVED]\n46\nTable of Contents"])
    assert is_reserved_item(["\t\t\nItem\xa06.\xa0[Reserved]", "33\nTable of Contents"])
    assert not is_reserved_item(["ITEM 6. [RESERVED]\n46\nActual disclosure"])
    assert not is_reserved_item(["ITEM 6. [RESERVED]\n46"])
    assert not is_reserved_item(chunk_html("<h2>Item 6. (Reserved)</h2><p>Revenue rose.</p>"))
    assert not is_reserved_item(chunk_html("<p>Reserves changed during the year.</p>"))
    assert not is_reserved_item([])


def test_model2_heading_filter_requires_matching_item_number_and_title():
    from domains.sec_modeling.chunking import is_item_heading

    item = {"itemCode": "1", "title": "Business"}
    assert is_item_heading("\t\t\nItem\xa01. Business", item)
    assert is_item_heading("Item 1: Business.", item)
    assert not is_item_heading("Item 1. Business\nRevenue rose.", item)
    assert not is_item_heading("Item 1A. Business", item)
    assert not is_item_heading("Company Business", item)


def test_topic_refusal_retries_only_the_original_question_and_keeps_valid_answers(monkeypatch):
    from domains.sec_modeling import model2_topics

    questions = [{"name": "p0"}, {"name": "p1"}]
    evidence = [{"content": [{"data": {"propositions": {"p0": "Sales grew.", "p1": "Rates fell."}}}]}]
    valid = {"name": "p0", "type": "choice", "choice": "Financial Performance and Metrics"}
    recovered = {"name": "p1", "type": "choice", "choice": "Macroeconomic Exposure"}
    refused = {"name": "p1", "type": "refusal"}
    requests = []

    def retry(client, body, *, require_choice):
        requests.append(body["questions"])
        assert body["input"] is evidence
        assert require_choice
        return {"answers": [recovered]}

    monkeypatch.setattr(model2_topics, "request_scores", retry)
    result = model2_topics.recover_refused_topic_choices(
        None, {"input": evidence, "questions": questions}, {"answers": [valid, refused]},
    )
    assert requests == [[questions[1]]]
    assert result["answers"] == [valid, recovered]
    assert result["answers"][0] is valid


def test_empty_form_summary_rule_preserves_negative_and_exhibit_disclosures():
    from domains.sec_modeling.chunking import is_empty_summary_chunk

    summary = {"itemCode": "16", "title": "Form 10-K Summary"}
    negative = {"itemCode": "1B", "title": "Unresolved Staff Comments"}
    assert is_empty_summary_chunk("Item 16. Form 10-K Summary\nNone. 51", summary)
    assert is_empty_summary_chunk("Not applicable. 103 | 2026 10-K\nTable of Contents", summary)
    assert not is_empty_summary_chunk("None.", negative)
    assert not is_empty_summary_chunk("None. An Exhibit follows.", summary)
    assert not is_empty_summary_chunk("Exhibit 10.3. Rights agreement.", summary)


def test_navigation_footer_needs_an_exact_issuer_and_navigation_anchor():
    from domains.sec_modeling.chunking import navigation_only

    assert navigation_only(["Lam Research Corporation 2026 10-K 78", "Table of Contents"], "LAM RESEARCH CORP")
    assert not navigation_only(["Other Organization 2026 10-K 78", "Table of Contents"], "LAM RESEARCH CORP")
    assert not navigation_only(["78"])
    assert not navigation_only(["Lam Research Corporation 2026 10-K 78"], "LAM RESEARCH CORP")


def test_model2_response_cache_reads_native_toolkit_key(tmp_path, monkeypatch):
    import hashlib

    from graphrag_toolkit.lexical_graph.utils.llm_cache import LLMCache
    from llama_index.core import PromptTemplate
    from llama_index.core.llms import MockLLM

    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache

    monkeypatch.chdir(tmp_path)
    llm = MockLLM()
    prompt = PromptTemplate("{text} {source_info}")
    values = {"text": "Same chunk", "source_info": "Filed by X"}
    # Source info is deliberately not excluded in this prompt. This lookup
    # must keep the exact key that unpatched Toolkit wrote.
    key = hashlib.sha256(f"{llm.to_json()},{prompt.format(**values)}".encode()).hexdigest()
    path = Path("cache/llm") / f"{key}.txt"
    path.parent.mkdir(parents=True)
    path.write_text("known native response")

    def unexpected_request(*args, **kwargs):
        pytest.fail("cache hit attempted a provider request")

    monkeypatch.setattr(LLMCache, "predict", unexpected_request)
    cache = LegacyValidatedPromptCache(llm=llm, enable_cache=True)
    assert cache.predict(prompt, **values) == "known native response"


def test_context_dependent_negative_keeps_item_in_extraction_cache_identity(tmp_path, monkeypatch):
    from graphrag_toolkit.lexical_graph.utils.llm_cache import LLMCache
    from llama_index.core import PromptTemplate
    from llama_index.core.llms import MockLLM

    from domains.sec_modeling.model2_cache import LegacyValidatedPromptCache
    from domains.sec_modeling.model2_policy import (
        PROPOSITIONS_PROMPT,
        extraction_policy_hash,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(LLMCache, "predict", lambda self, prompt, **args: repr(args["exclude_cache_keys"]))
    cache = LegacyValidatedPromptCache(llm=MockLLM(), enable_cache=True)
    prompt = PromptTemplate(f"Policy: {extraction_policy_hash()}\n{PROPOSITIONS_PROMPT}")

    assert cache.predict(prompt, text="None. 42", source_info="Unresolved Staff Comments",
                         exclude_cache_keys=["source_info"]) == "[]"
    assert cache.predict(prompt, text="Revenue fell due to timing.", source_info="Business",
                         exclude_cache_keys=["source_info"]) == "['source_info']"


def test_verified_note_heading_requires_a_heading_marker_and_no_other_prose():
    from domains.sec_modeling.model2 import verified_note_headings

    title = "Note 6. Inventories"
    html = "<div><span style='color: black; font-weight: 700'>Note 6. Inventories</span></div>"
    assert verified_note_headings(html, [title, "Inventories rose by $40 million."]) == {title}
    assert verified_note_headings(html, [title + "\nInventories rose by $40 million."]) == set()
    assert verified_note_headings("<p>Note 6. Inventories</p>", [title]) == set()


def test_unresolved_fact_alignment_preserves_exact_statements_without_edges():
    original = ["First complete statement.", "Second: exact details."]
    damaged = {
        "topics": [{
            "value": TOPICS[0],
            "entities": [{"value": "invented", "classification": "Company"}],
            "statements": [{"value": "Changed source.", "facts": [{"subject": {"value": "invented", "classification": "Company"}}]}],
        }]
    }
    with pytest.raises(ValueError, match="every proposition"):
        regroup_topics(damaged, original, [distribution(0), distribution(1)])
    result = regroup_topics(
        damaged, original, [distribution(0), distribution(1)], unresolved_fact_alignment=True
    )
    assert [statement["value"] for topic in result["topics"] for statement in topic["statements"]] == original
    assert all(not topic["entities"] for topic in result["topics"])
    assert all(not statement["facts"] for topic in result["topics"] for statement in topic["statements"])


def test_fact_alignment_fallback_uses_explicit_opt_in_and_versioned_policy(monkeypatch):
    from domains.sec_modeling.model2_policy import (
        model2_preserves_unresolved_statements,
        topic_answer_policy_hash,
    )

    monkeypatch.delenv("SEC_MODEL2_PRESERVE_UNRESOLVED_STATEMENTS", raising=False)
    monkeypatch.delenv("SEC_BENCHMARK_USAGE_DIR", raising=False)
    monkeypatch.setenv("SEC_BENCHMARK_PRESERVE_UNRESOLVED", "1")
    assert not model2_preserves_unresolved_statements()
    strict_policy = runtime_policy_hash()
    topic_policy = topic_answer_policy_hash()
    monkeypatch.setenv("SEC_MODEL2_PRESERVE_UNRESOLVED_STATEMENTS", "1")
    assert model2_preserves_unresolved_statements()
    assert runtime_policy_hash() != strict_policy
    assert topic_answer_policy_hash() == topic_policy
    monkeypatch.setenv("SEC_BENCHMARK_USAGE_DIR", "/owned/scratch")
    monkeypatch.setenv("SEC_BENCHMARK_PRESERVE_UNRESOLVED", "0")
    assert not model2_preserves_unresolved_statements()
