// Text style presets (Display, Heading, Subheading, Body, Caption, Label, Accent script, Number): one-click patches of
// {font_family, font_weight, font_size_pt, tracking_pt, line_height, text_case} built from the card font library. Sizes are
// designed for a 53.98 mm card side and scale with the card's SHORT side (the height of a landscape card), so a certificate or a
// portrait card keeps the same proportions. The space's brand fonts (heading_font / body_font, filled by the brand kit) replace
// the Heading-slot and Body-slot faces when set; a family outside the studio allow-list is used at weight 400 because its
// shipped weights are not known here (the server rejects a weight a family lacks).
import { t } from "@lingui/core/macro";

import type { BrandKit } from "./brandKitTypes";
import type { Layer, Side, TextCase } from "./cardTypes";
import { PT_TO_MM, round1 } from "./cardGeometry";
import { newLayer } from "./designDocument";
import { nearestWeight, studioFont } from "./studioFonts";

export const REFERENCE_SIDE_MM = 53.98;
export type TextPresetId = "display" | "heading" | "subheading" | "body" | "caption" | "label" | "accent" | "number";
export type PresetSlot = "heading" | "body" | null;
type Base = { family: string; weight: number; size: number; tracking: number; lineHeight: number; textCase?: TextCase; slot: PresetSlot };

const BASES: Record<TextPresetId, Base> = {
  display: { family: "Bebas Neue", weight: 400, size: 28, tracking: 0.5, lineHeight: 1, textCase: "upper", slot: "heading" },
  heading: { family: "Unbounded", weight: 700, size: 14, tracking: 0, lineHeight: 1.1, slot: "heading" },
  subheading: { family: "Outfit", weight: 600, size: 11, tracking: 0, lineHeight: 1.2, slot: "heading" },
  body: { family: "Outfit", weight: 400, size: 8, tracking: 0, lineHeight: 1.35, slot: "body" },
  caption: { family: "Outfit", weight: 400, size: 6.5, tracking: 0.1, lineHeight: 1.3, slot: "body" },
  label: { family: "Outfit", weight: 600, size: 6.5, tracking: 1.2, lineHeight: 1.2, textCase: "upper", slot: "body" },
  accent: { family: "Pacifico", weight: 400, size: 16, tracking: 0, lineHeight: 1.2, slot: null },
  number: { family: "Unbounded", weight: 700, size: 12, tracking: 0.8, lineHeight: 1.1, slot: null },
};

export const TEXT_PRESETS = (): { id: TextPresetId; label: string; sample: string }[] => [
  { id: "display", label: t`Display`, sample: t`Big title` }, { id: "heading", label: t`Heading`, sample: t`Heading` },
  { id: "subheading", label: t`Subheading`, sample: t`Subheading` }, { id: "body", label: t`Body`, sample: t`A little body text` },
  { id: "caption", label: t`Caption`, sample: t`Small caption` }, { id: "label", label: t`Label`, sample: t`Label` },
  { id: "accent", label: t`Accent script`, sample: t`With flair` }, { id: "number", label: t`Number`, sample: "0042" }];

export type PresetContext = { pageWidthMm: number; pageHeightMm: number; brand?: Pick<BrandKit, "heading_font" | "body_font"> | null };

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

/** The properties a preset sets on a text layer. */
export function presetPatch(id: TextPresetId, context: PresetContext): Partial<Layer> {
  const base = BASES[id];
  const scale = Math.min(context.pageWidthMm, context.pageHeightMm) / REFERENCE_SIDE_MM;
  const brand = base.slot === "heading" ? context.brand?.heading_font : base.slot === "body" ? context.brand?.body_font : undefined;
  const family = brand || base.family;
  const weight = !brand ? base.weight : studioFont(brand) ? nearestWeight(brand, base.weight) : 400;
  return { font_family: family, font_weight: weight, font_size_pt: round1(clamp(base.size * scale, 6, 200)),
    tracking_pt: round1(base.tracking * scale), line_height: base.lineHeight, text_case: base.textCase, uppercase: false };
}

/** A new text layer in a preset: sized to its text height and centred, a plain text layer the author then edits. */
export function presetLayer(id: TextPresetId, side: Side, stock: string, brand?: PresetContext["brand"]): Layer {
  const patch = presetPatch(id, { pageWidthMm: side.page_width_mm, pageHeightMm: side.page_height_mm, brand });
  const sample = TEXT_PRESETS().find((preset) => preset.id === id)!.sample;
  const height = round1(Math.max(4, (patch.font_size_pt ?? 10) * PT_TO_MM * (patch.line_height ?? 1.2) * 1.3));
  const width = round1(side.page_width_mm * 0.8);
  return newLayer("text", side, stock, { ...patch, text: sample, w_mm: width, h_mm: height, x_mm: round1((side.page_width_mm - width) / 2),
    y_mm: round1((side.page_height_mm - height) / 2), align: id === "display" || id === "accent" ? "center" : "left" });
}
