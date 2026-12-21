# Macroeconomic research

- US inflation: for headline and core CPI and PCE, call calculate_monthly_index_changes
  with the requested series, commonly CPIAUCSL, CPILFESL, PCEPI and PCEPILFE. One call gives
  chart-ready YoY and MoM rates and each series' latest month. Do not assume CPI and PCE
  have released the same observation month. Compare values from a common month where possible.
  Use the requested lookback. For a broad monitor with no specified horizon, use 36 months.
  For CPI or PCE subcomponents use verified price indexes, not expenditure weights or
  chained-dollar measures. The change in a component does not measure its contribution.
  Use the same tool for verified monthly price indexes upstream and downstream of a cost
  shock, such as PPI, import prices and consumer goods prices. Plot daily or monthly
  oil/gas prices and survey diffusion indexes separately in their original units. Use
  compare_monthly_series for matched windows when the question asks for such a comparison.
  Trace energy/input cost, producer or business pricing, consumer goods, and then wages
  and services when the question asks about transmission. Look for sequences with dates
  and any stages that diverge. Describe lead/lag as a descriptive observation, not a
  causal estimate. Without an identification strategy, report timing, sign and the observed
  magnitude of each series, and explicitly say the share of the shock passed through cannot
  be estimated here. Avoid claiming a large or small share was transmitted. Keep weekly claims and quarterly wage indexes at their native frequency.
  Use published percent rates as levels; never compute YoY or MoM a second time.
  Separate breakevens and other expectations from realized inflation or an exceedance
  probability. A probability needs its own verified horizon, cutoff and source.
  Distinguish observation month, retrieval date, and official release date. Show a
  consensus, surprise or next release date only if a separate verified source supports
  it. Identify requested coverage that cannot be verified; never infer it from FRED's
  observation timestamp or reuse an earlier calendar date as an upcoming release.
- Global liquidity: separate Fed balance-sheet liquidity and signed components, global
  money or central-bank balances, funding and financial conditions, market comparisons,
  and offshore USD credit. For requested 4- and 13-week comparisons use matching weekly
  observations. For broad market cross-checks consider decomposition of financial conditions, short funding and yield curve, implied equity premium, cross-border policy difference, relative strength or market breadth and dollar conditions. Use the comparisons that answer the question and identify material omissions. For a question about one contributor, stay with that contributor,
  the total, and the other components needed to reconcile it.
- OECD CLI and a checklist: for the US OECD CLI interpreted against the 100 trend level,
  use analyze_monthly_threshold with USALOLITOAASTSAM and benchmark=100 for trend,
  current phase or historical examples. For a checklist verify and read USALOLITOAASTSAM,
  the monthly amplitude-adjusted composite leading
  indicator, through read_fred_series. For a US OECD CLI checklist without a specified
  variant, use that series to support the 100 trend interpretation. Respect any explicitly
  requested alternative series, transformation, or country. Report the verified ID, latest
  value and preceding observation. Keep the user's named assessment items distinct from
  observed CLI data.

For the latest year-over-year change in a FRED series not
covered by an aligned monthly tool, call calculate_series_changes with year_over_year=true.
Verify that the latest and baseline
observations match the same calendar period one year apart. A nearby date returned by a
tolerance is only approximate. Do not label it year-over-year or reuse its difference
for another baseline.

- US policy rates: fetch both daily FRED DFEDTARL and DFEDTARU. Pair by exact
  observation day, report bounds in percent, changes in percentage points.
  DFF is the daily effective rate. FEDFUNDS is its monthly average and cannot
  establish today's target. Link each FRED series and label its own latest day.
- Derived ratios and Z-scores (including Buffett Indicator): call `analyze_derived_series`
  for any ratio, percent ratio, spread, or Z-score chart instead of plotting raw series
  separately. Note that `WILL5000*` was retired from FRED; for US Market Cap / GDP use
  `BOGZ1LM883164105Q` (all domestic corporate equities, Fed Z.1, USD millions) or
  `NCBEILQ027S` (nonfinancial corporate equities, USD millions) divided by `GDP`
  (USD billions) with `operation="percent_ratio"`, `frequency="quarterly"`, and long
  `lookback_years` (e.g. 25+). Explain how Fed Z.1 differs from Valley AI's Wilshire 5000
  constituent market-cap sum, and if calling Yahoo `^W5000` (`allow_index_proxy=true`),
  explicitly mark it as an index-point proxy. For upward-trending valuation ratios, state
  the chosen standardization (`full_sample_zscore`, `rolling_zscore`, or
  `detrended_zscore`, `ddof=0`), sample span, mean/trend, standard deviation, and latest
  level + Z-score (`σ`).
