import { createParser } from "@openuidev/lang-core";
import { describe, expect, it } from "vitest";
import { OpenuiSystemPromptSpec as spec } from "@/shared/config";
import { bg, color, fg, onColor, svgPaint } from "./style";

describe("OpenUI Color", () => {
  it.each([
    "Box([], null, null, null", "Pressable([], null, null, null",
    'Title("Title", null', 'Text("Text", null', 'Caption("Caption"', 'Icon("star", null',
  ])("restricts %s to palette tokens", prefix => {
    const errors = (value: string) => createParser(spec.schema, spec.root)
      .parse(`root = ${prefix}, "${value}")`).meta.errors;
    expect(errors("info")).toEqual([]);
    expect(errors("chart1")).toEqual([]);
    expect(errors("#d9c9b0")).not.toEqual([]);
  });

  it("resolves every enum value and keeps status tints distinct", () => {
    for (const token of color.options) {
      expect(fg(token)).toBeTruthy();
      expect(bg(token)).toBeTruthy();
    }
    expect(fg("info")).toBe("var(--iui-info)");
    expect(bg("info")).toBe("var(--iui-info-soft)");
  });

  it.each(["#d9c9b0", "red", "rgb(1,2,3)", "var(--chart-1)", "unknown"])("ignores dynamic %s", value => {
    expect(fg(value)).toBeUndefined();
    expect(bg(value)).toBeUndefined();
    expect(onColor(value)).toEqual({});
  });

  it("keeps SVG paint independent", () => {
    const result = createParser(spec.schema, spec.root)
      .parse('root = Svg([Circle(5, 5, 4, "#abcdef", "red")], "0 0 10 10")');
    expect(result.meta.errors).toEqual([]);
    expect(svgPaint("#abcdef")).toBe("#abcdef");
    expect(svgPaint("url(example)")).toBeUndefined();
  });
});
