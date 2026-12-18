// "Apply brand to both sides" (CARD-STUDIO-CANVA section 7): the space's heading font goes on the larger text, its body font
// on the rest, on the front AND the back, as one document change (one undo step). Rich-text spans keep their own font.
import type { CardDocument, Layer, SideName } from "./cardTypes";
import { nearestWeight } from "./studioFonts";

/** On a standard card (53.98 mm tall) text of 14 pt or more is a heading; the threshold scales with the card's height. */
export const HEADING_PT = 14;
const STANDARD_HEIGHT_MM = 53.98;
const TEXT = new Set(["text", "data_field"]);

export type BrandFonts = { heading?: string; body?: string };

export function applyBrandFonts(document: CardDocument, fonts: BrandFonts): { document: CardDocument; changed: number } {
  let changed = 0;
  const next = { ...document };
  (["front", "back"] as SideName[]).forEach((name) => {
    const side = document[name];
    const threshold = HEADING_PT * (side.page_height_mm / STANDARD_HEIGHT_MM);
    const layers = side.layers.map((layer): Layer => {
      if (!TEXT.has(layer.kind)) return layer;
      const family = (layer.font_size_pt ?? 10) >= threshold ? fonts.heading : fonts.body;
      if (!family || layer.font_family === family) return layer;
      changed += 1;
      return { ...layer, font_family: family, font_weight: nearestWeight(family, layer.font_weight ?? 400) };
    });
    next[name] = { ...side, layers };
  });
  return { document: changed ? next : document, changed };
}
