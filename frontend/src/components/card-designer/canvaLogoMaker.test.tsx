// Card Studio lane L4: the logo maker. Initials default from the space name, the AA hint follows the colour pair, the PNG is
// drawn on a 512 px canvas, and the save goes through the EXISTING space-logo route (presign, store, attach).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), ...api }));
const upload = vi.hoisted(() => ({ uploadPublicImage: vi.fn() }));
vi.mock("../../features/staff/ImageUploader", () => upload);

import type { SpaceBrandKit } from "./brandApi";
import { initialsOf, layout, LOGO_SIZE, pairRatio, renderLogoPng, shapePath } from "./logoCanvas";
import { LogoMaker } from "./LogoMaker";

const kit: SpaceBrandKit = { makerspace_id: 7, makerspace_name: "Maker Hub Kochi", logo_url: null, revision: 1, colours: [], logos: [], fonts: [],
  logo_colours: [{ hex: "#0B1F66", ratio_on_white: 15, ratio_on_dark: 1.2, aa_text_on_white: true, aa_text_on_dark: false }] };
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

beforeEach(() => { upload.uploadPublicImage.mockReset(); api.staffRequest.mockReset(); });
afterEach(() => vi.unstubAllGlobals());

describe("initials", () => {
  it("takes the first letters of up to three words, or the first letters of a single word", () => {
    expect(initialsOf("Maker Hub Kochi")).toBe("MHK");
    expect(initialsOf("Maker Hub Kochi Lab")).toBe("MHK");
    expect(initialsOf("fablab")).toBe("FAB");
    expect(initialsOf("Anne-Marie Hub")).toBe("AMH");
    expect(initialsOf("  ")).toBe("");
  });
});

