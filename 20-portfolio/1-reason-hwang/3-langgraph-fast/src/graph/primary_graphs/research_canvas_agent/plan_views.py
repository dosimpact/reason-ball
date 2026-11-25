"""Preserve explicit ranking and denominator requirements in a planned evidence view."""

import re

from .switchable_observation import comparison_available, merge_comparison_panels

_TOP = re.compile(r"(?:상위|최대|top)\s*(\d{1,3})|(?:큰|컸던|컸던 순서로|가장 컸던)\s*(\d{1,3})\s*개", re.I)
_SHARE = re.compile(r"비중|구성비|점유율|share of|weight(?:s|ing)?\b|concentration", re.I)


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
    if not (requested_limit or wants_share):
        return panels
    for index, panel in enumerate(panels):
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
    count = re.search(r"(\d{1,2})\s*(?:개\s*)?(?:공시\s*)?(?:분기|quarters?)", question, re.I)
    rows = f'@Filter({data}.rows,"metric","==","{metrics[0]}")'
    note = ""
    if count and int(count[1]) > 0:
        limit = int(count[1])
        rows = f"@Take({rows},{limit})"
        note = (f',Caption("요청한 {limit}개 분기 중 확인된 자료: " + @Count({rows}) + "개 분기")')
    result = f'{{source:{data}.source,sourceUrl:{data}.sourceUrl,rows:{rows}}}'
    return f'{data}.error ? Text({data}.error) : Col([ResearchCanvasData("sec",{result}){note}])'
