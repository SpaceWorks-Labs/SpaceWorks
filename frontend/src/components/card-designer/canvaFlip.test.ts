// CARD-STUDIO-CANVA lane L1 (C15): mirror maths, text/QR/barcode never flip, rotation negation, both sides.
import { describe, expect, it } from "vitest";

import { canFlip, flipPatches, flipSelection } from "./flip";
import { doc, layer } from "./designerFixtures.test";

describe("flip", () => {
  it("mirrors one image in place: only the flip flag changes", () => {
    const image = layer({ id: "i", kind: "image", x_mm: 10, y_mm: 5, w_mm: 20, h_mm: 10 });
    expect(flipPatches([image], "horizontal")).toEqual({ i: { x_mm: 10, flip_x: true } });
    expect(flipPatches([{ ...image, flip_x: true }], "horizontal").i.flip_x).toBe(false);
    expect(flipPatches([image], "vertical")).toEqual({ i: { y_mm: 5, flip_y: true } });
  });

  it("mirrors a multi-selection about its joint bounds and negates rotation", () => {
    const a = layer({ id: "a", kind: "shape", x_mm: 10, y_mm: 0, w_mm: 10, h_mm: 10, rotation: 30 });
    const b = layer({ id: "b", kind: "photo", x_mm: 40, y_mm: 0, w_mm: 10, h_mm: 10 });
    const patches = flipPatches([a, b], "horizontal");
    expect(patches.a).toMatchObject({ x_mm: 40, rotation: 330, flip_x: true });
    expect(patches.b).toMatchObject({ x_mm: 10, flip_x: true });
    expect(patches.b.rotation).toBeUndefined();
  });

  it("text, QR codes and barcodes move but are never mirrored", () => {
    const kinds = ["text", "data_field", "desk_qr", "verify_qr", "barcode"] as const;
    for (const kind of kinds) expect(canFlip(layer({ kind }))).toBe(false);
    const text = layer({ id: "t", kind: "text", x_mm: 10, w_mm: 10 });
    const shape = layer({ id: "s", kind: "shape", x_mm: 30, w_mm: 10 });
    const patches = flipPatches([text, shape], "horizontal");
    expect(patches.t).toEqual({ x_mm: 30 });
    expect("flip_x" in patches.t).toBe(false);
    expect(patches.s.x_mm).toBe(10);
  });

  it("an icon only has flip_x, so a top-to-bottom mirror is a left-to-right mirror turned half a circle", () => {
    const patches = flipPatches([layer({ id: "ic", kind: "icon", y_mm: 5, h_mm: 10, rotation: 30 })], "vertical");
    expect(patches.ic).toEqual({ y_mm: 5, flip_x: true, rotation: 150 });
    expect("flip_y" in patches.ic).toBe(false);
  });

  it("leaves locked and hidden layers alone", () => {
    const patches = flipPatches([layer({ id: "l", locked: true }), layer({ id: "h", hidden: true }), layer({ id: "ok", x_mm: 5, w_mm: 10 })], "horizontal");
    expect(Object.keys(patches)).toEqual(["ok"]);
  });

  it("flips on the back side too, and twice is the identity", () => {
    const back = [layer({ id: "b1", kind: "icon", x_mm: 5, w_mm: 10 }), layer({ id: "b2", kind: "band", x_mm: 30, w_mm: 10, rotation: 90 })];
    const start = doc([], back);
    const once = flipSelection(start, "back", ["b1", "b2"], "horizontal");
    expect(once.back.layers[0]).toMatchObject({ x_mm: 30, flip_x: true });
    expect(once.back.layers[1]).toMatchObject({ x_mm: 5, flip_x: true, rotation: 270 });
    expect(once.front.layers).toEqual([]);
    const twice = flipSelection(once, "back", ["b1", "b2"], "horizontal");
    expect(twice.back.layers.map((item) => [item.x_mm, item.rotation, Boolean(item.flip_x)]))
      .toEqual([[5, 0, false], [30, 90, false]]);
  });
});
