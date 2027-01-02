// Card Studio: the per-side pattern budget twin (RC-1). 60 card-sized dot patterns on a side is refused; a few are fine.
import { describe, expect, it } from "vitest";

import { doc, layer } from "./designerFixtures.test";
import { MAX_SIDE_PATTERN_PRIMITIVES, patternBudgetCheck, sidePatternPrimitives } from "./preflightPattern";

const dots = { kind: "dots" as const, colour: "#006E63", scale_mm: 1.5 };
const patterned = (id: string) => layer({ id, kind: "shape", shape: "rect", x_mm: 0, y_mm: 0, w_mm: 53.9, h_mm: 85.5, pattern: dots });

describe("the pattern budget per side", () => {
  it("is quiet for a few patterned layers", () => {
    expect(patternBudgetCheck(doc([patterned("a"), patterned("b")]))).toEqual([]);
  });
  it("flags a side whose patterns together pass the budget, and names the face", () => {
    const many = Array.from({ length: 12 }, (_, index) => patterned(`p${index}`));
    expect(sidePatternPrimitives(doc(many).front)).toBeGreaterThan(MAX_SIDE_PATTERN_PRIMITIVES);
    const issues = patternBudgetCheck(doc(many));
    expect(issues).toHaveLength(1);
    expect([issues[0].side, issues[0].severity]).toEqual(["front", "error"]);
  });
});
