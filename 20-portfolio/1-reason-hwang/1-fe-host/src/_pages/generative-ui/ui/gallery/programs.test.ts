import { createParser } from "@openuidev/lang-core";
import { describe, expect, it } from "vitest";
import { OpenuiSystemPromptSpec as spec } from "@/shared/config";
import { exampleDashboard, exampleShoppingList, exampleSteps, exampleTrip } from "./prompt-examples";
import { compositionPrograms } from "./composition-programs";
import { programs } from "./programs";
import { toolPrograms } from "./tool-programs";
import { canvasBlockExamples } from "../canvas-block-examples";
import { financialShowcases } from "../financial-examples";
import { demoTools } from "./demo-data";

const all = [...compositionPrograms, ...toolPrograms, ...programs,
  { id: "example-list", code: exampleShoppingList },
  { id: "example-trip", code: exampleTrip },
  { id: "example-steps", code: exampleSteps },
  { id: "example-dashboard", code: exampleDashboard },
];

describe("migrated gallery", () => {
  it("preserves all original examples with unique anchors", () => {
    expect(all).toHaveLength(45);
    const galleryExamples = [...all, ...canvasBlockExamples, ...financialShowcases];
    expect(canvasBlockExamples).toHaveLength(15);
    expect(financialShowcases).toHaveLength(8);
    expect(new Set(galleryExamples.map(program => program.id)).size).toBe(galleryExamples.length);
  });
  it.each([...all, ...canvasBlockExamples, ...financialShowcases])("parses $id against the host library", ({ code }) => {
    const result = createParser(spec.schema, spec.root).parse(code);
    expect(result.root).not.toBeNull();
    expect(result.meta.errors.map(error => error.message)).toEqual([]);
    expect(result.meta.unresolved).toEqual([]);
    expect(result.meta.orphaned).toEqual([]);
  });
  it("still parses saved DeskData programs using the compatibility alias", () => {
    const result = createParser(spec.schema, spec.root).parse('root = Col([DeskData("sec", {rows:[]})])');
    expect(result.root).not.toBeNull();
    expect(result.meta.errors).toEqual([]);
  });
  it("provides local data for all dashboard queries", async () => {
    for (const name of ["get_orders", "get_tickets", "get_traffic"]) {
      const data = await demoTools[name]({ days: 7 });
      expect(data).toHaveProperty("rows");
    }
  });
});
