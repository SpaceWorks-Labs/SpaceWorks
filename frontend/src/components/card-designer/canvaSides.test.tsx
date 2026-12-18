// CARD-STUDIO-CANVA lane L1, "Front AND back": copy the front layout to the back, mirror the decoration, enable the back from
// blank / a copy / mirrored decoration, the toolbar buttons that drive them, and the combined front + back PNG sheet layout.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { CardDocument } from "./cardTypes";
import { CanvasToolbar } from "./CanvasToolbar";
import { doc, layer } from "./designerFixtures.test";
import { sheetLayout } from "./printSheet";
import { copySideLayout, DECORATION_KINDS, mirrorDecoration, mirroredAcross } from "./sideCopy";

let n = 0;
const ids = () => `new-${(n += 1)}`;
const front = [layer({ id: "band", kind: "band", x_mm: 0, y_mm: 0, w_mm: 85.6, h_mm: 10 }), layer({ id: "a", kind: "shape", x_mm: 5, y_mm: 20, w_mm: 10, h_mm: 10, group: "g" }),
  layer({ id: "b", kind: "icon", x_mm: 20, y_mm: 20, w_mm: 10, h_mm: 10, group: "g" }), layer({ id: "name", kind: "data_field", x_mm: 30, y_mm: 20, w_mm: 40, h_mm: 8 }),
  layer({ id: "qr", kind: "desk_qr", x_mm: 60, y_mm: 30, w_mm: 20, h_mm: 20, rotation: 0 })];

describe("copy the front layout to the back", () => {
  it("replaces the back's layers with copies carrying new ids and a group of their own, keeping its background", () => {
    const start: CardDocument = doc(front, [layer({ id: "old", kind: "text" })]);
    start.front.groups = [{ id: "g", name: "Pair", locked: false, hidden: false }];
    start.back.background = { kind: "colour", colour: "#142C2A" };
    const out = copySideLayout(start, "front", ids);
    expect(out.back.layers).toHaveLength(front.length);
    expect(out.back.layers.map((item) => item.kind)).toEqual(front.map((item) => item.kind));
    expect(new Set(out.back.layers.map((item) => item.id)).size).toBe(front.length);
    expect(out.back.layers.some((item) => front.some((f) => f.id === item.id))).toBe(false);
    expect(out.back.layers[1].group).toBeTruthy();
    expect(out.back.layers[1].group).toBe(out.back.layers[2].group);
    expect(out.back.layers[1].group).not.toBe("g");
    expect(out.back.groups).toEqual([{ id: out.back.layers[1].group, name: "Pair", locked: false, hidden: false }]);
    expect(out.back.background).toEqual({ kind: "colour", colour: "#142C2A" });
    expect(out.front).toBe(start.front);
  });

  it("copies back to front the other way round", () => {
    const start = doc([layer({ id: "keep" })], [layer({ id: "b1", kind: "band" })]);
    expect(copySideLayout(start, "back", ids).front.layers.map((item) => item.kind)).toEqual(["band"]);
  });
});

describe("mirror the front decoration on the back", () => {
  it("preserves all 58 back layers and adds only two copies at the cap", () => {
    const kept = Array.from({ length: 58 }, (_, index) => layer({ id: `own-${index}`, kind: "text" }));
    const start = doc(front, kept);
    let next = 0;
    const mirrored = mirrorDecoration(start, "front", () => `copy-${++next}`);
    expect(mirrored.back.layers).toHaveLength(60);
    expect(mirrored.back.layers.slice(0, 2).map((item) => [item.id, item.kind])).toEqual([["copy-1", "band"], ["copy-3", "shape"]]);
    expect(mirrored.back.layers.slice(2).every((item, index) => item === kept[index])).toBe(true);
  });
  it("mirrors decoration left to right and keeps the back's own data layers on top", () => {
    const start = doc(front, [layer({ id: "bt", kind: "text", text: "Return me" }), layer({ id: "bq", kind: "verify_qr" }), layer({ id: "bs", kind: "shape" })]);
    start.front.background = { kind: "colour", colour: "#006E63" };
    const out = mirrorDecoration(start, "front", ids);
    const kinds = out.back.layers.map((item) => item.kind);
    expect(kinds.slice(0, 3)).toEqual(["band", "shape", "icon"]);          // mirrored decoration underneath
    expect(kinds.slice(3)).toEqual(["text", "verify_qr"]);                  // the back's data layers stay, its old shape is replaced
    expect(out.back.background).toEqual({ kind: "colour", colour: "#006E63" });
    const shape = out.back.layers[1];
    expect(shape.x_mm).toBeCloseTo(85.6 - 5 - 10, 1);                       // reflected about the vertical centre line
    expect(shape.flip_x).toBe(true);                                        // artwork mirrors where it can
    expect(out.back.layers[3]).toMatchObject({ id: "bt", text: "Return me" });
  });

  it("negates rotation, and never marks text or QR as mirrored", () => {
    const turned = mirroredAcross(layer({ kind: "shape", x_mm: 10, w_mm: 10, rotation: 30 }), 80);
    expect(turned).toMatchObject({ x_mm: 60, rotation: 330, flip_x: true });
    const text = mirroredAcross(layer({ kind: "text", x_mm: 10, w_mm: 10 }), 80);
    expect("flip_x" in text).toBe(false);
    expect(DECORATION_KINDS.has("text")).toBe(false);
    expect(DECORATION_KINDS.has("desk_qr")).toBe(false);
  });

  it("is one document change (so one undo step) and leaves the source side untouched", () => {
    const start = doc(front, [layer({ id: "x" })]);
    const out = mirrorDecoration(start, "front", ids);
    expect(out.front).toBe(start.front);
  });
});

