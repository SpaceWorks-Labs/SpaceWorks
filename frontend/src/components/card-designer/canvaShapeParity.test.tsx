// Lane L2: arrowhead, dash, bracket and ring geometry equals the server's (golden fixture), and the shape view draws them,
// patterns included, on a shape and a band.
import { render } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { layer, side } from "./designerFixtures.test";
import { SideBackground } from "./SideBackground";
import { ShapeInspector } from "./ShapeInspector";
import { bracketPoints, dashPattern, lineGeometry, ringGeometry } from "./studioMath";
import { ShapeSvg, usesSvgShape } from "./layerViewsShape";

type Case = { id: string; kind: string; input: Record<string, number | string | null>; expected: Record<string, unknown> };
const cases = (JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/canva_shape_cases.json"), "utf-8")) as { cases: Case[] }).cases;
const close = (a: number[], b: number[]) => { expect(a.length).toBe(b.length); a.forEach((value, index) => expect(Math.abs(value - b[index])).toBeLessThanOrEqual(0.0011)); };

describe("shape geometry twin", () => {
  it.each(cases.map((item) => [item.id, item] as const))("%s", (_id, item) => {
    const { width_mm: w, height_mm: h, stroke_mm: s } = item.input as Record<string, number>;
    if (item.kind === "line") {
      const got = lineGeometry(w, h, s, item.input.arrow as "start" | "end" | "both" | null);
      const want = item.expected as { line: number[]; heads: number[][][] };
      close(got.line, want.line);
      expect(got.heads.length).toBe(want.heads.length);
      got.heads.forEach((head, index) => close(head.flat(), want.heads[index].flat()));
    } else if (item.kind === "dash") {
      const got = dashPattern(item.input.dash as "dashed" | "dotted" | null, item.input.stroke_mm as number);
      expect(got).toEqual(item.expected);
    } else if (item.kind === "bracket") close(bracketPoints(w, h, s).flat(), (item.expected.points as number[][]).flat());
    else {
      const got = ringGeometry(w, h, s), want = item.expected as { cx: number; cy: number; r: number };
      close([got.cx, got.cy, got.r], [want.cx, want.cy, want.r]);
    }
  });
});

const svg = (extra: Parameters<typeof layer>[0]) => render(<ShapeSvg layer={layer({ w_mm: 30, h_mm: 20, ...extra })} px={4} mono={false} />).container;

describe("shape view", () => {
  it("draws a line with a dash array and arrowheads", () => {
    const container = svg({ shape: "line", fill: null, stroke: "#142C2A", stroke_mm: 1, arrow: "both", dash: "dashed" });
    expect(container.querySelector("line")?.getAttribute("stroke-dasharray")).toBe("3 2");
    expect(container.querySelectorAll("polygon").length).toBe(2);
  });
  it("draws a bracket as a polyline and a ring as an unfilled circle", () => {
    expect(svg({ shape: "bracket", fill: null, stroke: "#142C2A", stroke_mm: 0.8 }).querySelector("polyline")?.getAttribute("fill")).toBe("none");
    const ring = svg({ shape: "ring", fill: null, stroke: "#142C2A", stroke_mm: 1, w_mm: 20, h_mm: 20 }).querySelector("circle");
    expect(ring?.getAttribute("r")).toBe("9.5");
  });
  it("flips a bracket with the shape's own flip group", () => {
    expect(svg({ shape: "bracket", fill: null, stroke: "#142C2A", flip_x: true }).querySelector("g")?.getAttribute("transform")).toContain("scale(-1 1)");
  });
  it("draws a pattern clipped to the shape, for a shape and for a band", () => {
    const shape = svg({ shape: "circle", fill: "#FFFFFF", pattern: { kind: "dots", colour: "#006E63", scale_mm: 4 } });
    expect(shape.querySelector("clipPath")).not.toBeNull();
    expect(shape.querySelector("[data-pattern='dots']")?.getAttribute("clip-path")).toMatch(/^url\(#/);
    const band = svg({ kind: "band", shape: undefined, fill: "#006E63", pattern: { kind: "lines", colour: "#FFFFFF", scale_mm: 3 } });
    expect(band.querySelectorAll("[data-pattern='lines'] line").length).toBeGreaterThan(3);
  });
  it("routes the new features to the SVG drawing", () => {
    expect(usesSvgShape(layer({ shape: "rect" }))).toBe(false);
    for (const extra of [{ shape: "ring" as const }, { shape: "bracket" as const }, { pattern: { kind: "grid" as const, colour: "#000000", scale_mm: 4 } },
      { shape: "line" as const, arrow: "end" as const }, { shape: "line" as const, dash: "dotted" as const }]) expect(usesSvgShape(layer(extra))).toBe(true);
  });
  it("offers the corner accent and the ring in the shape inspector, and the line options for a line", () => {
    const { container, getByLabelText } = render(<ShapeInspector layer={layer({ shape: "line", fill: null, stroke: "#142C2A" })} disabled={false} onChange={() => undefined} />);
    expect(getByLabelText("Line style")).toBeTruthy();
    expect(container.textContent).toContain("Corner accent");
  });
});

describe("side background", () => {
  const imageSide = (extra: object) => ({ ...side([]), background: { kind: "image" as const, asset_id: "a", fit: "cover" as const, dim_pct: 0, ...extra } });
  it.each(["front", "back"])("applies the background image's adjustments and blur on the %s", () => {
    const { container } = render(<SideBackground side={imageSide({ adjust: { brightness_pct: 50, blur_mm: 1 }, blur_mm: 2 })} mono={false} imageUrl="x.png" px={4} />);
    expect(container.querySelector("img")?.style.filter).toBe("brightness(0.5) blur(4px) blur(8px)");
  });
  it("draws a side pattern above the overlay, in colour or one-colour", () => {
    const patterned = { ...side([]), pattern: { kind: "dots" as const, colour: "#006E63", scale_mm: 4 } };
    expect(render(<SideBackground side={patterned} mono={false} imageUrl={null} px={4} />).container.querySelectorAll("circle").length).toBeGreaterThan(10);
    expect(render(<SideBackground side={patterned} mono imageUrl={null} px={4} />).container.querySelector("circle")?.getAttribute("fill")).toBe("#000000");
  });
});
