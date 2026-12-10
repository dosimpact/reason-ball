import pytest

from domains.sec_modeling import light_extraction as light


def chunk(number, text):
    return {"id": f"c{number}", "itemId": "item-1", "text": text}


def relation(**overrides):
    return {
        "subject": "Alpha",
        "predicate": "may use",
        "object": "Beta",
        "objectKind": "entity",
        "chunk": 0,
        "quote": "Alpha may use Beta.",
        "topic": light.TOPICS[0],
        **overrides,
    }


def test_merges_triples_preserving_each_quote_and_rejects_ungrounded_rows(monkeypatch):
    rows = [
        relation(),
        relation(chunk=1, subject="ALPHA"),
        relation(quote="Alpha uses Beta."),
        relation(chunk=True),
        relation(chunk=-1),
        relation(topic="unknown"),
    ]
    monkeypatch.setattr(light, "request_structured", lambda *_: {"facts": rows})
    output = light.extract_facts(
        "Alpha",
        [
            chunk(1, "👉 Alpha may use Beta."),
            chunk(2, "Alpha may use Beta. More."),
        ],
    )
    assert output["batches"] == 1
    assert (output["proposed"], output["accepted"], output["rejected"]) == (6, 2, 4)
    (fact,) = output["facts"]
    assert fact == {
        "subject": "Alpha",
        "predicate": "may use",
        "object": "Beta",
        "objectKind": "entity",
        "topic": light.TOPICS[0],
        "evidence": [
            {
                "chunkId": "c1",
                "itemId": "item-1",
                "start": 2,
                "end": 21,
                "quote": "Alpha may use Beta.",
            },
            {
                "chunkId": "c2",
                "itemId": "item-1",
                "start": 0,
                "end": 19,
                "quote": "Alpha may use Beta.",
            },
        ],
    }


def test_unicode_window_offsets_and_batch_limits(monkeypatch):
    monkeypatch.setattr(light, "MAX_CHARACTERS", 8)
    monkeypatch.setattr(light, "MAX_CHUNKS", 2)
    sizes = []

    def request(_name, _schema, _instructions, payload, _purpose):
        entries = payload["chunks"]
        sizes.append((len(entries), sum(map(len, entries.values()))))
        return {
            "facts": [relation(chunk=idx, quote=text) for idx, text in entries.items()]
        }

    monkeypatch.setattr(light, "request_structured", request)
    output = light.extract_facts(
        "Alpha", [chunk(1, "🙂" * 8 + "한"), chunk(2, "b"), chunk(3, "c")]
    )
    assert sizes == [(1, 8), (2, 2), (1, 1)]
    assert output["facts"][0]["evidence"][1]["start"] == 8
    assert output["facts"][0]["evidence"][1]["end"] == 9


def test_each_chunk_has_at_most_two_topics_and_empty_answer_is_valid(monkeypatch):
    candidates = [relation(predicate=str(n), topic=light.TOPICS[n]) for n in range(3)]
    monkeypatch.setattr(light, "request_structured", lambda *_: {"facts": candidates})
    assert (
        light.extract_facts("Alpha", [chunk(1, "Alpha may use Beta.")])["accepted"] == 2
    )
    monkeypatch.setattr(light, "request_structured", lambda *_: {"facts": []})
    assert light.extract_facts("Alpha", [chunk(1, "Cover")])["facts"] == []


def test_invalid_response_or_lineage_and_cancel(monkeypatch):
    monkeypatch.setattr(
        light, "request_structured", lambda *_: {"facts": [relation()] * 7}
    )
    with pytest.raises(ValueError, match="response"):
        light.extract_facts("Alpha", [chunk(1, "Text.")])
    with pytest.raises(ValueError, match="Item"):
        light.extract_facts("Alpha", [{"id": "c", "text": "Text."}])
    with pytest.raises(ValueError, match="Duplicate"):
        light.extract_facts("Alpha", [chunk(1, "X"), chunk(1, "Y")])
    with pytest.raises(InterruptedError):
        light.extract_facts("Alpha", [chunk(1, "Text.")], cancelled=lambda: True)


