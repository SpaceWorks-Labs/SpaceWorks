// Element presets (E2-E8): lines and arrows, dividers, frames, corner accents, bands, badges. Each preset is a list of ORDINARY
// layers (grouped when it has more than one), so it ungroups, recolours, flips and prints like anything else; nothing here is
// a new layer kind. Presets sit inside the document's safe area and never push a side past the layer cap.
import { t } from "@lingui/core/macro";

import type { CardDocument, Layer, Side, SideName } from "./cardTypes";
import { round1, SAFE_AREA_MM } from "./cardGeometry";
import { MAX_LAYERS, newLayer } from "./designDocument";
import { groupLayers } from "./selection";

const INK = "#142C2A", TEAL = "#006E63", CITRON = "#DFFF8F", CREAM = "#FFF4E8";

export type PresetGroup = "lines" | "frames" | "bands" | "badges";
export type PresetContext = { side: Side; stock: string; safe: number };
export type Preset = { id: string; group: PresetGroup; label: () => string; /** One layer: also offered from the Add panel. */ single: boolean;
  build: (context: PresetContext) => Layer[] };

const shape = (context: PresetContext, shapeName: NonNullable<Layer["shape"]>, box: [number, number, number, number], extra: Partial<Layer>) =>
  newLayer("shape", context.side, context.stock, { shape: shapeName, x_mm: round1(box[0]), y_mm: round1(box[1]), w_mm: round1(box[2]),
    h_mm: round1(box[3]), fill: null, stroke: INK, stroke_mm: 0.3, radius_mm: 0, ...extra });

const band = (context: PresetContext, box: [number, number, number, number], extra: Partial<Layer>) =>
  newLayer("band", context.side, context.stock, { x_mm: round1(box[0]), y_mm: round1(box[1]), w_mm: round1(box[2]), h_mm: round1(box[3]),
    fill: TEAL, ...extra });

/** A horizontal line centred on the side, `span` of its inner width long, at vertical position `at` (0-1). */
function rule({ side, safe, stock }: PresetContext, extra: Partial<Layer>, at = 0.5, span = 0.7, yOffset = 0): Layer {
  const inner = side.page_width_mm - 2 * safe, w = round1(inner * span);
  return newLayer("shape", side, stock, { shape: "line", fill: null, stroke: INK, stroke_mm: 0.4, radius_mm: 0, w_mm: w, h_mm: 0.6,
    x_mm: round1((side.page_width_mm - w) / 2), y_mm: round1(side.page_height_mm * at - 0.3 + yOffset), ...extra });
}

const diamond = (context: PresetContext, size: number, x: number, y: number) =>
  shape(context, "diamond", [x, y, size, size], { fill: INK, stroke: null });

const inner = ({ side, safe }: PresetContext) => ({ x: safe, y: safe, w: side.page_width_mm - 2 * safe, h: side.page_height_mm - 2 * safe });

function frame(context: PresetContext, double: boolean): Layer[] {
  const { x, y, w, h } = inner(context);
  const outer = shape(context, "rect", [x, y, w, h], { stroke_mm: double ? 0.6 : 0.4, name: t`Frame` });
  if (!double) return [outer];
  const gap = 1.6;
  return [outer, shape(context, "rect", [x + gap, y + gap, w - 2 * gap, h - 2 * gap], { stroke_mm: 0.25, name: t`Inner frame` })];
}

function corners(context: PresetContext): Layer[] {
  const { x, y, w, h } = inner(context), size = round1(Math.min(8, w / 4, h / 4));
  const bracket = (name: string, left: boolean, top: boolean) => shape(context, "bracket", [left ? x : x + w - size, top ? y : y + h - size, size, size],
    { stroke_mm: 0.8, name, ...(left ? {} : { flip_x: true }), ...(top ? {} : { flip_y: true }) });
  return [bracket(t`Corner top left`, true, true), bracket(t`Corner top right`, false, true),
    bracket(t`Corner bottom left`, true, false), bracket(t`Corner bottom right`, false, false)];
}

function badge(context: PresetContext, sealed: boolean): Layer[] {
  const { side, stock } = context, size = round1(Math.min(18, side.page_width_mm * 0.3, side.page_height_mm * 0.3));
  const x = round1((side.page_width_mm - size) / 2), y = round1((side.page_height_mm - size) / 2);
  const text = newLayer("text", side, stock, { text: t`Member`, font_size_pt: 6, font_weight: 700, colour: CREAM, align: "center", valign: "middle",
    x_mm: x, y_mm: round1(y + size * 0.58), w_mm: size, h_mm: round1(size * 0.28), uppercase: true, tracking_pt: 0.6, name: t`Badge text` });
  const icon = newLayer("icon", side, stock, { icon: "star", colour: CITRON, x_mm: round1(x + size * 0.3), y_mm: round1(y + size * 0.18),
    w_mm: round1(size * 0.4), h_mm: round1(size * 0.4), name: t`Badge icon` });
  if (!sealed) return [shape(context, "circle", [x, y, size, size], { fill: TEAL, stroke: null, name: t`Badge` }), icon, text];
  return [shape(context, "circle", [x, y, size, size], { fill: TEAL, stroke: null, name: t`Seal` }),
    shape(context, "ring", [x + size * 0.07, y + size * 0.07, size * 0.86, size * 0.86], { stroke: CITRON, stroke_mm: 0.4, name: t`Seal ring` }), icon, text];
}

