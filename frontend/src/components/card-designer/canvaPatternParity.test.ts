// Lane L2: the pattern primitive list the preview draws equals the server's (golden fixture written by the real code).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { Pattern } from "./cardTypes";
import { minScaleFor, patternColour, patternPrimitives, patternStrokeMm, type PatternPrimitive } from "./patternSpec";

const fixture = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/canva_pattern_cases.json"), "utf-8")) as
  { cases: { id: string; input: { pattern: Pattern; width_mm: number; height_mm: number };
    expected: { stroke_mm: number; primitives: PatternPrimitive[] } }[] };

const numbers = (item: PatternPrimitive): number[] =>
  item.t === "dot" ? [item.x, item.y, item.r] : item.t === "line" ? [item.x1, item.y1, item.x2, item.y2] : item.points.flat();

describe("pattern primitives", () => {
  it("covers every kind in the fixture", () => {
    expect(new Set(fixture.cases.map((item) => item.input.pattern.kind))).toEqual(new Set(["dots", "lines", "grid", "crosshatch", "chevron", "waves", "hex"]));
  });
  it.each(fixture.cases.map((item) => [item.id, item] as const))("%s equals the server list within 0.002 mm", (_id, item) => {
    const got = patternPrimitives(item.input.pattern, item.input.width_mm, item.input.height_mm);
    expect(got.length).toBe(item.expected.primitives.length);
    got.forEach((primitive, index) => {
      const want = item.expected.primitives[index];
      expect(primitive.t).toBe(want.t);
      if (want.t === "path" && primitive.t === "path") expect(primitive.closed).toBe(want.closed);
      const [a, b] = [numbers(primitive), numbers(want)];
      expect(a.length).toBe(b.length);
      a.forEach((value, at) => expect(Math.abs(value - b[at])).toBeLessThanOrEqual(0.002));
    });
    expect(patternStrokeMm(item.input.pattern)).toBeCloseTo(item.expected.stroke_mm, 3);
  });
});

describe("pattern helpers", () => {
  it("keeps the spacing above the server's primitive budget for the area", () => {
    expect(minScaleFor(85.6, 53.98)).toBe(1.5);
    expect(minScaleFor(200, 200)).toBeGreaterThan(2.5);
    expect(minScaleFor(200, 200) ** 2 * 6000).toBeGreaterThanOrEqual(200 * 200);
  });
  it("prints black or white on a one-colour card", () => {
    const pattern: Pattern = { kind: "dots", colour: "#006E63", scale_mm: 4 };
    expect(patternColour(pattern, false)).toBe("#006E63");
    expect(patternColour(pattern, true)).toBe("#000000");
    expect(patternColour({ ...pattern, colour: "#FFF4E8" }, true)).toBe("#FFFFFF");
  });
});
