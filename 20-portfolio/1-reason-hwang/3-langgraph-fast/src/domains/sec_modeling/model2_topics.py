"""Validate Toolkit extraction and deterministically regroup it using Decisions."""

import copy
import hashlib
import itertools
import json
import logging
import math
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import httpx
from graphrag_toolkit.lexical_graph.indexing.constants import (
    PROPOSITIONS_KEY,
    TOPICS_KEY,
)
from graphrag_toolkit.lexical_graph.indexing.extract.topic_extractor import (
    TopicExtractor,
)
from llama_index.core.schema import BaseNode, TransformComponent
from pydantic import Field

from domains.sec_modeling.benchmark_usage import usage_enabled
from domains.sec_modeling.chunking import is_context_dependent_negative
from domains.sec_modeling.classification import (
    OAUTH_PROVIDER,
    classification_provider,
    request_scores,
    structured_client,
    structured_model,
)
from domains.sec_modeling.decisions_client import (
    decisions_http_client,
    probability,
    request_decisions,
)
from domains.sec_modeling.model2_policy import (
    DECISION_INSTRUCTIONS,
    DECISIONS_MODEL,
    ENTITY_CLASSES,
    TOPICS,
    extraction_policy_hash,
    model2_preserves_unresolved_statements,
    runtime_policy_hash,
    topic_answer_policy_hash,
)
from domains.sec_modeling.response_cache import cached_response


def standalone_marker_reason(text):
    text = text.strip()
    if re.fullmatch(r"_{3,}", text):
        return "standalone-underscore-divider"
    if re.fullmatch(r"\*\s+incorporated by reference\.", text, re.IGNORECASE):
        return "standalone-incorporation-reference"
    return None


def topic_classification_workers():
    name = "SEC_BENCHMARK_TOPIC_WORKERS" if usage_enabled() else "SEC_MODEL2_TOPIC_WORKERS"
    setting = os.getenv(name, "1")
    if setting not in {"1", "2", "3", "4"}:
        raise ValueError(f"{name} must be between 1 and 4")
    return int(setting)


def score_chunks(chunks, workers):
    if workers == 1:
        for propositions, context in chunks:
            yield classify_propositions(propositions, context)
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:
        scores_by_key = {}
        ordered = []
        for propositions, context in chunks:
            if not propositions:
                ordered.append(None)
                continue
            key = topic_cache_key(propositions, context)
            if key not in scores_by_key:
                scores_by_key[key] = pool.submit(classify_propositions, propositions, context)
            ordered.append(scores_by_key[key])
        for score in ordered:
            yield score.result() if score is not None else []


def topic_model():
    return structured_model() if classification_provider() == OAUTH_PROVIDER else DECISIONS_MODEL


def validate_topic_answers(raw, count):
    if not isinstance(raw, dict) or raw.get("model") != topic_model():
        raise ValueError("Invalid topic Decisions model")
    answers = raw.get("answers")
    if not isinstance(answers, list):
        raise ValueError("Missing topic Decisions answers")  # noqa: TRY004
    result = {}
    for answer in answers:
        name = answer.get("name") if isinstance(answer, dict) else None
        if name not in {f"p{i}" for i in range(count)} or name in result:
            raise ValueError("Unknown or duplicate topic decision")
        if answer.get("type") != "choice" or answer.get("choice") not in TOPICS:
            raise ValueError("Topic decision must be an allowed choice")
        probability(answer.get("confidence"))
        values = answer.get("probabilities")
        if not isinstance(values, list) or len(values) != len(TOPICS):
            raise ValueError("Topic decision requires eight probabilities")
        distribution = {}
        for entry in values:
            if (
                not isinstance(entry, dict)
                or entry.get("value") not in TOPICS
                or entry["value"] in distribution
            ):
                raise ValueError("Invalid topic probability keys")
            distribution[entry["value"]] = probability(entry.get("probability"))
        if not math.isclose(sum(distribution.values()), 1, abs_tol=0.001):
            raise ValueError("Topic probabilities must sum to one")
        result[name] = distribution
    if len(result) != count:
        raise ValueError("Every proposition needs one topic decision")
    return [result[f"p{i}"] for i in range(count)]


