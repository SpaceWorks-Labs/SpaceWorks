// Distance indicators (Canva-style): the gap in millimetres from a box to its nearest neighbour or card edge in each
// of the four directions, shown while a layer moves or resizes and in measure mode (Alt over another layer).
// Pure functions of the side, so they are testable; nothing here is stored in the document.
import type { Side } from "./cardTypes";
import { round1 } from "./cardGeometry";
import type { Box } from "./selection";

/** One measured gap: along `axis`, from `from` to `to` (mm on that axis), drawn at `cross` (mm on the other axis). */
export type Gap = { axis: "x" | "y"; from: number; to: number; cross: number; mm: number };

/** Gaps longer than this are not drawn (they only add clutter). */
export const GAP_RADIUS_MM = 20;
const MIN_GAP_MM = 0.05;

const overlap = (a0: number, a1: number, b0: number, b1: number) => Math.min(a1, b1) - Math.max(a0, b0);

/** The gap between two boxes along one axis, or null when they overlap on that axis or do not face each other on the other. */
function between(a: Box, b: Box, axis: "x" | "y"): Gap | null {
  const [p, s, cp, cs] = axis === "x" ? (["x", "w", "y", "h"] as const) : (["y", "h", "x", "w"] as const);
  if (overlap(a[cp], a[cp] + a[cs], b[cp], b[cp] + b[cs]) <= 0) return null;
  const aEnd = a[p] + a[s], bEnd = b[p] + b[s];
  const [from, to] = bEnd <= a[p] ? [bEnd, a[p]] : b[p] >= aEnd ? [aEnd, b[p]] : [0, 0];
  if (to - from < MIN_GAP_MM) return null;
  const lo = Math.max(a[cp], b[cp]), hi = Math.min(a[cp] + a[cs], b[cp] + b[cs]);
  return { axis, from: round1(from), to: round1(to), cross: round1((lo + hi) / 2), mm: round1(to - from) };
}

/** Measure mode: the horizontal and vertical gap between exactly two boxes (when they face each other). */
export function gapsBetween(a: Box, b: Box): Gap[] {
  return [between(a, b, "x"), between(a, b, "y")].filter((gap): gap is Gap => Boolean(gap));
}

/** The nearest non-overlapping neighbour or card edge in each of the four directions, within `radius` mm. */
export function nearestGaps(side: Side, box: Box, exclude: string[] = [], radius = GAP_RADIUS_MM): Gap[] {
  const skip = new Set(exclude);
  const others: Box[] = side.layers.filter((layer) => !skip.has(layer.id) && !layer.hidden)
    .map((layer) => ({ x: layer.x_mm, y: layer.y_mm, w: layer.w_mm, h: layer.h_mm }));
  const edges: Box[] = [
    { x: -1, y: box.y, w: 1, h: box.h }, { x: side.page_width_mm, y: box.y, w: 1, h: box.h },
    { x: box.x, y: -1, w: box.w, h: 1 }, { x: box.x, y: side.page_height_mm, w: box.w, h: 1 },
  ];
  const result: Gap[] = [];
  for (const axis of ["x", "y"] as const) {
    const found = [...others, ...edges].map((other) => between(box, other, axis)).filter((gap): gap is Gap => Boolean(gap));
    const length = axis === "x" ? box.w : box.h;
    const before = found.filter((gap) => gap.to <= box[axis] + MIN_GAP_MM).sort((a, b) => a.mm - b.mm)[0];
    const after = found.filter((gap) => gap.from >= box[axis] + length - MIN_GAP_MM).sort((a, b) => a.mm - b.mm)[0];
    for (const gap of [before, after]) if (gap && gap.mm <= radius) result.push(gap);
  }
  return result;
}
