from types import SimpleNamespace

from domains.sec_modeling import light_search
from domains.sec_modeling.contracts import SearchRequest


def test_light_search_only_enriches_current_input_and_profile(monkeypatch):
    heads = {
        "ready": {"id": "published", "inputGenerationId": "m1"},
        "stale": {"id": "old", "inputGenerationId": "previous-m1"},
    }
    graph = SimpleNamespace(active=lambda filing, stage: {"id": "m1", "searchableChunks": 3})
    request = SearchRequest(query="results", filingIds=["ready", "stale", "absent", "ready"])
    monkeypatch.setattr(light_search, "active_light", lambda store, filing, stage: heads.get(filing))

    def ranked(body, store, generations, count, statements):
        assert body is request and store is graph
        assert (generations, count, statements) == (["m1"], 3, False)
        return {"items": [{"filingId": "ready", "id": "a"}, {"filingId": "ready", "id": "b"}]}

    def facts(store, filing, chunks):
        assert filing == "ready" and chunks == ["a", "b"]
        return [
            {"generationId": "published", "chunkId": "a", "quote": "Results improved."},
            {"generationId": "replaced", "chunkId": "b", "quote": "Other."},
        ]

    monkeypatch.setattr(light_search, "search_generations", ranked)
    monkeypatch.setattr(light_search, "light_facts_for_chunks", facts)
    result = light_search.search_light(request, graph)
    assert result["profile"] == "light-v1"
    assert result["items"][0]["facts"][0]["quote"] == "Results improved."
    assert result["items"][1]["facts"] == []


def test_unpublished_light_search_never_embeds_query(monkeypatch):
    monkeypatch.setattr(light_search, "active_light", lambda *args: None)
    assert light_search.search_light(SearchRequest(query="risk", filingIds=["none"]), object()) == {
        "items": [], "total": 0, "profile": "light-v1"
    }