def select_topics(distributions):
    candidates = itertools.chain(
        itertools.combinations(TOPICS, 1), itertools.combinations(TOPICS, 2)
    )
    # Iteration order resolves exact ties by fewer topics, then canonical order.
    return max(
        candidates,
        key=lambda topics: sum(max(row[t] for t in topics) for row in distributions),
    )


def validate_extraction(collection, propositions):
    topics = collection.get("topics", [])
    statements = []
    normal = lambda value: value.strip().rstrip(".")
    for topic in topics:
        if topic.get("value") not in TOPICS:
            raise ValueError("Unknown extracted canonical topic")
        for entity in topic.get("entities", []):
            if entity.get("classification") not in ENTITY_CLASSES:
                raise ValueError("Unknown extracted SEC entity class")
        for statement in topic.get("statements", []):
            if not statement.get("value", "").strip():
                details = statement.get("details", [])
                if len(details) != 1 or normal(details[0]) not in {
                    normal(p) for p in propositions
                }:
                    raise ValueError("Invalid fact-free proposition")
                statement["value"] = details[0]
            for fact in statement.get("facts", []):
                for key in ("subject", "object", "complement"):
                    endpoint = fact.get(key)
                    if (
                        isinstance(endpoint, dict)
                        and endpoint.get("classification") not in ENTITY_CLASSES
                        and not (
                            key == "complement"
                            and endpoint.get("classification") == "__Local_Entity__"
                        )
                    ):
                        raise ValueError("Unknown fact endpoint SEC entity class")
            statements.append(statement)
    if Counter(map(normal, propositions)) != Counter(
        normal(st["value"]) for st in statements
    ):
        raise ValueError(
            "Extracted statements must preserve every proposition exactly once"
        )
    return statements


def reconstruct_statements(collection, propositions):
    """Restore formatting and exact split fragments while preserving source prose."""
    result = copy.deepcopy(collection)
    canonical = [value.strip().rstrip(".").replace(":", "") for value in propositions]
    single_without_blanks = None
    if len(canonical) == 1:
        without_blanks, count = re.subn(r"(?<!\w)_{3,}(?!\w)", " ", canonical[0])
        if count:
            single_without_blanks = without_blanks.split()
    matches = {i: [] for i in range(len(propositions))}
    for topic in result.get("topics", []):
        for statement in topic.get("statements", []):
            value = statement.get("value", "")
            if not value and len(statement.get("details", [])) == 1:
                value = statement["details"][0]
            fragment = value.strip().rstrip(".").replace(":", "")
            if single_without_blanks and fragment.split() == single_without_blanks:
                matches[0].append((0, len(canonical[0]), topic, statement))
                continue
            candidates = [
                i
                for i, original in enumerate(canonical)
                if fragment and fragment in original
            ]
            if len(candidates) != 1:
                raise ValueError("Cannot reconstruct proposition unambiguously")
            i = candidates[0]
            start = canonical[i].find(fragment)
            matches[i].append((start, start + len(fragment), topic, statement))
    for i, fragments in matches.items():
        cursor = 0
        for start, end, _, _ in sorted(fragments, key=lambda entry: entry[0]):
            if start < cursor or canonical[i][cursor:start].strip(" .\t\n"):
                raise ValueError(
                    "Cannot reconstruct missing or duplicate proposition content"
                )
            cursor = end
        if not fragments or canonical[i][cursor:].strip(" .\t\n"):
            raise ValueError("Cannot reconstruct missing proposition content")
    for topic in result.get("topics", []):
        topic["statements"] = []
    for i, fragments in matches.items():
        ordered = sorted(fragments, key=lambda entry: entry[0])
        statement = copy.deepcopy(ordered[0][3])
        statement["value"] = propositions[i]
        statement["facts"] = [
            fact for _, _, _, fragment in ordered for fact in fragment.get("facts", [])
        ]
        statement["details"] = [
            detail
            for _, _, _, fragment in ordered
            for detail in fragment.get("details", [])
        ]
        ordered[0][2]["statements"].append(statement)
    validate_extraction(result, propositions)
    return result


