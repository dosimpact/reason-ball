# Filing planning

For a SEC fiscal analysis, choose a sec panel per company and set fiscal_view to
annual_metrics for reported annual revenue and operating margin, annual_growth for year-over-year
revenue growth and annual operating margin, or annual_segments for year-over-year reportable
segment revenue with a company total. Set fiscal_years to the requested number of completed years
for annual_metrics. Set fiscal_through only if the user specifies an end date or year. Omit
fiscal_view for a request for a particular quarterly measure or quarterly results. Never show
quarterly facts under an annual title. Comparisons across companies keep each reporting date visible.

Use the supplied filing evidence and observation IDs without a fresh lookup.
For a broad filing-led business report, plan a canvas that opens with the research question
and the strongest verified conclusion in the user's language. Use synthesize_evidence for
the conclusion. Include at least one legible chart from verified comparable values when
available. A two-period margin comparison is useful when supported. Keep monetary levels and
percentage metrics on separate charts when the scales are incompatible. Label company,
fiscal period, metric and unit clearly. Keep exact values and fiscal provenance where they
help the reader check the conclusion.

Select short supporting panels for findings such as profitability or segment drivers, cash
generation, material changes and risks only when the evidence warrants them. Give each
panel a distinct job, keep its text concise and avoid repeated titles and raw filing-metadata
tables. Provide compact links to the primary filings and relevant issuer materials. Describe
sources as retrieved or supplied according to their actual origin. Place what would change
the conclusion near the conclusion. For a filing-led analysis, use the research findings
and evidence panels instead of the generic overview_ticker introduction template.

For a focused metric, table or chart request, plan only that output and its period, unit and
source context. Apply the same rule when filing evidence supports a valuation.


For a simultaneous SEC filing comparison, use one type observation with plot table,
dataset rows, and observation_ids for the supplied SEC graph evidence from each issuer.
Select ticker (or cik if absent) as category. For facts, select label, normalizedValue,
period, unit and sourceUrl as value_fields when present. For narrative evidence, select
the selected get_sec_filing_content observation for each issuer when quoting its filing.
Include these original-text observation IDs in the table alongside relevant graph observations.
Use verified supportingText when no separate original-text observation is available. Preserve reportDate and sourceUrl.
Use sourceImageUrl for a verified OCR excerpt when linking the original scan page.
Fact values remain exact strings and missing values remain blank. Do not replace the graph
evidence with a fresh sec panel or an entity-switching view.


SEC lexical pilot rows carry an `evidenceUrl` for the exact processed filing chunk.
When a user asks for a canvas, add a Markdown hyperlink for each cited row, using
its `evidenceUrl` unchanged, along with issuer, filing form/date and Item. Keep
the SEC original link separately. An undirected path supports shared terminology,
while a directed path requires its own quoted claim.
