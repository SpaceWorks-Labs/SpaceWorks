// Certificate-only layers use the same geometry as rendering_certificate.py.
import { useId } from "react";

import { PT_TO_MM } from "./cardGeometry";
import type { Layer } from "./cardTypes";
import { luminance, rgb } from "./contrast";
import { nameParts } from "./dataFields";
import { canonicalFamily, cssFamily } from "./fontLoader";
import { useFittedText } from "./layerExtras";
import { useFontEpoch } from "./studioMeasure";
import { canvasMeasure, cardTextBaselines } from "./textFit";

export const signatoryName = (values: Record<string, string>, slot: number) => values[`signatory_${slot}_name`] ?? "";
export const signatoryTitle = (values: Record<string, string>, slot: number) => values[`signatory_${slot}_title`] ?? "";
function inkFor(colour: string, mono: boolean) {
  const hex = /^#[a-f\d]{6}$/i.test(colour) ? colour : "#000000";
  return mono ? (luminance(rgb(hex)) < 0.4 ? "#000000" : "#FFFFFF") : hex;
}

export const SIGNATURE_FRACTIONS = {
  image: 0.56, rule: 0.6, rule_inset: 0.08, name_top: 0.62, name_height: 0.18, title_top: 0.8,
  line_height: 1.1, title_weight: 400, title_scale: 0.8, min_title_pt: 6, gap_mm: 8,
} as const;

export const SEAL_GEOMETRY = {
  scallops: 24, scallop_vertices: 480, scallop_base: 0.93, scallop_amplitude: 0.07, star_points: 12, star_inner: 0.84,
  inner_ring_radius: 0.62, ring_text_radius: 0.74, ring_text_size_of_ring_radius: 0.22,
  ring_text_max_degrees: 300, ring_circle_radius: 0.97, min_ring_text_pt: 5,
  ring_text_step_pt: 0.25, ring_baseline_shift: 0.35, stroke_inset: 0.5, keyline_width: 0.5,
  label_side: 1.1, label_half_height: 0.4, label_line_height: 1.1,
} as const;

export function signatureCells(width: number, gap: number, count: number) {
  if (!count) return [];
  const cell = (width - gap * (count - 1)) / count;
  return Array.from({ length: count }, (_v, index) => ({ offset: index * (cell + gap), width: cell }));
}

function Scribble({ colour }: { colour: string }) {
  return <svg viewBox="0 0 100 30" preserveAspectRatio="xMidYMax meet" className="h-full w-full" aria-hidden="true">
    <path d="M6 22 C14 2 20 4 22 14 C24 24 30 6 38 12 C44 17 40 24 50 14 C58 6 62 20 70 12 C76 6 84 20 94 10"
      fill="none" stroke={colour} strokeWidth="1.6" strokeLinecap="round" />
  </svg>;
}

function CertificateText({ layer, text, px, mono, x = 0, y = 0 }: {
  layer: Layer; text: string; px: number; mono: boolean; x?: number; y?: number;
}) {
  const fitted = useFittedText(layer, text, px);
  const width = layer.w_mm * px, height = layer.h_mm * px;
  const { first, leading } = cardTextBaselines(Number(fitted.style.fontSize), layer.line_height ?? 1.2,
    fitted.lines.length, height, layer.valign);
  const align = layer.align ?? "center";
  return <svg x={x} y={y} width={Math.max(0, width)} height={Math.max(0, height)} className="block overflow-hidden"
    style={fitted.style} fill={inkFor(layer.colour ?? "#142C2A", mono)}
    letterSpacing={(layer.tracking_pt ?? 0) * PT_TO_MM * px}>
    {fitted.lines.map((line, index) => <text key={index} {...{ dir: "auto" }} direction="ltr" style={{ unicodeBidi: "plaintext" }}
      x={{ left: 0, center: width / 2, right: width }[align]} textAnchor={align === "center" ? "middle" : align === "right" ? "end" : "start"}
      y={first + index * leading}>{line}</text>)}
  </svg>;
}

