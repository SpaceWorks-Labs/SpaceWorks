import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CardCanvas } from "./CardCanvas";
import { layer, side } from "./designerFixtures.test";

function setup() {
  const onCheckpoint = vi.fn();
  const onPatch = vi.fn();
  render(<CardCanvas side={side([layer({ id: "moving", name: "Moving" })], 80, 50)} designId={1}
    values={{}} mono={false} stock="cr80-landscape" selection={["moving"]} gridMm={1} showGrid={false}
    zoom={1} onSelect={vi.fn()} onPatch={onPatch} onCheckpoint={onCheckpoint} readOnly={false} label="Card canvas" />);
  const drawing = screen.getByRole("group", { name: "Card canvas" });
  const target = screen.getByRole("button", { name: "Moving layer" });
  const pointer = (type: string, x: number, node = drawing) => fireEvent(node,
    Object.assign(new MouseEvent(type, { bubbles: true, clientX: x, clientY: 30, altKey: true }), { pointerId: 1 }));
  return { onCheckpoint, onPatch, pointer, target };
}

describe("canvas drag history", () => {
  it("checkpoints once on the first move past the drag threshold and commits on release", () => {
    const { onCheckpoint, onPatch, pointer, target } = setup();
    pointer("pointerdown", 30, target);
    pointer("pointermove", 31);
    expect(onCheckpoint).toHaveBeenCalledTimes(0);
    for (const x of [36, 42, 48, 60]) {
      pointer("pointermove", x);
      expect(onCheckpoint).toHaveBeenCalledTimes(1);
    }
    expect(onPatch).toHaveBeenCalledTimes(0);
    pointer("pointerup", 60);
    expect(onCheckpoint).toHaveBeenCalledTimes(1);
    expect(onPatch.mock.calls).toEqual([[{ moving: { x_mm: 15, y_mm: 10 } }, false]]);
  });

  it("does not checkpoint or patch when clicking with no move", () => {
    const { onCheckpoint, onPatch, pointer, target } = setup();
    pointer("pointerdown", 30, target);
    pointer("pointerup", 30);
    expect(onCheckpoint).toHaveBeenCalledTimes(0);
    expect(onPatch).toHaveBeenCalledTimes(0);
  });
});