def test_only_the_batch_with_a_malformed_oauth_response_is_retried(monkeypatch):
    monkeypatch.setattr(light, "MAX_CHUNKS", 1)
    calls = []
    delays = []
    monkeypatch.setattr(light.time, "sleep", delays.append)

    def request(_name, _schema, _instructions, payload, _purpose):
        text = payload["chunks"][0]
        calls.append(text)
        if len(calls) == 2:
            raise light.MalformedStructuredPayload("Incomplete OAuth response")
        return {"facts": [relation(quote=text)]}

    monkeypatch.setattr(light, "request_structured", request)
    result = light.extract_facts("Alpha", [chunk(1, "first"), chunk(2, "second")])

    assert calls == ["first", "second", "second"]
    assert delays == [15]
    assert (result["batches"], result["accepted"]) == (2, 2)


def test_persistently_malformed_oauth_response_fails_after_two_retries(monkeypatch):
    attempts = []
    delays = []
    monkeypatch.setattr(light.time, "sleep", delays.append)

    def request(*args):
        attempts.append(args[3])
        raise light.MalformedStructuredPayload("Incomplete OAuth response")

    monkeypatch.setattr(light, "request_structured", request)
    with pytest.raises(light.MalformedStructuredPayload, match="Incomplete"):
        light.extract_facts("Alpha", [chunk(1, "first")])

    assert len(attempts) == 3
    assert delays == [15, 60]


@pytest.mark.parametrize("too_long", [False, True])
def test_final_retry_caps_quotes_and_preserves_exact_source_validation(
    monkeypatch, too_long
):
    requested_limits = []
    quote = (
        "q" * (light.RETRY_QUOTE_CHARACTERS + 1) if too_long else "Alpha may use Beta."
    )
    monkeypatch.setattr(light.time, "sleep", lambda _: None)

    def request(_name, schema, _instructions, _payload, _purpose):
        quote_fields = schema["properties"]["facts"]["items"]["properties"]["quote"]
        requested_limits.append(quote_fields.get("maxLength"))
        if len(requested_limits) < 3:
            raise light.MalformedStructuredPayload("Incomplete OAuth response")
        return {"facts": [relation(quote=quote), relation(quote="Not in the source")]}

    monkeypatch.setattr(light, "request_structured", request)
    source = [chunk(1, quote)]
    if too_long:
        with pytest.raises(light.MalformedStructuredPayload, match="short-quote"):
            light.extract_facts("Alpha", source)
    else:
        result = light.extract_facts("Alpha", source)
        assert (result["accepted"], result["rejected"]) == (1, 1)
        assert result["facts"][0]["evidence"][0]["quote"] == quote
    assert requested_limits == [None, None, light.RETRY_QUOTE_CHARACTERS]


def test_select_metrics_keeps_context_values_units_and_duplicate_occurrences():
    value = {
        "namespaceUri": "http://fasb.org/us-gaap/2025",
        "localName": "Assets",
        "normalizedValue": "0",
        "isNil": False,
        "valueType": "numeric",
        "sourceXPath": "/*[1]",
        "context": {
            "sourceContextIds": ["C1"],
            "instantDate": "2025-12-31",
            "periodType": "instant",
        },
        "unit": {"numerator": ["USD"], "denominator": []},
        "dimensions": [{"dimension": "Region", "member": "EU"}],
    }
    second = dict(value, sourceXPath="/*[2]")
    duration = dict(
        value,
        localName="NetIncomeLoss",
        context={
            "sourceContextIds": ["C2"],
            "periodType": "duration",
            "startDate": "2025-01-01",
            "endDate": "2025-12-31",
        },
    )
    excluded = [
        dict(value, namespaceUri="http://example.com/us-gaap/2025"),
        dict(value, localName="OtherAssets"),
        dict(value, isNil=True),
    ]
    assert light.select_metrics([value, second, duration, *excluded]) == [
        value,
        second,
        duration,
    ]
    missing = {
        **duration,
        "context": {
            "sourceContextIds": ["C2"],
            "periodType": "duration",
            "startDate": "2025-01-01",
        },
    }
    with pytest.raises(ValueError, match="evidence"):
        light.select_metrics([missing])
