// The "Adjust" inspector section of an image or photo layer: brightness, contrast, saturation and blur (CSS-order, see
// imageAdjust.ts), plus the grey / duotone look an image layer now takes. Every control is a labelled number field, so the
// whole section works from the keyboard; "Reset adjustments" restores the untouched image.
import { t } from "@lingui/core/macro";

import type { Layer } from "./cardTypes";
import { ADJUST_DEFAULTS, ADJUST_MAX, hasAdjust, withAdjust, type AdjustKey } from "./imageAdjust";
import { ColourInput, NumberInput, SelectInput } from "./inspectorFields";

type Change = (patch: Partial<Layer>) => void;

export function ImageAdjustControls({ layer, disabled, onChange }: { layer: Layer; disabled: boolean; onChange: Change }) {
  const adjust = layer.adjust ?? null;
  const set = (key: AdjustKey) => (value: number) => onChange({ adjust: withAdjust(adjust, key, value) });
  const value = (key: AdjustKey) => adjust?.[key] ?? ADJUST_DEFAULTS[key];
  const look = layer.filter ?? "none";
  return <div className="grid gap-3">
    <div className="grid grid-cols-2 gap-2">
      <NumberInput label={t`Brightness`} unit="%" value={value("brightness_pct")} min={0} max={ADJUST_MAX.brightness_pct} step={5}
        disabled={disabled} onChange={set("brightness_pct")} />
      <NumberInput label={t`Contrast`} unit="%" value={value("contrast_pct")} min={0} max={ADJUST_MAX.contrast_pct} step={5}
        disabled={disabled} onChange={set("contrast_pct")} />
      <NumberInput label={t`Saturation`} unit="%" value={value("saturation_pct")} min={0} max={ADJUST_MAX.saturation_pct} step={5}
        disabled={disabled} onChange={set("saturation_pct")} />
      <NumberInput label={t`Blur`} unit="mm" value={value("blur_mm")} min={0} max={ADJUST_MAX.blur_mm} step={0.1}
        disabled={disabled} onChange={set("blur_mm")} />
    </div>
    <p className="text-xs text-muted">{t`100% leaves a value as it is. The printed card matches this preview.`}</p>
    {layer.kind === "image" ? <>
      <SelectInput label={t`Look`} value={look} disabled={disabled}
        options={[{ value: "none", label: t`Original colours` }, { value: "grey", label: t`Greyscale` }, { value: "duotone", label: t`Duotone` }]}
        onChange={(filter) => onChange(filter === "duotone"
          ? { filter, duotone_dark: layer.duotone_dark ?? "#142C2A", duotone_light: layer.duotone_light ?? "#DFFF8F" } : { filter })} />
      {look === "duotone" ? <div className="grid grid-cols-2 gap-2">
        <ColourInput label={t`Shadows`} value={layer.duotone_dark} disabled={disabled} onChange={(duotone_dark) => duotone_dark && onChange({ duotone_dark })} />
        <ColourInput label={t`Highlights`} value={layer.duotone_light} disabled={disabled} onChange={(duotone_light) => duotone_light && onChange({ duotone_light })} />
      </div> : null}
    </> : null}
    <button type="button" className="desk-button-ghost min-h-11" disabled={disabled || !hasAdjust(adjust)}
      onClick={() => onChange({ adjust: null })}>{t`Reset adjustments`}</button>
  </div>;
}
