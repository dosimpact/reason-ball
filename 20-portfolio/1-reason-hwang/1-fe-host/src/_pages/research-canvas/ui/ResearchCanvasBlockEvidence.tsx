"use client";

import { useMemo, useState } from "react";
import { webUrl } from "@/shared/ui/intelligent-ui";
import { queryResultMetadata } from "../model/canvas-evidence";
import { evaluateCanvasQueries } from "../model/canvas-query-context";
import { legacyToolPrefix } from "../model/canvas-program";
import { researchCanvasQuery, type Block, type Snapshot } from "../model/research-canvas";

type Props = {
  block: Block;
  blocks: Snapshot["blocks"];
  getProgram: () => string;
  state: Record<string, unknown>;
  results: Record<string, unknown>;
  hasQuery: boolean;
  frozen: boolean;
};

type ResolvedQuery = NonNullable<ReturnType<typeof evaluateCanvasQueries>[number]>;

function actualArguments(query: ResolvedQuery, block?: Block) {
  if (!block?.query) return query.args;
  const parsed = researchCanvasQuery.safeParse({ ...block.query, ...query.args, type: block.query.type });
  const { type, ...args } = parsed.success ? parsed.data : block.query;
  return type === "price" ? { ...args, schema_version: 2 } : args;
}

function SourceLink({ url, source }: { url?: string; source?: string }) {
  const href = webUrl(url);
  return href ? <a href={href} target="_blank" rel="noreferrer">{source ?? href}</a> : source || "미기록";
}

export function ResearchCanvasBlockEvidence({ block, blocks, getProgram, state, results, hasQuery, frozen }: Props) {
  const [open, setOpen] = useState(false);
  const queries = useMemo(() => {
    if (!open || !hasQuery) return [];
    const seen = new Set<string>();
    return evaluateCanvasQueries(getProgram(), state, results).flatMap(query => {
      if (!query || seen.has(query.key)) return [];
      seen.add(query.key);
      return [query];
    });
  }, [getProgram, hasQuery, open, results, state]);

  return <details hidden className="research-canvas-block-evidence" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>데이터 근거</summary>
    {open && (hasQuery ? queries.length ? queries.map(query => {
      const legacyBlock = blocks.find(candidate => legacyToolPrefix + candidate.id === query.tool);
      const args = actualArguments(query, legacyBlock);
      const savedLegacy = frozen && !Object.hasOwn(results, query.key) && legacyBlock?.data !== undefined ? legacyBlock : undefined;
      const { source, sourceUrl, sources, asOf, fetchedAt, receivedAt } = queryResultMetadata(results[query.key] ?? savedLegacy?.data);
      return <div className="research-canvas-evidence-entry" key={query.key}>
        <dl>
          <dt>조회 도구</dt><dd><code>{query.tool}</code></dd>
          <dt>조회 조건</dt><dd>{Object.keys(args).length ? <ul>{Object.entries(args).map(([key, value]) =>
            <li key={key}><code>{key} = {typeof value === "string" ? value : JSON.stringify(value)}</code></li>)}</ul> : "없음"}</dd>
          <dt>출처</dt><dd>{sources.length ? <ul>{sources.map(item => <li key={item.url}><SourceLink url={item.url} source={item.name} /></li>)}</ul>
            : <SourceLink url={sourceUrl ?? savedLegacy?.sourceUrl} source={source ?? savedLegacy?.source} />}</dd>
          <dt>관측 기준일</dt><dd>{asOf ?? savedLegacy?.asOf ?? "미기록"}</dd>
          <dt>조회 시각</dt><dd>{fetchedAt ?? savedLegacy?.fetchedAt ?? "미기록"}</dd>
          {receivedAt && <><dt>응답 수신 시각</dt><dd>{receivedAt}</dd></>}
        </dl>
        {!savedLegacy && !Object.hasOwn(results, query.key) && <p role="status">현재 조건의 조회 결과가 없습니다.</p>}
      </div>;
    }) : <p>현재 조회 조건을 확인할 수 없습니다.</p> : <div className="research-canvas-evidence-entry">
      <dl>
        <dt>출처</dt><dd><SourceLink url={block.sourceUrl} source={block.source} /></dd>
        <dt>관측 기준일</dt><dd>{block.asOf ?? "미기록"}</dd>
        <dt>조회 시각</dt><dd>{block.fetchedAt ?? "미기록"}</dd>
        {block.analysisAt && <><dt>분석 시각</dt><dd>{block.analysisAt}</dd></>}
      </dl>
    </div>)}
  </details>;
}
