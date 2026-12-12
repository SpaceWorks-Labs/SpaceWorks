// CARD-STUDIO-CANVA lane L1 (C21): every command a key can fire has a row in the Keyboard shortcuts dialog, and the new Alt chords
// (flip, copy/paste style, switch side) fire the right command, work off the physical key, and never fire while typing.
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ShortcutsDialog } from "./ShortcutsDialog";
import { designerCommand, shortcutGroups, type DesignerCommand } from "./shortcuts";
import { runCommand } from "./useDesignerKeys";

const key = (init: Partial<KeyboardEvent> & { key: string }) => ({ ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, target: document.body, ...init });
const rows = () => shortcutGroups().flatMap((group) => group.rows);
const hasRow = (...keys: string[]) => rows().some((row) => keys.every((wanted) => row.keys.includes(wanted)));

describe("every command has a dialog row", () => {
  // One real key press per command type; the dialog must list that key (the label for Ctrl or Cmd is "Ctrl or Cmd").
  const MOD = "Ctrl or Cmd";
  const table: [DesignerCommand["type"], ReturnType<typeof key>, string[]][] = [
    ["undo", key({ key: "z", ctrlKey: true }), [MOD, "Z"]], ["redo", key({ key: "z", ctrlKey: true, shiftKey: true }), ["Shift", MOD, "Z"]],
    ["selectAll", key({ key: "a", ctrlKey: true }), [MOD, "A"]], ["group", key({ key: "g", ctrlKey: true }), [MOD, "G"]],
    ["ungroup", key({ key: "g", ctrlKey: true, shiftKey: true }), ["Shift", MOD, "G"]], ["duplicate", key({ key: "d", ctrlKey: true }), [MOD, "D"]],
    ["copy", key({ key: "c", ctrlKey: true }), [MOD, "C"]], ["paste", key({ key: "v", ctrlKey: true }), [MOD, "V"]],
    ["delete", key({ key: "Delete" }), ["Delete"]], ["clear", key({ key: "Escape" }), ["Esc"]], ["help", key({ key: "?" }), ["?"]],
    ["nudge", key({ key: "ArrowLeft" }), ["Arrows"]], ["resize", key({ key: "ArrowLeft", altKey: true }), ["Alt", "Arrows"]],
    ["stack", key({ key: "]", ctrlKey: true }), [MOD, "]"]], ["toggle", key({ key: "l", ctrlKey: true, shiftKey: true }), ["Shift", MOD, "L"]],
    ["zoom", key({ key: "0", ctrlKey: true }), [MOD, "0"]],
    ["flip", key({ key: "H", altKey: true, shiftKey: true, code: "KeyH" }), ["Shift", "Alt", "H"]],
    ["copyStyle", key({ key: "c", ctrlKey: true, altKey: true, code: "KeyC" }), [MOD, "Alt", "C"]],
    ["pasteStyle", key({ key: "v", ctrlKey: true, altKey: true, code: "KeyV" }), [MOD, "Alt", "V"]],
    ["side", key({ key: "b", ctrlKey: true, altKey: true, code: "KeyB" }), [MOD, "Alt", "B"]],
  ];
  it.each(table)("%s", (type, event, keys) => {
    expect(designerCommand(event)?.type).toBe(type);
    expect(hasRow(...keys), `no dialog row with ${keys.join(" + ")}`).toBe(true);
  });

  it("the dialog also explains pan, measure and guides, and renders them", () => {
    render(<ShortcutsDialog open onClose={() => undefined} />);
    for (const text of [/Pan a zoomed card/, /show the distances/, /Pull out a guide line/, /On a focused guide line/, /Mirror the selection left to right/])
      expect(screen.getByText(text)).toBeTruthy();
  });
});

describe("the new chords", () => {
  it("flip: Shift + Alt + H is horizontal, V is vertical (read from the physical key, so a Mac's Alt symbol still works)", () => {
    expect(designerCommand(key({ key: "˙", altKey: true, shiftKey: true, code: "KeyH" }))).toEqual({ type: "flip", axis: "horizontal" });
    expect(designerCommand(key({ key: "V", altKey: true, shiftKey: true }))).toEqual({ type: "flip", axis: "vertical" });
  });

  it("Alt + Shift + arrows still resize (no regression)", () => {
    expect(designerCommand(key({ key: "ArrowRight", altKey: true, shiftKey: true }))).toEqual({ type: "resize", dw: 5, dh: 0 });
  });

  it("plain Ctrl + C and Ctrl + V are still copy and paste, not the style chords", () => {
    expect(designerCommand(key({ key: "c", ctrlKey: true }))?.type).toBe("copy");
    expect(designerCommand(key({ key: "v", metaKey: true }))?.type).toBe("paste");
  });

  it("nothing fires while typing in a field", () => {
    const input = document.createElement("input");
    expect(designerCommand(key({ key: "H", altKey: true, shiftKey: true, code: "KeyH", target: input }))).toBeNull();
    expect(designerCommand(key({ key: "b", ctrlKey: true, altKey: true, code: "KeyB", target: input }))).toBeNull();
  });
});

describe("running the new commands", () => {
  const editing = (extra: Record<string, unknown> = {}) => ({ canEdit: true, flip: vi.fn(), copyStyle: vi.fn(), pasteStyle: vi.fn(), canPasteStyle: () => true, ...extra }) as never;
  const handlers = (e: never, toggleSide?: () => void) => ({ editing: e, selection: ["a"], undo: vi.fn(), redo: vi.fn(), help: vi.fn(), toggleSide });

  it("flip acts on the selection and is swallowed only when it did something", () => {
    const e = editing();
    expect(runCommand({ type: "flip", axis: "horizontal" }, handlers(e), true)).toBe(true);
    expect((e as unknown as { flip: ReturnType<typeof vi.fn> }).flip).toHaveBeenCalledWith("horizontal");
    const none = { ...handlers(editing()), selection: [] };
    expect(runCommand({ type: "flip", axis: "vertical" }, none, true)).toBe(false);
  });

  it("copy style needs a selection; paste style needs a copied style and edit rights", () => {
    expect(runCommand({ type: "copyStyle" }, { ...handlers(editing()), selection: [] }, true)).toBe(false);
    expect(runCommand({ type: "copyStyle" }, handlers(editing()), true)).toBe(true);
    expect(runCommand({ type: "pasteStyle" }, handlers(editing({ canPasteStyle: () => false })), true)).toBe(false);
    expect(runCommand({ type: "pasteStyle" }, handlers(editing({ canEdit: false })), true)).toBe(false);
    expect(runCommand({ type: "pasteStyle" }, handlers(editing()), true)).toBe(true);
  });

  it("switch side runs only when the design has a back", () => {
    const toggle = vi.fn();
    expect(runCommand({ type: "side" }, handlers(editing(), toggle), true)).toBe(true);
    expect(toggle).toHaveBeenCalledOnce();
    expect(runCommand({ type: "side" }, handlers(editing()), true)).toBe(false);
  });
});