describe("the logo maker", () => {
  it("starts with the space's initials and its first logo colour, and previews them", () => {
    wrap(<LogoMaker designId={1} kit={kit} />);
    expect((screen.getByLabelText(/Letters/) as HTMLInputElement).value).toBe("MHK");
    const preview = screen.getByRole("img", { name: /Logo preview: MHK on a Circle/ });
    expect(preview.querySelector("path")?.getAttribute("fill")).toBe("#0B1F66");
    expect(preview.querySelector("text")?.textContent).toBe("MHK");
  });

  it("caps the letters at three and upper-cases them", () => {
    wrap(<LogoMaker designId={1} kit={kit} />);
    fireEvent.change(screen.getByLabelText(/Letters/), { target: { value: "abcdef" } });
    expect((screen.getByLabelText(/Letters/) as HTMLInputElement).value).toBe("ABC");
  });

  it("says whether the letters are readable on the shape (AA 4.5:1)", () => {
    wrap(<LogoMaker designId={1} kit={kit} />);
    expect(screen.getByRole("status").textContent).toMatch(/Readable.*AA/);
    fireEvent.change(screen.getByLabelText("Letter colour hex"), { target: { value: "#0C2070" } });
    expect(screen.getByRole("status").textContent).toMatch(/Hard to read/);
  });

  it("saves the baked PNG through the existing space-logo route", async () => {
    const blob = new Blob(["png"], { type: "image/png" });
    vi.stubGlobal("Path2D", class { constructor(public d?: string) {} });
    const context = { clearRect: vi.fn(), fill: vi.fn(), save: vi.fn(), restore: vi.fn(), translate: vi.fn(), scale: vi.fn(), fillText: vi.fn(),
      fillStyle: "", textAlign: "", textBaseline: "", font: "" };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((callback) => callback(blob));
    upload.uploadPublicImage.mockResolvedValue(undefined);
    wrap(<LogoMaker designId={1} kit={kit} />);
    fireEvent.click(screen.getByRole("button", { name: "Save as the space logo" }));
    await waitFor(() => expect(upload.uploadPublicImage).toHaveBeenCalled());
    const [endpoint, file] = upload.uploadPublicImage.mock.calls[0];
    expect(endpoint).toBe("/admin/makerspace/7/logo");
    expect(file).toBeInstanceOf(File);
    expect(file.type).toBe("image/png");
    expect(context.fillText).toHaveBeenCalledWith("MHK", LOGO_SIZE / 2, expect.any(Number));
    expect(await screen.findByText(/Saved\./)).toBeTruthy();
    expect(api.staffRequest).not.toHaveBeenCalled();  // no new endpoint: only the existing logo route is used
  });

  it("shows the failure when the logo route refuses", async () => {
    vi.stubGlobal("Path2D", class {});
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ clearRect: vi.fn(), fill: vi.fn(), fillText: vi.fn() } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((callback) => callback(new Blob(["x"])));
    upload.uploadPublicImage.mockRejectedValue(new Error("Image too large (max 8 MB)."));
    wrap(<LogoMaker designId={1} kit={kit} />);
    fireEvent.click(screen.getByRole("button", { name: "Save as the space logo" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Image too large");
  });

  it("will not save without letters", () => {
    wrap(<LogoMaker designId={1} kit={kit} />);
    fireEvent.change(screen.getByLabelText(/Letters/), { target: { value: "" } });
    expect((screen.getByRole("button", { name: "Save as the space logo" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the drawing", () => {
  it("describes every shape as one path inside the box", () => {
    expect(shapePath("circle", 100)).toContain("A 50 50");
    expect(shapePath("rounded", 100)).toContain("A 22 22");
    expect(shapePath("hexagon", 100).split("L")).toHaveLength(6);
    expect(shapePath("star", 100).split("L")).toHaveLength(10);
  });
  it("puts the icon above smaller letters, or the letters alone in the middle", () => {
    expect(layout({ initials: "AB" }).icon).toBeNull();
    expect(layout({ initials: "AB", icon: "star" }).icon).not.toBeNull();
    expect(layout({ initials: "ABC" }).text.size).toBeLessThan(layout({ initials: "AB" }).text.size);
  });
  it("measures the contrast of the lettering", () => {
    expect(pairRatio("#FFFFFF", "#000000")).toBeCloseTo(21, 0);
  });
  it("draws on a transparent 512 px canvas and waits for the font first", async () => {
    vi.stubGlobal("Path2D", class { constructor(public d?: string) {} });
    const calls: string[] = [];
    const context = { clearRect: () => calls.push("clear"), fill: () => calls.push("fill"), save() {}, restore() {}, translate() {}, scale() {},
      fillText: () => calls.push("text"), fillStyle: "", textAlign: "", textBaseline: "", font: "" };
    const canvas = { width: 0, height: 0, getContext: () => context as unknown as CanvasRenderingContext2D,
      toBlob: (callback: (blob: Blob | null) => void) => callback(new Blob(["x"])) };
    const blob = await renderLogoPng({ initials: "AB", shape: "star", background: "#006E63", foreground: "#FFFFFF", font: "Outfit", icon: "star" }, LOGO_SIZE, () => canvas);
    expect(canvas.width).toBe(512);
    expect(canvas.height).toBe(512);
    expect(calls.slice(0, 2)).toEqual(["clear", "fill"]);
    expect(context.font).toContain("SW Card Outfit");
    expect(blob).toBeInstanceOf(Blob);
  });
  it("refuses cleanly when the canvas cannot draw", async () => {
    const canvas = { width: 0, height: 0, getContext: () => null, toBlob: () => undefined };
    await expect(renderLogoPng({ initials: "A", shape: "circle", background: "#000000", foreground: "#FFFFFF", font: "Outfit" }, 64, () => canvas)).rejects.toThrow();
  });
});

it("guards the logo save while the artwork is still rendering", async () => {
  vi.stubGlobal("Path2D", class {});
  const canvas = vi.spyOn(HTMLCanvasElement.prototype, "getContext")
    .mockReturnValue({ clearRect: vi.fn(), fill: vi.fn(), fillText: vi.fn() } as unknown as CanvasRenderingContext2D);
  let renderPng!: BlobCallback;
  const toBlob = vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((callback) => { renderPng = callback; });
  upload.uploadPublicImage.mockResolvedValue(undefined);
  try {
    wrap(<LogoMaker designId={1} kit={kit} />);
    const save = screen.getByRole("button", { name: "Save as the space logo" });
    toBlob.mockClear();
    fireEvent.click(save);
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
    fireEvent.click(save);
    await waitFor(() => expect(renderPng).toBeTypeOf("function"));
    expect(toBlob).toHaveBeenCalledTimes(1);
    renderPng(new Blob(["png"], { type: "image/png" }));
    expect(await screen.findByText('Saved. Every logo layer set to "The space\'s logo" now shows it.')).toBeVisible();
    expect(upload.uploadPublicImage).toHaveBeenCalledTimes(1);
  } finally {
    canvas.mockRestore();
    toBlob.mockRestore();
  }
});
