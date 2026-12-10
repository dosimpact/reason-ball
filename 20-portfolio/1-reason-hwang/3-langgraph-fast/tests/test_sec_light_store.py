"""Publication regressions. Set SEC_LIGHT_TEST_BOLT to an isolated, auth-free Neo4j."""

import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from neo4j import GraphDatabase

from domains.sec_modeling.light_store import (
    _lexical_rows,
    active_light,
    light_facts_for_chunks,
    light_xbrl_facts,
    publish_light,
    rollback_light,
)
from domains.sec_modeling.model2_policy import TOPICS
from domains.sec_modeling.store import GraphStore


def fact(item, chunk, quote="Acme buys steel"):
    return {
        "subject": "Acme",
        "predicate": "buys",
        "object": "steel",
        "objectKind": "entity",
        "topic": TOPICS[2],
        "evidence": [
            {
                "chunkId": chunk,
                "itemId": item,
                "start": 0,
                "end": len(quote),
                "quote": quote,
            }
        ],
    }


@pytest.mark.parametrize(
    "bad_field", ["topic", "objectKind", "start", "end", "emptyQuotes"]
)
def test_lexical_reference_validation(bad_field):
    row = fact("item", "chunk")
    if bad_field in ("topic", "objectKind"):
        row[bad_field] = "invalid"
    elif bad_field == "emptyQuotes":
        row["evidence"] = []
    else:
        row["evidence"][0][bad_field] = -1
    with pytest.raises(ValueError):
        _lexical_rows([row])


@pytest.fixture
def source_graph():
    uri = os.getenv("SEC_LIGHT_TEST_BOLT")
    if not uri:
        pytest.skip("SEC_LIGHT_TEST_BOLT must point to an isolated Neo4j")
    store = object.__new__(GraphStore)
    store.driver = GraphDatabase.driver(uri, auth=None)
    store.database = "neo4j"
    token = uuid4().hex
    ids = SimpleNamespace(
        filing="filing:" + token,
        base="base:" + token,
        item="item:" + token,
        chunk="chunk:" + token,
    )
    store.query(
        """
        CREATE (p:SecPublication {id:$filing+':1'})-[:ACTIVE]->(g:SecGeneration {id:$base,stage:1,sourceHash:'sha',filingId:$filing})
        CREATE (f:Filing {id:$filing,sourceUrl:'https://example.test/form'})-[:HAS_ITEM]->(:Item {id:$item,generationId:$base,filingId:$filing})
        CREATE (:SecVector {id:$chunk,filingId:$filing,generationId:$base,kind:'chunk',text:'Acme buys steel.',metadata:$meta})
        CREATE (:SecPublication {id:$filing+':2'})-[:ACTIVE]->(:SecGeneration {id:$filing+'-legacy',stage:2,filingId:$filing})""",
        **vars(ids),
        meta='{"itemId":"' + ids.item + '"}',
    )
    try:
        yield store, ids
    finally:
        store.query(
            """MATCH (p:SecPublication {id:$source})-[:LIGHT_PROFILE]->(slot)
            OPTIONAL MATCH (slot)-[:HAS_GENERATION]->(gen) OPTIONAL MATCH (gen)-[:HAS_METRIC|HAS_ENTITY|HAS_TOPIC|HAS_FACT]->(child)
            DETACH DELETE child,gen,slot""",
            source=ids.filing + ":1",
        )
        store.query(
            """MATCH (n) WHERE n.filingId=$filing OR n.id IN [$filing,$filing+':1',$filing+':2']
            DETACH DELETE n""",
            filing=ids.filing,
        )
        store.close()


