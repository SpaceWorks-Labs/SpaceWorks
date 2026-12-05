// Curved text (lane L3): the TS plan equals the server's golden plans within 0.01 mm, the geometry behaves, and
// non-Latin text is not curvable.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { PT_TO_MM } from "./cardGeometry";
import { curvePlan, glyphClusters, isCurvable, type CurveInput, type CurvePlan } from "./curvePlan";

const fixture = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/curve_plan.json"), "utf-8")) as
  { cases: { id: string; input: CurveInput; expected: CurvePlan }[] };
const TOLERANCE_PT = 0.01 / PT_TO_MM;  // 0.01 mm, in the plan's points

describe("curve plan", () => {
  it("equals every golden server plan within 0.01 mm", () => {
    expect(fixture.cases.length).toBeGreaterThanOrEqual(8);
    for (const { id, input, expected } of fixture.cases) {
      const plan = curvePlan(input);
      expect(plan.glyphs.length, id).toBe(expected.glyphs.length);
      expect(Math.abs(plan.size - expected.size), id).toBeLessThan(1e-6);
      expect(Math.abs(plan.radius - expected.radius), id).toBeLessThan(TOLERANCE_PT);
      expected.glyphs.forEach((glyph, index) => {
        const got = plan.glyphs[index];
        expect(got.text).toBe(glyph.text);
        for (const key of ["x", "y", "w"] as const) expect(Math.abs(got[key] - glyph[key]), `${id} ${index} ${key}`).toBeLessThan(TOLERANCE_PT);
        expect(Math.abs(got.rot - glyph.rot), `${id} ${index} rot`).toBeLessThan(0.01);
      });
    }
  });
  const base: CurveInput = { glyphs: [..."SPACE WORKS"], units: Array(11).fill(0.6), sweep_deg: 120, size: 14, tracking: 0,
    align: "center", valign: "top", box_w: 200, box_h: 120, shrink: true };
  it("arches up for a positive sweep and smiles for a negative one", () => {
    const up = curvePlan(base), down = curvePlan({ ...base, sweep_deg: -120 });
    const middle = (plan: CurvePlan) => plan.glyphs.reduce((best, glyph) => (Math.abs(glyph.x - 100) < Math.abs(best.x - 100) ? glyph : best));
    expect(middle(up).y).toBeLessThan(up.glyphs[0].y);
    expect(middle(down).y).toBeGreaterThan(down.glyphs[0].y);
    expect(up.glyphs[0].rot).toBeLessThan(0);
    expect(down.glyphs[0].rot).toBeGreaterThan(0);
  });
  it("sets the radius from the text width and the sweep", () => {
    const plan = curvePlan({ ...base, sweep_deg: 90, tracking: 1 });
    expect(plan.radius).toBeCloseTo((11 * 0.6 * 14 + 10) / (Math.PI / 2), 2);
  });
  it("shrinks to the box (never below 6 pt) and stops when told not to", () => {
    const long = { ...base, glyphs: [..."A VERY LONG CARD HEADING"], units: Array(24).fill(0.6), size: 20, box_w: 110, box_h: 70, sweep_deg: 100 };
    const tight = curvePlan(long);
    expect(tight.size).toBeLessThan(20);
    expect(tight.width).toBeLessThanOrEqual(110.01);
    expect(curvePlan({ ...long, shrink: false }).size).toBe(20);
    expect(curvePlan({ ...long, box_w: 20, box_h: 10 }).size).toBe(6);
  });
  it("returns no glyphs for a flat sweep or no text", () => {
    expect(curvePlan({ ...base, sweep_deg: 0 }).glyphs).toEqual([]);
    expect(curvePlan({ ...base, glyphs: [], units: [] }).glyphs).toEqual([]);
  });
  it("accepts Latin and Latin-extended text and refuses other scripts", () => {
    expect(isCurvable("Émilie Østergaard Łódź")).toBe(true);
    expect(isCurvable("مرحبا")).toBe(false);
    expect(isCurvable("നമസ്കാരം")).toBe(false);
  });
  it("keeps a letter with its combining mark as one glyph", () => {
    expect(glyphClusters("éa")).toHaveLength(2);
  });
});
