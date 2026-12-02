// Format painter (Canva's "Copy style"): copy a layer's appearance and paint it onto others, on either side. Only
// appearance keys travel, by layer class; geometry, text, fields, assets and ids never do. The copied style lives in the
// editor, never in the document.
import type { CardDocument, Layer, SideName } from "./cardTypes";
import { patchLayers, type Patches } from "./selection";

export type StyleClass = "text" | "shape" | "image";

const TEXT = ["font_family", "font_weight", "colour", "tracking_pt", "line_height", "text_case", "uppercase", "stroke", "hollow",
  "shadow", "highlight", "underline", "align", "opacity"] as const;
const SHAPE = ["fill", "fill_gradient", "pattern", "stroke", "stroke_mm", "radius_mm", "shadow", "opacity"] as const;
const IMAGE = ["mask", "outline", "shadow", "adjust", "filter", "duotone_dark", "duotone_light", "radius_mm", "opacity"] as const;
const KEYS: Record<StyleClass, readonly (keyof Layer)[]> = { text: TEXT, shape: SHAPE, image: IMAGE };

/** The class of a layer for painting, or null when it has no paintable appearance (QR, barcode, perforation, certificate parts). */
export function styleClass(layer: Layer): StyleClass | null {
  if (layer.kind === "text" || layer.kind === "data_field") return "text";
  if (layer.kind === "shape" || layer.kind === "band") return "shape";
  if (layer.kind === "image" || layer.kind === "photo" || layer.kind === "logo") return "image";
  return null;
}

export type CopiedStyle = { class: StyleClass; props: Partial<Layer> };

/** The appearance of `layer`: only the keys that are set. Null when the layer cannot be painted from. */
export function styleOf(layer: Layer): CopiedStyle | null {
  const kind = styleClass(layer);
  if (!kind) return null;
  const props: Record<string, unknown> = {};
  for (const key of KEYS[kind]) if (layer[key] !== undefined && layer[key] !== null) props[key] = layer[key];
  return { class: kind, props: props as Partial<Layer> };
}

/** Patches that give each compatible layer the copied style (keys the source lacks are cleared, so the look matches exactly). */
export function stylePatches(layers: Layer[], style: CopiedStyle): Patches {
  const patches: Patches = {};
  const source = style.props as Record<string, unknown>;
  for (const layer of layers) {
    if (layer.locked || styleClass(layer) !== style.class) continue;
    const change: Record<string, unknown> = {};
    for (const key of KEYS[style.class]) change[key] = source[key] ?? undefined;
    patches[layer.id] = change as Partial<Layer>;
  }
  return patches;
}

export function applyStyle(document: CardDocument, side: SideName, ids: string[], style: CopiedStyle): CardDocument {
  const wanted = new Set(ids);
  return patchLayers(document, side, stylePatches(document[side].layers.filter((layer) => wanted.has(layer.id)), style));
}