def test_atomic_light_evidence_reuse_rollback_and_xbrl(source_graph):
    store, ids = source_graph
    args = {
        "filing_id": ids.filing,
        "source_hash": "sha",
        "input_generation_id": ids.base,
    }
    record = fact(ids.item, ids.chunk)
    with pytest.raises(ValueError, match="quote mismatch"):
        publish_light(
            store,
            **args,
            stage=2,
            records=[record, fact(ids.item, ids.chunk, "Acme buys steel?")],
        )
    assert active_light(store, ids.filing, 2) is None
    assert store.query(
        "MATCH (g:SecLightGeneration {filingId:$filing}) RETURN count(g) AS n",
        filing=ids.filing,
    ) == [{"n": 0}]

    gen = publish_light(store, **args, stage=2, records=[record])
    assert publish_light(store, **args, stage=2, records=[record]) == gen
    assert active_light(store, ids.filing, 2)["recordCount"] == 1
    assert store.active(ids.filing, 2)["id"] == ids.filing + "-legacy"
    rows = light_facts_for_chunks(store, ids.filing, [ids.chunk])
    assert rows is not None
    assert [(r["itemId"], r["chunkId"], r["quote"]) for r in rows] == [
        (ids.item, ids.chunk, "Acme buys steel")
    ]
    assert light_facts_for_chunks(
        store, ids.filing, [ids.chunk], expected_generation=gen
    ) == rows
    assert light_facts_for_chunks(
        store, ids.filing, ["unused-chunk"], expected_generation=gen
    ) == []
    assert rollback_light(store, ids.filing, 2, gen) is None
    assert light_facts_for_chunks(store, ids.filing, [ids.chunk]) == []
    assert light_facts_for_chunks(
        store, ids.filing, [ids.chunk], expected_generation=gen
    ) is None
    with pytest.raises(ValueError, match="changed before rollback"):
        rollback_light(store, ids.filing, 2, gen)
    assert publish_light(store, **args, stage=2, records=[record]) == gen

    metrics = [{"sourceXPath": f"/fact[{i}]", "dimensions": []} for i in range(2)]
    publish_light(store, **args, stage=3, records=metrics)
    assert light_xbrl_facts(store, ids.filing) == metrics
    assert light_xbrl_facts(store, ids.filing, offset=1, limit=1) == metrics[1:]
    store.query(
        "MATCH (g:SecGeneration {id:$base}) SET g.sourceHash='updated'", base=ids.base
    )
    assert active_light(store, ids.filing, 2) is None
    assert light_xbrl_facts(store, ids.filing) == []
    with pytest.raises(ValueError, match="changed before lightweight"):
        publish_light(store, **args, stage=3, records=metrics)


def test_competing_writers_have_one_winner_and_previous_generation_survives(
    source_graph,
):
    from concurrent.futures import ThreadPoolExecutor

    store, ids = source_graph
    args = {
        "filing_id": ids.filing,
        "stage": 3,
        "source_hash": "sha",
        "input_generation_id": ids.base,
    }

    def publish(index):
        return publish_light(store, **args, records=[{"marker": index}])

    with ThreadPoolExecutor(max_workers=2) as pool:
        generations = list(pool.map(publish, (1, 2)))
    assert generations[0] == generations[1]
    assert light_xbrl_facts(store, ids.filing) in ([{"marker": 1}], [{"marker": 2}])

    next_base = ids.base + "-next"
    store.query(
        """MATCH (p:SecPublication {id:$id})-[old:ACTIVE]->(g)
        DELETE old CREATE (p)-[:ACTIVE]->(:SecGeneration {id:$base,stage:1,sourceHash:'sha',filingId:$filing})""",
        id=ids.filing + ":1",
        base=next_base,
        filing=ids.filing,
    )
    new = publish_light(
        store,
        filing_id=ids.filing,
        stage=3,
        source_hash="sha",
        input_generation_id=next_base,
        records=[],
    )
    assert new != generations[0]
    assert active_light(store, ids.filing, 3)["recordCount"] == 0
    assert rollback_light(store, ids.filing, 3, new) == generations[0]
    # The retained previous result stays hidden while Model 1 points elsewhere.
    assert active_light(store, ids.filing, 3) is None
