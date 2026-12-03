import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Layer, LayerDocument } from "../layout";
import { DesignCanvas } from "./DesignCanvas";
import { compatTextValue, fitCompat, PT_MM } from "./geometry";

vi.mock("../../../../components/card-designer/textFit", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../components/card-designer/textFit")>(),
  canvasMeasure: () => (text: string, size: number) => [...text].length * 0.5 * size,
}));

type Case = {
  id: string; layout: LayerDocument; values: Record<string, string>;
  expected: { text_plan: { id: string; size_pt: number; leading_pt: number; first_baseline_from_top_mm: number; lines: string[] }[] };
};
const { cases } = JSON.parse(readFileSync(resolve(__dirname,
  "../../../../../../backend/apps/card_designs/fixtures/certificate_compat_cases.json"), "utf8")) as { cases: Case[] };

const layer: Layer = { id: "text", type: "text", order: 0, x_mm: 0, y_mm: 0, width_mm: 100 * PT_MM, height_mm: 8 * PT_MM,
  rotation: 0, font_size_pt: 11, line_height: 1.3, text: "An event" };
const measure = (text: string, size: number) => [...text].length * size * 0.5;

describe("stored certificate text geometry", () => {
  for (const item of cases) {
    it(item.id, () => {
      const values = { ...item.values, eventDate: item.values.event_date, issueDate: item.values.issue_date,
        crewRole: item.values.role, certificate_id: item.values.serial };
      for (const expected of item.expected.text_plan) {
        const layer = item.layout.layers.find((row) => row.id === expected.id)!;
        expect(layer).toBeDefined();
        // Use controlled widths in jsdom. At 0.43 em per character the tight role box
        // needs the same half-point step as the real font in the server fixture.
        const plan = fitCompat(compatTextValue(layer, values), layer,
          (text, size) => [...text].length * 0.43 * size + Math.max(0, [...text].length - 1) * (layer.tracking_pt ?? 0));
        expect(plan.error).toBeUndefined();
        expect(plan.lines).toEqual(expected.lines);
        expect(plan.sizePt).toBe(expected.size_pt);
        expect(plan.leadingPt).toBeCloseTo(expected.leading_pt, 6);
        expect(plan.firstBaselineMm).toBeCloseTo(expected.first_baseline_from_top_mm, 2);
      }
    });
  }

  it("reaches the six-point floor and refuses overflow or an overlong merge", () => {
    expect(fitCompat("An event", layer, measure)).toMatchObject({ sizePt: 6, lines: ["An event"],
      firstBaselineMm: 6 * PT_MM });
    expect(fitCompat("An event", { ...layer, shrink_to_fit: false }, measure)).toEqual({ error: "overflow" });
    expect(fitCompat("W", { ...layer, width_mm: 2 * PT_MM }, measure)).toEqual({ error: "overflow" });
    expect(fitCompat("a\nb", layer, measure)).toEqual({ error: "overflow" });
    expect(fitCompat("a".repeat(1001), layer, measure)).toEqual({ error: "too_long" });
  });

  it("shows the refusal and keeps the layer selectable", () => {
    const noop = () => {};
    const overflow = { ...layer, width_mm: 2 * PT_MM, text: "W" };
    const { getByRole, container } = render(createElement(DesignCanvas, { document: { version: 2, page_width_mm: 210, page_height_mm: 297,
      layers: [overflow] }, zoom: 1, selectedId: overflow.id, onSelect: noop, onBegin: noop, onLive: noop, onChange: noop,
    onDelete: noop, onDuplicate: noop }));
    expect(getByRole("status").textContent).toContain("Text does not fit at a legible size. Enlarge its box.");
    expect(getByRole("button").getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelector("svg text")).toBeNull();
  });
});
