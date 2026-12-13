"""Preserve explicit ranking and denominator requirements in a planned evidence view."""

import re

from .openui.panels.switchable_observation import (
    comparison_available,
    merge_comparison_panels,
)

_TOP = re.compile(r"(?:상위|최대|top)\s*(\d{1,3})|(?:큰|컸던|컸던 순서로|가장 컸던)\s*(\d{1,3})\s*개", re.I)
_SHARE = re.compile(r"비중|구성비|점유율|share of|weight(?:s|ing)?\b|concentration", re.I)


def monthly_index_views(plan, observations, make_panel, *, new_canvas):
    """Bind each researched index-rate comparison to one panel with the shared control."""
    if not (new_canvas or plan.add_to_canvas or plan.inline) or plan.edit_selected:
        return plan

    ready = {
        key: item["payload"] for key, item in observations.items()
        if item["tool"] == "calculate_monthly_index_changes"
        and (item["payload"].get("rows") or item["payload"].get("changes"))
    }
    if not ready:
        return plan

    selected = set()
    panels = []
    for panel in plan.panels:
        if panel.type != "observation" or panel.observation_id not in ready:
            panels.append(panel)
        elif panel.observation_id not in selected:
            selected.add(panel.observation_id)
            payload = ready[panel.observation_id]
            dataset = panel.dataset
            if dataset not in ("rows", "changes") or not payload.get(dataset):
                dataset = "rows" if payload.get("rows") else "changes"
            # A panel's title remains visible while the user switches the displayed rate.
            sources = [source["id"] for source in payload.get("sources", []) if source.get("id")]
            title = " · ".join(sources) or payload.get("title") or "월별 물가 변화율"
            panels.append(panel.model_copy(update={
                "title": title[:160], "dataset": dataset, "category": "date", "value_fields": [], "plot": "line",
            }))

    # Keep the planner's panel budget, with at least one verified index panel.
    slots = max(0 if selected else 1, 12 - len(panels))
    missing = [
        make_panel(
            type="observation",
            title=(" · ".join(source["id"] for source in payload.get("sources", []) if source.get("id"))
                   or payload.get("title") or "월별 물가 변화율")[:160],
            observation_id=key, dataset="rows" if payload.get("rows") else "changes",
            plot="line", category="date",
        )
        for key, payload in ready.items() if key not in selected
    ][:slots]
    return plan.model_copy(update={"panels": [*panels[:12 - len(missing)], *missing]})


def _shared_comparison(question, panels, observations):
    switch_requested = re.search(r"전환|바꿔|바꾸|switch|selector|드롭다운", question, re.I)
    if not switch_requested and not any(p.type == "comparison" for p in panels):
        return panels
    # Group only sources that explicitly declare the same comparable dimensions.
    groups = {}
    for key, item in observations.items():
        basis = item["payload"].get("comparisonBasis")
        if basis and item["payload"].get("status") == "ready":
            groups.setdefault((item["tool"], item["payload"].get("unit")), []).append(key)
    for ids in groups.values():
        if len(ids) < 2:
            continue
        indices = [i for i, p in enumerate(panels)
                   if (p.type == "comparison" and set(p.observation_ids).intersection(ids))
                   or (p.type == "observation" and p.observation_id in ids)]
        if not indices:
            continue
        items = [panels[i] for i in indices]
        basis = observations[ids[0]]["payload"]["comparisonBasis"]
        changes = any(p.dataset == "changes" or p.change_fields for p in items) or bool(
            re.search(r"변화|증감|change", question, re.I))
        rows = next((p for p in items if p.dataset == "rows"), None)
        if not rows and not changes:
            continue
        dataset = "rows" if rows or re.search(r"순포지션|순매수|net position", question, re.I) else "changes"
        schema = basis[dataset]
        requested = [field for p in items if p.dataset == dataset for field in p.value_fields
                     if field in schema["values"]]
        primary = rows or items[0]
        fields = list(dict.fromkeys(requested)) or schema["values"]
        panel = primary.model_copy(update={
            "type": "comparison", "observation_ids": ids, "dataset": dataset,
            "category": schema["category"], "value_fields": fields,
            "plot": primary.plot if primary.plot in ("line", "bar", "table") else "table",
            "change_fields": basis["changes"]["values"] if changes and dataset == "rows" else [],
            "change_category": basis["changes"]["category"] if changes and dataset == "rows" else None,
            "change_plot": "bar",
            "title": primary.title if len(items) == 1 else "대상별 관측값 비교",
        })
        if comparison_available(observations, panel):
            panels = [panel if i == indices[0] else p for i, p in enumerate(panels)
                      if i == indices[0] or i not in indices]
    return panels


