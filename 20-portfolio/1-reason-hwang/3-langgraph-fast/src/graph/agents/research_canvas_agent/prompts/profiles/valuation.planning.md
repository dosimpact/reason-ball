# Valuation planning

Use earnings_scenario for editable user-assumed EPS times target PER, attribution waterfall or sensitivity matrix. For conservative/base/optimistic alternatives use scenario_view=scenarios; alternate inputs are conservative and optimistic inputs are separate. Populate baseline_eps, baseline_multiple, alternate_eps, alternate_multiple, scenario_currency, scenario_view, sensitivity_pct and scenario_multiples from the current or referenced scenario. Leave unidentified input values empty so users can enter them. Observed TTM valuation uses a different basis. Set valuation_basis=implied_eps and baseline_multiple to the requested target for reverse valuation. A reverse-implied EPS requires dividing verified market price by the user target multiple even when four reported quarters are unavailable.

For each calculate_valuation observation requested on the canvas, choose type=observation,
observation_id=the corresponding observation ID, dataset=rows, plot=table. The renderer
supplies editable assumptions, recalculation and sensitivity for the exact method. Do not
substitute trailing valuation, an earnings multiple or a generated visual for these models.

An editable EPS × target P/E sensitivity panel already includes both inputs and the live
price. For one baseline use exactly one earnings_scenario panel (scenario_view=sensitivity)
and one set of controls. Do not create an additional calculator or a fixed price card.

For contested theses order observations, bridged calculations, alternative explanations and dated
falsification conditions separately. Compare only matched periods. Put evidence links beside the
facts, state which assumption moves the decision and keep edits bound to the calculation.
