"""Verify SEC claims against original filing excerpts read during a turn."""
from langchain_core.messages import AIMessage

from domains.sec_tools.agent import artifacts
from domains.sec_tools.financial_verification import verify_research_answer
from domains.sec_tools.tools import html_to_text, normalize_text


async def build_verified_research_answer(messages, model):
    final = messages[-1]
    if not isinstance(final, AIMessage) or final.tool_calls:
        raise ValueError('Agent did not finish its report')
    calls = artifacts({"messages": messages})
    sources = {}
    for record in calls:
        if record['tool'] == 'list_sec_filings':
            for row in record['result']['items']:
                sources[(row['cik'], row['accessionNo'])] = {key: row.get(key) for key in ('cik', 'accessionNo', 'formType', 'filingDate', 'filingUrl')}
    read = {(row['args']['cik'], row['args']['accessionNo']) for row in calls if row['tool'] == 'get_sec_filing_content'}
    source_texts: dict[str, list[str]] = {}
    for row in calls:
        if row['tool'] == 'get_sec_filing_content' and isinstance(row['result'], str):
            args = row['args']
            text = normalize_text(html_to_text(row['result']))
            query = args.get('query') or ''
            start = args.get('offset') or max(0, text.lower().find(query.lower()))
            excerpt = text[start:start + args.get('limit', 12000)]
            key = f"{args['cik']}:{args['accessionNo']}"
            source_texts.setdefault(key, []).append(excerpt)
    for record in calls:
        if record["tool"] != "read_latest_sec_filing_items":
            continue
        result = record["result"]
        filing = result["filing"]
        key = (filing["cik"], filing["accessionNo"])
        excerpts = [packet["text"] for packet in result["evidence"].values()]
        if excerpts:
            read.add(key)
            sources[key] = {**filing, "filingUrl": result["sourceUrl"]}
            source_texts.setdefault(":".join(key), []).extend(excerpts)
    answer = {'report': final.text, 'toolCalls': [{'name': row['tool'], 'args': row.get('args', {})} for row in calls],
            'sources': [value for key, value in sources.items() if key in read]}
    return await verify_research_answer(answer, source_texts, model)
