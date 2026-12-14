/// <reference lib="es2022.intl" />

import { cardFontStack } from "./fontLoader";

// Shrink-to-fit for the on-screen card, mirroring apps/card_designs/rendering_text.py so
// the designer shows what prints: wrap at the design size and shrink in 0.5 pt steps
// until the lines fit the box (6 pt floor), but keep a short value such as a name on
// ONE line, down to 60 % of its size, whenever wrapping would have to shrink it anyway.

export const MIN_PT = 6;
export const ONE_LINE_FLOOR = 0.6;
const CARD_BASELINE_RATIO = 0.9;

export type FitStyle = { family: string; weight: number; sizePt: number; lineHeight: number; trackingPt: number;
  uppercase?: boolean; shrink: boolean };
export type Measure = (text: string, sizePt: number) => number; // width in pt

let context: CanvasRenderingContext2D | null | undefined;
let contextFontEpoch: number | undefined;
const segmenter = typeof Intl.Segmenter === "function" ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;

function graphemes(text: string) {
  return segmenter ? Array.from(segmenter.segment(text), ({ segment }) => segment) : Array.from(text);
}

function measurementContext(fontEpoch?: number) {
  // Refresh the measurement context when a loaded font may have replaced a fallback face.
  if (context === undefined || (fontEpoch !== undefined && fontEpoch !== contextFontEpoch)) {
    contextFontEpoch = fontEpoch;
    try {
      context = typeof document !== "undefined" ? document.createElement("canvas").getContext("2d") : null;
    } catch { context = null; }
  }
  return context;
}

/** A canvas measurer for one family/weight; widths in points (1 CSS px is treated as 1 pt). */
export function canvasMeasure(style: Pick<FitStyle, "family" | "weight" | "trackingPt">, fontEpoch?: number): Measure | null {
  const ctx = measurementContext(fontEpoch);
  if (!ctx) return null;
  return (text, sizePt) => {
    ctx.font = `${style.weight} ${sizePt}px ${cardFontStack(style.family, style.weight)}`;
    return ctx.measureText(text).width + Math.max(0, [...text].length - 1) * style.trackingPt;
  };
}

export function wrap(text: string, sizePt: number, boxWidth: number, measure: Measure): string[];
export function wrap(text: string, sizePt: number, boxWidth: number, measure: Measure, strict: true): string[] | null;
export function wrap(text: string, sizePt: number, boxWidth: number, measure: Measure, strict = false) {
  const lines: string[] = [];
  for (const paragraph of text.split("\n")) {
    let line = "";
    for (const word of paragraph.split(" ")) {
      const candidate = line ? `${line} ${word}` : word;
      if (measure(candidate, sizePt) <= boxWidth) { line = candidate; continue; }
      if (line) lines.push(line);
      line = "";
      for (const cluster of graphemes(word)) {
        if ((line || strict) && measure(line + cluster, sizePt) > boxWidth) {
          if (!line) return null;
          lines.push(line);
          line = "";
        }
        line += cluster;
      }
    }
    lines.push(line);
  }
  return lines;
}

/** The fitted size and display lines. Box sizes are in points. */
export function fitText(text: string, style: FitStyle, boxWidth: number, boxHeight: number, measure: Measure | null) {
  const value = style.uppercase ? text.toUpperCase() : text;
  if (!measure || !value) return { sizePt: style.sizePt, oneLine: false, lines: value.split("\n") };
  let size = style.sizePt;
  let lines = wrap(value, size, boxWidth, measure);
  while (style.shrink && size > MIN_PT && lines.length * size * style.lineHeight > boxHeight) {
    size = Math.max(MIN_PT, size - 0.5);
    lines = wrap(value, size, boxWidth, measure);
  }
  if (lines.length > 1 && style.shrink && !value.includes("\n")) {
    const floor = Math.max(MIN_PT, style.sizePt * ONE_LINE_FLOOR);
    for (let single = style.sizePt; single >= floor - 0.001; single -= 0.25) {
      if (single * style.lineHeight <= boxHeight + 0.01 && measure(value, single) <= boxWidth) {
        if (single >= size) return { sizePt: single, oneLine: true, lines: [value] };
        break;
      }
    }
  }
  const capacity = Math.max(1, Math.floor(boxHeight / (size * style.lineHeight)));
  if (lines.length > capacity) {
    lines = lines.slice(0, capacity);
    const last = graphemes(lines[capacity - 1]);
    while (last.length && measure(last.join("") + "…", size) > boxWidth) last.pop();
    lines[capacity - 1] = last.join("").trimEnd() + "…";
  }
  return { sizePt: size, oneLine: lines.length === 1, lines };
}

/** Baseline from the top of an HTML line box with line-height: 1, in CSS pixels. */
export function lineBoxBaseline(size: number, family = "sans-serif", weight: string | number = 400) {
  const ctx = measurementContext();
  if (!ctx) return size * CARD_BASELINE_RATIO;
  ctx.font = `${weight} ${size}px ${family}`;
  const { fontBoundingBoxAscent: ascent, fontBoundingBoxDescent: descent } = ctx.measureText("M");
  // CSS divides the extra leading equally above and below the font box.
  const baseline = ascent + (size - ascent - descent) / 2;
  return Number.isFinite(baseline) ? baseline : size * CARD_BASELINE_RATIO;
}

/** PDF baselines measured down from the box top. All inputs use the same unit. */
export function cardTextBaselines(size: number, lineHeight: number, lineCount: number, height: number,
  valign: "top" | "middle" | "bottom" = "top") {
  const leading = size * lineHeight;
  const spare = height - lineCount * leading;
  const offset = { top: 0, middle: spare / 2, bottom: spare }[valign];
  return { first: size * CARD_BASELINE_RATIO + Math.max(0, offset), leading };
}
