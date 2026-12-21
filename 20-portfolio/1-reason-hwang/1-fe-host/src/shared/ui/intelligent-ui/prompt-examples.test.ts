import { describe, expect, it } from "vitest";
import { createParser } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec as spec, savedOpenuiSchema } from "@/shared/config";
import { svgPaletteExamples } from "./svg-examples";
import { financialPromptExamples } from "./components/financial/prompt-examples";
import { researchCanvasPromptExamples } from "./research-canvas-examples";

describe("shared catalog composition examples", () => {
  it("accepts retired finance constructors only when reading a saved program", () => {
    const program = [
      'root = Col([FinancialChart(chart),FinancialChartSummary(chart,"key"),FinancialChartMetadata(chart),IndicatorControls($instances,catalog)])',
      'chart = {bars:[]}',
      'catalog = {schemaVersion:2,catalogVersion:"fixture",maxInstances:40,maxVisiblePanels:4,defaultInstances:[],indicators:[]}',
      '$instances = "[]"',
    ].join("\n");
    expect(createParser(savedOpenuiSchema, spec.root).parse(program).meta.errors).toEqual([]);
    expect(createParser(spec.schema, spec.root).parse(program).meta.errors.map(error => error.component)).toEqual([
      "FinancialChart", "FinancialChartSummary", "FinancialChartMetadata",
    ]);
  });

  it("accepts a legacy CanvasItem only in the saved program schema", () => {
    const program = 'root = Col([CanvasItem("analysis:1", "분석", [Card([Text("분석 내용")])])])';
    expect(createParser(savedOpenuiSchema, spec.root).parse(program).meta.errors).toEqual([]);
    expect(createParser(spec.schema, spec.root).parse(program).meta.errors.map(error => error.component)).toContain("CanvasItem");
  });

  it("rejects the removed container constructors in new and saved programs", () => {
    const program = 'root = Col([Disclosure("근거", []), QueryPanel([], Action([]))])';
    for (const schema of [spec.schema, savedOpenuiSchema]) {
      const parsed = createParser(schema, spec.root).parse(program);
      expect(parsed.meta.errors.map(error => error.component)).toEqual(["Disclosure", "QueryPanel"]);
    }
  });

  it.each([...financialPromptExamples, ...researchCanvasPromptExamples, ...svgPaletteExamples.map(example => example.code)])("parses a complete example %#", program => {
    const parsed = createParser(spec.schema, spec.root).parse(program);
    expect(parsed.meta.errors).toEqual([]);
    expect(parsed.meta.unresolved).toEqual([]);
    expect(parsed.meta.incomplete).toBe(false);
    expect(parsed.root).toBeTruthy();
  });
});
