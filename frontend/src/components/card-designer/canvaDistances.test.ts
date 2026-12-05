// CARD-STUDIO-CANVA lane L1 (C5): distance indicators to the nearest neighbour or card edge, front and back.
import { describe, expect, it } from "vitest";

import { gapsBetween, nearestGaps } from "./distances";
import { doc, layer, side } from "./designerFixtures.test";

describe("distance indicators", () => {
  const box = { x: 30, y: 20, w: 10, h: 10 };

  it("measures to the card edges when nothing else is near", () => {
    const gaps = nearestGaps(side([]), box);
    // Card is 85.6 x 53.98; only gaps within 20 mm are drawn: left 30, right 45.6, top 20 -> just the top.
    expect(gaps.map((gap) => [gap.axis, gap.mm])).toEqual([["y", 20]]);
  });

  it("finds the nearest facing neighbour on each of the four sides", () => {
    const layers = [layer({ id: "l", x_mm: 20, y_mm: 20, w_mm: 5, h_mm: 10 }), layer({ id: "r", x_mm: 48, y_mm: 22, w_mm: 5, h_mm: 5 }),
      layer({ id: "t", x_mm: 32, y_mm: 8, w_mm: 6, h_mm: 4 }), layer({ id: "b", x_mm: 31, y_mm: 38, w_mm: 6, h_mm: 4 })];
    const gaps = nearestGaps(side(layers), box);
    expect(gaps.map((gap) => `${gap.axis}:${gap.mm}`).sort()).toEqual(["x:5", "x:8", "y:8", "y:8"]);
  });

  it("ignores hidden layers, the excluded ones and neighbours that do not face the box", () => {
    const layers = [layer({ id: "x", x_mm: 20, y_mm: 20, w_mm: 5, h_mm: 10, hidden: true }), layer({ id: "self", x_mm: 44, y_mm: 20, w_mm: 5, h_mm: 10 }),
      layer({ id: "diag", x_mm: 20, y_mm: 40, w_mm: 5, h_mm: 5 })];
    expect(nearestGaps(side(layers), box, ["self"]).filter((gap) => gap.axis === "x")).toEqual([]);
  });

  it("drops gaps longer than the radius and zero gaps", () => {
    expect(nearestGaps(side([]), { x: 30, y: 25, w: 10, h: 4 }, [], 10)).toEqual([]);
    const touching = [layer({ id: "n", x_mm: 40, y_mm: 20, w_mm: 5, h_mm: 10 })];
    expect(nearestGaps(side(touching), box).filter((gap) => gap.axis === "x" && gap.from >= 40 && gap.to <= 45)).toEqual([]);
  });

  it("measure mode returns the horizontal and vertical gap between two boxes that face each other", () => {
    const a = { x: 10, y: 10, w: 10, h: 10 };
    expect(gapsBetween(a, { x: 25, y: 12, w: 5, h: 5 })).toEqual([{ axis: "x", from: 20, to: 25, cross: 14.5, mm: 5 }]);
    expect(gapsBetween(a, { x: 12, y: 30, w: 5, h: 5 })).toEqual([{ axis: "y", from: 20, to: 30, cross: 14.5, mm: 10 }]);
    expect(gapsBetween(a, { x: 12, y: 12, w: 2, h: 2 })).toEqual([]);
  });

  it("works the same on the back side of a two-sided document", () => {
    const back = [layer({ id: "n", x_mm: 20, y_mm: 20, w_mm: 5, h_mm: 10 })];
    const document = doc([], back);
    expect(nearestGaps(document.back, box).some((gap) => gap.axis === "x" && gap.mm === 5)).toBe(true);
    expect(nearestGaps(document.front, box).some((gap) => gap.axis === "x" && gap.mm === 5)).toBe(false);
  });
});
