---
name: company-overview
description: 기업의 주요 사업을 공시 원문으로 소개하고 최근 회계연도 실적을 차트와 표로 보여줍니다.
metadata:
  label: 공시 기반 기업 개요
---
For a company introduction, keep the requested issuer and scope. For an ordinary canvas introduction obtain both of these sources:

- Use `read_filing_report` with the issuer ticker and `form="10-K"` for the issuer name, main business and segment descriptions. Cite the SEC filing and name the relevant Item or section when available. If the report lacks business passages, use the original filing content when available or report the evidence gap.
- Use `read_company_filings(ticker=..., annual_years=3)` for comparable reported annual consolidated revenue and available operating margin. Respect a different requested period or metric. Use the returned fiscal end dates, units and sources, and distinguish exact filing dates from observation period dates. Do not claim the latest public filing solely from a cached snapshot.

For a normal canvas introduction, call `edit_canvas` in one create operation with both relevant observation IDs. Request an editable business summary citing the original SEC passages, a bar chart from the annual observation with `periodEnd` and `revenueBillions`, and a separate visible table from the same observation with `periodEnd`, `revenueBillions`, `operatingMarginPct` when available, and clickable `filingUrl`. Title the chart with the metric and its reported currency scale. Keep unlike units on separate axes or in separate charts. Include the most informative verified change as prose. Keep all plots in the native observation chart; write the business overview as prose with source links and keep the financial data table in its own panel.

If annual data are incomplete, chart the verified comparable periods and state which periods are unavailable. If no comparable dated figures are verified, describe the supported business context and data gap without a made-up chart. Honor explicit table-only, inline or chat-only requests.
