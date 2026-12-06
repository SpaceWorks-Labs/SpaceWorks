// CARD-STUDIO-CANVA lane L1 (C6): draggable guides. A press on a ruler that moves pulls out a new guide, a guide can be moved or
// dropped outside the card to delete it, the same guides move with the arrow keys and Delete, and Lock guides freezes them.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GuideLockContext } from "./guideLock";
import { GuidesOverlay } from "./GuidesOverlay";
import { GuidesPanel } from "./GuidesPanel";
import { doc } from "./designerFixtures.test";
import { dropGuide, useGuideDrag, type Ruler } from "./useGuideDrag";

const PX = 4; // pixels per millimetre in the harness; the card is 85.6 x 53.98 mm at the origin of the screen

function Harness({ locked = false, ...rest }: { initial?: Ruler[]; onChange?: (rulers: Ruler[]) => void; locked?: boolean }) {
  // The hook reads the lock from context, so it has to run below the provider.
  return <GuideLockContext.Provider value={{ locked, setLocked: () => undefined }}><Inner locked={locked} {...rest} /></GuideLockContext.Provider>;
}

function Inner({ initial = [], onChange, locked = false }: { initial?: Ruler[]; onChange?: (rulers: Ruler[]) => void; locked?: boolean }) {
  const surface = useRef<HTMLDivElement>(null);
  const [rulers, setRulers] = useState<Ruler[]>(initial);
  const drag = useGuideDrag({ surface, px: PX, widthMm: 85.6, heightMm: 53.98, rulers, onChange: (next) => { setRulers(next); onChange?.(next); } });
  return <>
    <div ref={surface} data-testid="card" style={{ width: 85.6 * PX, height: 53.98 * PX }} className="relative">
      <GuidesOverlay guides={{ bleed_mm: 0, safe_mm: 3, margin_mm: 0, punch_slot: null, rulers }} px={PX} side="front"
        handlers={{ onStartMove: drag.startMove, onNudge: drag.nudge, onRemove: drag.remove, preview: drag.preview, locked }} />
    </div>
    <button type="button" data-testid="ruler" onPointerDown={(event) => drag.startNew("x", event)}>ruler</button>
    <output data-testid="count">{JSON.stringify(rulers)}</output>
  </>;
}

const rectOf = () => ({ left: 0, top: 0, right: 85.6 * PX, bottom: 53.98 * PX, width: 85.6 * PX, height: 53.98 * PX, x: 0, y: 0, toJSON: () => ({}) });
afterEach(() => vi.restoreAllMocks());
function mockCard() { vi.spyOn(screen.getByTestId("card"), "getBoundingClientRect").mockReturnValue(rectOf() as DOMRect); }
const pointer = (type: string, x: number, y: number) => act(() => { window.dispatchEvent(Object.assign(new Event(type), { clientX: x, clientY: y })); });
const rulers = () => JSON.parse(screen.getByTestId("count").textContent ?? "[]") as Ruler[];

describe("dropGuide", () => {
  it("adds, moves, deletes, never duplicates and never passes 20", () => {
    const base: Ruler[] = [{ axis: "x", at_mm: 10 }, { axis: "y", at_mm: 5 }];
    expect(dropGuide(base, "x", null, 20)).toEqual([...base, { axis: "x", at_mm: 20 }]);
    expect(dropGuide(base, "x", 0, 30)).toEqual([{ axis: "x", at_mm: 30 }, { axis: "y", at_mm: 5 }]);
    expect(dropGuide(base, "x", 0, null)).toEqual([{ axis: "y", at_mm: 5 }]);
    expect(dropGuide(base, "x", null, 10)).toEqual(base);
    const full = Array.from({ length: 20 }, (_item, i): Ruler => ({ axis: "x", at_mm: i }));
    expect(dropGuide(full, "x", null, 50)).toEqual(full);
  });
});

describe("pulling out, moving and deleting guides", () => {
  it("dragging from a ruler onto the card adds a guide at the half-millimetre under the pointer", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    mockCard();
    fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 100, clientY: -10 });
    pointer("pointermove", 140, 60);
    pointer("pointerup", 140, 60);
    expect(rulers()).toEqual([{ axis: "x", at_mm: 35 }]);
    expect(onChange).toHaveBeenCalledOnce();
  });

  it("a press that does not move adds nothing (the ruler's own click does that)", () => {
    render(<Harness />);
    mockCard();
    fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 100, clientY: -10 });
    pointer("pointerup", 100, -10);
    expect(rulers()).toEqual([]);
  });

  it("releasing a new guide outside the card cancels it", () => {
    render(<Harness />);
    mockCard();
    fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 100, clientY: -10 });
    pointer("pointermove", 500, 60);
    pointer("pointerup", 500, 60);
    expect(rulers()).toEqual([]);
  });

  it("dragging a guide moves it, and dropping it back on the ruler (outside the card) deletes it", () => {
    render(<Harness initial={[{ axis: "x", at_mm: 20 }]} />);
    mockCard();
    const strip = screen.getByRole("separator", { name: "Vertical guide at 20 mm" });
    fireEvent.pointerDown(strip, { clientX: 80, clientY: 50 });
    pointer("pointermove", 120, 50);
    pointer("pointerup", 120, 50);
    expect(rulers()).toEqual([{ axis: "x", at_mm: 30 }]);
    fireEvent.pointerDown(screen.getByRole("separator", { name: "Vertical guide at 30 mm" }), { clientX: 120, clientY: 50 });
    pointer("pointermove", 120, -30);
    pointer("pointerup", 120, -30);
    expect(rulers()).toEqual([]);
  });
});

