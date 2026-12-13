"use client";

import { Table as ShadcnTable, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { defineComponent } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { inline } from "./markdown";

const headerLabels: Record<string, string> = {
  quarterlySource: "분기 수치 출처", netIncome: "순이익", dilutedEps: "희석 주당순이익",
  fiscalYear: "회계연도", fiscalQuarter: "회계분기", periodStart: "기간 시작일", periodEnd: "기간 종료일",
  year: "연도", quarter: "분기", filingUrl: "공시 원문", filed: "제출일", form: "공시 유형",
  revenue: "매출", value: "값", yoy: "전년 동기 대비", yoyPct: "전년 동기 대비 (%)",
  date: "관측일", unit: "단위", sourceUrl: "출처", accession: "접수번호",
};
const yearColumn = /^(?:(?:fiscal\s*)?year|fy|(?:회계|결산|기준)?\s*[연년]도?)$/i;
const NUMERIC = /^[-+−]?[$€£¥₹]?\s?\d[\d,]*(\.\d+)?\s?(%|[kKmMbB]|bn)?$/;
const isElement = (value: unknown) => !!value && typeof value === "object" && (value as { type?: unknown }).type === "element";

export const Table = defineComponent({
  name: "Table",
  props: z.object({
    columns: z.array(z.string()),
    rows: z.array(z.array(z.any())),
  }),
  description: "Each row lists its cells in column order; a cell may be a component. Number columns align right.",
  component: ({ props, renderNode }) => {
    const columns = Array.isArray(props.columns) ? props.columns.map((c) => String(c ?? "")) : [];
    const rows = (Array.isArray(props.rows) ? props.rows : []).filter(Array.isArray) as unknown[][];
    // A column of numbers (or amounts like "$1.2k" and "45%") aligns right.
    const numeric = columns.map((_, c) => {
      const cells = rows.map((r) => r[c]).filter((v) => v != null && v !== "" && !(typeof v === "string" && /^(n\/a|\u2014|\u2013|-)$/i.test(v.trim())));
      return cells.length > 0 && cells.every((v) => typeof v === "number" || (typeof v === "string" && NUMERIC.test(v.trim())));
    });
    const cell = (value: unknown, column: string) =>
      value === "secEarningsExhibit" ? "SEC 8-K 실적 발표 첨부자료 99.1" :
      value === "annualMinusNineMonths" ? "연간 실적에서 9개월 누적 실적 차감" :
      typeof value === "number" && Number.isInteger(value) && yearColumn.test(column.trim()) ? String(value) :
      isElement(value) ? renderNode(value) : typeof value === "number" ? value.toLocaleString("en-US", { maximumFractionDigits: /십억|billion/i.test(column) ? 3 : 2 }) : inline(String(value ?? ""));
    return (
      <div className="min-w-0 rounded-lg border">
        <ShadcnTable>
          <TableHeader>
            <TableRow>
              {columns.map((c, i) => (
                <TableHead key={i} className={numeric[i] ? "text-right tabular-nums" : undefined}>
                  {Object.hasOwn(headerLabels, c) ? headerLabels[c] : c}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row, r) => (
              <TableRow key={r}>
                {columns.map((_, c) => (
                  <TableCell key={c} className={numeric[c] ? "text-right tabular-nums" : "whitespace-normal"}>
                    {cell(row[c], columns[c])}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </ShadcnTable>
      </div>
    );
  },
});
