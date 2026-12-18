// Front <-> back helpers (pure; each is ONE undo step because the designer applies it as one document change).
//  - copySideLayout: "Copy front layout to back": the target's layers become copies of the source's.
//  - mirrorDecoration: "Mirror front decoration on back": the source's background, overlay, pattern and decorative layers
//    (bands, shapes, icons, images, logos) are placed on the target mirrored left-to-right, as the back of a flipped card
//    reads; the target's own data layers (names, photo, QR, text) stay on top, untouched.
import type { CardDocument, Layer, LayerGroup, Side, SideName } from "./cardTypes";
import { newLayerId, round1 } from "./cardGeometry";
import { MAX_LAYERS, withSide } from "./designDocument";
import { canFlip } from "./flip";

/** Layer kinds that are decoration rather than data. */
export const DECORATION_KINDS = new Set(["band", "shape", "icon", "image", "logo"]);

const other = (side: SideName): SideName => (side === "front" ? "back" : "front");
export const otherSide = other;

/** Copies with fresh ids; group ids are remapped (and their group rows copied) so the copies stay a group of their own. */
function cloneLayers(layers: Layer[], groups: LayerGroup[] | undefined, makeId: () => string) {
  const map = new Map<string, string>();
  const copies = layers.map((layer): Layer => {
    let group = layer.group ?? null;
    if (group) { if (!map.has(group)) map.set(group, makeId()); group = map.get(group)!; }
    return { ...layer, id: makeId(), group };
  });
  const rows = (groups ?? []).filter((row) => map.has(row.id)).map((row) => ({ ...row, id: map.get(row.id)! }));
  return { copies, rows };
}

/** The target side takes copies of the source side's layers (its background is kept). Pages share one size, so positions carry over. */
export function copySideLayout(document: CardDocument, from: SideName, makeId: () => string = newLayerId): CardDocument {
  const source = document[from];
  const { copies, rows } = cloneLayers(source.layers.slice(0, MAX_LAYERS), source.groups, makeId);
  return withSide(document, other(from), (target: Side) => ({ ...target, layers: copies, ...(rows.length ? { groups: rows } : { groups: undefined }) }));
}

/** A layer reflected about the vertical centre line of a page `width` mm wide (artwork flips where it can; rotation is negated). */
export function mirroredAcross(layer: Layer, width: number): Layer {
  const next: Layer = { ...layer, x_mm: round1(width - layer.x_mm - layer.w_mm) };
  if (layer.rotation) next.rotation = round1((360 - layer.rotation) % 360);
  if (canFlip(layer)) next.flip_x = !layer.flip_x;
  return next;
}

export function mirrorDecoration(document: CardDocument, from: SideName, makeId: () => string = newLayerId): CardDocument {
  const source = document[from];
  return withSide(document, other(from), (target) => {
    const kept = target.layers.filter((layer) => !DECORATION_KINDS.has(layer.kind));
    const room = Math.max(0, MAX_LAYERS - kept.length);
    const decoration = source.layers.filter((layer) => DECORATION_KINDS.has(layer.kind)).slice(0, room)
      .map((layer) => mirroredAcross(layer, source.page_width_mm));
    const { copies, rows } = cloneLayers(decoration, source.groups, makeId);
    const groups = [...(target.groups ?? []).filter((row) => kept.some((layer) => layer.group === row.id)), ...rows];
    return { ...target, background: source.background, overlay: source.overlay, pattern: source.pattern,
      layers: [...copies, ...kept], groups: groups.length ? groups : undefined };
  });
}
