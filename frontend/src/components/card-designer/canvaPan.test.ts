// CARD-STUDIO-CANVA lane L1 (C19): pan gestures and zoom toward the cursor (the maths that panning.ts and usePanZoom share).
import { describe, expect, it } from "vitest";

import { isPanPress, panScroll, scrollForAnchor, zoomAnchor } from "./panning";

describe("pan and zoom maths", () => {
  it("a press pans with the middle button, Space held or the Hand tool, and a plain left press does not", () => {
    expect(isPanPress({ button: 1 }, { spaceHeld: false, handTool: false })).toBe(true);
    expect(isPanPress({ button: 0 }, { spaceHeld: true, handTool: false })).toBe(true);
    expect(isPanPress({ button: 0 }, { spaceHeld: false, handTool: true })).toBe(true);
    expect(isPanPress({ button: 0 }, { spaceHeld: false, handTool: false })).toBe(false);
  });

  it("dragging moves the content with the pointer, clamped to the scrollable range", () => {
    expect(panScroll({ left: 100, top: 50 }, { x: 200, y: 200 }, { x: 150, y: 220 })).toEqual({ left: 150, top: 30 });
    expect(panScroll({ left: 10, top: 10 }, { x: 0, y: 0 }, { x: 100, y: 100 })).toEqual({ left: 0, top: 0 });
    expect(panScroll({ left: 10, top: 10 }, { x: 100, y: 100 }, { x: 0, y: 0 }, { left: 60, top: 40 })).toEqual({ left: 60, top: 40 });
  });

  it("zooming keeps the millimetre under the pointer under the pointer", () => {
    const viewport = { left: 0, top: 0 };
    // Before: surface at left 20 (scroll 0), 4 px per mm; the pointer is at x = 220 -> mm 50.
    const anchor = zoomAnchor({ x: 220, y: 100 }, { left: 20, top: 20 }, viewport, 4);
    expect(anchor.mmX).toBeCloseTo(50);
    expect(anchor.mmY).toBeCloseTo(20);
    // After doubling to 8 px per mm with scroll 0 the surface still starts at 20, so mm 50 would be at x 420.
    const scroll = scrollForAnchor(anchor, { left: 20, top: 20 }, viewport, { left: 0, top: 0 }, 8);
    expect(scroll.left).toBeCloseTo(200); // 420 - 220
    expect(scroll.top).toBeCloseTo(80);   // (20 + 20 * 8) - 100
  });

  it("never scrolls to a negative offset", () => {
    const anchor = zoomAnchor({ x: 30, y: 30 }, { left: 20, top: 20 }, { left: 0, top: 0 }, 4);
    expect(scrollForAnchor(anchor, { left: 20, top: 20 }, { left: 0, top: 0 }, { left: 0, top: 0 }, 2)).toEqual({ left: 0, top: 0 });
  });
});
