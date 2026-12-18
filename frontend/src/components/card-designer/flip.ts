// Mirror the selection (Canva's Flip horizontal / vertical). Layers whose artwork can be mirrored toggle `flip_x` / `flip_y`;
// every unit also swaps places about the selection's bounds and negates its rotation, so a multi-selection mirrors as a whole.
// Text, QR codes and barcodes never mirror (they would be unreadable or unscannable): they only change position.
import type { CardDocument, Layer, LayerKind, SideName } from "./cardTypes";
import { round1 } from "./cardGeometry";
import { boundsOf, patchLayers, type Patches } from "./selection";

export type FlipAxis = "horizontal" | "vertical";

/** Kinds whose artwork may be mirrored (the `flip_x` / `flip_y` keys exist on these only). */
export const FLIPPABLE: ReadonlySet<LayerKind> = new Set<LayerKind>(["image", "photo", "shape", "icon", "logo", "band"]);

export const canFlip = (layer: Layer) => FLIPPABLE.has(layer.kind);

/** The patches that mirror `layers` about their joint bounds. Locked and hidden layers are left alone. */
export function flipPatches(layers: Layer[], axis: FlipAxis): Patches {
  const movable = layers.filter((layer) => !layer.locked && !layer.hidden);
  const bounds = boundsOf(movable);
  const patches: Patches = {};
  if (!bounds) return patches;
  const key = axis === "horizontal" ? "flip_x" : "flip_y";
  for (const layer of movable) {
    const change: Partial<Layer> = {};
    if (axis === "horizontal") change.x_mm = round1(2 * bounds.x + bounds.w - layer.x_mm - layer.w_mm);
    else change.y_mm = round1(2 * bounds.y + bounds.h - layer.y_mm - layer.h_mm);
    const negated = layer.rotation ? (360 - layer.rotation) % 360 : 0;
    if (layer.kind === "icon" && axis === "vertical") {
      // Icons only carry flip_x (the server refuses flip_y): a top-to-bottom mirror is a left-to-right mirror turned half a circle.
      change.flip_x = !layer.flip_x;
      change.rotation = round1((negated + 180) % 360);
    } else {
      if (layer.rotation) change.rotation = round1(negated);
      if (canFlip(layer)) change[key] = !layer[key];
    }
    patches[layer.id] = change;
  }
  return patches;
}

export function flipSelection(document: CardDocument, side: SideName, ids: string[], axis: FlipAxis): CardDocument {
  const wanted = new Set(ids);
  return patchLayers(document, side, flipPatches(document[side].layers.filter((layer) => wanted.has(layer.id)), axis));
}
