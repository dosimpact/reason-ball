import { describe, expect, it } from "vitest";
import { createParser } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec, runtimeOpenuiSchema } from "@/shared/config";
import { extractCanvasItems, projectCanvasItems } from "./extract-canvas-items";

describe("CanvasItem extraction", () => {
  it("retains only transitive Query and reactive dependencies for the selected child", () => {
    const program = [
      '$ticker = "AAPL"',
      'wanted = Query("technical_analysis_chart", {ticker: $ticker}, {bars: []})',
      'unused = Query("technical_analysis_chart", {ticker: "MSFT"}, {bars: []})',
      'chart = Text(wanted.symbol)',
      'root = Col([CanvasItem("report:chart", "차트", [Input($ticker, "종목"), chart]), CanvasItem("report:other", "별도", [Text(unused.symbol)])])',
    ].join("\n");
    const items = extractCanvasItems(program);
    expect(items).toHaveLength(2);
    expect(items[0].program).toContain('wanted = Query(');
    expect(items[0].program).toContain('$ticker = "AAPL"');
    expect(items[0].program).not.toContain('unused = Query(');
    expect(items[0].program).not.toContain('report:other');
    expect(items[0].program).toContain('root = Col([Input($ticker, "종목"), chart])');
  });

  it("ignores duplicate and invalid ids", () => {
    const items = extractCanvasItems('root = Col([CanvasItem("one", "First", [Text("A")]), CanvasItem("one", "Second", [Text("B")]), CanvasItem("", "Empty", [Text("C")])])');
    expect(items.map(item => item.title)).toEqual(["First"]);
  });
});

it("projects metadata boundaries at render time and keeps pinned query dependencies", () => {
  const program = [
    'root = Col([price, indicator, Text("설명")])',
    'price = Col([FinancialChartPlot(priceQuery),Button("데이터 새로고침",Action([@Run(priceQuery)])),Input($ticker,"종목")])',
    'indicator = Col([FinancialChartPlot(indicatorQuery),Button("데이터 새로고침",Action([@Run(indicatorQuery)]))])',
    'priceQuery = Query("technical_analysis_chart", {ticker: $ticker, instances: $instances}, null)',
    'indicatorQuery = Query("technical_analysis_chart", {ticker: $other}, null)',
    '$ticker = "AAPL"',
    '$instances = "[]"',
    '$other = "MSFT"',
  ].join("\n");
  const descriptors = [{ id: "report:chart", title: "가격 차트", declaration: "price" }];
  const [price] = extractCanvasItems(program, descriptors);
  expect(price).toMatchObject({ id: "report:chart", title: "가격 차트" });
  expect(price.program).toContain("root = Col(");
  expect(price.program).toContain("priceQuery = Query(");
  expect(price.program).toContain('$ticker = "AAPL"');
  expect(price.program).toContain('$instances = "[]"');
  expect(price.program).not.toContain("indicatorQuery");
  expect(price.program).not.toContain("CanvasGrid");
  const projected = projectCanvasItems(program, descriptors);
  expect(projected).toContain('price = CanvasGrid(["report:chart"], [Col(');
  expect(createParser(runtimeOpenuiSchema, OpenuiSystemPromptSpec.root).parse(projected).meta.errors).toEqual([]);
  expect(createParser(OpenuiSystemPromptSpec.schema, OpenuiSystemPromptSpec.root).parse(price.program).meta.errors).toEqual([]);
});
