// Text style presets (lane L3): the card fonts, brand fonts overriding the heading and body slots, sizes that scale with the card.
import { describe, expect, it } from "vitest";

import { STUDIO_FONTS } from "./studioFonts";
import { presetLayer, presetPatch, REFERENCE_SIDE_MM, TEXT_PRESETS, type PresetContext } from "./textPresets";

const card: PresetContext = { pageWidthMm: 85.6, pageHeightMm: REFERENCE_SIDE_MM };
const side = { page_width_mm: 85.6, page_height_mm: REFERENCE_SIDE_MM, background: { kind: "colour", colour: "#FFFFFF" } as const, layers: [] };

describe("text presets", () => {
  it("offers the eight styles", () => {
    expect(TEXT_PRESETS().map((preset) => preset.id)).toEqual(["display", "heading", "subheading", "body", "caption", "label", "accent", "number"]);
  });
  it("uses only card fonts, with a weight each family ships", () => {
    for (const { id } of TEXT_PRESETS()) {
      const patch = presetPatch(id, card);
      const font = STUDIO_FONTS.find((item) => item.family === patch.font_family);
      expect(font, id).toBeTruthy();
      expect(font!.weights, id).toContain(patch.font_weight);
    }
  });
  it("sets case: Display and Label are capitals, Body is as typed", () => {
    expect(presetPatch("display", card).text_case).toBe("upper");
    expect(presetPatch("label", card).text_case).toBe("upper");
    expect(presetPatch("body", card).text_case).toBeUndefined();
  });
  it("scales size and tracking with the card's short side", () => {
    const big = presetPatch("heading", { pageWidthMm: 210, pageHeightMm: 148 });
    const small = presetPatch("heading", card);
    expect(big.font_size_pt! / small.font_size_pt!).toBeCloseTo(148 / REFERENCE_SIDE_MM, 0);
    expect(small.font_size_pt).toBe(14);
    expect(presetPatch("display", { pageWidthMm: 400, pageHeightMm: 400 }).font_size_pt).toBeLessThanOrEqual(200);
    expect(presetPatch("caption", { pageWidthMm: 20, pageHeightMm: 20 }).font_size_pt).toBeGreaterThanOrEqual(6);
  });
  it("keeps a portrait card in proportion to its width, not its height", () => {
    expect(presetPatch("heading", { pageWidthMm: 53.98, pageHeightMm: 85.6 }).font_size_pt).toBe(14);
  });
  it("lets the brand fonts override the heading and body slots only", () => {
    const brand = { heading_font: "Unbounded", body_font: "DM Serif Display" };
    expect(presetPatch("heading", { ...card, brand }).font_family).toBe("Unbounded");
    expect(presetPatch("display", { ...card, brand }).font_family).toBe("Unbounded");
    expect(presetPatch("body", { ...card, brand }).font_family).toBe("DM Serif Display");
    expect(presetPatch("accent", { ...card, brand }).font_family).toBe("Pacifico");
    expect(presetPatch("number", { ...card, brand }).font_family).toBe("Unbounded");
  });
  it("uses weight 400 for a brand font outside the studio list, whose weights are unknown", () => {
    const patch = presetPatch("heading", { ...card, brand: { heading_font: "Lora", body_font: undefined } });
    expect(patch.font_family).toBe("Lora");
    expect(patch.font_weight).toBe(400);
  });
  it("snaps a brand font's weight to one it ships", () => {
    expect(presetPatch("heading", { ...card, brand: { heading_font: "Bebas Neue" } }).font_weight).toBe(400);
  });
  it("builds a centred text layer sized to its text", () => {
    const layer = presetLayer("heading", side, "cr80-landscape");
    expect(layer.kind).toBe("text");
    expect(layer.font_family).toBe("Unbounded");
    expect(layer.x_mm! + layer.w_mm / 2).toBeCloseTo(85.6 / 2, 0);
    expect(layer.h_mm).toBeGreaterThan(4);
  });
});