def reconcile_views(question, panels, observations):
    panels = _shared_comparison(question, merge_comparison_panels(panels, observations), observations)
    match = _TOP.search(question)
    requested_limit = int(match[1] or match[2]) if match else None
    wants_share = bool(_SHARE.search(question))
    drilldown = bool(re.search(r"누르|누르면|클릭|click|select.*holding", question, re.I))
    if not (requested_limit or wants_share):
        return panels
    for index, panel in enumerate(panels):
        if wants_share and panel.type == "visual" and re.search(r"treemap|트리맵|구성비|비중", panel.title + " " + panel.visualization, re.I):
            candidates = [(key, obs["payload"]) for key, obs in observations.items()
                          if (obs["payload"].get("rankingBasis") or {}).get("measure") in
                          obs["payload"].get("additiveFields", {}).get("rows", [])]
            if len(candidates) == 1:
                key, payload = candidates[0]
                profile = payload["rankingBasis"]
                panel = panel.model_copy(update={"type": "observation", "observation_id": key,
                                                 "dataset": "rows", "plot": "composition",
                                                 "category": profile["category"], "value_fields": [profile["measure"]]})
                panels[index] = panel
        if panel.type != "observation" or panel.dataset != "rows":
            continue
        payload = observations.get(panel.observation_id, {}).get("payload", {})
        profile = payload.get("rankingBasis")
        if re.search(r"(?:전체|모든)\s*(?:연도|기간|목록)", panel.title) and not _TOP.search(panel.title):
            continue
        if not profile or panel.plot not in ("table", "bar", "ranking", "composition"):
            continue
        measure = profile["measure"]
        additive = measure in payload.get("additiveFields", {}).get("rows", [])
        if panel.value_fields and measure not in panel.value_fields and not (additive and wants_share):
            continue
        share_view = additive and wants_share and (
            panel.plot == "composition" or _SHARE.search(panel.title)
            or not any(other is not panel and other.observation_id == panel.observation_id
                       and (other.plot == "composition" or _SHARE.search(other.title))
                       for other in panels)
        )
        if not (requested_limit or (additive and wants_share)):
            continue
        values = list(dict.fromkeys([measure, *panel.value_fields, *profile.get("detail", [])]))
        panels[index] = panel.model_copy(update={
            "category": profile["category"], "value_fields": values,
            "show_item_details": panel.show_item_details or drilldown,
            "sort_direction": profile["order"],
            "plot": "composition" if share_view else "ranking",
            "limit": min(requested_limit, 100) if requested_limit else panel.limit,
        })
    return panels


def sec_metric_view(question, data):
    """Render the one requested SEC measure and report short quarterly coverage."""
    labels = {"netIncome": r"순이익|net income", "revenue": r"매출|revenue",
              "operatingIncome": r"영업이익|operating income", "dilutedEps": r"희석 EPS|diluted EPS"}
    metrics = [key for key, pattern in labels.items() if re.search(pattern, question, re.I)]
    if len(metrics) != 1 or not re.search(r"분기|quarter", question, re.I):
        return None
    count = re.search(r"(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟)\s*(?:개\s*)?(?:공시\s*)?(?:분기|quarters?)", question, re.I)
    rows = f'@Filter({data}.rows,"metric","==","{metrics[0]}")'
    note = ""
    if count:
        numbers = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8}
        limit = int(count[1]) if count[1].isdecimal() else numbers[count[1]]
        limit = max(1, limit)
        rows = f"@Take({rows},{limit})"
        note = (f',Caption("요청한 {limit}개 분기 중 확인된 자료: " + @Count({rows}) + "개 분기")')
    result = f'{{source:{data}.source,sourceUrl:{data}.sourceUrl,rows:{rows}}}'
    return f'{data}.error ? Text({data}.error) : Col([ResearchCanvasData("sec",{result}){note}])'
