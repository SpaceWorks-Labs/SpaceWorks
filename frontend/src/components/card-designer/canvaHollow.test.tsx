// Lane L3 text and image views: hollow letters, curved text, case, image adjust and the image look, drawn by CardLayerView and
// the inspector controls. Every view takes a layer only, so the back face is the same code; the inspector and views are exercised
// here with a back-side document layer as well.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Layer, Side } from "./cardTypes";
import { CardLayerView } from "./CardLayerView";
import { newLayer } from "./designDocument";
import { ImageAdjustControls } from "./ImageAdjustControls";
import { RichTextInspector } from "./RichTextInspector";
import { TextStylesGroup } from "./TextStylePicker";
import { TextCurve } from "./TextCurve";

const front: Side = { page_width_mm: 54, page_height_mm: 86, background: { kind: "colour", colour: "#FFFFFF" }, layers: [] };
const back: Side = { ...front, layers: [] };  // the back face is an ordinary Side: nothing below depends on which one it is
const make = (kind: Parameters<typeof newLayer>[0], extra: Partial<Layer> = {}, where: Side = front) => newLayer(kind, where, "cr80-portrait", extra);
const show = (value: Layer, values: Record<string, string> = { name: "fathima shenza" }) =>
  render(<div style={{ width: 300, height: 120 }}><CardLayerView layer={value} px={4} values={values} designId={1} mono={false} /></div>);
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