export const PRESETS: Preset[] = [
  { id: "line", group: "lines", single: true, label: () => t`Line`, build: (c) => [rule(c, { name: t`Line` })] },
  { id: "line-dashed", group: "lines", single: true, label: () => t`Dashed line`, build: (c) => [rule(c, { dash: "dashed", name: t`Dashed line` })] },
  { id: "line-dotted", group: "lines", single: true, label: () => t`Dotted line`, build: (c) => [rule(c, { dash: "dotted", name: t`Dotted line` })] },
  { id: "arrow", group: "lines", single: true, label: () => t`Arrow`, build: (c) => [rule(c, { arrow: "end", name: t`Arrow` })] },
  { id: "arrow-both", group: "lines", single: true, label: () => t`Double arrow`, build: (c) => [rule(c, { arrow: "both", name: t`Double arrow` })] },
  { id: "divider-double", group: "lines", single: false, label: () => t`Double divider`,
    build: (c) => [rule(c, { name: t`Divider`, stroke_mm: 0.3 }, 0.5, 0.7, -0.6), rule(c, { name: t`Divider`, stroke_mm: 0.3 }, 0.5, 0.7, 0.6)] },
  { id: "divider-ornament", group: "lines", single: false, label: () => t`Ornament divider`, build: (c) => {
    const w = c.side.page_width_mm, mid = w / 2, y = c.side.page_height_mm / 2, span = (w - 2 * c.safe) * 0.7, half = (span - 4) / 2;
    return [rule(c, { name: t`Divider left`, w_mm: round1(half), x_mm: round1(mid - 2 - half) }), diamond(c, 2.4, round1(mid - 1.2), round1(y - 1.2)),
      rule(c, { name: t`Divider right`, w_mm: round1(half), x_mm: round1(mid + 2) })];
  } },
  { id: "frame", group: "frames", single: true, label: () => t`Frame`, build: (c) => frame(c, false) },
  { id: "frame-double", group: "frames", single: false, label: () => t`Double frame`, build: (c) => frame(c, true) },
  { id: "corners", group: "frames", single: false, label: () => t`Corner accents`, build: corners },
  { id: "band-top", group: "bands", single: true, label: () => t`Top band`, build: (c) => {
    const { x, y, w } = inner(c);
    return [band(c, [x, y, w, c.side.page_height_mm * 0.16], { radius_mm: 2, name: t`Top band` })];
  } },
  { id: "band-bottom", group: "bands", single: true, label: () => t`Bottom band`, build: (c) => {
    const { x, y, w, h } = inner(c), height = c.side.page_height_mm * 0.16;
    return [band(c, [x, y + h - height, w, height], { radius_mm: 2, name: t`Bottom band` })];
  } },
  { id: "strip-left", group: "bands", single: true, label: () => t`Side strip`, build: (c) => {
    const { x, y, h } = inner(c);
    return [band(c, [x, y, c.side.page_width_mm * 0.1, h], { radius_mm: 2, name: t`Side strip` })];
  } },
  { id: "pill", group: "bands", single: true, label: () => t`Floating pill`, build: (c) => {
    const w = round1(Math.min(30, c.side.page_width_mm * 0.5)), h = 5;
    return [band(c, [(c.side.page_width_mm - w) / 2, (c.side.page_height_mm - h) / 2, w, h], { radius_mm: h / 2, name: t`Pill` })];
  } },
  { id: "badge", group: "badges", single: false, label: () => t`Badge`, build: (c) => badge(c, false) },
  { id: "badge-seal", group: "badges", single: false, label: () => t`Seal badge`, build: (c) => badge(c, true) },
];

export const presetContext = (document: CardDocument, sideName: SideName): PresetContext =>
  ({ side: document[sideName], stock: document.stock, safe: document.guides?.safe_mm ?? SAFE_AREA_MM });

/** Add a preset to a side as ONE edit: its layers on top, grouped when there are several. Refused (document unchanged, empty
 *  ids) when the side could not hold them all. */
export function insertPreset(document: CardDocument, sideName: SideName, id: string): { document: CardDocument; ids: string[] } {
  const preset = PRESETS.find((item) => item.id === id);
  if (!preset) return { document, ids: [] };
  const layers = preset.build(presetContext(document, sideName));
  if (document[sideName].layers.length + layers.length > MAX_LAYERS) return { document, ids: [] };
  const added = { ...document, [sideName]: { ...document[sideName], layers: [...document[sideName].layers, ...layers] } } as CardDocument;
  const ids = layers.map((layer) => layer.id);
  return { document: groupLayers(added, sideName, ids), ids };
}
