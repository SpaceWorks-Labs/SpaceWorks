import { expect, it } from "vitest";
import { assetKindLabel, linkKindLabel } from "./kindLabels";

// Links from submissions/links.py. File kinds from UploadSerializer and the private résumé contract.
it.each([
  ["repo", "Repository"], ["demo", "Demo"], ["video", "Video"], ["slides", "Slides"],
  ["cad", "CAD design"], ["pcb", "Circuit board design"], ["firmware", "Firmware"], ["other", "Other link"],
])("labels link kind %s as %s", (kind, label) => {
  expect(linkKindLabel(kind)).toBe(label);
});

it.each([
  ["fab-2d", "2D fabrication file"], ["fab-3dprint", "3D printing file"], ["fab-cnc", "CNC file"],
  ["hardware-cad", "CAD design"], ["hardware-pcb", "Circuit board design"], ["firmware", "Firmware"],
  ["source", "Source code"], ["embroidery", "Embroidery file"], ["archives", "Archive"],
  ["video", "Video"], ["deck", "Slides"], ["images", "Image"], ["model", "3D model"],
  ["resume", "Résumé"], ["slides", "Slides"],
])("labels asset kind %s as %s", (kind, label) => {
  expect(assetKindLabel(kind)).toBe(label);
});

it("uses reader-facing fallbacks for new kinds", () => {
  expect(linkKindLabel("future_link")).toBe("Unknown link type");
  expect(assetKindLabel("future_asset")).toBe("Unknown file type");
});
