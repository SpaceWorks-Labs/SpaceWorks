// Curved text on the card: one line on an arc, drawn as one <text> per glyph from the shared curve plan (curvePlan.ts, the twin
// of the server's curve_plan), so the preview and the printed card place every letter at the same point. Glyph advances come
// from the loaded face (the server measures the same face); spans are flattened to the layer style; hollow, outline and shadow
// follow the layer. The plan is in points; the SVG is in millimetres. Layers with non-Latin text are drawn straight by the caller.
import { useMemo } from "react";

import { PT_TO_MM } from "./cardGeometry";
import type { Layer } from "./cardTypes";
import { glyphClusters, curvePlan } from "./curvePlan";
import { merge } from "./dataFields";
import { canonicalFamily } from "./fontLoader";
import { canvasMeasure, useFontEpoch } from "./studioMeasure";
import { rgbaCss } from "./studioMath";
import { applyCase, effectiveCase } from "./textCase";
import { textStroke, type MeasureText } from "./studioText";

const mm = (points: number) => points * PT_TO_MM;
export const HOLLOW_PT = 0.8;

/** The text a curved layer shows: the translation when there is one, tags merged, case applied, one line. */
export function curvedText(layer: Layer, values: Record<string, string>, locale?: string): string {
  const raw = (locale ? layer.translations?.[locale] : undefined) ?? layer.text ?? "";
  return applyCase(merge(raw, values), effectiveCase(layer)).slice(0, 1000).split(/\s+/).filter(Boolean).join(" ");
}

export function TextCurve({ layer, px, values, mono, locale, measure = canvasMeasure }: {
  layer: Layer; px: number; values: Record<string, string>; mono: boolean; locale?: string; measure?: MeasureText;
}) {
  const epoch = useFontEpoch();
  const text = curvedText(layer, values, locale);
  const family = layer.font_family ?? "Outfit", weight = layer.font_weight ?? 400;
  const plan = useMemo(() => {
    const glyphs = glyphClusters(text);
    const span = { text: "", family, weight, colour: "", size: 100, tracking: 0 };
    return curvePlan({ glyphs, units: glyphs.map((glyph) => measure(glyph, span, 100) / 100), sweep_deg: layer.curve_deg ?? 0,
      size: layer.font_size_pt ?? 10, tracking: layer.tracking_pt ?? 0, align: layer.align ?? "left", valign: layer.valign ?? "top",
      box_w: layer.w_mm / PT_TO_MM, box_h: layer.h_mm / PT_TO_MM, shrink: layer.shrink_to_fit !== false });
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `epoch` re-measures once fonts have loaded
  }, [text, family, weight, layer.curve_deg, layer.font_size_pt, layer.tracking_pt, layer.align, layer.valign, layer.w_mm,
    layer.h_mm, layer.shrink_to_fit, measure, epoch]);
  const stroke = textStroke(layer);
  const shadow = layer.shadow;
  const ink = (colour: string) => (mono ? "#000000" : colour);
  const colour = ink(layer.colour ?? "#142C2A");
  const line = stroke?.width_pt ?? HOLLOW_PT;
  const filter = shadow && shadow.opacity_pct > 0
    ? `drop-shadow(${shadow.dx_mm}px ${shadow.dy_mm}px ${Math.min(2, shadow.blur_mm) / 2}px ${rgbaCss(shadow.colour, shadow.opacity_pct)})` : undefined;
  const paint = layer.hollow
    ? { fill: "none", stroke: ink(stroke?.colour ?? layer.colour ?? "#142C2A"), strokeWidth: mm(line), strokeLinejoin: "round" as const }
    : { fill: colour, stroke: stroke ? ink(stroke.colour) : undefined, strokeWidth: stroke ? mm(stroke.width_pt * 2) : undefined,
      strokeLinejoin: "round" as const, paintOrder: stroke ? "stroke" : undefined };
  return <svg width={layer.w_mm * px} height={layer.h_mm * px} viewBox={`0 0 ${layer.w_mm} ${layer.h_mm}`}
    style={{ overflow: "visible", display: "block" }} role="img" aria-label={text} data-curve-size={plan.size}>
    <g style={{ filter }}>
      {plan.glyphs.map((glyph, index) => <text key={index} transform={`translate(${mm(glyph.x)} ${mm(glyph.y)}) rotate(${glyph.rot})`}
        x={-mm(glyph.w) / 2} y={0} style={{ whiteSpace: "pre" }} aria-hidden="true"
        fontFamily={`"SW Card ${canonicalFamily(family)}", ${canonicalFamily(family)}, sans-serif`} fontWeight={weight}
        fontSize={mm(plan.size)} {...paint}>{glyph.text}</text>)}
    </g>
  </svg>;
}
