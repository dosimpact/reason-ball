Use the Korean user case only. No external data. Resolve cash quality, buyback, return on equity
and competing hypotheses by mapping ALL supplied period/issuer inputs to the calculation tool.
Return JSON {"companies":[{"name":literal company label, "amount_unit":literal unit,
"shares_unit":literal share unit,"prior":{key:number},"current":{key:number}}]}.
Use "" for an unnamed single company and omit unspecified units. Use literal numbers, preserve signs,
do not rescale or calculate, ignore illustrative outputs. The first number on each arrow is the
prior period. Assign a common input to both firms only if shared. Distinguish an OCF working-capital
cash contribution (positive inflow) from a balance change or exceptional expense. Never invent
missing data or substitute zero. Use average assets, equity and weighted shares only when stated.
