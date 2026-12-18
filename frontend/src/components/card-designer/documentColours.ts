// Document colours (K2): every colour a design uses, found by walking the colour-bearing paths of the document. The path table
// is the TS copy of backend layout_canva.SIDE_COLOUR_PATHS; canvaColours.test.ts holds it equal to fixtures/colour_paths.json so
// a future colour key cannot silently escape "replace this colour everywhere" (replaceColour.ts walks the same table).
import type { CardDocument, SideName } from "./cardTypes";

/** Path relative to a side (`[]` marks a list) -> the layer kinds that can carry it (empty = any side-level or any kind). */
export const SIDE_COLOUR_PATHS: Record<string, readonly string[]> = {
  "background.colour": [], "background.fallback": [], "background.stops[].colour": [], "overlay.stops[].colour": [],
  "pattern.colour": [],
  "layers[].colour": ["text", "data_field", "perforation", "icon", "signature", "signature_row", "certificate_id"],
  "layers[].fill": ["shape", "band", "seal"],
  "layers[].stroke": ["shape", "seal"],
  "layers[].stroke.colour": ["text", "data_field"],
  "layers[].fill_gradient.stops[].colour": ["shape", "band"],
  "layers[].shadow.colour": ["text", "data_field", "image", "photo", "shape", "band"],
  "layers[].outline.colour": ["image", "photo"],
  "layers[].highlight.colour": ["text", "data_field"],
  "layers[].underline.colour": ["text", "data_field"],
  "layers[].spans[].colour": ["text"],
  "layers[].duotone_dark": ["photo", "image"], "layers[].duotone_light": ["photo", "image"],
  "layers[].pattern.colour": ["shape", "band"],
  "layers[].rule.colour": ["signature", "signature_row"],
  "layers[].ring_text_colour": ["seal"], "layers[].label_style.colour": ["seal"],
};
export const WATERMARK_PATH = "watermark.colour";
export const HEX = /^#[0-9A-Fa-f]{6}$/;
export const normaliseHex = (value: string) => value.toUpperCase();

type Node = Record<string, unknown>;
type Segment = { key: string; list: boolean };

const parsed = new Map<string, Segment[]>();
function segments(path: string): Segment[] {
  let found = parsed.get(path);
  if (!found) {
    found = path.split(".").map((part) => (part.endsWith("[]") ? { key: part.slice(0, -2), list: true } : { key: part, list: false }));
    parsed.set(path, found);
  }
  return found;
}

/** Rewrite every colour string at `path` (a side-relative path) under `node` with `change`; returns the same object when
 *  nothing changed, so unchanged parts keep their identity. */
export function mapPath(node: unknown, path: Segment[], change: (value: string) => string): unknown {
  if (path.length === 0) return typeof node === "string" && HEX.test(node) ? change(node) : node;
  if (node === null || typeof node !== "object") return node;
  const [head, ...rest] = path;
  const value = (node as Node)[head.key];
  if (value === undefined || value === null) return node;
  let next: unknown;
  if (head.list) {
    if (!Array.isArray(value)) return node;
    const items = value.map((item) => mapPath(item, rest, change));
    next = items.some((item, index) => item !== value[index]) ? items : value;
  } else next = mapPath(value, rest, change);
  return next === value ? node : { ...(node as Node), [head.key]: next };
}

/** Visit every colour of one side: (path, value, layerId?) */
export function visitSide(side: CardDocument["front"], visit: (path: string, hex: string, layerId?: string, name?: string) => void) {
  for (const [path, kinds] of Object.entries(SIDE_COLOUR_PATHS)) {
    const parts = segments(path);
    if (parts[0].key !== "layers") {
      mapPath(side, parts, (hex) => { visit(path, hex); return hex; });
      continue;
    }
    for (const layer of side.layers ?? []) {
      if (kinds.length && !kinds.includes(layer.kind)) continue;
      mapPath({ layers: [layer] }, parts, (hex) => { visit(path, hex, layer.id, layer.name); return hex; });
    }
  }
}

export type DocumentColour = { hex: string; count: number; where: { side: SideName | "watermark"; path: string; layerId?: string }[] };

/** Every colour the document uses, most used first, with where each occurs (both sides and the watermark). */
export function collectColours(document: CardDocument): DocumentColour[] {
  const found = new Map<string, DocumentColour>();
  const add = (hex: string, where: DocumentColour["where"][number]) => {
    const key = normaliseHex(hex);
    const row = found.get(key) ?? { hex: key, count: 0, where: [] };
    row.count += 1;
    row.where.push(where);
    found.set(key, row);
  };
  for (const side of ["front", "back"] as const) {
    if (side === "back" && !document.back_enabled && !(document.back?.layers?.length)) continue;
    visitSide(document[side], (path, hex, layerId) => add(hex, { side, path, layerId }));
  }
  const watermark = document.watermark;
  if (watermark && watermark.kind !== "none" && HEX.test(watermark.colour ?? "")) add(watermark.colour, { side: "watermark", path: WATERMARK_PATH });
  return [...found.values()].sort((a, b) => b.count - a.count || a.hex.localeCompare(b.hex));
}
