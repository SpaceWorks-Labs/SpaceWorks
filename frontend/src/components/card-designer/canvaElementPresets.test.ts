// Lane L2: every element preset fits the page, stays inside the safe area, respects the layer cap and ungroups cleanly,
// on the front and on the back.
import { describe, expect, it } from "vitest";

import type { CardDocument, SideName } from "./cardTypes";
import { MAX_LAYERS, newLayer } from "./designDocument";
import { doc, layer } from "./designerFixtures.test";
import { insertPreset, PRESETS, presetContext } from "./elementPresets";
import { ungroupLayers } from "./selection";

const document = (): CardDocument => ({ ...doc([layer()], [layer()], { version: 3 }), guides: { bleed_mm: 0, safe_mm: 3, margin_mm: 0, punch_slot: null, rulers: [] } });
const SIDES: SideName[] = ["front", "back"];

describe.each(SIDES)("presets on the %s", (sideName) => {
  it.each(PRESETS.map((preset) => [preset.id] as const))("%s fits the page inside the safe area", (id) => {
    const start = document();
    const { document: next, ids } = insertPreset(start, sideName, id);
    const added = next[sideName].layers.filter((item) => ids.includes(item.id));
    expect(added.length).toBeGreaterThan(0);
    for (const item of added) {
      expect(item.x_mm).toBeGreaterThanOrEqual(3 - 0.05);
      expect(item.y_mm).toBeGreaterThanOrEqual(3 - 0.05);
      expect(item.x_mm + item.w_mm).toBeLessThanOrEqual(next[sideName].page_width_mm - 3 + 0.05);
      expect(item.y_mm + item.h_mm).toBeLessThanOrEqual(next[sideName].page_height_mm - 3 + 0.05);
    }
    expect(next[sideName].layers.length).toBe(start[sideName].layers.length + added.length);
    expect(next[sideName === "front" ? "back" : "front"]).toBe(start[sideName === "front" ? "back" : "front"]);
  });

  it("groups a multi-layer preset and ungroups it into ordinary layers", () => {
    const { document: next, ids } = insertPreset(document(), sideName, "corners");
    expect(ids).toHaveLength(4);
    const groups = new Set(next[sideName].layers.filter((item) => ids.includes(item.id)).map((item) => item.group));
    expect(groups.size).toBe(1);
    expect([...groups][0]).toBeTruthy();
    const loose = ungroupLayers(next, sideName, ids);
    expect(loose[sideName].layers.filter((item) => ids.includes(item.id)).every((item) => !item.group)).toBe(true);
  });
});

describe("presets", () => {
  it("builds each corner accent as a bracket oriented with flips", () => {
    const { document: next, ids } = insertPreset(document(), "front", "corners");
    const corners = next.front.layers.filter((item) => ids.includes(item.id));
    expect(corners.every((item) => item.shape === "bracket")).toBe(true);
    expect(corners.map((item) => [Boolean(item.flip_x), Boolean(item.flip_y)])).toEqual([[false, false], [true, false], [false, true], [true, true]]);
  });

  it("builds only ordinary layer kinds, and a single layer for the single presets", () => {
    const context = presetContext(document(), "front");
    for (const preset of PRESETS) {
      const layers = preset.build(context);
      expect(layers.every((item) => ["shape", "band", "text", "icon"].includes(item.kind)), preset.id).toBe(true);
      expect(layers.length === 1, preset.id).toBe(preset.single);
    }
  });

  it("refuses to push a side past the layer cap and leaves the document untouched", () => {
    const start = document();
    start.front = { ...start.front, layers: Array.from({ length: MAX_LAYERS - 2 }, () => layer()) };
    const result = insertPreset(start, "front", "corners");
    expect(result.ids).toEqual([]);
    expect(result.document).toBe(start);
    expect(insertPreset(start, "front", "frame").ids).toHaveLength(1);
  });

  it("honours a wider safe area", () => {
    const wide = { ...document(), guides: { ...document().guides!, safe_mm: 8 } };
    const frame = insertPreset(wide, "front", "frame");
    expect(wide.front.page_width_mm).toBeGreaterThan(0);
    const item = frame.document.front.layers.find((entry) => entry.id === frame.ids[0])!;
    expect(item.x_mm).toBe(8);
  });

  it("leaves newLayer's band and shape defaults alone", () => {
    const band = newLayer("band", document().front, "cr80-landscape");
    expect([band.x_mm, band.w_mm, band.fill]).toEqual([0, 85.6, "#006E63"]);
  });

  it("ignores an unknown preset", () => {
    const start = document();
    expect(insertPreset(start, "front", "nope").document).toBe(start);
  });
});
