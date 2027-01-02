import { act, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { CardLayerView } from "./CardLayerView";
import { PT_TO_MM } from "./cardGeometry";
import { layer } from "./designerFixtures.test";
import { useFittedText } from "./layerExtras";
import { StudioAssetsProvider } from "./studioAssets";
import { canvasMeasure } from "./textFit";

vi.mock("./textFit", async (load) => ({ ...await load<typeof import("./textFit")>(), canvasMeasure: vi.fn() }));

const fontsDescriptor = Object.getOwnPropertyDescriptor(document, "fonts");

afterEach(() => {
  if (fontsDescriptor) Object.defineProperty(document, "fonts", fontsDescriptor);
  else Reflect.deleteProperty(document, "fonts");
  vi.mocked(canvasMeasure).mockReset();
});

it("shows a broken image after rejection and fetches the same asset again on remount", async () => {
  const id = "broken-test-art";
  const load = vi.fn().mockRejectedValueOnce(new Error("Fetch failed")).mockResolvedValueOnce("blob:retried");
  const assets = { load, upload: vi.fn() };
  const image = layer({ kind: "image", asset_id: id, alt: "Artwork" });
  const view = <StudioAssetsProvider value={assets}>
    <CardLayerView layer={image} px={4} values={{}} designId={1} mono={false} />
  </StudioAssetsProvider>;
  const first = render(view);
  expect(screen.queryByRole("img", { name: "Image could not be loaded" })).toBeNull();
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole("img", { name: "Image could not be loaded" })).toBeInTheDocument();
  expect(load.mock.calls).toEqual([[id]]);
  first.unmount();
  render(view);
  await act(async () => { await Promise.resolve(); });
  expect(load.mock.calls).toEqual([[id], [id]]);
  expect(screen.getByRole("img", { name: "Artwork" })).toHaveAttribute("src", "blob:retried");
  expect(screen.queryByRole("img", { name: "Image could not be loaded" })).toBeNull();
});

it("refits plain text after the font loading epoch changes", () => {
  const fonts = new EventTarget();
  Object.defineProperty(document, "fonts", { value: fonts, configurable: true });
  let charWidth = 2;
  vi.mocked(canvasMeasure).mockReturnValue((text) => text.length * charWidth);
  const text = layer({ kind: "text", font_size_pt: 6, shrink_to_fit: false,
    w_mm: 10.1 * PT_TO_MM, h_mm: 30 * PT_TO_MM, line_height: 1 });
  const { result } = renderHook(() => useFittedText(text, "ABCD", 4));
  expect(result.current.lines).toEqual(["ABCD"]);
  expect(canvasMeasure).toHaveBeenCalledTimes(1);
  act(() => { charWidth = 4; fonts.dispatchEvent(new Event("loadingdone")); });
  expect(result.current.lines).toEqual(["AB", "CD"]);
  expect(canvasMeasure).toHaveBeenCalledTimes(2);
});

it("renders fitted plain text with automatic direction and the fitted ellipsis", () => {
  vi.mocked(canvasMeasure).mockReturnValue((text) => text.length);
  const text = layer({ kind: "text", text: "נעם ABCDEFG", font_size_pt: 6, line_height: 1, shrink_to_fit: false,
    w_mm: 4.1 * PT_TO_MM, h_mm: 6.1 * PT_TO_MM });
  render(<CardLayerView layer={text} px={4} values={{}} designId={1} mono={false} />);
  expect(screen.getByText("נעם…")).toHaveAttribute("dir", "auto");
  expect(screen.queryByText(/ABCDEFG/)).toBeNull();
});
