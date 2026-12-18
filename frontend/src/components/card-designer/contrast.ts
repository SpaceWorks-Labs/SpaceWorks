// Keep the studio's preflight aligned with apps/card_designs/contrast.py.
import type { Background, GradientSpec, Side } from "./cardTypes";

export const MINIMUM_RATIO = 4.5;
type RGB = [number, number, number];

export function rgb(hex: string): RGB {
  const value = hex.replace("#", "");
  return [0, 2, 4].map((index) => parseInt(value.slice(index, index + 2), 16)) as RGB;
}

export function luminance([r, g, b]: RGB) {
  const channel = (colour: number) => {
    const value = colour / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

export function ratio(a: RGB, b: RGB) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const blend = (under: RGB, over: RGB, alpha: number) =>
  under.map((channel, index) => channel * (1 - alpha) + over[index] * alpha) as RGB;

function gradientAt(spec: GradientSpec, x: number, y: number, width: number, height: number, overlay = false) {
  let position: number;
  if (spec.type === "radial") {
    const half = (Math.hypot(width / 2, height / 2) || 1) * (spec.radius_pct ?? 100) / 100;
    position = Math.hypot(x - width * (spec.cx_pct ?? 50) / 100, y - height * (spec.cy_pct ?? 50) / 100) / half;
  } else {
    const angle = (spec.angle_deg ?? 0) * Math.PI / 180;
    const dx = Math.sin(angle), dy = -Math.cos(angle);
    position = ((x - width / 2) * dx + (y - height / 2) * dy) / (Math.abs(width * dx) + Math.abs(height * dy) || 1) + 0.5;
  }
  const at = Math.min(1, Math.max(0, position)) * 100;
  const stops = overlay ? spec.stops : [...spec.stops].sort((a, b) => a.at - b.at);
  let previous = stops[0];
  for (const stop of stops) {
    if (at <= stop.at) {
      const mix = (at - previous.at) / (stop.at - previous.at || 1);
      const startAlpha = previous.alpha_pct ?? 100;
      return { colour: blend(rgb(previous.colour), rgb(stop.colour), mix),
        alpha: (startAlpha + ((stop.alpha_pct ?? 100) - startAlpha) * mix) / 100 };
    }
    previous = stop;
  }
  return { colour: rgb(previous.colour), alpha: (previous.alpha_pct ?? 100) / 100 };
}

function backgroundAt(background: Background, x: number, y: number, width: number, height: number,
  assetColours: Record<string, string>): RGB {
  if (background.kind === "colour") return rgb(background.colour);
  if (background.kind === "image") return blend(rgb(assetColours[background.asset_id] ?? "#808080"), [0, 0, 0], background.dim_pct / 100);
  return gradientAt(background, x, y, width, height).colour;
}

/** The lowest contrast ratio among the layer's text colours, or null for layers the server skips. */
export function layerContrast(side: Side, index: number, assetColours: Record<string, string> = {}) {
  const layer = side.layers[index];
  if (!layer || layer.hidden || layer.decorative || !layer.colour
    || (layer.kind !== "text" && layer.kind !== "data_field" && layer.kind !== "certificate_id")) return null;
  const x = layer.x_mm + layer.w_mm / 2, y = layer.y_mm + layer.h_mm / 2;
  let under = backgroundAt(side.background, x, y, side.page_width_mm, side.page_height_mm, assetColours);
  if (side.overlay) {
    const overlay = gradientAt(side.overlay, x, y, side.page_width_mm, side.page_height_mm, true);
    under = blend(under, overlay.colour, overlay.alpha);
  }
  for (const below of side.layers.slice(0, index)) {
    if (below.hidden || !below.fill || (below.kind !== "shape" && below.kind !== "band")) continue;
    if (below.kind === "shape" && below.shape === "line") continue;
    if (x >= below.x_mm && x <= below.x_mm + below.w_mm && y >= below.y_mm && y <= below.y_mm + below.h_mm) {
      under = blend(under, rgb(below.fill), (below.opacity ?? 100) / 100);
    }
  }
  const opacity = (layer.opacity ?? 100) / 100;
  if (layer.highlight) under = blend(under, rgb(layer.highlight.colour), opacity);
  const colours = [layer.colour, ...(layer.spans ?? []).flatMap(span => span.colour ? [span.colour] : [])];
  return Math.min(...colours.map(colour => ratio(blend(under, rgb(colour), opacity), under)));
}

export function unreadable(side: Side, assetColours: Record<string, string> = {}) {
  return side.layers.filter((_layer, index) => (layerContrast(side, index, assetColours) ?? Infinity) < MINIMUM_RATIO);
}
