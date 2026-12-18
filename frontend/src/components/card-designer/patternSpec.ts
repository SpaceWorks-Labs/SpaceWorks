// Vector patterns, the TypeScript twin of apps/card_designs/rendering_pattern.py `primitives`: the same primitive list (mm,
// top-left origin, 3 decimals) is drawn by reportlab for print and rendered here as plain SVG elements, so the preview cannot
// drift from the card. Golden: fixtures/canva_pattern_cases.json (compared within 0.002 mm by canvaPatternParity.test.ts).
import type { Pattern } from "./cardTypes";
import { hexToRgb } from "./studioMath";

export type PatternPrimitive =
  | { t: "dot"; x: number; y: number; r: number }
  | { t: "line"; x1: number; y1: number; x2: number; y2: number }
  | { t: "path"; points: [number, number][]; closed: boolean };

export const MIN_SCALE_MM = 1.5;
export const MAX_SCALE_MM = 20;
/** The server refuses a pattern whose estimated primitive count (area / scale^2) is above this. */
export const MAX_PATTERN_PRIMITIVES = 6000;
export const DEFAULT_PATTERN: Pattern = { kind: "dots", colour: "#006E63", scale_mm: 4 };

const r = (value: number) => Math.round(value * 1000) / 1000 + 0;
const line = (x1: number, y1: number, x2: number, y2: number): PatternPrimitive => ({ t: "line", x1: r(x1), y1: r(y1), x2: r(x2), y2: r(y2) });
const path = (points: [number, number][], closed = false): PatternPrimitive => ({ t: "path", points: points.map(([x, y]) => [r(x), r(y)]), closed });
const thickness = (pattern: Pattern) => pattern.thickness_pct ?? 20;
const count = (n: number) => Array.from({ length: Math.max(0, n) }, (_v, index) => index);

export const patternStrokeMm = (pattern: Pattern) => Math.max(0.05, Math.round(pattern.scale_mm * thickness(pattern)) / 100);

/** The smallest scale the server accepts for an area (so the control can refuse a too-fine pattern before saving). */
export const minScaleFor = (w: number, h: number) =>
  Math.min(MAX_SCALE_MM, Math.max(MIN_SCALE_MM, Math.ceil(Math.sqrt((w * h) / MAX_PATTERN_PRIMITIVES) * 10) / 10));

function stripes(angleDeg: number, scale: number, w: number, h: number) {
  const angle = angleDeg * Math.PI / 180, dx = Math.cos(angle), dy = Math.sin(angle), nx = -dy, ny = dx;
  const projections = [[0, 0], [w, 0], [0, h], [w, h]].map(([px, py]) => nx * px + ny * py);
  const reach = Math.hypot(w, h), out: PatternPrimitive[] = [];
  for (let k = Math.ceil(Math.min(...projections) / scale); k <= Math.floor(Math.max(...projections) / scale); k += 1) {
    out.push(line(nx * k * scale - dx * reach, ny * k * scale - dy * reach, nx * k * scale + dx * reach, ny * k * scale + dy * reach));
  }
  return out;
}

/** The primitives of `pattern` over a w x h mm box. Mirror of `rendering_pattern.primitives`. */
export function patternPrimitives(pattern: Pattern, w: number, h: number): PatternPrimitive[] {
  const scale = Number.isFinite(pattern.scale_mm) ? Math.max(MIN_SCALE_MM, Math.min(MAX_SCALE_MM, pattern.scale_mm)) : DEFAULT_PATTERN.scale_mm;
  const angle = pattern.angle_deg ?? 0;
  switch (pattern.kind) {
    case "dots": {
      const radius = r(scale * thickness(pattern) / 100);
      return count(Math.ceil(h / scale)).flatMap((j) => count(Math.ceil(w / scale)).map((i): PatternPrimitive =>
        ({ t: "dot", x: r((i + 0.5) * scale), y: r((j + 0.5) * scale), r: radius })));
    }
    case "lines": return stripes(angle, scale, w, h);
    case "crosshatch": return [...stripes(angle + 45, scale, w, h), ...stripes(angle + 135, scale, w, h)];
    case "grid": return [...count(Math.floor(w / scale) + 1).map((k) => line(k * scale, 0, k * scale, h)),
      ...count(Math.floor(h / scale) + 1).map((k) => line(0, k * scale, w, k * scale))];
    case "chevron": return count(Math.ceil(h / scale) + 1).map((row) =>
      path(count(2 * Math.ceil(w / scale) + 1).map((i): [number, number] => [i * scale / 2, row * scale + (i % 2 ? scale / 2 : 0)])));
    case "waves": return count(Math.ceil(h / scale) + 1).map((row) =>
      path(count(Math.ceil((w + scale) / (scale / 8)) + 1).map((i): [number, number] =>
        [i * scale / 8, row * scale + scale / 4 * Math.sin(Math.PI * i / 8)])));
    default: {
      const radius = scale / Math.sqrt(3), rows = Math.ceil((h + radius) / (1.5 * radius)) + 1, out: PatternPrimitive[] = [];
      for (let row = 0; row < rows; row += 1) {
        const cy = row * 1.5 * radius, offset = row % 2 ? scale / 2 : 0;
        for (let column = -1; column < Math.ceil(w / scale) + 2; column += 1) {
          const cx = column * scale + offset;
          out.push(path(count(6).map((k): [number, number] => [cx + radius * Math.cos((-90 + 60 * k) * Math.PI / 180),
            cy + radius * Math.sin((-90 + 60 * k) * Math.PI / 180)]), true));
        }
      }
      return out;
    }
  }
}

/** The colour the server prints a pattern in: its own, or black / white on a one-colour (mono) card. */
export function patternColour(pattern: Pattern, mono: boolean) {
  if (!mono) return pattern.colour;
  const [red, green, blue] = hexToRgb(pattern.colour).map((value) => {
    const channel = value / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue < 0.4 ? "#000000" : "#FFFFFF";
}
