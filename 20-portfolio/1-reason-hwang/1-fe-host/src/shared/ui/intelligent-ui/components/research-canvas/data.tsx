"use client";

import { fieldLabel } from "../field-label";
import { defineComponent } from "@openuidev/react-lang";
import { createContext, useContext } from "react";
import { z } from "zod/v4";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

type VisibleEvidence = { source?: string; sourceUrl?: string; asOf?: string };
export const ResearchCanvasSourceContext = createContext<{ urls: readonly string[]; evidence?: readonly VisibleEvidence[] }>({ urls: [] });

const observation = z.object({ date: z.string(), value: z.number().nullable() });
const filing = z.object({
  metric: z.string(), label: z.string(), value: z.number(), unit: z.string(), form: z.string(),
  periodEnd: z.string(), filed: z.string(), accession: z.string(),
  url: z.string().optional(), sourceUrl: z.string().optional(), filingUrl: z.string().optional(),
  fiscalQuarter: z.string().nullish(), fiscalYear: z.number().int().nullish(), periodStart: z.string().optional(),
});
const result = z.object({
  source: z.string().optional(), sourceUrl: z.string().nullish(), unit: z.string().nullish(),
  frequency: z.string().nullish(),
  asOf: z.string().optional(), rows: z.array(z.unknown()), error: z.string().optional(),
});

const propsSchema = z.object({ kind: z.enum(["sec", "fred"]), result: z.unknown() });
const format = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 4 });
const SEC_SOURCE = /^https:\/\/(?:www\.)?sec\.gov\//i;
const FRED_SOURCE = /^https:\/\/fred\.stlouisfed\.org\//i;
const FREQUENCY_LABELS: Readonly<Record<string, string>> = {
  daily: "일간",
  weekly: "주간",
  "weekly Wednesday": "주간 (수요일)",
  monthly: "월간",
  "monthly, end of period": "월간 (월말 기준)",
  quarterly: "분기",
};

