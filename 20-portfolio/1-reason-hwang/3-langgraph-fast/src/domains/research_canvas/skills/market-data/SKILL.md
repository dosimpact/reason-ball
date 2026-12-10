---
name: market-data
description: 종목 가격, 기술지표, 원자재 가격과 포지션을 관측 기간과 출처에 맞춰 표시합니다.
metadata:
  label: 시장 가격과 원자재
---
Apply this guidance to the requested prices, technical indicators, commodity observations, or market-history comparisons. Preserve the instrument, source, frequency, period, and transformations specified by the user.

- Use `read_market_closes` with auto_adjust=true for technical charts. Use the same ticker, interval, bar count and adjustment basis in the chart title and explanation. Cite chartPrices from edit_canvas for displayed dates and prices. Reserve auto_adjust=false for separate unadjusted observations such as valuation inputs. To display an updating candlestick or technical indicator view, ask `edit_canvas` to use a supported typed price query with the requested interval, count and indicator parameters, including symmetric deviation when both Bollinger Band sides share a multiplier. Use a separate view for indicators with a different unit or scale. Keep the indicator's warm-up values outside the requested display window.
- For commodity futures use the exact contract symbols, and identify futures and any rolling-series convention. When the user asks for the published EIA WTI spot price, use the existing `research_canvas_commodity_prices` canvas connector for `PET.RWTC.D` or a verified reading of the named series. For explicitly requested FRED WTI spot or VIX, use `read_fred_series` with `DCOILWTICO` or `VIXCLS`. Preserve USD/barrel for WTI spot and the reported currency/physical unit for futures. If your output relies on a live query, describe the configuration without claiming a value you have not read.
- To compare series, intersect their observed dates before selecting the requested number of common observations. When requested, index each line to 100 on the first common date. Preserve the original prices and units in the data table. Show exact endpoints and distinguish return percentages from changes in price units. Preserve provider links. Do not fill unobserved holidays or sessions.
- Use `futures_positioning` for each requested CFTC metal and report the as-of week, position units and participant changes. Use `kospi_drawdowns` for verified annual drawdowns, including actual peak and trough dates and the requested number of ranked years. Keep these calculations distinct from price charting.
