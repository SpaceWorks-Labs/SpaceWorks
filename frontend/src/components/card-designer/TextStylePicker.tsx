// Text style presets in the studio: an "Apply a style" select in the text inspector and a "Text styles" group in the Add panel.
// Both read the space's brand fonts when a query client is in scope (the studio always has one), so Display, Heading and Body
// follow the brand kit; without one they use the card fonts.
import { QueryClientContext } from "@tanstack/react-query";
import { t } from "@lingui/core/macro";
import { useContext } from "react";

import type { BrandKit } from "./brandKitTypes";
import { useBrandKit } from "./brandKit";
import { SelectInput } from "./inspectorFields";
import type { AddMenuProps, InspectorSectionProps } from "./studioRegistry/types";
import { presetLayer, presetPatch, TEXT_PRESETS, type PresetContext, type TextPresetId } from "./textPresets";

type Brand = PresetContext["brand"];
const fontsOf = (kit: unknown): Brand => {
  const { heading_font, body_font } = (kit ?? {}) as Partial<BrandKit>;
  return { heading_font, body_font };
};

function StyleSelect({ side, disabled, onChange, brand }: Pick<InspectorSectionProps, "side" | "disabled" | "onChange"> & { brand: Brand }) {
  return <SelectInput label={t`Apply a style`} value="" disabled={disabled}
    options={[{ value: "", label: t`Choose a style` }, ...TEXT_PRESETS().map((preset) => ({ value: preset.id as string, label: preset.label }))]}
    onChange={(id) => { if (id) onChange(presetPatch(id as TextPresetId, { pageWidthMm: side.page_width_mm, pageHeightMm: side.page_height_mm, brand })); }} />;
}

function StyleSelectWithKit(props: Pick<InspectorSectionProps, "side" | "disabled" | "onChange" | "designId">) {
  const kit = useBrandKit(props.designId);
  return <StyleSelect {...props} brand={fontsOf(kit.data)} />;
}

/** Inspector section: swap the selected text layer's face, size, spacing and case for a preset (its words stay). */
export function TextStyleSection(props: InspectorSectionProps) {
  const client = useContext(QueryClientContext);
  return client ? <StyleSelectWithKit {...props} /> : <StyleSelect {...props} brand={null} />;
}

function StyleButtons({ side, stock, full, onAdd, brand }: Pick<AddMenuProps, "side" | "stock" | "full" | "onAdd"> & { brand: Brand }) {
  return <div className="grid grid-cols-2 gap-2">
    {TEXT_PRESETS().map((preset) => {
      const patch = presetPatch(preset.id, { pageWidthMm: side.page_width_mm, pageHeightMm: side.page_height_mm, brand });
      return <button key={preset.id} type="button" disabled={full} onClick={() => onAdd(presetLayer(preset.id, side, stock, brand))}
        className="grid min-h-16 content-center gap-0.5 rounded-control border border-line bg-panel px-2 py-2 text-left text-ink hover:border-accent-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:border-line disabled:bg-surface disabled:text-muted">
        <span className="truncate text-sm" style={{ fontFamily: `"SW Card ${patch.font_family}", ${patch.font_family}, sans-serif`, fontWeight: patch.font_weight,
          textTransform: patch.text_case === "upper" ? "uppercase" : undefined }}>{preset.sample}</span>
        <span className="text-xs text-muted">{preset.label}</span>
      </button>;
    })}
  </div>;
}

function StyleButtonsWithKit(props: Pick<AddMenuProps, "side" | "stock" | "full" | "onAdd" | "designId">) {
  const kit = useBrandKit(props.designId);
  return <StyleButtons {...props} brand={fontsOf(kit.data)} />;
}

/** Add-panel group "Text styles": one click adds a styled text layer. */
export function TextStylesGroup(props: AddMenuProps) {
  const client = useContext(QueryClientContext);
  if (props.readOnly) return null;
  return client ? <StyleButtonsWithKit {...props} /> : <StyleButtons {...props} brand={null} />;
}
