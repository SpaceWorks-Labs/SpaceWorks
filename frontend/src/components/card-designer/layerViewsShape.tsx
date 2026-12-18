// Shape and band drawing of the studio: gradients, arch, circle, rounded, polygons, shadow, flips, arrowheads and dashes,
// corner brackets, rings and vector patterns. Static drawing; the canvas adds interaction. Lane L2 owns this file.
import { useId, type ReactNode } from "react";

import type { Layer, Pattern } from "./cardTypes";
import { patternColour, patternPrimitives, patternStrokeMm } from "./patternSpec";
import { ACCENT_SHAPES, bracketPoints, dashPattern, lineGeometry, polygonPoints, POLYGON_SHAPES, ringGeometry, roundedRadius } from "./studioMath";
import { archPath, shadowStyle, useGradientDef } from "./studioSvg";

const INK = "#142C2A";
const MONO_INK = "#000000";
const isPolygon = (shape?: string) => (POLYGON_SHAPES as readonly string[]).includes(shape ?? "");
const isAccent = (shape?: string) => (ACCENT_SHAPES as readonly string[]).includes(shape ?? "");

/** Shapes are drawn as SVG when they use a v3 or Canva feature (gradient, arch, circle, rounded, shadow, pattern, arrows,
 *  dashes, brackets, rings). A band qualifies too when it has a gradient, a pattern or a flip. */
export function usesSvgShape(layer: Layer) {
  return layer.shape === "arch" || layer.shape === "circle" || layer.shape === "rounded" || Boolean(layer.fill_gradient)
    || isPolygon(layer.shape) || isAccent(layer.shape) || Boolean(layer.shadow) || Boolean(layer.flip_x || layer.flip_y)
    || Boolean(layer.pattern) || Boolean(layer.arrow || layer.dash);
}

/** A pattern as SVG elements from the shared primitive list, clipped to the box or to `clip` (a clip-path id). In mm. */
export function PatternElements({ pattern, w, h, mono, clip }: { pattern: Pattern; w: number; h: number; mono: boolean; clip?: string }) {
  const colour = patternColour(pattern, mono), stroke = patternStrokeMm(pattern), opacity = (pattern.opacity_pct ?? 100) / 100;
  const items = patternPrimitives(pattern, w, h).map((item, index) => {
    if (item.t === "dot") return <circle key={index} cx={item.x} cy={item.y} r={item.r} fill={colour} stroke="none" />;
    if (item.t === "line") return <line key={index} x1={item.x1} y1={item.y1} x2={item.x2} y2={item.y2} />;
    const points = item.points.map(([x, y]) => `${x},${y}`).join(" ");
    return item.closed ? <polygon key={index} points={points} /> : <polyline key={index} points={points} />;
  });
  return <g clipPath={clip ? `url(#${clip})` : undefined} opacity={opacity} fill="none" stroke={colour} strokeWidth={stroke}
    strokeLinecap="round" strokeLinejoin="round" data-pattern={pattern.kind}>{items}</g>;
}

/** A pattern over a whole side (above the background and overlay, below the layers). */
export function PatternSvg({ pattern, w, h, px, mono }: { pattern: Pattern; w: number; h: number; px: number; mono: boolean }) {
  return <svg aria-hidden="true" className="pointer-events-none absolute inset-0" width={w * px} height={h * px}
    viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" style={{ overflow: "hidden" }}>
    <PatternElements pattern={pattern} w={w} h={h} mono={mono} />
  </svg>;
}

function LineShape({ layer, mono }: { layer: Layer; mono: boolean }) {
  const { w_mm: w, h_mm: h } = layer;
  const sw = Math.max(0.1, layer.stroke_mm ?? 0.3);
  const colour = mono ? MONO_INK : (typeof layer.stroke === "string" ? layer.stroke : null) ?? layer.fill ?? INK;
  const { line, heads } = lineGeometry(w, h, sw, layer.arrow);
  const { array, cap } = dashPattern(layer.dash, sw);
  return <>
    <line x1={line[0]} y1={line[1]} x2={line[2]} y2={line[3]} stroke={colour} strokeWidth={sw} strokeLinecap={cap === "round" ? "round" : "butt"}
      strokeDasharray={array.length ? array.join(" ") : undefined} />
    {heads.map((head, index) => <polygon key={index} points={head.map(([x, y]) => `${x},${y}`).join(" ")} fill={colour} />)}
  </>;
}

