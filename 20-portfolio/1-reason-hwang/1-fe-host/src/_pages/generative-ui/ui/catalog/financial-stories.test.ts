import { describe, expect, it } from "vitest";
import { createParser } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec as spec } from "@/shared/config";
import { chartIndicators, financialSnapshotSchema } from "@/shared/ui/intelligent-ui-data";
import { financialStories } from "./financial-stories";
import libraryStories from "./stories.json";

describe("financial chart showcases", () => {
  it("parses the Library Explorer plot examples", () => {
    const examples = libraryStories.find(item => item.name === "FinancialChartPlot")?.examples ?? [];
    expect(examples).toHaveLength(3);
    for (const { code } of examples) {
      expect(code).toContain("FinancialChartPlot(");
      const parsed = createParser(spec.schema, spec.root).parse(code);
      expect(parsed.root).toBeTruthy();
      expect(parsed.meta.errors).toEqual([]);
      expect(parsed.meta.unresolved).toEqual([]);
    }
  });

  it("uses valid snapshots and OpenUI programs for every chart combination", () => {
    expect(financialStories).toHaveLength(8);
    const expected = [[], ["SMA"], ["RSI"], ["MACD"], ["SMA", "RSI", "MACD"]];
    financialStories.forEach((story, index) => {
      const code = story.examples[0].code;
      expect(code).toContain("FinancialChartPlot(snapshot)");
      const raw = code.slice("snapshot = ".length, code.indexOf(";\nroot"));
      const snapshot = financialSnapshotSchema.parse(JSON.parse(raw));
      if (index < 5) expect(chartIndicators(snapshot).map(indicator => indicator.name)).toEqual(expected[index]);
      else expect(snapshot.schemaVersion).toBe(2);
      const parsed = createParser(spec.schema, spec.root).parse(code);
      expect(parsed.root).toBeTruthy();
      expect(parsed.meta.errors).toEqual([]);
      expect(parsed.meta.unresolved).toEqual([]);
    });
  });
});
