// Curved text (`curve_deg`): the TypeScript twin of apps/card_designs/rendering_curved.py `curve_plan`, held to
// fixtures/curve_plan.json (glyph positions within 0.01 mm). Pure: it takes the glyphs and their em advances, so the preview
// measures with the loaded face and the test with fixed numbers. One line; the arc length is the laid-out text width L, so
// r = L / |sweep|; a positive sweep arches up (rainbow), a negative one smiles. Points, origin at the box's top-left, y DOWN.
// Kerning is not applied; spans are flattened; text outside the Latin range is drawn straight.
import { MIN_PT } from "./textFit";

export const CURVE_ASCENT = 0.9;
export const CURVE_DESCENT = 0.25;
const STEP = 0.5;
const LATIN_LIMIT = 0x24f;

export type CurveGlyph = { text: string; x: number; y: number; rot: number; w: number };
export type CurvePlan = { size: number; radius: number; width: number; height: number; glyphs: CurveGlyph[] };
export type CurveInput = { glyphs: string[]; units: number[]; sweep_deg: number; size: number; tracking: number;
  align: "left" | "center" | "right"; valign: "top" | "middle" | "bottom"; box_w: number; box_h: number; shrink: boolean };

const round4 = (value: number) => Math.round(value * 1e4) / 1e4;

function extent(radius: number, sweep: number): [number, number] {
  const half = sweep / 2;
  return [sweep <= Math.PI ? 2 * radius * Math.sin(half) : 2 * radius, radius * (1 - Math.cos(half))];
}

export function curvePlan(input: CurveInput): CurvePlan {
  const { glyphs, units, sweep_deg: degrees, tracking, align, valign, box_w: boxW, box_h: boxH, shrink } = input;
  let size = input.size;
  const sweep = Math.abs(degrees) * Math.PI / 180;
  const sign = degrees > 0 ? 1 : -1;
  const count = glyphs.length;
  if (!count || !sweep) return { size, radius: 0, width: 0, height: 0, glyphs: [] };
  const floor = Math.min(size, MIN_PT);
  let widths: number[], length: number, radius: number, chord: number, sag: number, height: number;
  for (;;) {
    widths = units.map((unit) => unit * size);
    length = widths.reduce((sum, value) => sum + value, 0) + (count - 1) * tracking;
    radius = length / sweep;
    [chord, sag] = extent(radius, sweep);
    height = sag + size * (CURVE_ASCENT + CURVE_DESCENT);
    if (!shrink || size <= floor + 1e-6 || (chord <= boxW + 0.01 && height <= boxH + 0.01)) break;
    size = Math.max(floor, size - STEP);
  }
  const cx = { left: chord / 2, center: boxW / 2, right: boxW - chord / 2 }[align];
  const top = Math.max(0, { top: 0, middle: (boxH - height) / 2, bottom: boxH - height }[valign]);
  const edge = top + CURVE_ASCENT * size;
  const placed: CurveGlyph[] = [];
  let at = 0;
  glyphs.forEach((text, index) => {
    const width = widths[index];
    const angle = (at + width / 2 - length / 2) / radius;
    const x = cx + radius * Math.sin(angle);
    const y = sign > 0 ? edge + radius - radius * Math.cos(angle) : edge + sag - radius + radius * Math.cos(angle);
    placed.push({ text, x: round4(x), y: round4(y), rot: round4(sign * angle * 180 / Math.PI), w: round4(width) });
    at += width + tracking;
  });
  return { size, radius: round4(radius), width: round4(chord), height: round4(height), glyphs: placed };
}

/** True when every character is in the Latin / Latin-extended range curved text supports. */
export const isCurvable = (text: string) => [...text].every((char) => char.codePointAt(0)! <= LATIN_LIMIT);

/** Glyph clusters (a letter with its combining marks stays together). */
export function glyphClusters(text: string): string[] {
  const Segmenter = (Intl as unknown as { Segmenter?: new (locale?: string, options?: { granularity: string }) =>
    { segment: (value: string) => Iterable<{ segment: string }> } }).Segmenter;
  if (Segmenter) return [...new Segmenter(undefined, { granularity: "grapheme" }).segment(text)].map((part) => part.segment);
  return [...text];
}
