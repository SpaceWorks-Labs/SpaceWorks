// Card Studio lane L4: the crop dialog. zoomFocal hands back the layer's zoom and focal point, bake hands back a PNG, the
// keyboard can pan and zoom, and the circle shape is a preview only.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { bakeBox, bakeSize, clampZoom, dragFocal, frameSize, placement } from "./cropMath";
import { ImageCropDialog } from "./ImageCropDialog";
import type { ImageCropDialogProps } from "./cropTypes";

function open(props: Partial<ImageCropDialogProps> = {}, natural = { w: 400, h: 200 }) {
  const onApply = vi.fn(), onCancel = vi.fn();
  const view = render(<ImageCropDialog source="blob:picture" mode="zoomFocal" aspect={1} shape="rect" onApply={onApply} onCancel={onCancel} {...props} />);
  const image = view.baseElement.querySelector("img") as HTMLImageElement;
  Object.defineProperty(image, "naturalWidth", { value: natural.w });
  Object.defineProperty(image, "naturalHeight", { value: natural.h });
  fireEvent.load(image);
  return { ...view, image, onApply, onCancel };
}

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("the crop dialog", () => {
  it("applies the untouched picture as zoom 1 at the centre", () => {
    const { onApply } = open();
    fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
    expect(onApply).toHaveBeenCalledWith({ zoom: 1, focal_x_pct: 50, focal_y_pct: 50 });
  });

  it("writes the zoom from the slider and the focal point from the position sliders", () => {
    const { onApply } = open();
    fireEvent.change(screen.getByRole("slider", { name: /Zoom/ }), { target: { value: "2.5" } });
    fireEvent.change(screen.getByRole("slider", { name: "Left–right" }), { target: { value: "20" } });
    fireEvent.change(screen.getByRole("slider", { name: "Up–down" }), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
    expect(onApply).toHaveBeenCalledWith({ zoom: 2.5, focal_x_pct: 20, focal_y_pct: 80 });
  });

  it("pans and zooms from the keyboard and applies with Enter", () => {
    const { onApply } = open();
    const frame = screen.getByTestId("crop-frame");
    fireEvent.keyDown(frame, { key: "+" });
    fireEvent.keyDown(frame, { key: "+" });
    fireEvent.keyDown(frame, { key: "ArrowRight" });
    fireEvent.keyDown(frame, { key: "ArrowDown" });
    fireEvent.keyDown(frame, { key: "ArrowDown" });
    fireEvent.keyDown(frame, { key: "-" });
    fireEvent.keyDown(frame, { key: "Enter" });
    expect(onApply).toHaveBeenCalledWith({ zoom: 1.1, focal_x_pct: 52, focal_y_pct: 54 });
  });

  it("keeps the zoom inside 1 to 4", () => {
    const { onApply } = open();
    const frame = screen.getByTestId("crop-frame");
    for (let index = 0; index < 5; index += 1) fireEvent.keyDown(frame, { key: "-" });
    fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
    expect(onApply).toHaveBeenLastCalledWith(expect.objectContaining({ zoom: 1 }));
    expect(clampZoom(9)).toBe(4);
  });

  it("previews a circle without changing what is stored, and says so", () => {
    open({ shape: "circle" });
    expect(screen.getByTestId("crop-frame").className).toContain("rounded-full");
    expect(screen.getByText(/only previews the shape/)).toBeTruthy();
  });

  it("resizes the frame with the aspect presets, and Free follows the picture", () => {
    // A layer's zoom/focal crop keeps the layer's own frame, so the presets belong to the bake mode only.
    const layerCrop = open();
    expect(screen.queryByRole("group", { name: "Frame shape" })).not.toBeInTheDocument();
    layerCrop.unmount();
    open({ mode: "bake" });
    const frame = () => screen.getByTestId("crop-frame") as HTMLElement;
    expect(frame().style.width).toBe(frame().style.height);
    fireEvent.click(screen.getByRole("button", { name: "4:5" }));
    expect(parseInt(frame().style.width, 10)).toBeLessThan(parseInt(frame().style.height, 10));
    fireEvent.click(screen.getByRole("button", { name: "Free" }));
    expect(parseInt(frame().style.width, 10)).toBeGreaterThan(parseInt(frame().style.height, 10));
  });

  it("bake mode returns a PNG blob drawn from the framed region", async () => {
    const drawImage = vi.fn();
    const blob = new Blob(["png"], { type: "image/png" });
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((callback) => callback(blob));
    const { onApply } = open({ mode: "bake" });
    fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
    await waitFor(() => expect(onApply).toHaveBeenCalledWith({ blob }));
    expect(drawImage).toHaveBeenCalledTimes(1);
  });

  it("says so when the picture cannot be baked", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const { onApply } = open({ mode: "bake" });
    fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
    expect((await screen.findByRole("alert")).textContent).toContain("could not be cropped");
    expect(onApply).not.toHaveBeenCalled();
  });

  it("cancels without applying", () => {
    const { onApply, onCancel } = open();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
    expect(onApply).not.toHaveBeenCalled();
  });

  it("keeps Apply disabled until the picture has loaded", () => {
    render(<ImageCropDialog source="blob:never" mode="zoomFocal" aspect={1} shape="rect" onApply={vi.fn()} onCancel={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Apply crop" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the crop maths", () => {
  const image = { w: 400, h: 200 };
  it("sizes the frame from the aspect, or from the picture when free", () => {
    expect(frameSize(1, image)).toEqual({ w: 280, h: 280 });
    expect(frameSize(null, image)).toEqual({ w: 320, h: 160 });
  });
  it("lays the picture out like an image layer (cover, zoom, focal point)", () => {
    const frame = { w: 100, h: 100 };
    expect(placement(frame, image, 1, 50, 50)).toEqual({ x: -50, y: 0, w: 200, h: 100 });
    expect(placement(frame, image, 2, 0, 0)).toEqual({ x: 0, y: 0, w: 400, h: 200 });
  });
  it("drags the focal point, and leaves an axis with nothing to scroll alone", () => {
    const frame = { w: 100, h: 100 };
    const moved = dragFocal(frame, image, 1, 50, 50, -25, 30);
    expect(moved.fx).toBeCloseTo(75);  // the picture moved left, so the window moved right
    expect(moved.fy).toBe(50);
    expect(dragFocal(frame, image, 1, 50, 50, -500, 0).fx).toBe(100);
  });
  it("bakes at the frame's shape, never larger than the source", () => {
    expect(bakeSize({ w: 100, h: 100 }, image)).toEqual({ w: 400, h: 400 });
    expect(bakeSize({ w: 200, h: 100 }, { w: 2000, h: 1000 })).toEqual({ w: 512, h: 256 });
    const box = bakeBox({ w: 100, h: 100 }, image, 1, 50, 50);
    expect(box.out).toEqual({ w: 400, h: 400 });
    expect(box.w).toBe(800);
  });
});