def restore_exact_fact_free_details(raw: str, propositions: list[str]) -> str:
    """Keep exact, bodyless propositions the Toolkit would otherwise discard."""
    source = {value.strip() for value in propositions}
    pending = None
    topic = None
    repaired = []
    boundary = ("topic:", "proposition:")
    for line in raw.split("\n"):
        content = line.strip()
        if pending and content.startswith(boundary):
            repaired.append(pending)
        repaired.append(line)
        if not content:
            continue
        pending = None
        if content.startswith("topic:"):
            topic = content.partition(":")[2].strip()
        elif topic in TOPICS and content.startswith("proposition:"):
            proposition = content.partition(":")[2].strip()
            if (
                proposition
                and proposition in source
                # Toolkit interprets pipes as relationships inside a detail.
                and "|" not in proposition
                and not proposition.startswith((*boundary, "entities:", "entity-"))
            ):
                pending = proposition
    if pending:
        repaired.append(pending)
    return "\n".join(repaired)


def validated_collection(collection, propositions):
    # Legacy prompts placed this exact application-owned marker below Statements.
    # Remove only a fact-free marker absent from the actual proposition inputs.
    marker = "Policy " + extraction_policy_hash()
    collection = copy.deepcopy(collection)
    for topic in collection.get("topics", []):
        retained = []
        for statement in topic.get("statements", []):
            value = statement.get("value", "").replace(":", "").strip()
            details = statement.get("details", [])
            own_marker = (
                value == marker
                and statement.get("value") not in propositions
                and not statement.get("facts")
                and all(detail.replace(":", "").strip() == marker for detail in details)
            )
            if not own_marker:
                retained.append(statement)
        topic["statements"] = retained
    try:
        validate_extraction(collection, propositions)
        return collection
    except ValueError:
        return reconstruct_statements(collection, propositions)


def retry_topic_extraction(propositions):
    """Repair exact propositions and reuse strictly validated repairs."""
    from graphrag_toolkit.lexical_graph import GraphRAGConfig
    from graphrag_toolkit.lexical_graph.indexing.extract.topic_extractor import (
        parse_extracted_topics,
    )
    from llama_index.core import PromptTemplate

    from domains.sec_modeling.model2_policy import TOPICS_PROMPT

    prompt = (
        "Strict repair: output each input proposition EXACTLY ONCE, preserving all its sentences together. Never split, paraphrase, or omit text.\n"
        + TOPICS_PROMPT
    )
    template = PromptTemplate(prompt)
    llm = GraphRAGConfig.extraction_llm

    def repair(batch):
        raw = llm.predict(template, text="\n".join(batch))
        parsed, _ = parse_extracted_topics(restore_exact_fact_free_details(raw, batch))
        try:
            return validated_collection(parsed.model_dump(), batch)
        except ValueError:
            if len(batch) <= 1:
                raise

        midpoint = len(batch) // 2
        left = repair(batch[:midpoint])
        right = repair(batch[midpoint:])
        combined = {"topics": left["topics"] + right["topics"]}
        validate_extraction(combined, batch)
        return combined

    if usage_enabled():
        return repair(propositions)
    key = hashlib.sha256(json.dumps([
        llm.to_json(), llm.api_base, extraction_policy_hash(), prompt, propositions,
    ]).encode()).hexdigest()
    path = Path("cache/sec-model2-topic-repair") / (key + ".json")

    def valid(content):
        try:
            validate_extraction(json.loads(content), propositions)
        except (AttributeError, KeyError, TypeError, ValueError):
            return False
        return True

    return json.loads(cached_response(
        path, lambda: json.dumps(repair(propositions)), valid=valid,
    ))


TOPIC_REFUSAL_RECOVERY_VERSION = "single-required-question/1"


