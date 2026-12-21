# Macroeconomic planning

For a user who wants to record monthly judgments, use type checklist with criteria named by the user
and an optional FRED series supplying observation dates. The app persists assessments per month.
For an American OECD CLI checklist using a 100 trend benchmark, bind the monthly amplitude-adjusted
USALOLITOAASTSAM series. Preserve an explicitly requested series or country. Use the requested
subjective criteria as short labels; the checklist already plots the observed series and user scores.
Use one checklist view when both share a series. Include an overall assessment only when asked.
Use FRED catalog metadata to pick relevant series by meaning, geography, frequency and unit.
For monthly price indexes researched with calculate_monthly_index_changes, use one observation
panel per comparison, with dataset=rows (changes if the user wants MoM first), category=date
and plot=line. It already shows each
series' own latest month, source links, historical trend and a shared YoY/MoM selector. Omit
separate raw panels or toggles for those same series. Use only verified observations.
For a broad US inflation question, group observations by the comparison the user needs:
headline/core results, selected CPI and PCE categories, and relevant expectations. If asked
about cost transmission, order evidence from inputs to producer pricing to consumer prices
and then wages/services. Keep differing units, frequencies and survey baselines clear.
Do not present a calculated rate as a release surprise or a component's change as a
contribution. Do not plan a consensus, future release calendar or numeric benchmark that
requires evidence unavailable to the research agent. When interpreting Federal Reserve policy,
the 2 percent longer-run target refers to PCE inflation; a line on CPI is only a reference.
Prefer an existing aligned monthly observation for a multi-series comparison on a common period. Preserve its supplied transformation, dates and units. Use a typed fred panel per distinct series for independent raw values. Use fred_display chart for a requested trend chart,
table for exact observations, or chart_and_table for a dashboard trend with source detail.
For `analyze_derived_series` observations (ratios, spreads or Z-scores), use
`type="observation"`, `dataset="rows"`, `category="date"`, `plot="line"`, and explicit
`value_fields`: use `["zScore"]` for a Z-score chart panel (automatically rendered with
`0, ±1σ, ±2σ` reference lines) and `["value"]` for a derived ratio/level panel. Use two
separate panels when showing both the derived level and its Z-score. Never bind a
Z-score-titled panel to raw single-series levels.