describe.each([["front", front], ["back", back]] as const)("text views on the %s", (_name, where) => {
  it("draws hollow letters with no fill and an outline in the layer colour at 0.8 pt", () => {
    const { container } = show(make("text", { text: "Hollow", hollow: true, colour: "#006E63", w_mm: 40, h_mm: 10 }, where));
    const run = container.querySelector("tspan")!;
    expect(run.getAttribute("fill")).toBe("none");
    expect(run.getAttribute("stroke")).toBe("#006E63");
    expect(Number(run.getAttribute("stroke-width"))).toBeCloseTo(0.8 * 0.3528, 3);
  });
  it("draws hollow letters in the stroke colour and width when a stroke is set", () => {
    const { container } = show(make("text", { text: "Hollow", hollow: true, stroke: { colour: "#FF0000", width_pt: 2 }, w_mm: 40, h_mm: 10 }, where));
    const run = container.querySelector("tspan")!;
    expect(run.getAttribute("fill")).toBe("none");
    expect(run.getAttribute("stroke")).toBe("#FF0000");
    expect(Number(run.getAttribute("stroke-width"))).toBeCloseTo(2 * 0.3528, 3);
  });
  it("keeps filled text filled", () => {
    const { container } = show(make("text", { text: "Solid", stroke: { colour: "#FFFFFF", width_pt: 1 }, w_mm: 40, h_mm: 10 }, where));
    expect(container.querySelector("tspan")?.getAttribute("fill")).not.toBe("none");
  });
  it("applies the case to the merged text, not the template", () => {
    show(make("data_field", { field: "name", text: "{{name}}", text_case: "title", w_mm: 40, h_mm: 10 }, where));
    expect(screen.getByText("Fathima Shenza")).toBeTruthy();
  });
  it("applies a legacy uppercase flag as UPPER and lets text_case beat it", () => {
    const { unmount } = show(make("text", { text: "legacy", uppercase: true, w_mm: 40, h_mm: 10 }, where));
    expect(screen.getByText("LEGACY")).toBeTruthy();
    unmount();
    show(make("text", { text: "MiXeD", uppercase: true, text_case: "lower", w_mm: 40, h_mm: 10 }, where));
    expect(screen.getByText("mixed")).toBeTruthy();
  });
  it("draws curved text as one rotated glyph per letter", () => {
    const { container } = show(make("text", { text: "ARC", curve_deg: 90, w_mm: 40, h_mm: 20 }, where));
    const glyphs = container.querySelectorAll("svg text");
    expect(glyphs).toHaveLength(3);
    expect(glyphs[0].getAttribute("transform")).toMatch(/^translate\(.+\) rotate\(-/);
    expect(glyphs[2].getAttribute("transform")).toMatch(/rotate\(\d/);
    expect(screen.getByRole("img", { name: "ARC" })).toBeTruthy();
  });
  it("cases and merges before curving", () => {
    show(make("data_field", { field: "name", text: "{{name}}", curve_deg: -60, text_case: "upper", w_mm: 40, h_mm: 20 }, where));
    expect(screen.getByRole("img", { name: "FATHIMA SHENZA" })).toBeTruthy();
  });
  it("draws hollow curved text with no fill", () => {
    const { container } = show(make("text", { text: "AB", curve_deg: 60, hollow: true, w_mm: 40, h_mm: 20 }, where));
    expect(container.querySelector("svg text")?.getAttribute("fill")).toBe("none");
  });
  it("draws a merged non-Latin value straight instead of curving it", () => {
    const { container } = show(make("data_field", { field: "name", text: "{{name}}", curve_deg: 60, w_mm: 40, h_mm: 20 }, where),
      { name: "مرحبا" });
    expect(container.querySelectorAll("svg text")).toHaveLength(0);
    expect(screen.getByText("مرحبا")).toBeTruthy();
  });
  it("shrinks a long curved line to fit its box", () => {
    const { container } = render(<TextCurve layer={make("text", { text: "A VERY LONG CARD HEADING INDEED", curve_deg: 100, font_size_pt: 30, w_mm: 30, h_mm: 20 }, where)}
      px={4} values={{}} mono={false} measure={(text, _span, size) => [...text].length * 0.55 * size} />);
    expect(Number(container.querySelector("svg")!.getAttribute("data-curve-size"))).toBeLessThan(30);
  });
});

describe("image views", () => {
  it("puts the CSS adjust filter on a wrapper inside the mask, in CSS order", () => {
    const layer = make("photo", { adjust: { brightness_pct: 120, saturation_pct: 0, blur_mm: 0.5 }, w_mm: 20, h_mm: 24 });
    const { container } = render(<CardLayerView layer={layer} px={4} values={{}} designId={1} mono={false}
      live={{ photo: "data:image/png;base64,AAAA", logos: {}, assets: {}, desk_qr: null, verify_qr: null }} />);
    const filtered = [...container.querySelectorAll<HTMLElement>("div")].find((node) => node.style.filter.startsWith("brightness("));
    expect(filtered?.style.filter).toBe("brightness(1.2) saturate(0) blur(2px)");
    expect(filtered?.querySelector("img")).not.toBeNull();
  });
  it("adds no wrapper when nothing is adjusted", () => {
    const layer = make("photo", { w_mm: 20, h_mm: 24 });
    const { container } = render(<CardLayerView layer={layer} px={4} values={{}} designId={1} mono={false}
      live={{ photo: "data:image/png;base64,AAAA", logos: {}, assets: {}, desk_qr: null, verify_qr: null }} />);
    expect([...container.querySelectorAll<HTMLElement>("div")].some((node) => node.style.filter.includes("brightness"))).toBe(false);
  });
  it("draws a greyscale look on an image layer", () => {
    const layer = make("image", { asset_id: "a1", filter: "grey", w_mm: 20, h_mm: 20 });
    const { container } = render(<CardLayerView layer={layer} px={4} values={{}} designId={1} mono={false}
      live={{ photo: null, logos: {}, assets: { a1: "data:image/png;base64,AAAA" }, desk_qr: null, verify_qr: null }} />);
    expect(container.querySelector("img")?.style.filter).toContain("grayscale(1)");
  });
});

describe("inspector controls", () => {
  it("replaces the Capitals toggle with a four-way case control that writes text_case", () => {
    const onChange = vi.fn();
    render(<QueryClientProvider client={client()}><RichTextInspector layer={make("text", { text: "Hi", uppercase: true })} disabled={false} onChange={onChange} /></QueryClientProvider>);
    const group = screen.getByRole("radiogroup", { name: "Letter case" });
    expect(group.querySelectorAll('[role="radio"]')).toHaveLength(4);
    expect(screen.getByRole("radio", { name: "UPPER" }).getAttribute("aria-checked")).toBe("true");  // legacy uppercase reads as UPPER
    fireEvent.click(screen.getByRole("radio", { name: "Title" }));
    expect(onChange).toHaveBeenCalledWith({ text_case: "title", uppercase: false });
    fireEvent.click(screen.getByRole("radio", { name: "As typed" }));
    expect(onChange).toHaveBeenLastCalledWith({ text_case: undefined, uppercase: false });
  });
  it("writes curve_deg and hollow, and warns about non-Latin text", () => {
    const onChange = vi.fn();
    const inspector = (layer: Layer) => <QueryClientProvider client={client()}><RichTextInspector layer={layer} disabled={false} onChange={onChange} /></QueryClientProvider>;
    const { rerender } = render(inspector(make("text", { text: "Hi" })));
    fireEvent.change(screen.getByLabelText(/Curve/), { target: { value: "90" } });
    fireEvent.blur(screen.getByLabelText(/Curve/));
    expect(onChange).toHaveBeenCalledWith({ curve_deg: 90 });
    fireEvent.click(screen.getByLabelText(/Hollow letters/));
    expect(onChange).toHaveBeenCalledWith({ hollow: true });
    rerender(inspector(make("text", { text: "مرحبا", curve_deg: 40 })));
    expect(screen.getByRole("alert").textContent).toContain("Latin");
  });
  it("edits adjust sparsely and resets it", () => {
    const onChange = vi.fn();
    render(<ImageAdjustControls layer={make("photo", { adjust: { brightness_pct: 130 } })} disabled={false} onChange={onChange} />);
    const brightness = screen.getByLabelText(/Brightness/);
    fireEvent.change(brightness, { target: { value: "100" } });
    fireEvent.blur(brightness);
    expect(onChange).toHaveBeenCalledWith({ adjust: null });
    fireEvent.change(screen.getByLabelText(/Blur/), { target: { value: "1.5" } });
    fireEvent.blur(screen.getByLabelText(/Blur/));
    expect(onChange).toHaveBeenCalledWith({ adjust: { brightness_pct: 130, blur_mm: 1.5 } });
    fireEvent.click(screen.getByRole("button", { name: "Reset adjustments" }));
    expect(onChange).toHaveBeenLastCalledWith({ adjust: null });
  });
  it("offers the greyscale and duotone look on an image layer only", () => {
    const { rerender } = render(<ImageAdjustControls layer={make("image", { asset_id: "a" })} disabled={false} onChange={() => {}} />);
    expect(screen.getByLabelText("Look")).toBeTruthy();
    rerender(<ImageAdjustControls layer={make("photo")} disabled={false} onChange={() => {}} />);
    expect(screen.queryByLabelText("Look")).toBeNull();
  });
  it("adds a styled text layer from the Text styles group", () => {
    const onAdd = vi.fn();
    render(<TextStylesGroup side={front} stock="cr80-portrait" domain="member_cards" designId={1} readOnly={false} full={false}
      onAdd={onAdd} onAssetColour={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /Heading/ }));
    expect(onAdd.mock.calls[0][0]).toMatchObject({ kind: "text", font_family: "Unbounded", font_weight: 700 });
  });
});
