"use client";

import { webUrl } from "@/shared/ui/intelligent-ui";
import { compactQueryEvidence, type canvasPanelEvidence } from "../model/canvas-query-context";

function SourceLink({ url, source }: { url?: string; source?: string }) {
  const href = webUrl(url);
  return href ? <a href={href} target="_blank" rel="noreferrer">{source ?? href}</a> : source || "미기록";
}

export function ResearchCanvasQuerySources({ entries }: {
  entries: ReturnType<typeof canvasPanelEvidence>;
}) {
  const compactEntries = new Map(entries.flatMap(entry => {
    const compact = compactQueryEvidence(entry);
    return compact ? [[JSON.stringify(compact), compact] as const] : [];
  }));

  return Array.from(compactEntries, ([key, { source, sourceUrl, asOf }]) => <p key={key} className="research-canvas-source">
    {(source || sourceUrl) && <SourceLink url={sourceUrl} source={source} />}
    {asOf && <span>기준일 {asOf}</span>}
  </p>);
}
