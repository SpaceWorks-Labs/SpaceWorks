// Card Studio lane L4: replace and crop an image layer. Replace patches ONLY asset_id (the frame, fit, mask and effects stay);
// crop writes only the layer's own zoom and focal point. Both work on the back side too (the section is side-agnostic).
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./BackgroundPicker", () => ({
  UploadButton: ({ label, onUploaded, disabled }: { label: string; disabled?: boolean; onUploaded: (assetId: string, colour: string) => void }) =>
    <button type="button" disabled={disabled} onClick={() => onUploaded("asset-new", "#112233")}>{label}</button>,
}));
vi.mock("./CardLayerView", () => ({ useAssetUrl: (_design: number, assetId: string | undefined) => (assetId ? `blob:${assetId}` : null) }));

import { layer } from "./designerFixtures.test";
import { ReplaceImage } from "./ReplaceImage";
import { laneBrand } from "./studioRegistry/laneBrand";

const photo = () => layer({ kind: "image", asset_id: "asset-old", w_mm: 30, h_mm: 20, fit: "cover", mask: "circle", zoom: 2, focal_x_pct: 30, focal_y_pct: 70,
  outline: { width_mm: 1, colour: "#FFFFFF" }, shadow: { dx_mm: 1, dy_mm: 1, blur_mm: 1, colour: "#000000", opacity_pct: 40 }, adjust: { brightness_pct: 120 } });

describe("replace image", () => {
  it("patches only asset_id, so the frame, mask, effects and framing stay", () => {
    const onChange = vi.fn();
    render(<ReplaceImage layer={photo()} designId={5} disabled={false} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Replace image" }));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith({ asset_id: "asset-new" });
  });

  it("is disabled when the design is read-only or the layer is locked", () => {
    render(<ReplaceImage layer={photo()} designId={5} disabled onChange={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Replace image" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Crop…" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("opens the crop dialog for the layer's own picture and writes zoom and focal point only", async () => {
    const onChange = vi.fn();
    const { baseElement } = render(<ReplaceImage layer={photo()} designId={5} disabled={false} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Crop…" }));
    const image = baseElement.querySelector("img") as HTMLImageElement;
    expect(image.getAttribute("src")).toBe("blob:asset-old");
    Object.defineProperty(image, "naturalWidth", { value: 300 });
    Object.defineProperty(image, "naturalHeight", { value: 200 });
    fireEvent.load(image);
    expect(screen.getByRole("slider", { name: /Zoom/ })).toHaveValue("2");
    fireEvent.change(screen.getByRole("slider", { name: /Zoom/ }), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply crop" }));
    // The dialog opens on the layer's own framing, so an untouched focal point is kept, not reset to the centre.
    expect(onChange).toHaveBeenCalledWith({ zoom: 3, focal_x_pct: 30, focal_y_pct: 70 });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Apply crop" })).toBeNull());
  });

  it("closes the crop dialog on Cancel without touching the layer", async () => {
    const onChange = vi.fn();
    render(<ReplaceImage layer={photo()} designId={5} disabled={false} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Crop…" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onChange).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Apply crop" })).toBeNull());
  });
});

describe("the inspector section registration", () => {
  const sections = laneBrand.inspectorSections ?? [];
  it("offers replace and crop on image layers only, after the kind settings and before Arrange", () => {
    const replace = sections.find((section) => section.id === "image-replace")!;
    expect(replace.applies(layer({ kind: "image" }))).toBe(true);
    expect(["logo", "photo", "text", "shape"].some((kind) => replace.applies(layer({ kind: kind as never })))).toBe(false);
    expect(replace.order).toBeGreaterThan(200);
    expect(replace.order).toBeLessThan(900);
  });
});