export function SignatureCell({ layer, slot, px, values, mono }: { layer: Layer; slot: number; px: number;
  values: Record<string, string>; mono: boolean }) {
  const f = SIGNATURE_FRACTIONS;
  const name = signatoryName(values, slot), title = signatoryTitle(values, slot);
  const ink = inkFor(layer.colour ?? "#142C2A", mono);
  const rule = layer.rule === undefined ? { colour: ink, width_pt: 0.6 } : layer.rule;
  const h = layer.h_mm * px;
  const base = { ...layer, line_height: f.line_height, shrink_to_fit: true, valign: "top" as const,
    font_weight: layer.font_weight ?? 600, font_size_pt: layer.font_size_pt ?? 12, colour: ink };
  return <div className="relative h-full w-full">
    {name && layer.show_image !== false ? <div className="absolute inset-x-0 top-0" style={{ height: h * f.image }}>
      <Scribble colour={ink} /></div> : null}
    {rule ? <svg className="absolute inset-0 h-full w-full overflow-visible" aria-hidden="true">
      <line x1={`${100 * f.rule_inset}%`} x2={`${100 * (1 - f.rule_inset)}%`} y1={h * f.rule} y2={h * f.rule}
        strokeWidth={rule.width_pt * PT_TO_MM * px} stroke={inkFor(rule.colour, mono)} />
    </svg> : null}
    {name && layer.show_name !== false ? <div className="absolute inset-x-0" style={{ top: h * f.name_top }}>
      <CertificateText layer={{ ...base, h_mm: layer.h_mm * f.name_height }} text={name} px={px} mono={mono} />
    </div> : null}
    {name && title && layer.show_title !== false ? <div className="absolute inset-x-0" style={{ top: h * f.title_top }}>
      <CertificateText layer={{ ...base, h_mm: layer.h_mm * (1 - f.title_top), font_weight: f.title_weight,
        font_size_pt: Math.max(f.min_title_pt, base.font_size_pt * f.title_scale) }} text={title} px={px} mono={mono} />
    </div> : null}
  </div>;
}

export function SignatureLayerView({ layer, px, values, mono }: { layer: Layer; px: number; values: Record<string, string>; mono: boolean }) {
  if (layer.kind === "signature") {
    return <SignatureCell layer={layer} slot={layer.signatory_slot ?? 1} px={px} values={values} mono={mono} />;
  }
  const present = (layer.slots ?? [1, 2]).filter((slot) => signatoryName(values, slot));
  const cells = signatureCells(layer.w_mm, layer.gap_mm ?? SIGNATURE_FRACTIONS.gap_mm, present.length);
  return <div className="relative h-full w-full">
    {cells.map(({ offset, width }, index) => <div key={present[index]} className="absolute top-0 h-full"
      style={{ left: offset * px, width: width * px }}>
      <SignatureCell layer={{ ...layer, w_mm: width }} slot={present[index]} px={px} values={values} mono={mono} />
    </div>)}
  </div>;
}

export function sealPoints(style: "star" | "scallop", cx: number, cy: number, radius: number) {
  const g = SEAL_GEOMETRY;
  const count = style === "star" ? 2 * g.star_points : g.scallop_vertices;
  return Array.from({ length: count }, (_v, index) => {
    const angle = 2 * Math.PI * index / count;
    const r = radius * (style === "star" ? (index % 2 === 0 ? 1 : g.star_inner)
      : g.scallop_base + g.scallop_amplitude * Math.cos(g.scallops * angle));
    return [cx + Math.sin(angle) * r, cy - Math.cos(angle) * r];
  });
}

function SealRingText({ text, radius, cx, cy, family, weight, colour }: {
  text: string; radius: number; cx: number; cy: number; family: string; weight: number; colour: string;
}) {
  useFontEpoch();
  const pathId = `seal-ring-${useId().replace(/[^a-zA-Z0-9-]/g, "")}`;
  const g = SEAL_GEOMETRY;
  const measure = canvasMeasure({ family: `SW Card ${canonicalFamily(family)}`, weight, trackingPt: 0 });
  const glyphs = [...text], maxSpan = g.ring_text_max_degrees * Math.PI / 180;
  let size = Math.max(g.min_ring_text_pt, radius / PT_TO_MM * g.ring_text_size_of_ring_radius);
  const spanFor = () => glyphs.reduce((sum, glyph) => sum + (measure?.(glyph, size) ?? size * 0.55) * PT_TO_MM / radius, 0);
  let span = spanFor();
  while (span > maxSpan && size > g.min_ring_text_pt) {
    size -= g.ring_text_step_pt;
    span = spanFor();
  }
  const sizeMm = size * PT_TO_MM;
  const startAngle = -span / 2;
  const dx = radius * Math.sin(startAngle), dy = -radius * Math.cos(startAngle);
  // Extra half circles keep the whole inscription on the path if a small seal reaches the print size floor.
  const arcs = Array.from({ length: Math.max(2, Math.ceil(span / Math.PI)) }, (_value, index) => {
    const sign = index % 2 === 0 ? -1 : 1;
    return `A ${radius} ${radius} 0 0 1 ${cx + sign * dx} ${cy + sign * dy}`;
  });
  return <g fill={colour} fontFamily={`${cssFamily(family)}, "${family}", sans-serif`} fontWeight={weight}
    fontSize={sizeMm} style={{ whiteSpace: "pre", fontKerning: "none", fontVariantLigatures: "none" }}>
    <defs><path id={pathId} d={`M ${cx + dx} ${cy + dy} ${arcs.join(" ")}`} /></defs>
    <text dy={sizeMm * g.ring_baseline_shift} textLength={span > 0 ? span * radius : undefined} lengthAdjust="spacingAndGlyphs">
      <textPath href={`#${pathId}`}>{text}</textPath>
    </text>
  </g>;
}

