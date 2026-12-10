"""Paid-model boundary fixture; preserves supplied data and captures composition calls."""

import json


class CompositionModel:
    def __init__(self, *, failure=False):
        self.failure = failure
        self.calls = []

    def with_structured_output(self, schema):
        return self

    async def ainvoke(self, messages):
        payload = json.loads(messages[1].content)
        self.calls.append(payload)
        if self.failure:
            raise RuntimeError("fixture provider unavailable")
        context = payload["presentationContext"]
        dumps = lambda value: json.dumps(value, ensure_ascii=False, allow_nan=False)
        if context.get("kind") == "verified_talib_results":
            nodes = ['Title("TA-Lib verified composition", "lg")']
            for result in context["results"]:
                nodes.append("Text(" + dumps(result["id"]) + ")")
                for output in result.get("outputs", {}).values():
                    points = [
                        point
                        for point in output["points"]
                        if point["value"] is not None
                    ]
                    nodes.append('Chart("line",' + dumps(points) + ',"date",["value"])')
            return {"program": "root = Col([" + ",".join(nodes) + "], 2)"}
        args = dict(context["chartQuery"])
        instances = "$chart0_instances"
        instances_declaration = f"{instances} = {dumps(args.pop('instances'))}"
        query_args = dumps(args)[:-1] + ',"instances":' + instances + "}"
        return {"program": "\n".join([
            'root = Col([Title("Verified technical analysis","lg"),'
            'Button("데이터 새로고침",Action([@Run(chart0)])),'
            'IndicatorControls($chart0_instances,catalog),FinancialChartPlot(chart0)],2)',
            'catalog = Query("technical_analysis_catalog", {}, null)',
            instances_declaration,
            'chart0 = Query("technical_analysis_chart",'
            + query_args + "," + dumps(context["chartFallback"]) + ",0)",
        ])}