function editingStub(overrides: Record<string, unknown> = {}) {
  return { canEdit: true, align: vi.fn(), distribute: vi.fn(), restack: vi.fn(), group: vi.fn(), ungroup: vi.fn(), toggleFlag: vi.fn(),
    flip: vi.fn(), copyStyle: vi.fn(), pasteStyle: vi.fn(), setPainterSticky: vi.fn(), painter: null, enableBack: vi.fn(),
    copyLayoutToOtherSide: vi.fn(), mirrorDecorationToOtherSide: vi.fn(), ...overrides } as never;
}

describe("the toolbar's front and back actions", () => {
  const twoSided = doc(front, [layer({ id: "b" })]);

  it("shows both-sides, copy layout and mirror decoration only on a two-sided design, and runs them", () => {
    const editing = editingStub();
    const onBoth = vi.fn();
    render(<CanvasToolbar side={twoSided.front} selection={[]} editing={editing} document={twoSided} sideName="front" onBoth={onBoth} />);
    fireEvent.click(screen.getByRole("button", { name: "Show both sides" }));
    expect(onBoth).toHaveBeenCalledWith(true);
    fireEvent.click(screen.getByRole("button", { name: "Copy layout to back" }));
    fireEvent.click(screen.getByRole("button", { name: "Mirror decoration on back" }));
    const calls = editing as unknown as { copyLayoutToOtherSide: ReturnType<typeof vi.fn>; mirrorDecorationToOtherSide: ReturnType<typeof vi.fn> };
    expect(calls.copyLayoutToOtherSide).toHaveBeenCalledOnce();
    expect(calls.mirrorDecorationToOtherSide).toHaveBeenCalledOnce();
  });

  it("on the back the same actions point at the front", () => {
    render(<CanvasToolbar side={twoSided.back} selection={[]} editing={editingStub()} document={twoSided} sideName="back" onBoth={() => undefined} />);
    expect(screen.getByRole("button", { name: "Copy layout to front" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Mirror decoration on front" })).toBeTruthy();
  });

  it("a one-sided design offers Add a back: blank, a copy of the front, or its decoration mirrored", () => {
    const one = doc(front);
    const editing = editingStub();
    const onSide = vi.fn();
    render(<CanvasToolbar side={one.front} selection={[]} editing={editing} document={one} sideName="front" onSide={onSide} />);
    expect(screen.queryByRole("button", { name: "Show both sides" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Copy of the front layout" }));
    fireEvent.click(screen.getByRole("button", { name: "Blank" }));
    fireEvent.click(screen.getByRole("button", { name: "Front decoration, mirrored" }));
    const enable = (editing as unknown as { enableBack: ReturnType<typeof vi.fn> }).enableBack;
    expect(enable.mock.calls.map((call) => call[0])).toEqual(["copy", "blank", "mirror"]);
    expect(onSide).toHaveBeenCalledWith("back");
  });

  it("the mirror, copy-style and paste-style buttons need a selection (and a copied style to paste)", () => {
    const editing = editingStub();
    const { rerender } = render(<CanvasToolbar side={twoSided.front} selection={[]} editing={editing} document={twoSided} />);
    expect((screen.getByRole("button", { name: "Mirror the selection left to right" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<CanvasToolbar side={twoSided.front} selection={["a"]} editing={editing} document={twoSided} />);
    fireEvent.click(screen.getByRole("button", { name: "Mirror the selection left to right" }));
    fireEvent.click(screen.getByRole("button", { name: "Copy the style of the selected layer" }));
    const stub = editing as unknown as { flip: ReturnType<typeof vi.fn>; copyStyle: ReturnType<typeof vi.fn> };
    expect(stub.flip).toHaveBeenCalledWith("horizontal");
    expect(stub.copyStyle).toHaveBeenCalled();
    expect((screen.getByRole("button", { name: "Paste the copied style onto the selection" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the combined front and back PNG sheet", () => {
  it("lays the faces side by side with a gap, tops aligned, front on the left", () => {
    const layout = sheetLayout([{ width: 1000, height: 650 }, { width: 1000, height: 650 }], 60);
    expect(layout).toEqual({ width: 2060, height: 650, at: [{ x: 0, y: 0 }, { x: 1060, y: 0 }] });
    expect(sheetLayout([{ width: 500, height: 300 }], 60)).toEqual({ width: 500, height: 300, at: [{ x: 0, y: 0 }] });
  });
});
