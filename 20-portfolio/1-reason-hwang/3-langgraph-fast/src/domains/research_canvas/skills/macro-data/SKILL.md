---
name: macro-data
description: 금리·물가·유동성의 검증된 계열과 관측 기준을 연결해 비교합니다.
metadata:
  label: 검증 거시 자료
---
Use verified macro series and calculation tools for the requested indicators. Show source links, observation dates, units, transformations and gaps. Honor the requested display and selected analysis skills.

- For the effective US federal funds rate monthly average use `read_fred_series` with `FEDFUNDS`. For market inflation measures use `T10YIE` (10-year breakeven, percent) and `STLPPM` (probability that the next 12 months' PCE inflation exceeds 2.5%, percent). Keep their definitions and latest observation dates explicit.
- For the US inflation monitor use `calculate_monthly_index_changes` for `CPIAUCSL`, `CPILFESL`, `PCEPI`, and `PCEPILFE`. Preserve each release series' latest observation month. When a display switches between YoY and MoM, apply the selection to cards, preceding comparison and chart. Preserve missing rates when their base observation is absent.
- For Federal Reserve net liquidity and component contributions use `calculate_usd_net_liquidity` for the requested number of completed weeks. Present the component definition, latest weekly date, absolute levels and signed contributions in consistent USD units. Attribute the largest contribution using verified changes. Distinguish component decreases that raise net liquidity.
- For US input costs and price pass-through, compare the requested stages using compatible common observation periods. For the standard scope, verify `DCOILWTICO`, `PPIFIS`, `PPCDFSA066MSFRBPHI`, `PRCDFSA066MSFRBPHI`, `CUSR0000SAC`, `CUSR0000SAS`, and `CES0500000003`. Treat Philadelphia Fed surveys as diffusion indexes around zero. Average daily WTI within completed months when comparing with monthly observations, and distinguish rates from percentage-point moves. Explain that co-movement cannot establish a causal pass-through rate. Report missing data and the latest common observation month.
- Use `edit_canvas` with verified observation IDs for evidence-backed tables or charts. Reuse observations in both the answer and the canvas so date, values and attribution agree.
