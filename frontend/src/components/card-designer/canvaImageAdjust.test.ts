// Image adjustments (lane L3): the preview's CSS filter string (order and values) and the explicit-matrix pixel twin, held to the
// server's numeric tolerance fixture (fixtures/image_adjust.json, +-2/255 per channel).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { ImageAdjust } from "./cardTypes";
import { adjustFilter, adjustPixel, hasAdjust, withAdjust } from "./imageAdjust";

const fixture = JSON.parse(readFileSync(resolve(__dirname, "../../../../backend/apps/card_designs/fixtures/image_adjust.json"), "utf-8")) as {
  tolerance: number; cases: { id: string; adjust: ImageAdjust; pixels: number[][]; expected: number[][] }[];
  css: { adjust: ImageAdjust; px_per_mm: number; filter: string }[];
};

describe("image adjust CSS filter", () => {
  it("writes the functions in CSS order with the server's values", () => {
    for (const item of fixture.css) expect(adjustFilter(item.adjust, item.px_per_mm) ?? "").toBe(item.filter);
  });
  it("orders brightness, contrast, saturate, blur whatever order the keys were set in", () => {
    expect(adjustFilter({ blur_mm: 1, saturation_pct: 50, contrast_pct: 120, brightness_pct: 90 }, 4))
      .toBe("brightness(0.9) contrast(1.2) saturate(0.5) blur(4px)");
  });
  it("converts blur millimetres to pixels with the layer scale", () => {
    expect(adjustFilter({ blur_mm: 0.5 }, 11.81)).toBe("blur(5.905px)");
  });
  it("omits defaults and returns undefined for nothing", () => {
    expect(adjustFilter({ brightness_pct: 100, contrast_pct: 100 }, 3)).toBeUndefined();
    expect(adjustFilter(null, 3)).toBeUndefined();
    expect(adjustFilter({}, 3)).toBeUndefined();
  });
});

describe("image adjust pixels", () => {
  it("is within the fixture's tolerance of the server for every case and pixel", () => {
    expect(fixture.tolerance).toBe(2);
    for (const item of fixture.cases) {
      item.pixels.forEach((pixel, index) => {
        const got = adjustPixel([pixel[0], pixel[1], pixel[2]], item.adjust);
        got.forEach((value, channel) => expect(Math.abs(value - item.expected[index][channel]), `${item.id} px ${index} ch ${channel}`).toBeLessThanOrEqual(fixture.tolerance));
      });
    }
  });
  it("saturation 0 gives the CSS luminance grey", () => {
    const [r, g, b] = adjustPixel([200, 40, 40], { saturation_pct: 0 });
    expect(r).toBe(g); expect(g).toBe(b);
    expect(Math.abs(r - (0.213 * 200 + 0.715 * 40 + 0.072 * 40))).toBeLessThanOrEqual(1);
  });
  it("applies brightness before contrast", () => {
    const both = adjustPixel([160, 90, 40], { brightness_pct: 170, contrast_pct: 60 });
    const swapped = [160, 90, 40].map((value) => Math.round(Math.min(1, 1.7 * Math.min(1, Math.max(0, 0.6 * (value / 255 - 0.5) + 0.5))) * 255));
    expect(both).not.toEqual(swapped);
  });
});

describe("sparse adjust objects", () => {
  it("drops a key at its default and an empty object", () => {
    expect(withAdjust(null, "brightness_pct", 120)).toEqual({ brightness_pct: 120 });
    expect(withAdjust({ brightness_pct: 120 }, "brightness_pct", 100)).toBeNull();
    expect(withAdjust({ brightness_pct: 120, blur_mm: 1 }, "blur_mm", 0)).toEqual({ brightness_pct: 120 });
  });
  it("tells an identity adjust from a real one", () => {
    expect(hasAdjust(null)).toBe(false);
    expect(hasAdjust({})).toBe(false);
    expect(hasAdjust({ saturation_pct: 100 })).toBe(false);
    expect(hasAdjust({ saturation_pct: 0 })).toBe(true);
  });
});
