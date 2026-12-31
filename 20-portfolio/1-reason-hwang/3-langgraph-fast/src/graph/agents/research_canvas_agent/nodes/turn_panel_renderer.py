"""Panel-by-panel OpenUI rendering and staging for Research Canvas turns."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage

from domains.research_canvas.data import FRED_CATALOG, trailing_eps

from ..prompts.turn import NARRATIVE_PROMPT
from ..schemas import CanvasBlockLimitError, FredQuery, PriceQuery, SecQuery
from ..tools.research.market_indicators import latest_indicators
from ..tools.research.market_rsi import rsi_evidence
from ..tools.research.research_metrics import volume_profile_tool
from ..tools.research.verified_observations import (
    FRED_CHART_SERIES,
    fred_note,
    fred_points,
    fred_unit,
)
from .openui.edit_validation import CanvasProgramValidationError, validation_failure
from .openui.panels.checklist_panel import monthly_checklist
from .openui.panels.derived_series_panel import derived_series_panel
from .openui.panels.index_change_panel import index_change_panel
from .openui.panels.kospi_mdd import kospi_ranking_panel
from .openui.panels.monthly_comparison_panel import monthly_comparison_panel
from .openui.panels.observation_panel import observation_panel, zscore_panel_error
from .openui.panels.price_evidence import price_evidence_view, price_provenance
from .openui.panels.relationship_panel import relationship_panel
from .openui.panels.sec_fiscal_views import fiscal_view, requested_fiscal_view
from .openui.panels.switchable_observation import switchable_observation
from .openui.panels.valuation_model import valuation_panel
from .openui.panels.valuation_scenario import (
    eps_coverage,
    implied_eps_view,
    scenario_title,
    scenario_view,
)
from .openui.panels.volume_panel import volume_panel
from .openui.program import reachable_statements, render, statements
from .openui.program import literal as _literal
from .openui.rendering import _explicit_rsi, _fred_plot, _indicator_plot, quarterly_segment_request
from .openui.rich_text import rich_text_block
from .plan_views import sec_metric_view
from .research_response import research_lead
from .turn_draft_helpers import (
    _price_bindings,
    _query_line,
    _state_binding,
    _ticker_binding,
    _valuation_summary,
)
from .turn_evidence import (
    _bounded_evidence,
    _panel_completion,
    _sec_graph_render_context,
    _source_metadata,
    _synthesis_evidence,
    _synthesis_observation,
)


class RetryableAgentEditError(ValueError):
    """Panel planning error that the CLI agent can correct and retry."""


async def generate_panels(
    parts: dict[str, str],
    *,
    emit: bool,
    plan,
    observations: dict,
    request,
    read,
    status,
    stage,
    emit_patch,
    check,
    active_model,
    visual_program,
    existing_queries: dict,
    verified_ttm_symbols: set[str],
    panel_notes: list[str],
    brief: str,
    original_question: str | None,
    reference_context,
    graph_context: dict,
    verified_request,
    rendered_prices,
    scenario_bindings,
    overview_ticker: str | None,
    agent_edit,
) -> list[dict]:
    async def prepare_views():
        # Independent editorial panels can be composed concurrently. Apply their
        # validated patches in plan order, with reactive queries handled serially.
        start = 0
        while start < len(plan.panels):
            panel = plan.panels[start]
            if panel.type != "visual" or panel.data_source or panel.query_ref:
                yield f"panel_{uuid4().hex[:10]}", panel, None
                start += 1
                continue
            pending = []
            async with asyncio.TaskGroup() as group:
                for panel in plan.panels[start:start + 3]:
                    if panel.type != "visual" or panel.data_source or panel.query_ref:
                        break
                    name = f"panel_{uuid4().hex[:10]}"
                    status(f"{panel.title} 구성 중")
                    task = group.create_task(visual_program(
                        name, panel, request.question, None, "", [],
                        {
                            "researchBrief": brief,
                            **graph_context,
                            **({"references": reference_context} if reference_context else {}),
                        },
                        model=active_model, check=check,
                    ))
                    pending.append((name, panel, task))
            for name, panel, task in pending:
                yield name, panel, task.result()
            start += len(pending)

    evidence = []
    state = (request.state or {}) if emit else {}
    bindings = _price_bindings(parts, state)
    live_ticker = _state_binding(parts, state, "$ticker")
    default_ticker = request.ticker or (
        live_ticker if isinstance(live_ticker, str) else None
    )
    async for name, panel, visual_lines in prepare_views():
        if agent_edit is None and panel.type == "valuation" and panel.valuation_basis == "trailing":
            symbol = panel.ticker or default_ticker
            if (symbol and symbol.upper() in verified_ttm_symbols) or (
                not symbol and len(verified_ttm_symbols) == 1
            ):
                # Use the point-in-time observations already selected for this edit.
                panel = panel.model_copy(update={"type": "prose"})
        panel_title = scenario_title(panel) if panel.type == "earnings_scenario" else panel.title
        status(f"{panel_title} 준비 중")
        reused = panel.query_ref
        if reused and (reused not in existing_queries or not emit or panel.type != "visual"):
            raise CanvasProgramValidationError("invalid_query_reference")
        query = existing_queries[reused] if reused else panel.query(default_ticker)
        sec_fiscal = (
            requested_fiscal_view(request.question, panel.fiscal_view)
            if isinstance(query, SecQuery) and not reused
            else None
        )
        price_detail = panel.price_detail if isinstance(query, PriceQuery) and not reused else None
        if price_detail and panel.price_months is not None and query.interval == "1d":
            query = query.model_copy(update={"count": max(query.count, panel.price_months * 23 + 1)})
        rsi_period = _explicit_rsi(query) if panel.type == "price" and not price_detail else None
        observed_query = (
            query.model_copy(update={"instances": "[]"})
            if rsi_period is not None and isinstance(query, PriceQuery)
            else query
        )
        snapshot = await read(observed_query) if observed_query else {}
        displayed_rsi = rsi_evidence(snapshot, rsi_period) if rsi_period and snapshot.get("bars") else None
        if observed_query and plan.synthesize_evidence:
            evidence.append(
                {
                    "title": panel.title,
                    "query": observed_query.model_dump(
                        exclude={"instances"}, exclude_none=True
                    ),
                    "observationSample": {
                        **_synthesis_evidence(snapshot),
                        **({"rsi": displayed_rsi} if displayed_rsi else {}),
                    },
                }
            )
        points = None
        if panel.type == "fred" and isinstance(query, FredQuery):
            if verified_request in {"inflation_expectations", "wti", "vix", "fred_single"}:
                points = fred_points(query.series, snapshot)
            catalog_entry = FRED_CATALOG.get(query.series)
            if verified_request in {"policy_rate", "global_liquidity", "inflation_expectations"}:
                panel_title = f"{panel.title} ({query.series})"
            elif query.series == "PCOPPUSDM":
                panel_title = "월별 구리 가격 · USD/톤 (PCOPPUSDM)"
            elif catalog_entry:
                subject = catalog_entry.split("; ", 1)[0]
                panel_title = f"{subject} ({query.series})"
        metadata = {
            "statement": name,
            "title": panel_title,
            **_source_metadata(snapshot),
        }
        if "error" in snapshot and not (sec_fiscal or price_detail):
            status(
                f"{panel.title}의 데이터는 조회 패널에서 다시 시도할 수 있습니다."
            )
        lines = []
        display = f"{name}_display"
        settings = f"{name}_settings"
        query_panel = f"{name}_query"
        ticker = (
            getattr(query, "ticker", None)
            or panel.ticker
            or default_ticker
            or ""
        )
        ticker_ref = _literal(ticker)
        count_ref = (
            _literal(str(query.count)) if isinstance(query, PriceQuery) else ""
        )
        data_name = reused or f"{name}_data"
        if not reused and isinstance(query, PriceQuery) and not price_detail and (
            query.instances == "[]" or rsi_period is not None
        ):
            key = (query.ticker, query.interval, query.count)
            if key in bindings:
                data_name, ticker_ref, count_ref = bindings[key]
            else:
                ticker_ref = _ticker_binding(
                    parts, state, query.ticker, name, lines
                )
                count_ref = (
                    f"${name}_period" if "$period" in parts else "$period"
                )
                data_name = f"{name}_price" if "price" in parts else "price"
                bindings[key] = data_name, ticker_ref, count_ref
                base_query = query.model_copy(update={"instances": "[]"})
                lines.extend(
                    [
                        f"{count_ref} = {_literal(str(query.count))}",
                        _query_line(
                            data_name,
                            base_query,
                            ticker_ref=ticker_ref,
                            count_ref=count_ref,
                        ),
                    ]
                )
        elif not reused and query and not (sec_fiscal or price_detail or points):
            if isinstance(query, PriceQuery):
                binding = bindings.get(
                    (query.ticker, query.interval, query.count)
                )
                if binding:
                    _, ticker_ref, count_ref = binding
            if isinstance(query, PriceQuery):
                ticker_ref = _ticker_binding(
                    parts, state, query.ticker, name, lines
                )
            elif isinstance(query, SecQuery):
                # An issuer-bound filing must not follow the price panel's $ticker control.
                ticker_ref = "$issuer" if _state_binding(parts, state, "$issuer") == query.ticker else _literal(query.ticker)
            lines.append(
                _query_line(
                    data_name, query, ticker_ref=ticker_ref, count_ref=count_ref
                )
            )

        title = f"Title({_literal(panel_title)})"
        if panel.type == "checklist":
            criteria = list(dict.fromkeys(panel.criteria)) or ["종합 판단"]
            lines.extend(monthly_checklist(
                name, criteria, data_name if query else None,
                normalized_cli=panel.series == "USALOLITOAASTSAM",
            ))
            content = f"{name}_checklist"
        elif panel.type == "comparison":
            comparison_lines = switchable_observation(name, observations, panel)
            if agent_edit is not None and comparison_lines == [
                f'{name}_comparison = Text("함께 비교할 관측값을 확인할 수 없습니다.")'
            ]:
                raise RetryableAgentEditError(
                    "comparison 패널은 동일한 표/시계열 구조의 관측값만 지원합니다. "
                    "SEC 공시·그래프 비교표는 type='visual'에 openui(Table/Link)를 작성하거나 type='prose'로 만들어 주세요."
                )
            lines.extend(comparison_lines)
            content = f"{name}_comparison"
            metadata["analysisAt"] = datetime.now(UTC).isoformat()
            if plan.synthesize_evidence:
                evidence.append({
                    "title": panel.title,
                    "observationVariants": [
                        _synthesis_observation(observations[observation_id], panel.dataset)
                        for observation_id in dict.fromkeys(panel.observation_ids)
                        if observation_id in observations
                    ],
                })
        elif panel.type == "volume_profile":
            observed = observations.get(panel.observation_id, {})
            if observed.get("tool") != "calculate_volume_profile" and ticker:
                result = await volume_profile_tool(read).ainvoke({
                    "ticker": ticker, "interval": panel.interval, "count": panel.count,
                })
                if result.get("status") == "ready":
                    observed = {"tool": "calculate_volume_profile", "payload": result}
            if observed.get("tool") == "calculate_volume_profile":
                symbol = observed["payload"]["ticker"]
                binding = _ticker_binding(parts, state, symbol, name, lines)
                lines.extend(volume_panel(name, observed, binding, panel.include_eps))
                content = f"{name}_content"
            else:
                content = 'Text("가격대별 거래량 산출 근거를 확보하지 못했습니다.")'
        elif panel.type == "observation":
            observed = observations.get(panel.observation_id, {})
            payload = observed.get("payload", {})
            if plan.synthesize_evidence and observed:
                evidence.append({
                    "title": panel.title,
                    "observationSample": _synthesis_observation(observed, panel.dataset),
                })
            selected_graph_rows = _sec_graph_render_context({
                key: observations[key] for key in (panel.observation_ids or [panel.observation_id])
                if key in observations
            }) if panel.plot == "table" and graph_context else {}
            ranking = kospi_ranking_panel(name, observed, panel) if observed else None
            if observed and (zscore_error := zscore_panel_error(panel, payload)):
                if agent_edit is not None:
                    raise RetryableAgentEditError(zscore_error)
            if verified_request == "drawdowns":
                from .openui.panels.kospi_mdd import drawdown_snapshot
                lines.extend(drawdown_snapshot(name, payload, panel))
                content = f"{name}_drawdown"
            elif observed.get("tool") == "calculate_valuation":
                lines.extend(valuation_panel(name, payload))
                content = f"{name}_model"
            elif selected_graph_rows and agent_edit is None:
                lines.extend(await visual_program(
                    name, panel, request.question, None, "", [], selected_graph_rows,
                    model=active_model, check=check,
                ))
                content = f"{name}_content"
            elif observed.get("tool") == "calculate_monthly_index_changes" and payload.get("latest"):
                lines.extend(index_change_panel(name, payload, panel.dataset))
                content = f"{name}_index_changes"
            elif observed.get("tool") == "compare_monthly_series" and payload.get(panel.dataset):
                lines.extend(monthly_comparison_panel(name, observed, panel))
                content = f"{name}_monthly"
            elif observed.get("tool") == "analyze_derived_series" and payload.get(panel.dataset):
                lines.extend(derived_series_panel(name, observed, panel))
                content = f"{name}_derived"
            elif ranking:
                lines.extend(ranking)
                content = f"{name}_kospi_ranking"
            else:
                content = relationship_panel(payload, panel) if panel.plot == "relationship" else None
                content = content or observation_panel(
                    observations, panel, extended_charts=bool(request.supportsExtendedCharts)
                )
                if agent_edit is not None and content in (
                    'Text("요청한 조사 자료를 확인할 수 없습니다.")',
                    'Text("표시할 관측값이 없습니다.")',
                ):
                    raise RetryableAgentEditError(
                        "observation 패널에 유효한 observation_id와 dataset을 찾을 수 없습니다. "
                        "현재 턴에서 받은 observationId를 확인하거나, SEC 공시·XBRL·그래프 비교표는 "
                        "type='visual'에 openui(Table/Link)를 작성해 주세요."
                    )
            metadata["analysisAt"] = datetime.now(UTC).isoformat()
        elif panel.type == "symbol":
            ticker_ref = _ticker_binding(parts, state, ticker, name, lines)
            content = f'SymbolSearch({ticker_ref},[],"종목 검색")'
        elif panel.type == "earnings_scenario":
            lines.extend(scenario_view(name, panel, scenario_bindings, parts))
            content = f"{name}_scenario"
        elif panel.type == "valuation":
            ticker = (panel.ticker or default_ticker or "").upper()
            price, sec = await asyncio.gather(
                read(PriceQuery(ticker=ticker, count=2)),
                read(SecQuery(ticker=ticker)),
            )
            matched = trailing_eps(price, sec)
            stamp = datetime.now(UTC).isoformat()
            if panel.valuation_basis == "implied_eps":
                lines.extend(implied_eps_view(name, price, sec, panel.baseline_multiple))
                content = f"{name}_implied"
            else:
                coverage = eps_coverage(price, sec)
                summary = _valuation_summary(matched, stamp=stamp) + coverage
                content = f"Markdown({_literal(summary)})"
            metadata.update(
                {"source": "Yahoo Finance · SEC EDGAR", "analysisAt": stamp}
            )
            if plan.synthesize_evidence:
                evidence.append(
                    {
                        "title": panel.title,
                        "source": "Yahoo Finance · SEC EDGAR",
                        "valuation": matched,
                    }
                )
        elif price_detail:
            items = price_evidence_view(
                snapshot, price_detail,
                indicator=panel.indicators[0].name if len(panel.indicators) == 1 else None,
                threshold=panel.indicator_threshold, relation=panel.threshold_relation,
                limit=panel.limit or 5,
                months=panel.price_months,
            )
            metadata["analysisAt"] = datetime.now(UTC).isoformat()
            content = f"Col([{','.join(items)}])"
        elif sec_fiscal:
            fiscal_title, items = fiscal_view(
                sec_fiscal, ticker, snapshot, count=panel.fiscal_years,
                through=panel.fiscal_through.isoformat() if panel.fiscal_through else None,
            )
            panel_title = fiscal_title
            title = f"Title({_literal(fiscal_title)})"
            metadata.pop("asOf", None)
            metadata["title"] = fiscal_title
            content = f"Col([{','.join(items)}])"
        elif panel.type == "prose" and agent_edit is not None:
            if not panel.visualization.strip():
                raise ValueError("본문 패널에 표시할 텍스트를 입력해 주세요.")
            binding, content = rich_text_block(name, panel_title, panel.visualization)
            lines.append(binding)
        elif panel.type == "prose":
            instruction, section_brief = request.question, panel.visualization
            if overview_ticker and not re.search(r"분기|위험|quarter|risk", panel.title, re.I):
                instruction = (
                    f"Introduce {overview_ticker}'s main businesses, products and relevant changes in prose. "
                    "Use the supplied SEC filing excerpts and cite their original links. "
                    "This block is the business introduction; its companion financial table and chart are rendered separately."
                )
                section_brief = ""
            response = await active_model.ainvoke([
                SystemMessage(content=NARRATIVE_PROMPT),
                HumanMessage(content=_literal({
                    "question": original_question or request.question,
                    "instruction": instruction,
                    "section": panel.title,
                    "brief": section_brief,
                    "research": brief,
                    "references": reference_context,
                    "observations": {
                        key: {
                            **_synthesis_observation(observation, "rows"),
                            "arguments": observation["args"],
                        }
                        for key, observation in list(observations.items())[:6]
                    },
                    **graph_context,
                })),
            ])
            prose = response.text.strip()[:2400]
            if not prose:
                raise ValueError("캔버스에 표시할 본문을 작성하지 못했습니다.")
            binding, content = rich_text_block(name, panel_title, prose)
            lines.append(binding)
        elif panel.type == "visual":
            if (
                isinstance(query, SecQuery)
                and quarterly_segment_request(" ".join((request.question, panel.title, panel.visualization or "")))
                and not snapshot.get("quarterlySegments")
            ):
                raise validation_failure(
                    render(parts) if parts else "root = Col([])",
                    ["요청한 단일 분기 사업부 관측값을 확보하지 못했습니다. 공시 기간과 자료 범위를 확인해 주세요."],
                    code="data_unavailable",
                )
            if reused and isinstance(query, FredQuery) and panel.plot == "table":
                limit = panel.limit or 12
                rows = f'@Each(@Take(@Sort({data_name}.rows,"date"),-{limit}),"row",[row.date,row.value])'
                lines.append(
                    f'{name}_content = {data_name}.status == "loading" ? Text("지표를 조회 중입니다.") : '
                    f'{data_name}.error ? Text({data_name}.error) : @Count({data_name}.rows) > 0 ? '
                    f'Col([Caption({data_name}.unit),Table(["관측일","값"],{rows})]) : Text("표시할 관측값이 없습니다.")'
                )
            else:
                lines.extend(
                    visual_lines or await visual_program(
                        name,
                        panel,
                        request.question,
                        query,
                        data_name,
                        list(reachable_statements(parts, reused).values()) if reused
                        else lines or ([parts[data_name]] if data_name in parts else []),
                        (_bounded_evidence(snapshot) if "error" not in snapshot else snapshot)
                        if query else {"researchBrief": brief, **graph_context},
                        model=active_model,
                        check=check,
                    )
                )
            content = f"{name}_content"
            metadata["analysisAt"] = datetime.now(UTC).isoformat()
        elif rsi_period is not None:
            period_ref = (
                f"${name}_rsiPeriod" if "$rsiPeriod" in parts else "$rsiPeriod"
            )
            lines.extend(
                [
                    f"{period_ref} = {rsi_period}",
                    f"{display} = ResearchCanvasRsi({data_name},{period_ref})",
                ]
            )
            lines.append(
                f'{settings} = Col([Slider({period_ref},2,50,1,"RSI 계산 기간","봉"),{display}])'
            )
            content = settings
            # The planner can put both price and RSI in one panel. Preserve
            # both views without duplicating a separate price chart.
            if (
                not panel.indicator_only
                and not any(
                    sibling is not panel and sibling.type == "price" and not sibling.indicator_only
                    and (sibling.ticker or default_ticker) == (panel.ticker or default_ticker)
                    and sibling.interval == panel.interval and sibling.count == panel.count
                    for sibling in plan.panels
                )
                and not any(f"FinancialChartPlot({data_name})" in line for line in parts.values())
            ):
                content = f"Col([FinancialChartPlot({data_name}),{settings},{price_provenance(data_name)}])"
        elif isinstance(query, PriceQuery):
            if (
                panel.indicator_only
                and len(panel.indicators) == 1
                and panel.indicators[0].name in {"MACD", "ATR"}
            ):
                indicator = panel.indicators[0]
                lines.append(f"{display} = {_indicator_plot(data_name, indicator)}")
                notes = [
                    f'{data_name}.error ? Text({data_name}.error) : {display}',
                    price_provenance(data_name),
                ]
                if indicator.name == "ATR":
                    n = int(indicator.request().parameters["timeperiod"])
                    bars = f"{data_name}.bars"
                    origin = f"{data_name}.origin"
                    notes.extend([
                        f'@Count({bars}) > 0 && {origin}.availableHistory ? '
                        f'Caption("산출용 선행 기간 " + {origin}.date + " ~ " + @First({bars}).time + '
                        f'" 직전까지 · " + ({origin}.availableHistory - @Count({bars})) + "봉 · 완료봉 기준") : Caption("")',
                        (
                            f'Text("ATR({n})은 가격 변동폭입니다. 첫 봉은 이전 종가가 없어 제외합니다. '
                            f'둘째 봉부터 고가−저가, 고가와 직전 봉 종가의 차이, 저가와 직전 봉 종가의 차이 중 '
                            f'절댓값이 가장 큰 값이 TR입니다. 첫 {n}개 TR의 평균으로 시작해 '
                            f'이후 직전 ATR에 (TR−직전 ATR)÷{n}을 더합니다(Wilder). '
                            f'시세 제공처·수정 방식·선행 기간에 따라 값이 달라집니다.")'
                        ),
                    ])
                notes.insert(
                    0,
                    f'Caption({data_name}.currency ? "단위 " + {data_name}.currency : "")',
                )
                lines.append(f"{settings} = Col([{','.join(notes)}])")
                content = settings
            else:
                lines.append(
                    f"{display} = FinancialChartPlot({data_name})"
                )
                content = f"Col([{display},{price_provenance(data_name)}])"
        elif isinstance(query, SecQuery) and (metric_view := sec_metric_view(request.question, data_name)):
            if panel.fiscal_view and not sec_fiscal:
                fiscal_title = f"{ticker} 분기 공시 실적"
                panel_title = fiscal_title
                title = f"Title({_literal(fiscal_title)})"
                metadata["title"] = fiscal_title
            content = metric_view
        elif isinstance(query, FredQuery) and points:
            # Freeze the observations used by the answer, including on reopen.
            note = fred_note(query.series, snapshot)
            unit = fred_unit(query.series, snapshot)
            fmt = "percent" if unit in {"%", "Percent"} else "number"
            items = [f"Caption({_literal(note)})"]
            if len(points) > 1:
                lines.append(f'{display} = Chart("line",{_literal(points)},"date",["value"],"{fmt}")')
                items.append(display)
            table_rows = [[r["date"], r["value"]] for r in points]
            headers = ["관측일", f"{query.series} ({unit})"]
            lines.append(f"{settings} = Table({_literal(headers)},{_literal(table_rows)})")
            items.append(settings)
            items.append(f'Link("FRED {query.series}","https://fred.stlouisfed.org/series/{query.series}")')
            content = f"Col([{','.join(items)}])"
            metadata["analysisAt"] = datetime.now(UTC).isoformat()
        elif isinstance(query, FredQuery) and points == []:
            content = f'ResearchCanvasData("fred",{data_name})'
        elif isinstance(query, FredQuery) and panel.fred_display != "table":
            lines.append(f"{display} = {_fred_plot(data_name)}")
            table = f'ResearchCanvasData("fred",{data_name})'
            details = [
                f'{data_name}.unit ? Caption("단위 " + {data_name}.unit) : Caption("")',
                f'{data_name}.frequency ? Caption("관측 빈도 " + {data_name}.frequency) : Caption("")',
                display,
            ]
            if panel.fred_display == "chart_and_table":
                details.append(f'Col([Title("관측값 표"),{table}])')
            lines.append(f"{settings} = Col([{','.join(details)}])")
            content = f'{data_name}.error ? {table} : {settings}'
        elif query:
            lines.append(
                f'{display} = ResearchCanvasData("{query.type}",{data_name})'
            )
            content = display
        else:
            raise ValueError("패널에 조회 조건이 필요합니다.")

        if query and not (sec_fiscal or price_detail or points):
            metadata["query"] = query.model_dump(exclude_none=True)
            controls = []
            if isinstance(query, PriceQuery) and rsi_period is None and not reused:
                controls.append(f'SymbolSearch({ticker_ref},[],"종목")')
                if count_ref.startswith("$"):
                    counts = sorted({60, 120, 200, query.count})
                    choices = _literal([str(count) for count in counts])
                    controls.append(
                        f'Select({count_ref},{choices},"조회 기간 (봉)")'
                    )
            controls.append(f'Button("데이터 새로고침",Action([@Run({data_name})]))')
            lines.append(f"{query_panel} = Col([{','.join([*controls, content])}])")
            content = query_panel
        body = content if panel.type == "prose" else f"Card([{title},{content}])"
        lines.append(f"{name} = {body}")
        try:
            delta = await stage(parts, [name], lines, allow_repair=panel.type == "visual")
        except (CanvasBlockLimitError, CanvasProgramValidationError):
            raise
        except ValueError:
            if not brief or panel.type != "visual":
                raise
            # A malformed generated view must not discard the verified research.
            lead = research_lead(brief) or brief[:900]
            limitation = "요청한 시각화의 형식 검증에 실패해 조사 결과를 본문으로 표시합니다."
            binding, content = rich_text_block(name, panel_title, f"{limitation}\n\n{lead}")
            lines = [binding, f"{name} = {content}"]
            query = None
            metadata.pop("query", None)
            delta = await stage(parts, [name], lines)
        if (
            rendered_prices is not None and panel.type == "price" and not price_detail
            and isinstance(observed_query, PriceQuery) and snapshot.get("bars")
        ):
            # Return exactly the displayed bar window to the agent that writes the answer.
            bars = snapshot["bars"]
            price_evidence = {
                "ticker": observed_query.ticker, "interval": observed_query.interval,
                "count": len(bars), "currency": snapshot.get("currency"),
                "autoAdjust": snapshot.get("auto_adjust"),
                "firstBar": bars[0], "lastBar": bars[-1],
            }
            if displayed_rsi:
                price_evidence["rsi"] = displayed_rsi
            if readings := latest_indicators(snapshot):
                price_evidence["indicators"] = readings
            rendered_prices[query.model_dump_json()] = price_evidence
        if emit:
            names = [name]
            declarations = statements(delta)
            if query:
                names.append(query_panel)
            if display in declarations:
                names.append(display)
            if rsi_period is not None:
                names.append(settings)
            emit_patch(
                delta,
                blocks=[{**metadata, "statement": item} for item in names],
            )
            panel_program = "\n".join(
                reachable_statements(parts, name).values()
            )
            panel_notes.append(
                _panel_completion(
                    panel_title, panel, panel_program, None if sec_fiscal or price_detail else query,
                    snapshot, verified_fred=verified_request in FRED_CHART_SERIES,
                )
            )
    return evidence
