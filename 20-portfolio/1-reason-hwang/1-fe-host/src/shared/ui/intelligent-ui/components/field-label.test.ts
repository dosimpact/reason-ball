import { createElement, type ComponentType } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ChartView } from "./chart";
import { ResearchCanvasData } from "./research-canvas/data";import { Table } from "./table";

const series = ["revenueBillions", "operatingIncomeBillions", "operatingMarginPct", "매출 (십억 EUR)"];
const labels = ["매출 (십억)", "영업이익 (십억)", "영업이익률 (%)", "매출 (십억 EUR)"];

it("renders the saved series as localized legend entries without renaming data keys", () => {
  const row = Object.freeze({ periodEnd: "2025-06-30", revenueBillions: 3.125, operatingIncomeBillions: 1, operatingMarginPct: 32, "매출 (십억 EUR)": 2 });
  const html = renderToStaticMarkup(createElement(ChartView, { type: "bar", data: [row], x: "periodEnd", series }));
  for (const label of labels) expect(html).toContain(label);
  for (const key of series.slice(0, 3)) expect(html).not.toContain(key);
});

it("keeps observed values and uses the unit column for raw SEC operating income", () => {
  const props = { columns: [...series, "operatingIncome", "unit"], rows: [[3.125, 1, 32, 2, 1000, "KRW"]] };
  const View = Table.component as ComponentType<{ props: typeof props }>;
  const html = renderToStaticMarkup(createElement(View, { props }));
  for (const label of [...labels, "영업이익", "단위", "3.125", "1,000", "KRW"]) expect(html).toContain(`>${label}<`);
  expect(html).not.toMatch(/revenueBillions|operatingIncome|operatingMarginPct|USD/);
});

it("uses SEC labels as supplied unless a field key is the label", () => {
  const base = { metric: "operatingIncome", value: 120, unit: "EUR", form: "10-K", periodEnd: "2025-12-31", filed: "2026-02-01", accession: "test" };
  const rows = [{ ...base, label: "operatingIncome" }, { ...base, label: "연결 영업이익", accession: "other" }];
  const props = { kind: "sec" as const, result: { rows } };
  const View = ResearchCanvasData.component as ComponentType<{ props: typeof props }>;
  const html = renderToStaticMarkup(createElement(View, { props }));
  for (const label of ["영업이익", "연결 영업이익", "공시 값 (EUR)"]) expect(html).toContain(`>${label}<`);
  expect(html).not.toMatch(/operatingIncome|USD/);
});

it("translates SEC concept identifiers in a query result and keeps fiscal units", () => {
  const rows = ["RevenueFromContractWithCustomerExcludingAssessedTax", "OperatingIncomeLoss", "NetIncomeLoss", "EarningsPerShareDiluted"]
    .map((metric, index) => ({ metric, label: metric, value: index + 1, unit: index === 3 ? "USD/shares" : "USD",
      form: "10-Q", periodEnd: "2025-12-31", filed: "2026-02-01", accession: metric }));
  const props = { kind: "sec" as const, result: { rows } };
  const View = ResearchCanvasData.component as ComponentType<{ props: typeof props }>;
  const html = renderToStaticMarkup(createElement(View, { props }));
  for (const label of ["매출", "영업이익", "순이익", "희석 주당순이익", "USD/shares"]) expect(html).toContain(label);
  for (const row of rows) expect(html).not.toContain(`>${row.metric}<`);
});
