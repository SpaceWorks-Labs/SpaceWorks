// Replace this colour everywhere (K3): a pure edit of a CardDocument, so the caller makes it ONE undo step. It rewrites every
// occurrence of `from` on both sides (backgrounds, gradient stops, overlay, patterns, text, spans, shadows, outlines, duotone,
// seals, signatures) and the watermark, through the same path table `collectColours` walks.
import type { CardDocument, SideName } from "./cardTypes";
import { HEX, mapPath, normaliseHex, SIDE_COLOUR_PATHS, WATERMARK_PATH } from "./documentColours";

export type ReplaceOptions = {
  /** Only this side (the watermark is document-wide and is left alone). */ side?: SideName;
  /** Only these layers (side-level colours, the other layers and the watermark are left alone). */ layerIds?: string[];
};

const split = (path: string) => path.split(".").map((part) => (part.endsWith("[]") ? { key: part.slice(0, -2), list: true } : { key: part, list: false }));

/** -> the new document and how many colour values changed. Unchanged parts keep their identity; `from === to` is a no-op. */
export function replaceColour(document: CardDocument, from: string, to: string, options: ReplaceOptions = {}): { document: CardDocument; changed: number } {
  if (!HEX.test(from) || !HEX.test(to)) return { document, changed: 0 };
  const source = normaliseHex(from), target = normaliseHex(to);
  if (source === target) return { document, changed: 0 };
  let changed = 0;
  const change = (value: string) => {
    if (normaliseHex(value) !== source) return value;
    changed += 1;
    return target;
  };
  let next = document;
  for (const sideName of ["front", "back"] as const) {
    if (options.side && options.side !== sideName) continue;
    let side = next[sideName];
    for (const [path, kinds] of Object.entries(SIDE_COLOUR_PATHS)) {
      const parts = split(path);
      if (parts[0].key !== "layers") {
        if (!options.layerIds) side = mapPath(side, parts, change) as typeof side;
        continue;
      }
      const layers = side.layers.map((layer) => {
        if ((kinds.length && !kinds.includes(layer.kind)) || (options.layerIds && !options.layerIds.includes(layer.id))) return layer;
        return (mapPath({ layers: [layer] }, parts, change) as { layers: typeof side.layers }).layers[0];
      });
      if (layers.some((layer, index) => layer !== side.layers[index])) side = { ...side, layers };
    }
    if (side !== next[sideName]) next = { ...next, [sideName]: side };
  }
  if (!options.side && !options.layerIds) {
    const watermark = mapPath(next, split(WATERMARK_PATH), change) as CardDocument;
    if (watermark !== next) next = watermark;
  }
  return { document: next, changed };
}