function ResearchCanvasDataView({ props, openuiComponent }: { props: z.infer<typeof propsSchema>; openuiComponent: "ResearchCanvasData" | "DeskData" }) {
  const { urls: visibleSourceUrls, evidence } = useContext(ResearchCanvasSourceContext);
  const parsed = result.safeParse(props.result);
  if (!parsed.success) return null;
  const { source, sourceUrl, unit, frequency, asOf, rows, error } = parsed.data;
  if (error) return <p data-openui-component={openuiComponent} role="alert">{error}</p>;
  const isSec = props.kind === "sec";
  const filings = isSec ? z.array(filing).safeParse(rows).data : undefined;
  const observations = isSec ? undefined : z.array(observation).safeParse(rows).data;
  const scrollable = rows.length > 10;
  const scrollRegion = scrollable ? {
    className: "max-h-80 print:max-h-none print:overflow-visible outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
    role: "region",
    "aria-label": isSec ? "SEC 공시 표" : "FRED 관측값 표",
    tabIndex: 0,
  } : undefined;
  const stickyHeader = scrollable ? "sticky top-0 print:static z-10 bg-background shadow-[0_1px_0_var(--border)]" : undefined;
  const units = new Set(filings?.map(row => row.unit));
  const sharedUnit = isSec ? (units.size === 1 ? filings?.[0]?.unit : undefined) : unit;
  const visibleDate = filings?.some(row => row.periodEnd === asOf) || observations?.some(row => row.date === asOf);
  const validSourceUrl = sourceUrl && (isSec ? SEC_SOURCE : FRED_SOURCE).test(sourceUrl) ? sourceUrl : undefined;
  const sourceAlreadyVisible = validSourceUrl && (
    visibleSourceUrls.includes(validSourceUrl)
    || filings?.some(row => (row.filingUrl ?? row.url ?? row.sourceUrl) === validSourceUrl)
  );
  const sameSource = evidence?.filter(item => sourceUrl ? item.sourceUrl === sourceUrl : !item.sourceUrl && item.source === source);
  const sourceLabel = sourceAlreadyVisible || sameSource?.length ? null : source || (validSourceUrl && (isSec ? "SEC EDGAR" : "FRED"));
  const asOfLabel = asOf && !sameSource?.some(item => item.asOf === asOf) && (scrollable || !visibleDate) ? `기준일 ${asOf}` : null;

  return <div data-openui-component={openuiComponent} className="min-w-0">
    {!isSec && frequency && <p className="mb-2 text-xs text-muted-foreground">
      관측 빈도 {FREQUENCY_LABELS[frequency] ?? frequency}
    </p>}
    {Boolean(filings?.length) && <div className="rounded-lg border"><Table containerProps={scrollRegion}>
      <TableHeader className={stickyHeader}><TableRow>
        <TableHead scope="col">회계 기간 종료</TableHead>
        <TableHead scope="col">항목</TableHead>
        <TableHead scope="col" className="text-right">공시 값{sharedUnit && ` (${sharedUnit})`}</TableHead>
        <TableHead scope="col">근거</TableHead>
      </TableRow></TableHeader>
      <TableBody>{filings?.map((row, index) => {
        const url = row.filingUrl ?? row.url ?? row.sourceUrl;
        return <TableRow key={`${row.accession}/${row.metric}/${index}`}>
          <TableCell>
            {row.fiscalQuarter && <><strong>{row.fiscalYear ? `FY${row.fiscalYear} ` : ""}{row.fiscalQuarter}</strong><br /></>}
            {row.periodStart ? `${row.periodStart} ~ ` : ""}{row.periodEnd}
          </TableCell>
          <TableCell className="whitespace-normal">{fieldLabel(row.label)}</TableCell>
          <TableCell className="text-right tabular-nums">{format.format(row.value)}{!sharedUnit && row.unit && ` ${row.unit}`}</TableCell>
          <TableCell>{url && SEC_SOURCE.test(url) ? <a className="underline" href={url} target="_blank" rel="noreferrer">{row.form} · {row.filed}</a> : <span title={row.accession}>{row.form} · {row.filed}</span>}</TableCell>
        </TableRow>;
      })}</TableBody>
    </Table></div>}
    {Boolean(observations?.length) && <div className="rounded-lg border"><Table containerProps={scrollRegion}>
      <TableHeader className={stickyHeader}><TableRow>
        <TableHead scope="col">관측일</TableHead>
        <TableHead scope="col" className="text-right">값{sharedUnit && ` (${sharedUnit})`}</TableHead>
      </TableRow></TableHeader>
      <TableBody>{observations?.map(row => <TableRow key={row.date}>
        <TableCell>{row.date}</TableCell>
        <TableCell className="text-right tabular-nums">{row.value === null ? "—" : format.format(row.value)}</TableCell>
      </TableRow>)}</TableBody>
    </Table></div>}
    {!rows.length && <p>표시할 데이터가 없습니다.</p>}
    {(sourceLabel || asOfLabel) && <p className="mt-2 text-xs text-muted-foreground">
      {sourceLabel && (validSourceUrl ? <a className="underline" href={validSourceUrl} target="_blank" rel="noreferrer">{sourceLabel}</a> : sourceLabel)}
      {sourceLabel && asOfLabel && " · "}
      {asOfLabel}
    </p>}
  </div>;
}

export const ResearchCanvasData = defineComponent({
  name: "ResearchCanvasData",
  description: "Render verified SEC financial or FRED economic observations returned by Query. Use kind sec or fred.",
  props: propsSchema,
  component: ({ props }) => <ResearchCanvasDataView props={props} openuiComponent="ResearchCanvasData" />,
});

// Retain the DSL used by canvas snapshots saved before the feature rename.
export const LegacyDeskData = defineComponent({
  name: "DeskData",
  description: "Compatibility alias for saved programs. Use ResearchCanvasData in new programs.",
  // The catalog generator needs a separate schema identity to emit both names.
  props: propsSchema.extend({}),
  component: ({ props }) => <ResearchCanvasDataView props={props} openuiComponent="DeskData" />,
});
