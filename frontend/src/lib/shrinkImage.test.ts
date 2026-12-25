import { afterEach, describe, expect, it, vi } from "vitest";

import { shrinkImage } from "./shrinkImage";

function browser(width: number, height: number, output: (type: string) => Blob | null) {
  vi.stubGlobal("createImageBitmap", vi.fn(async () => ({ width, height, close: vi.fn() })));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: vi.fn() } as never);
  const sizes: number[][] = [];
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (this: HTMLCanvasElement, done, type) {
    sizes.push([this.width, this.height]);
    done(output(type ?? "image/png"));
  });
  return sizes;
}
const photo = (name: string, type: string, size = 4000) => new File([new Uint8Array(size)], name, { type });
const smaller = (type: string) => new Blob([new Uint8Array(10)], { type });

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("shrinkImage", () => {
  it("scales a large photo so its longest side is 2048, in the same format", async () => {
    const sizes = browser(4000, 3000, smaller);
    const out = await shrinkImage(photo("a.jpg", "image/jpeg"), "image/jpeg");
    expect([out.name, out.type, out.size]).toEqual(["a.jpg", "image/jpeg", 10]);
    expect(sizes).toEqual([[2048, 1536]]);
    // The copy carries no camera tag, so it has to be drawn upright.
    expect(createImageBitmap).toHaveBeenCalledWith(expect.any(File), { imageOrientation: "from-image" });
  });

  it("keeps a transparent PNG a PNG", async () => {
    browser(4000, 1000, smaller);
    const out = await shrinkImage(photo("logo.png", "image/png"), "image/png");
    expect([out.name, out.type]).toEqual(["logo.png", "image/png"]);
    expect(HTMLCanvasElement.prototype.getContext).toHaveBeenCalledWith("2d");
  });

  it("leaves animated pictures as they are", async () => {
    browser(4000, 3000, smaller);
    const webp = new File(["RIFF0000WEBPVP8X0000", new Uint8Array([2]), new Uint8Array(4000)], "a.webp", { type: "image/webp" });
    const png = new File(["\x01PNG....IHDR....acTL....IDAT", new Uint8Array(4000)], "a.png", { type: "image/png" });
    expect(await shrinkImage(webp, "image/webp")).toBe(webp);
    expect(await shrinkImage(png, "image/png")).toBe(png);
  });

  it("sends the original when the browser cannot read it", async () => {
    browser(4000, 3000, smaller);
    vi.mocked(createImageBitmap).mockRejectedValue(new DOMException("no"));
    const file = photo("b.heic", "image/heic");
    expect(await shrinkImage(file, "image/heic")).toBe(file);
  });

  it("turns HEIC into JPEG even when it already fits", async () => {
    browser(1000, 800, smaller);
    const out = await shrinkImage(photo("b.heic", "image/heic"), "image/heic");
    expect([out.name, out.type]).toEqual(["b.jpg", "image/jpeg"]);
  });

  it.each([
    ["a photo that fits", 800, 600, "image/jpeg", smaller],
    ["a GIF", 4000, 3000, "image/gif", smaller],
    ["a copy that is not smaller", 4000, 3000, "image/png", (type: string) => new Blob([new Uint8Array(9000)], { type })],
  ] as const)("leaves %s as it is", async (_name, width, height, type, output) => {
    browser(width, height, output);
    const file = photo("c", type);
    expect(await shrinkImage(file, type)).toBe(file);
  });
});
