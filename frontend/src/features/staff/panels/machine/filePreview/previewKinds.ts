import { i18n } from "../../../../../lib/i18n";
/** Which machine-job files the browser previews (#142 OQ-12: safe formats only), by extension. */
export type PreviewKind = "mesh" | "toolpath" | "drawing" | "image";

const KINDS: Record<string, PreviewKind> = {
  stl: "mesh", obj: "mesh", "3mf": "mesh", "gcode.3mf": "mesh",
  gcode: "toolpath", gco: "toolpath", g: "toolpath", nc: "toolpath", ngc: "toolpath", tap: "toolpath", cnc: "toolpath",
  dxf: "drawing", svg: "image",
};

/** The registry-style extension of a file name (`gcode.3mf` kept whole). */
export function extensionOf(filename: string) {
  const name = filename.toLowerCase();
  if (name.endsWith(".gcode.3mf")) return "gcode.3mf";
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot + 1) : "";
}

export function previewKind(extension: string): PreviewKind | null {
  return KINDS[extension] ?? null;
}

export const KIND_LABELS: Record<PreviewKind, string> = {
  get mesh() { return i18n._({ id: "file_preview.mesh", message: "3D model" }); },
  get toolpath() { return i18n._({ id: "file_preview.toolpath", message: "Toolpath seen from above" }); },
  get drawing() { return i18n._({ id: "file_preview.drawing", message: "Drawing" }); },
  get image() { return i18n._({ id: "file_preview.image", message: "Image" }); },
};