def recover_refused_topic_choices(client, body, raw):
    questions = {question["name"]: question for question in body["questions"]}
    answers = []
    for answer in raw["answers"]:
        if answer["type"] == "refusal":
            logging.getLogger(__name__).warning("SEC OAuth topic refusal retry")
            question = questions[answer["name"]]
            propositions = body["input"][0]["content"][0]["data"]["propositions"]
            if propositions[answer["name"]].casefold().startswith(
                "no extractable sec filing analysis statement"
            ):
                raise ValueError("Extractor returned no-evidence metatext for a substantive chunk")
            retry = request_scores(
                client, {**body, "questions": [question]}, require_choice=True
            )
            replacement, = retry["answers"]
            if replacement["name"] != answer["name"]:
                raise ValueError("Topic refusal retry returned the wrong proposition")
            answer = replacement
        answers.append(answer)
    return {**raw, "answers": answers}


def topic_cache_key(propositions, context):
    return hashlib.sha256(
        json.dumps(
            [topic_answer_policy_hash(), context or {}, propositions], sort_keys=True
        ).encode()
    ).hexdigest()


def topic_cache_path(propositions, context):
    return Path(".tmp/sec-modeling/topic-decision-cache") / (
        topic_cache_key(propositions, context) + ".json"
    )


def previous_topic_response(propositions, context, previous_item_id):
    if (
        not previous_item_id or not propositions
        or topic_cache_path(propositions, context).is_file()
    ):
        return None
    previous = {**context, "source": {**context["source"], "itemId": previous_item_id}}
    try:
        raw = json.loads(topic_cache_path(propositions, previous).read_text())
        return previous_item_id, validate_topic_answers(raw, len(propositions))
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return None


def classify_propositions(propositions, context=None):
    if not propositions:
        return []
    context = context or {}
    cache_path = topic_cache_path(propositions, context)
    response = cached_response(cache_path, lambda: _fetch_topic_response(propositions, context))
    return validate_topic_answers(json.loads(response), len(propositions))


def _fetch_topic_response(propositions, context):
    oauth = classification_provider() == OAUTH_PROVIDER
    distributions = []
    batch_size = 12 if oauth else 100
    client_factory = structured_client("model2-topic") if oauth else decisions_http_client()
    request = request_scores if oauth else request_decisions
    with client_factory as client:
        for offset in range(0, len(propositions), batch_size):
            batch = propositions[offset : offset + batch_size]
            body = {
                "model": topic_model(),
                "input": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_json",
                                "data": {
                                    "context": context,
                                    "propositions": {
                                        f"p{i}": value for i, value in enumerate(batch)
                                    },
                                },
                            }
                        ],
                    }
                ],
                "questions": [
                    {
                        "type": "choice",
                        "name": f"p{i}",
                        "instructions": DECISION_INSTRUCTIONS
                        + f"\nClassify input p{i}.",
                        "choices": [
                            {"value": topic, "description": topic} for topic in TOPICS
                        ],
                    }
                    for i in range(len(batch))
                ],
            }
            for attempt in range(3):
                try:
                    raw = request(client, body)
                    break
                except (httpx.TransportError, ValueError) as error:
                    transient = isinstance(error, httpx.TransportError) or str(
                        error
                    ).rsplit(" ", 1)[-1] in {"408", "500", "502", "503", "504"}
                    if not transient or attempt == 2:
                        raise
                    time.sleep(0.5 * (2**attempt))
            if oauth:
                raw = recover_refused_topic_choices(client, body, raw)
            distributions.extend(validate_topic_answers(raw, len(batch)))
    cached = {
        "model": topic_model(),
        "answers": [
            {
                "name": f"p{i}",
                "type": "choice",
                "choice": max(row, key=row.get),
                "confidence": max(row.values()),
                "probabilities": [
                    {"value": topic, "probability": row[topic]} for topic in TOPICS
                ],
            }
            for i, row in enumerate(distributions)
        ],
    }
    return json.dumps(cached)


