import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { CardCanvas } from "./CardCanvas";
import { layer, side } from "./designerFixtures.test";

// This unmemoised child renders whenever its CanvasLayerItem renders, so calls count item renders by ID.
const { renderLayer } = vi.hoisted(() => ({ renderLayer: vi.fn((_props: { layer: { id: string } }) => null) }));
vi.mock("./CardLayerView", () => ({ CardLayerView: renderLayer, useAssetUrl: () => null }));

it("renders only the dragged CanvasLayerItem during five moves and the commit on a 60-layer card", () => {
  const layers = Array.from({ length: 60 }, (_, index) => layer({ id: `item-${index}`, name: `Item ${index}` }));
  const onCommit = vi.fn();
  const values = {};
  function Harness() {
    const [current, setCurrent] = useState(() => side(layers, 80, 50));
    return <CardCanvas side={current} designId={1} values={values} mono={false} stock="cr80-landscape"
      selection={["item-0"]} gridMm={1} showGrid={false} zoom={1} onSelect={() => undefined}
      onCheckpoint={() => undefined} readOnly={false} label="Card canvas" onPatch={(patches, record) => {
        onCommit(patches, record);
        setCurrent((before) => ({ ...before,
          layers: before.layers.map((item) => patches[item.id] ? { ...item, ...patches[item.id] } : item) }));
      }} />;
  }
  render(<Harness />);
  const drawnIds = () => renderLayer.mock.calls.map(([props]) => props.layer.id);
  expect(drawnIds()).toEqual(layers.map((item) => item.id));
  renderLayer.mockClear();
  const drawing = screen.getByRole("group", { name: "Card canvas" });
  const target = screen.getByRole("button", { name: "Item 0 layer" });
  const pointer = (type: string, x: number, node = drawing) => fireEvent(node,
    Object.assign(new MouseEvent(type, { bubbles: true, clientX: x, clientY: 30, altKey: true }), { pointerId: 1 }));
  pointer("pointerdown", 30, target);
  for (const x of [36, 42, 48, 54, 60]) pointer("pointermove", x);
  expect(drawnIds()).toEqual(Array(5).fill("item-0"));
  expect(onCommit).toHaveBeenCalledTimes(0);
  renderLayer.mockClear();
  pointer("pointerup", 60);
  expect(drawnIds()).toEqual(["item-0"]);
  expect(onCommit.mock.calls).toEqual([[{ "item-0": { x_mm: 15, y_mm: 10 } }, false]]);
});
