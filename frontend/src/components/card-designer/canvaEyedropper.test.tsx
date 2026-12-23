// Lane L2: the eyedropper uses the browser's EyeDropper when present, and otherwise samples the card proof by mouse or keyboard.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CardSampler, ColourToolsProvider, DocumentColourRow, EyedropperButton } from "./EyedropperButton";
import { hasNativeEyeDropper, moveCrosshair, pickColour, sampleImage } from "./eyedropper";

type Win = Window & { EyeDropper?: unknown };
afterEach(() => { delete (window as Win).EyeDropper; vi.restoreAllMocks(); });

describe("eyedropper helpers", () => {
  it("uses window.EyeDropper when it exists and normalises the colour", async () => {
    (window as Win).EyeDropper = class { open = async () => ({ sRGBHex: "#0a1b2c" }); };
    expect(hasNativeEyeDropper()).toBe(true);
    expect(await pickColour()).toBe("#0A1B2C");
  });
  it("returns null when the pick is cancelled, or the browser has none", async () => {
    (window as Win).EyeDropper = class { open = async () => { throw new DOMException("cancelled", "AbortError"); }; };
    expect(await pickColour()).toBeNull();
    delete (window as Win).EyeDropper;
    expect(hasNativeEyeDropper()).toBe(false);
    expect(await pickColour()).toBeNull();
  });
  it("reads one opaque pixel and skips a transparent one", () => {
    const data = (pixel: number[]) => ({ getImageData: () => ({ data: Uint8ClampedArray.from(pixel) }) }) as unknown as Pick<CanvasRenderingContext2D, "getImageData">;
    expect(sampleImage(data([0, 110, 99, 255]), 3.7, 2)).toBe("#006E63");
    expect(sampleImage(data([0, 110, 99, 0]), 3, 2)).toBeNull();
  });
  it("moves the crosshair with the arrow keys, ten at a time with Shift, inside the image", () => {
    expect(moveCrosshair({ x: 5, y: 5 }, "ArrowRight", false, 100, 50)).toEqual({ x: 6, y: 5 });
    expect(moveCrosshair({ x: 5, y: 5 }, "ArrowUp", true, 100, 50)).toEqual({ x: 5, y: 0 });
    expect(moveCrosshair({ x: 99, y: 49 }, "ArrowDown", true, 100, 50)).toEqual({ x: 99, y: 49 });
  });
});

describe("the eyedropper button", () => {
  it("shows nothing without a native EyeDropper or a card proof", () => {
    render(<EyedropperButton label="Fill" onPick={() => undefined} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("picks through the native EyeDropper", async () => {
    (window as Win).EyeDropper = class { open = async () => ({ sRGBHex: "#112233" }); };
    const onPick = vi.fn();
    render(<EyedropperButton label="Fill" onPick={onPick} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Fill: pick a colour/ })); });
    expect(onPick).toHaveBeenCalledWith("#112233");
  });
  it("opens the card sampler when the browser has no EyeDropper but a proof is available", async () => {
    const proof = vi.fn(() => new Promise<Blob>(() => undefined));
    render(<ColourToolsProvider value={{ colours: [], proof }}><EyedropperButton label="Fill" onPick={() => undefined} /></ColourToolsProvider>);
    fireEvent.click(screen.getByRole("button", { name: /Fill: pick a colour/ }));
    expect(await screen.findByRole("dialog", { name: "Pick a colour from the card" })).toBeTruthy();
    await waitFor(() => expect(proof).toHaveBeenCalled());
  });
  it("closes the sampler with Escape", () => {
    const onClose = vi.fn();
    render(<CardSampler proof={() => new Promise<Blob>(() => undefined)} onPick={() => undefined} onClose={onClose} />);
    fireEvent.keyDown(screen.getByLabelText("Card preview to pick a colour from"), { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
  it("shows the design's colours under a field and picks one", () => {
    const onPick = vi.fn();
    render(<ColourToolsProvider value={{ colours: [{ hex: "#006E63", count: 4, where: [] }, { hex: "#AA0000", count: 1, where: [] }] }}>
      <DocumentColourRow label="Fill" value="#AA0000" onPick={onPick} /></ColourToolsProvider>);
    fireEvent.click(screen.getByRole("button", { name: "4 uses of #006E63" })); // a translated, pluralised name
    expect(onPick).toHaveBeenCalledWith("#006E63");
    expect(screen.getByRole("button", { name: "1 use of #AA0000" }).getAttribute("aria-pressed")).toBe("true");
  });
  it("renders no row outside the provider", () => {
    const { container } = render(<DocumentColourRow label="Fill" value={null} onPick={() => undefined} />);
    expect(container.textContent).toBe("");
  });
});
