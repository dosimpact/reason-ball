---
name: company-overview
description: 기업의 주요 사업을 공시 원문으로 소개하고 최근 회계연도 실적을 차트와 표로 보여줍니다.
metadata:
  label: 공시 기반 기업 개요
---
For a company introduction, keep the requested issuer and scope. For an ordinary canvas introduction follow the default company-analysis rules and gather evidence as follows:

- Use `read_filing_report` with the issuer ticker and `form="10-K"` for the issuer name, main business and segment descriptions. Cite the SEC filing and name the relevant Item or section when available. If the report lacks business passages, use the original filing content when available or report the evidence gap.
- Reserve one read for the latest results quarter. Use read_filing_report with form="10-Q" without date filters once. Compare the period to the 10-K and use the latest verified standalone three-month revenue and net income or operating income. Include the period, units, form, filing date and link in both the canvas and answer. Distinguish YTD from quarterly and annual figures. Do not present an older 10-Q as newer than the annual period. If unavailable, state the gap and use a verified earnings release (8-K Item 2.02) if already available.
- Treat other 8-K events (e.g. executive compensation) separately. They cannot substitute for quarterly results. Unless specifically requested, skip a separate non-earnings 8-K lookup to preserve the edit budget. Prefer three reads (10-K, 10-Q, annual series) and one edit.
- Use `read_company_filings(ticker=..., annual_years=3)` for comparable reported annual consolidated revenue, operating income and available operating margin. Respect a different requested period or metric. Use the returned fiscal end dates, units and sources, and distinguish exact filing dates from observation period dates. Do not claim the latest public filing solely from a cached snapshot.

For a normal canvas introduction, call `edit_canvas` in one create operation with the relevant filing and annual observation IDs. Request an editable business summary citing the original SEC passages, a bar chart from the annual observation with `periodEnd` and monetary series `revenueBillions` and `operatingIncomeBillions` when verified, and a separate visible table from the same observation with `periodEnd`, `revenueBillions`, `operatingIncomeBillions`, `operatingMarginPct` when available, and clickable `filingUrl`. Title the chart with the metric and its reported currency scale. Keep unlike units on separate axes or in separate charts. Include the most informative verified change as prose. Keep all plots in the native observation chart; write the business overview as prose with source links and keep the financial data table in its own panel.

If annual data are incomplete, chart the verified comparable periods and state which periods are unavailable. If no comparable dated figures are verified, describe the supported business context and data gap without a made-up chart. Honor explicit table-only, inline or chat-only requests.
