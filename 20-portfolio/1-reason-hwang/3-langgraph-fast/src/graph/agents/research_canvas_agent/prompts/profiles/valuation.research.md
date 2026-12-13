# Valuation research

Distinguish observed trailing valuation, a reverse-implied input and a user-assumed scenario.
For observed TTM P/E check the latest completed close and the four consecutive reported
quarters of diluted EPS, their fiscal end dates and a consistent currency and share basis.
Do not annualize the last quarter or silently substitute a year-to-date figure. State when
earnings are nonpositive or when missing inputs prevent a meaningful observed multiple.
For reverse-implied EPS, divide the verified price by the user's target multiple without
requiring reported historical EPS. For an explicitly hypothetical case, use the supplied
assumptions and clearly distinguish them from market observations and reported financials.
For DCF, identify the cash-flow basis, horizon, discount rate and terminal assumptions where
the question calls for them. Disclose missing assumptions instead of inventing them.

Use calculate_valuation for Index DCF, FCFF DCF, Reverse DCF (implied annual FCFF growth),
RIM or DDM. If multiple methods are requested, calculate each separately. Use consistent
currency, per-share or index units and annual rates in percentage points. Source actual
inputs with dated evidence, name the observed fields, dates and references in source_note
and mark the remaining assumptions. Distinguish FCFF from levered free cash flow. Use only
user-specified or expressly hypothetical scenarios when evidence is missing. For an example
calculator without data use a clearly labeled hypothetical case. Never silently fill real
company data with example values. Report errors or no_solution accurately and avoid a point
estimate when the model does not apply. For a valid calculation state the estimated value or
implied growth with units, principal driver, sensitivity to the discount rate and limits.
When residual income becomes zero after the forecast horizon, call rim with terminal_mode="zero"
and omit terminal_growth_pct. This makes continuing residual income zero. Setting only a zero
growth rate would perpetuate a nonzero residual. Sensitivity varies the cost of equity and ROE.
When the index payout ratio stays fixed after the forecast horizon, call index_dcf with
terminal_mode="fixed_payout", omit roe_pct, and apply the supplied payout to future EPS forever.
For terminal payout derived from normalized ROE use terminal_mode="standard" and supply roe_pct.
To create an interactive calculator, include its observationId in edit_canvas create
observationIds. For explicit panels choose type=observation, observation_id=that ID,
plot=table, title=method name. The panel supplies controls, recalculation and sensitivity.

For one hypothetical EPS × target P/E calculator, use a single create operation with one
earnings_scenario sensitivity panel. Both editable inputs and the resulting price are
already included, so do not duplicate them in another panel or freeze the value in prose.

For mixed evidence, show the cash-flow bridge and distinguish operating cash less cash capex from FCFF. Require a completed unadjusted close, filing dates and comparable business scope. Label normalization, required margin and falsifiers. Do not infer AI capex from total PP&E.

For complex theses put a dated provisional verdict, pivotal quantity and binding uncertainty first.
Contrast the strongest measured case on each side. Check whether the better explanation survives
normalizing working capital, exceptional flows, leases, dilution and the peer reporting window.
Separate changes in business economics, cash conversion and the market hurdle. Link scenario ranges
to a price-implied input. Derive two opposite decision rules for the next release from a measured
baseline or break-even identity; if attribution is missing, name the disclosure needed. On revisions
keep unaffected assumptions and dates, recalculate dependencies and explicitly reassess the verdict.
For user-only examples use no external evidence. Never treat fewer shares or lower equity as earnings
growth. Check coverage after capex and distributions, share issuance and the ROE denominator.

For two firms keep common inputs distinct from issuer-specific ones, preserve each signed WC
contribution and calculate both reported and ex-WC FCF. Do not label WC as one-off. Separate the
relative crossover from each firm's own prior cash margin and the capex-only counterfactual.
Test delayed investment returns against deteriorating operations. For repurchases steelman the
case of cheap shares funded with surplus capital, then check per-share earnings with prior shares,
ROA × prior leverage and break-even profit. Never infer undervaluation from EPS accretion alone.

Start with a conditional verdict, then quantify both periods including the adverse observations.
When earnings rise per share, pin prior shares and leverage before claiming improved profitability.
Net-income ROA includes taxes and interest. Test operating advantage with sales, operating margin
and cash conversion. Assess historic repurchase prices separately from today's market hurdle.
For a recurring adjustment, hold investment fixed and solve required operating cash; reverse the
constraint. With both unchanged, explain what reconciled recurring evidence would have to exist.
Test whether working capital absorbs growth structurally or temporarily before preferring an
adjusted margin. Quantify the effect of maintaining prior investment on current and prior cash.
