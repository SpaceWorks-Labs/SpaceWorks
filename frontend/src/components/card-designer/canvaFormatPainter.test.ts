// CARD-STUDIO-CANVA lane L1 (C17): the format painter copies appearance by layer class and never geometry, content or ids.
import { describe, expect, it } from "vitest";

import { applyStyle, styleClass, styleOf, stylePatches } from "./formatPainter";
import { doc, layer } from "./designerFixtures.test";

describe("format painter", () => {
  const source = layer({ id: "s", kind: "text", text: "Hello", x_mm: 3, y_mm: 4, w_mm: 30, h_mm: 8, colour: "#006E63", font_family: "Outfit",
    font_weight: 700, tracking_pt: 1, text_case: "upper", shadow: { colour: "#000000", opacity_pct: 40, offset_x_mm: 0.2, offset_y_mm: 0.2, blur_mm: 0.5 } as never });

  it("classes: text, shape, image; QR and barcode have no paintable look", () => {
    expect(styleClass(layer({ kind: "data_field" }))).toBe("text");
    expect(styleClass(layer({ kind: "band" }))).toBe("shape");
    expect(styleClass(layer({ kind: "photo" }))).toBe("image");
    expect(styleClass(layer({ kind: "desk_qr" }))).toBeNull();
    expect(styleOf(layer({ kind: "barcode" }))).toBeNull();
  });

  it("copies appearance keys only, never geometry, text, ids or field", () => {
    const style = styleOf(source)!;
    expect(style.class).toBe("text");
    expect(Object.keys(style.props).sort()).toEqual(["colour", "font_family", "font_weight", "opacity", "shadow", "text_case", "tracking_pt"]);
    for (const key of ["id", "text", "x_mm", "y_mm", "w_mm", "h_mm", "field", "rotation", "name"]) expect(key in style.props).toBe(false);
  });

  it("paints compatible layers only and clears keys the source lacks", () => {
    const target = layer({ id: "t", kind: "data_field", field: "name", text: "{{name}}", colour: "#FF0000", uppercase: true, hollow: true, x_mm: 50, w_mm: 20 });
    const shape = layer({ id: "sh", kind: "shape" });
    const locked = layer({ id: "lk", kind: "text", locked: true, colour: "#111111" });
    const patches = stylePatches([target, shape, locked], styleOf(source)!);
    expect(Object.keys(patches)).toEqual(["t"]);
    expect(patches.t.colour).toBe("#006E63");
    expect(patches.t.hollow).toBeUndefined();
    expect(patches.t.uppercase).toBeUndefined();
    expect("x_mm" in patches.t || "text" in patches.t || "field" in patches.t).toBe(false);
  });

  it("copies from the front and paints the back (across sides), geometry untouched", () => {
    const back = layer({ id: "b", kind: "text", text: "Back", x_mm: 7, y_mm: 9, w_mm: 22, h_mm: 6, colour: "#222222" });
    const document = applyStyle(doc([source], [back]), "back", ["b"], styleOf(source)!);
    expect(document.back.layers[0]).toMatchObject({ id: "b", text: "Back", x_mm: 7, y_mm: 9, w_mm: 22, h_mm: 6, colour: "#006E63", font_family: "Outfit" });
    expect(document.front.layers[0]).toEqual(source);
  });

  it("shape and image classes carry their own keys", () => {
    const shape = layer({ id: "a", kind: "shape", fill: "#142C2A", stroke: "#FFFFFF", stroke_mm: 0.4, radius_mm: 2, x_mm: 1 });
    expect(styleOf(shape)!.props).toMatchObject({ fill: "#142C2A", stroke: "#FFFFFF", stroke_mm: 0.4, radius_mm: 2 });
    const photo = layer({ id: "p", kind: "photo", mask: "circle", filter: "grey", adjust: { brightness_pct: 120 } });
    expect(styleOf(photo)!.props).toMatchObject({ mask: "circle", filter: "grey", adjust: { brightness_pct: 120 } });
    expect(styleOf(photo)!.props).not.toHaveProperty("fill");
  });
});
