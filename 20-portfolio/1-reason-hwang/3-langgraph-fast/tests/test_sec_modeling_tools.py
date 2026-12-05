import asyncio

from domains.sec_tools.modeling import build_sec_modeling_tools


class Client:
    def __init__(self):
        self.calls = []

    async def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        return {"items": []}


def test_analysis_tools_use_published_bff_endpoints():
    client = Client()
    tools = {tool.name: tool for tool in build_sec_modeling_tools(client)}
    scope = ["filing:0000320193:0000320193-26-000001"]
    asyncio.run(tools["graph_search_evidence_sec"].ainvoke({"query": "risk", "filingIds": scope}))
    asyncio.run(tools["graph_query_xbrl_facts_sec"].ainvoke({"filingIds": scope, "conceptQName": "{gaap}Revenue"}))
    asyncio.run(tools["graph_get_evidence_sec"].ainvoke({"evidenceId": "chunk/a?b"}))
    assert [call[:2] for call in client.calls] == [("POST", "modeling/search"), ("POST", "modeling/facts/query"), ("GET", "modeling/evidence/chunk%2Fa%3Fb")]
    assert client.calls[0][2]["body"]["filingIds"] == scope