type SealLabelStyle = Pick<Layer, "font_family" | "font_weight" | "font_size_pt" | "colour">;

export function sealLabelStyle(layer: Layer) {
  return { font_family: "Outfit", font_weight: 700, font_size_pt: 14, colour: "#142C2A",
    ...(layer as Layer & { label_style?: SealLabelStyle }).label_style };
}

/** The certificate context uses the ordinary merge rules, including withholding sensitive card fields. */
function mergeSealText(text: string, values: Record<string, string>) {
  const fields: Record<string, string> = { ...nameParts(values.name), ...values };
  return text.replace(/{{\s*([^{}]*?)\s*}}/g, (_match, tag: string) =>
    tag === "blood_group" || tag === "emergency_contact" || !Object.prototype.hasOwnProperty.call(fields, tag) ? "" : fields[tag] ?? "");
}

export function SealLayerView({ layer, px, mono, values }: { layer: Layer; px: number; mono: boolean; values: Record<string, string> }) {
  const g = SEAL_GEOMETRY;
  const cx = layer.w_mm / 2, cy = layer.h_mm / 2, radius = Math.min(cx, cy);
  const fill = layer.fill ? inkFor(layer.fill, mono) : "none";
  const stroke = typeof layer.stroke === "string" ? inkFor(layer.stroke, mono) : null;
  const sw = layer.stroke_mm ?? 0.6;
  const body = layer.style === "star" || layer.style === "scallop"
    ? <polygon points={sealPoints(layer.style, cx, cy, radius - sw * g.stroke_inset).map((point) => point.join(",")).join(" ")} />
    : <circle cx={cx} cy={cy} r={Math.max(0, radius * g.ring_circle_radius - sw * g.stroke_inset)} />;
  const label = mergeSealText(layer.label ?? "", values);
  const ringText = mergeSealText(layer.ring_text ?? "", values);
  const spec = sealLabelStyle(layer);
  const side = radius * g.label_side, halfHeight = side * g.label_half_height;
  return <svg width={layer.w_mm * px} height={layer.h_mm * px} viewBox={`0 0 ${layer.w_mm} ${layer.h_mm}`}
    role="img" aria-label={label.trim() || undefined} aria-hidden={label.trim() ? undefined : true}>
    <g fill={fill} stroke={sw > 0 ? stroke ?? "none" : "none"} strokeWidth={sw}>{body}</g>
    {stroke ? <circle cx={cx} cy={cy} r={radius * g.inner_ring_radius} fill="none" stroke={stroke}
      strokeWidth={sw === 0 ? 1 : sw * g.keyline_width} vectorEffect={sw === 0 ? "non-scaling-stroke" : undefined} /> : null}
    {ringText && radius > 0 ? <SealRingText text={ringText} radius={radius * g.ring_text_radius} cx={cx} cy={cy}
      family={spec.font_family} weight={spec.font_weight}
      colour={inkFor(layer.ring_text_colour ?? (typeof layer.stroke === "string" ? layer.stroke : layer.fill) ?? "#142C2A", mono)} /> : null}
    {label.trim() ? <CertificateText layer={{ ...layer, ...spec, w_mm: side, h_mm: 2 * halfHeight, align: "center",
      valign: "middle", uppercase: false, tracking_pt: 0, line_height: g.label_line_height, shrink_to_fit: true }}
      text={label} px={1} mono={mono} x={cx - side / 2} y={cy - halfHeight} /> : null}
  </svg>;
}

/** The certificate serial, from the same frozen merge slots as print. */
export function CertificateIdView({ layer, px, values, mono }: { layer: Layer; px: number; values: Record<string, string>; mono: boolean }) {
  const text = layer.format === "short"
    ? (values.serial_short ?? values.serial?.slice(0, 8) ?? "").toUpperCase()
    : values.serial ?? "";
  return <CertificateText layer={{ ...layer, align: layer.align ?? "left" }} text={text} px={px} mono={mono} />;
}
