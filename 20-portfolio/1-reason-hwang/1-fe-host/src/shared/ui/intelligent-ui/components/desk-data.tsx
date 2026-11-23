"use client";

import { defineComponent } from "@openuidev/react-lang";
import { z } from "zod/v4";

const observation = z.object({ date: z.string(), value: z.number().nullable() });
const filing = z.object({
  metric: z.string(), label: z.string(), value: z.number(), unit: z.string(), form: z.string(),
  periodEnd: z.string(), filed: z.string(), accession: z.string(),
  url: z.string().optional(), sourceUrl: z.string().optional(), filingUrl: z.string().optional(),
  fiscalQuarter: z.string().nullish(), periodStart: z.string().optional(),
});
const result = z.object({ source: z.string().optional(), asOf: z.string().optional(), rows: z.array(z.unknown()), error: z.string().optional() });

export const DeskData = defineComponent({
  name: "DeskData",
  description: "Render trusted SEC financial observations or FRED economic observations returned by Query. The kind is sec or fred.",
  props: z.object({ kind: z.enum(["sec", "fred"]), result: z.unknown() }),
  component: ({ props }) => {
    const parsed = result.safeParse(props.result);
    if (!parsed.success) return null;
    const { source, asOf, rows, error } = parsed.data;
    if (error) return <p role="alert">{error}</p>;
    const filings = z.array(filing).safeParse(rows);
    const observations = z.array(observation).safeParse(rows);
    const format = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 4 });
    return <div className="overflow-x-auto">
      {props.kind === "sec" && filings.success && <table className="w-full text-left text-sm">
        <thead><tr><th>회계 기간 종료</th><th>항목</th><th>공시 값</th><th>근거</th></tr></thead>
        <tbody>{filings.data.map((row, index) => {
          const url = row.filingUrl ?? row.url ?? row.sourceUrl;
          return <tr className="border-b" key={`${row.accession}/${row.metric}/${index}`}>
            <td>{row.fiscalQuarter && <><strong>{row.fiscalQuarter}</strong><br /></>}{row.periodStart ? `${row.periodStart} ~ ` : ""}{row.periodEnd}</td><td>{row.label}</td><td>{format.format(row.value)} {row.unit}</td>
            <td>{url && /^https:\/\/(?:www\.)?sec\.gov\//i.test(url) ? <a className="underline" href={url} target="_blank" rel="noreferrer">{row.form} · {row.filed}</a> : <span title={row.accession}>{row.form} · {row.filed}</span>}</td>
          </tr>;
        })}</tbody>
      </table>}
      {props.kind === "fred" && observations.success && <table className="w-full text-left text-sm">
        <thead><tr><th>관측일</th><th>값</th></tr></thead>
        <tbody>{observations.data.map(row => <tr className="border-b" key={row.date}><td>{row.date}</td><td>{row.value === null ? "—" : format.format(row.value)}</td></tr>)}</tbody>
      </table>}
      {!rows.length && <p>표시할 데이터가 없습니다.</p>}
      <p className="my-2 text-xs text-muted-foreground">{[source, asOf && `기준일 ${asOf}`].filter(Boolean).join(" · ")}</p>
    </div>;
  },
});