def regroup_topics(collection, propositions, distributions, *, unresolved_fact_alignment=False):
    result = copy.deepcopy(collection)
    if unresolved_fact_alignment:
        statements = [
            {"value": proposition, "details": [proposition], "facts": []}
            for proposition in propositions
        ]
    else:
        statements = validate_extraction(result, propositions)
    if len(distributions) != len(propositions):
        raise ValueError("Topic distribution coverage mismatch")
    by_text = {
        value.strip().rstrip("."): row
        for value, row in zip(propositions, distributions)
    }
    if not propositions:
        result["topics"] = []
        return result
    selected = select_topics(distributions)
    # Reuse exact entity definitions for facts reassigned across original topics.
    entities = {
        (entity["value"], entity.get("classification")): entity
        for topic in result["topics"]
        for entity in topic.get("entities", [])
    }
    grouped = {topic: [] for topic in selected}
    for statement in statements:
        row = by_text[statement["value"].strip().rstrip(".")]
        topic = max(selected, key=lambda candidate: row[candidate])
        grouped[topic].append(statement)

    def connected_entities(values):
        names = {
            endpoint["value"]
            for statement in values
            for fact in statement.get("facts", [])
            for key in ("subject", "object", "complement")
            if isinstance((endpoint := fact.get(key)), dict)
        }
        return [entity for entity in entities.values() if entity["value"] in names]

    result["topics"] = [
        {"value": topic, "entities": connected_entities(values), "statements": values}
        for topic, values in grouped.items()
        if values
    ]
    validate_extraction(result, propositions)
    return result


def extracted_propositions(node):
    propositions = node.metadata.get(PROPOSITIONS_KEY)
    if not isinstance(propositions, list) or any(
        not isinstance(value, str) or not value.strip() for value in propositions
    ):
        raise ValueError("Expected an explicit extracted proposition list")
    return propositions


class SecPropositionTopicExtractor(TopicExtractor):
    """Do not fall back to raw chunk text after a successful empty extraction."""

    @classmethod
    def replace_configured(cls, components):
        positions = [
            position for position, component in enumerate(components)
            if isinstance(component, TopicExtractor)
        ]
        if len(positions) != 1:
            raise RuntimeError("Expected one SEC Toolkit topic extractor")
        position = positions[0]
        extractor = components[position]
        components[position] = cls(
            llm=extractor.llm,
            prompt_template=extractor.prompt_template,
            source_metadata_field=extractor.source_metadata_field,
            num_workers=extractor.num_workers,
            entity_classification_provider=extractor.entity_classification_provider,
            topic_provider=extractor.topic_provider,
            ontology_constraints=extractor.ontology_constraints,
        )

    async def _extract_for_node(self, node):
        propositions = extracted_propositions(node)
        if not propositions or standalone_marker_reason(node.text):
            return {TOPICS_KEY: {"topics": []}}
        return await super()._extract_for_node(node)


class _PreparedTopic(NamedTuple):
    node: BaseNode
    chunk_id: str
    propositions: list[str]
    collection: dict
    context: dict
    unresolved_fact_alignment: bool
    reason: str | None
    previous_score: tuple[str, list[dict[str, float]]] | None


