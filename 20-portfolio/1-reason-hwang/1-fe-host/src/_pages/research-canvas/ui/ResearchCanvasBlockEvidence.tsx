"use client";

import { useState } from "react";
import { webUrl } from "@/shared/ui/intelligent-ui";
import { compactQueryEvidence, type canvasPanelEvidence } from "../model/canvas-query-context";
import type { Block } from "../model/research-canvas";

function SourceLink({ url, source }: { url?: string; source?: string }) {
  const href = webUrl(url);
  return href ? <a href={href} target="_blank" rel="noreferrer">{source ?? href}</a> : source || "미기록";
}

export function ResearchCanvasBlockEvidence({ block, entries, hasQuery }: {
  block: Block;
  entries: ReturnType<typeof canvasPanelEvidence>;
  hasQuery: boolean;
}) {
  const [open, setOpen] = useState(false);
  const compactEntries = new Map(entries.flatMap(entry => {
    const compact = compactQueryEvidence(entry);
    return compact ? [[JSON.stringify(compact), compact] as const] : [];
  }));

  return <>
    {Array.from(compactEntries, ([key, { source, sourceUrl, asOf }]) => <p key={key} className="research-canvas-source">
      {(source || sourceUrl) && <SourceLink url={sourceUrl} source={source} />}
      {asOf && <span>기준일 {asOf}</span>}
    </p>)}
    <details className="research-canvas-block-evidence" onToggle={event => setOpen(event.currentTarget.open)}>
      <summary>데이터 근거</summary>
      {open && (hasQuery ? entries.length ? entries.map(entry => <div className="research-canvas-evidence-entry" key={entry.query.key}>
        <dl>
          <dt>조회 도구</dt><dd><code>{entry.query.tool}</code></dd>
          <dt>조회 조건</dt><dd>{Object.keys(entry.args).length ? <ul>{Object.entries(entry.args).map(([key, value]) =>
            <li key={key}><code>{key} = {typeof value === "string" ? value : JSON.stringify(value)}</code></li>)}</ul> : "없음"}</dd>
          <dt>출처</dt><dd>{entry.sources.length ? <ul>{entry.sources.map(item => <li key={item.url}><SourceLink url={item.url} source={item.name} /></li>)}</ul>
            : <SourceLink url={entry.sourceUrl} source={entry.source} />}</dd>
          <dt>관측 기준일</dt><dd>{entry.asOf ?? "미기록"}</dd>
          <dt>조회 시각</dt><dd>{entry.fetchedAt ?? entry.receivedAt ?? "미기록"}</dd>
          {entry.fetchedAt && entry.receivedAt && <><dt>응답 수신 시각</dt><dd>{entry.receivedAt}</dd></>}
        </dl>
        {!entry.available && <p role="status">현재 조건의 조회 결과가 없습니다.</p>}
      </div>) : <p>현재 조회 조건을 확인할 수 없습니다.</p> : <div className="research-canvas-evidence-entry">
        <dl>
          <dt>출처</dt><dd><SourceLink url={block.sourceUrl} source={block.source} /></dd>
          <dt>관측 기준일</dt><dd>{block.asOf ?? "미기록"}</dd>
          <dt>조회 시각</dt><dd>{block.fetchedAt ?? "미기록"}</dd>
          {block.analysisAt && <><dt>분석 시각</dt><dd>{block.analysisAt}</dd></>}
        </dl>
      </div>)}
    </details>
  </>;
}