function AccentShape({ layer, mono }: { layer: Layer; mono: boolean }) {
  const { w_mm: w, h_mm: h } = layer;
  const sw = Math.max(0.1, layer.stroke_mm ?? 0.3);
  const colour = mono ? MONO_INK : (typeof layer.stroke === "string" ? layer.stroke : null) ?? layer.fill ?? INK;
  if (layer.shape === "ring") {
    const { cx, cy, r } = ringGeometry(w, h, sw);
    return <circle cx={cx} cy={cy} r={r} fill="none" stroke={colour} strokeWidth={sw} />;
  }
  return <polyline points={bracketPoints(w, h, sw).map(([x, y]) => `${x},${y}`).join(" ")} fill="none" stroke={colour}
    strokeWidth={sw} strokeLinejoin="miter" strokeLinecap="butt" />;
}

export function ShapeSvg({ layer, px, mono }: { layer: Layer; px: number; mono: boolean }) {
  const { w_mm: w, h_mm: h } = layer;
  const clipId = `c${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const [gradientId, def] = useGradientDef(mono ? null : layer.fill_gradient, w, h);
  const stroke = typeof layer.stroke === "string" ? (mono ? MONO_INK : layer.stroke) : null;
  const sw = layer.stroke_mm ?? 0.3;
  const fill = gradientId ? `url(#${gradientId})` : layer.fill ?? "none";
  const paint = { fill: mono && layer.fill ? "#DDDDDD" : fill, stroke: stroke ?? undefined, strokeWidth: stroke ? sw : undefined };
  const radius = layer.shape === "rounded" ? roundedRadius(w, h, layer.radius_mm && layer.radius_mm > 0 ? layer.radius_mm : 3)
    : layer.radius_mm ?? 0;
  const flip = `${layer.flip_x ? `translate(${w} 0) scale(-1 1) ` : ""}${layer.flip_y ? `translate(0 ${h}) scale(1 -1)` : ""}`.trim();
  const outline = (common: object): ReactNode => {
    if (layer.shape === "ellipse") return <ellipse cx={w / 2} cy={h / 2} rx={w / 2} ry={h / 2} {...common} />;
    if (layer.shape === "circle") return <circle cx={w / 2} cy={h / 2} r={Math.min(w, h) / 2} {...common} />;
    if (layer.shape === "arch") return <path d={archPath(w, h)} {...common} />;
    if (isPolygon(layer.shape)) return <polygon points={polygonPoints(layer.shape!, w, h).map(([x, y]) => `${x},${y}`).join(" ")} {...common} />;
    return <rect width={w} height={h} rx={radius} {...common} />;
  };
  let shape: ReactNode;
  if (layer.shape === "line") shape = <LineShape layer={layer} mono={mono} />;
  else if (isAccent(layer.shape)) shape = <AccentShape layer={layer} mono={mono} />;
  else if (layer.pattern) {
    // fill, then the pattern clipped to the outline, then the outline on top (the order the printer draws)
    shape = <>
      <defs><clipPath id={clipId}>{outline({})}</clipPath></defs>
      {outline({ ...paint, stroke: undefined, strokeWidth: undefined })}
      <PatternElements pattern={layer.pattern} w={w} h={h} mono={mono} clip={clipId} />
      {stroke ? outline({ fill: "none", stroke, strokeWidth: sw }) : null}
    </>;
  } else shape = outline(paint);
  return <svg width={w * px} height={h * px} viewBox={`0 0 ${w} ${h}`} style={{ overflow: "visible", display: "block",
    filter: shadowStyle(layer.shadow, px) }} aria-hidden="true">
    <defs>{def}</defs><g transform={flip || undefined}>{shape}</g>
  </svg>;
}
