import { afterEach, expect, it, vi } from "vitest";
import { slugifyUsername } from "../../profile/username/usernameApi";
import { publicContentSlug } from "../../publicPages/pageApi";
import { saveProjectFile } from "./api";
import { checkPreviewZip } from "./previewBounds";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("checks the slug after decoding and trims the final suggested handle", () => {
  expect(publicContentSlug("wood%2Dshop")).toBe("wood-shop");
  for (const slug of ["wood%2Fshop", "%2E%2E", "%ZZ", "shop%0A"]) {
    expect(publicContentSlug(slug)).toBeUndefined();
  }
  expect(slugifyUsername("a".repeat(29) + ".workshop")).toBe("a".repeat(29));
});

function zipWithEntry(name: string) {
  const encoded = new TextEncoder().encode(name);
  const directory = 30 + encoded.length + 1;
  const directorySize = 46 + encoded.length;
  const end = directory + directorySize;
  const bytes = new Uint8Array(end + 22);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, 0x04034b50, true);
  view.setUint16(26, encoded.length, true);
  bytes.set(encoded, 30);
  view.setUint32(directory, 0x02014b50, true);
  view.setUint32(directory + 20, 1, true);
  view.setUint32(directory + 24, 1, true);
  view.setUint16(directory + 28, encoded.length, true);
  bytes.set(encoded, directory + 46);
  view.setUint32(end, 0x06054b50, true);
  view.setUint16(end + 10, 1, true);
  view.setUint32(end + 12, directorySize, true);
  view.setUint32(end + 16, directory, true);
  return bytes.buffer;
}

it.each(["3D/\uff0e\uff0e /part.model", "3D/\u202epart.model", "\ufeff3D/part.model"])(
  "refuses unsafe archive names before preview parsing (%s)",
  name => expect(() => checkPreviewZip(zipWithEntry(name))).toThrow("Textures are excluded from this preview."),
);

it.each([
  ["memo%EF%BC%8Fpart.stl", "project-file-9.stl"],
  ["memo%E2%80%AEpart.stl", "project-file-9.stl"],
  ["chassis%20v2.stl", "chassis v2.stl"],
])("checks the final attachment name after percent-decoding (%s)", (encoded, expected) => {
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:file";
    static revokeObjectURL = vi.fn();
  });
  const clicks: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    clicks.push(this.download);
  });
  const header = "attachment; filename=download; filename*=UTF-8''" + encoded;
  saveProjectFile({ blob: new Blob(["x"]), headers: new Headers({ "Content-Disposition": header }) }, 9, "stl");
  expect(clicks).toEqual([expected]);
});