describe("keyboard parity", () => {
  it("arrows move a focused guide 0.5 mm (Shift: 5 mm) and Delete removes it", () => {
    render(<Harness initial={[{ axis: "x", at_mm: 20 }, { axis: "y", at_mm: 10 }]} />);
    const vertical = screen.getByRole("separator", { name: "Vertical guide at 20 mm" });
    fireEvent.keyDown(vertical, { key: "ArrowRight" });
    expect(rulers()[0].at_mm).toBe(20.5);
    fireEvent.keyDown(screen.getByRole("separator", { name: "Vertical guide at 20.5 mm" }), { key: "ArrowLeft", shiftKey: true });
    expect(rulers()[0].at_mm).toBe(15.5);
    fireEvent.keyDown(screen.getByRole("separator", { name: "Horizontal guide at 10 mm" }), { key: "ArrowDown" });
    expect(rulers()[1]).toEqual({ axis: "y", at_mm: 10.5 });
    fireEvent.keyDown(screen.getByRole("separator", { name: "Horizontal guide at 10.5 mm" }), { key: "Delete" });
    expect(rulers()).toEqual([{ axis: "x", at_mm: 15.5 }]);
  });

  it("stays on the card: a guide is not nudged past the edge", () => {
    render(<Harness initial={[{ axis: "x", at_mm: 0 }]} />);
    fireEvent.keyDown(screen.getByRole("separator", { name: "Vertical guide at 0 mm" }), { key: "ArrowLeft" });
    expect(rulers()).toEqual([{ axis: "x", at_mm: 0 }]);
  });

  it("an unrelated key does nothing and is not swallowed", () => {
    render(<Harness initial={[{ axis: "x", at_mm: 20 }]} />);
    const notCancelled = fireEvent.keyDown(screen.getByRole("separator", { name: "Vertical guide at 20 mm" }), { key: "a" });
    expect(notCancelled).toBe(true);
    expect(rulers()).toEqual([{ axis: "x", at_mm: 20 }]);
  });
});

describe("lock guides", () => {
  it("a locked guide cannot be nudged, removed or pulled out", () => {
    render(<Harness initial={[{ axis: "x", at_mm: 20 }]} locked />);
    mockCard();
    const strip = screen.getByRole("separator", { name: "Vertical guide at 20 mm, locked" });
    fireEvent.keyDown(strip, { key: "ArrowRight" });
    fireEvent.keyDown(strip, { key: "Delete" });
    fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 100, clientY: -10 });
    pointer("pointermove", 140, 60);
    pointer("pointerup", 140, 60);
    expect(rulers()).toEqual([{ axis: "x", at_mm: 20 }]);
  });

  it("the Page panel has the toggle and lists the same guides with a remove button", () => {
    const setLocked = vi.fn();
    const update = vi.fn();
    const document = { ...doc([]), guides: { bleed_mm: 0, safe_mm: 3, margin_mm: 0, punch_slot: null, rulers: [{ axis: "x" as const, at_mm: 12 }] } };
    render(<GuideLockContext.Provider value={{ locked: false, setLocked }}><GuidesPanel document={document} sideName="front" readOnly={false} update={update} /></GuideLockContext.Provider>);
    fireEvent.click(screen.getByRole("checkbox", { name: "Lock guides on the card" }));
    expect(setLocked).toHaveBeenCalledWith(true);
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(update).toHaveBeenCalledOnce();
    const next = update.mock.calls[0][0](document);
    expect(next.guides.rulers).toEqual([]);
  });
});

describe("the same guides on the back side", () => {
  it("the overlay draws and handles guides for either side name", () => {
    const onStartMove = vi.fn();
    render(<GuidesOverlay guides={{ bleed_mm: 0, safe_mm: 3, margin_mm: 0, punch_slot: null, rulers: [{ axis: "y", at_mm: 7 }] }} px={PX} side="back"
      handlers={{ onStartMove, onNudge: () => undefined, onRemove: () => undefined, preview: null, locked: false }} />);
    fireEvent.pointerDown(screen.getByRole("separator", { name: "Horizontal guide at 7 mm" }));
    expect(onStartMove).toHaveBeenCalledWith(0, expect.anything());
  });
});