class DecisionsTopicReclassifier(TransformComponent):
    """Runs after Toolkit extractors and before its build pipeline."""

    evidence_dir: str = ""
    tenant_id_value: str = ""
    classification_workers: int = Field(default=1, ge=1, le=4)
    previous_item_ids: dict[str, str] = Field(default_factory=dict)

    def __call__(self, nodes, **kwargs):
        from graphrag_toolkit.lexical_graph import TenantId
        from graphrag_toolkit.lexical_graph.indexing import IdGenerator
        id_generator = IdGenerator(tenant_id=TenantId(self.tenant_id_value or None))

        def prepared():
            for node in nodes:
                final_chunk_id = (
                    id_generator.rewrite_id_for_tenant(node.node_id)
                    if self.tenant_id_value
                    else node.node_id
                )
                unresolved_fact_alignment = False
                propositions = extracted_propositions(node)
                reason = standalone_marker_reason(node.text)
                if not reason and node.metadata.get("secNoPropositionsReason") == "standalone-note-heading":
                    reason = "standalone-note-heading"
                if reason:
                    propositions = []
                    collection = {"topics": []}
                    node.metadata[PROPOSITIONS_KEY] = propositions
                elif not propositions:
                    reason = "empty-proposition-extraction"
                    collection = {"topics": []}
                else:
                    collection = node.metadata.get(TOPICS_KEY, {})
                    try:
                        collection = validated_collection(collection, propositions)
                    except ValueError:
                        try:
                            collection = retry_topic_extraction(propositions)
                        except ValueError:
                            if not model2_preserves_unresolved_statements():
                                raise
                            collection = {"topics": []}
                            unresolved_fact_alignment = True
                source = {
                    key: node.metadata.get(key)
                    for key in ("itemId", "filingId", "itemCode", "contentHash")
                }
                if is_context_dependent_negative(node.text):
                    source["itemTitle"] = node.metadata.get("itemTitle")
                context = {"chunk": node.text, "source": source}
                previous_score = previous_topic_response(
                    propositions, context, self.previous_item_ids.get(source["itemId"])
                )
                yield _PreparedTopic(
                    node, final_chunk_id, propositions, collection, context,
                    unresolved_fact_alignment, reason, previous_score,
                )

        if self.classification_workers == 1:
            scored = (
                (entry, entry.previous_score[1] if entry.previous_score else
                 classify_propositions(entry.propositions, entry.context))
                for entry in prepared()
            )
        else:
            entries = list(prepared())
            pending = score_chunks(
                (
                    (entry.propositions, entry.context)
                    for entry in entries
                    if entry.previous_score is None
                ),
                self.classification_workers,
            )
            scored = (
                (entry, entry.previous_score[1] if entry.previous_score else next(pending))
                for entry in entries
            )
        for (
            node,
            final_chunk_id,
            propositions,
            collection,
            _,
            unresolved_fact_alignment,
            reason,
            previous_score,
        ), distributions in scored:
            node.metadata[TOPICS_KEY] = regroup_topics(
                collection, propositions, distributions,
                unresolved_fact_alignment=unresolved_fact_alignment,
            )
            node.metadata["secTopicDecisionPolicyHash"] = runtime_policy_hash()
            selected_topics = tuple(
                topic["value"] for topic in node.metadata[TOPICS_KEY]["topics"]
            )
            assignments = []
            for proposition, row in zip(propositions, distributions):
                chosen = max(selected_topics, key=lambda topic: row[topic])
                assignments.append(
                    {
                        "proposition": proposition,
                        "topic": chosen,
                        "confidence": row[chosen],
                    }
                )
            node.metadata["secTopicDecisions"] = {
                "model": topic_model(),
                "provider": classification_provider(),
                "policyHash": runtime_policy_hash(),
                "chunkId": final_chunk_id,
                "selectedTopics": list(selected_topics),
                "assignments": assignments,
                "propositions": propositions,
                "probabilities": distributions,
                **({"classificationSourceItemId": previous_score[0]} if previous_score else {}),
                **({"unresolvedFactAlignment": {
                    "reason": "entity-fact alignment could not be validated",
                    "affectedStatements": len(propositions),
                }} if unresolved_fact_alignment else {}),
                **({"noPropositionsReason": reason} if not propositions and reason else {}),
            }
            if self.evidence_dir:
                directory = Path(self.evidence_dir)
                directory.mkdir(parents=True, exist_ok=True)
                content_hash = hashlib.sha256(final_chunk_id.encode()).hexdigest()
                (directory / (content_hash + ".json")).write_text(
                    json.dumps(node.metadata["secTopicDecisions"])
                )
            for key in ("secTopicDecisions", "secTopicDecisionPolicyHash"):
                if key not in node.excluded_embed_metadata_keys:
                    node.excluded_embed_metadata_keys.append(key)
                if key not in node.excluded_llm_metadata_keys:
                    node.excluded_llm_metadata_keys.append(key)
        return nodes

    async def acall(self, nodes, **kwargs):
        import asyncio

        return await asyncio.to_thread(self.__call__, nodes, **kwargs)
