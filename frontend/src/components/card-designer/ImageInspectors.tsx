// Inspectors for the picture layers: photo (cut-out, sticker outline, masks, pan and zoom) and image. Lane L4 owns this file.
import { t } from "@lingui/core/macro";

import type { Layer } from "./cardTypes";
import { ColourInput, SelectInput, Toggle } from "./inspectorFields";
import { FramingControls, MaskSelect, OutlineControls, ShadowControls } from "./StudioEffectControls";

type Props = { layer: Layer; disabled: boolean; onChange: (patch: Partial<Layer>) => void };
const maskOf = (shape: Layer["shape"]) => (shape === "circle" || shape === "arch" || shape === "rounded" ? shape : "none");

export function PhotoInspector({ layer, disabled, onChange }: Props) {
  return <div className="grid gap-3">
    <SelectInput label={t`Photo version`} value={layer.variant ?? "original"} disabled={disabled}
      options={[{ value: "original", label: t`Original photo` }, { value: "cutout", label: t`Cut-out (background removed)` },
        { value: "auto", label: t`Each holder's choice` }]}
      onChange={(variant) => onChange({ variant })} />
    {layer.variant === "cutout" ? <p className="text-xs text-muted">{t`A cut-out shows only for holders who have one; everyone else gets the original photo in the shape below.`}</p> : null}
    {layer.variant === "auto" ? <p className="text-xs text-muted">{t`The cut-out shows for holders who chose "Use cut-out"; everyone else gets the original photo in the shape below.`}</p> : null}
    <MaskSelect value={maskOf(layer.shape)} disabled={disabled}
      onChange={(mask) => onChange({ shape: mask === "none" ? "square" : mask })} />
    <SelectInput label={t`Photo look`} value={layer.filter ?? "none"} disabled={disabled}
      options={[{ value: "none", label: t`Original colours` }, { value: "grey", label: t`Black and white` },
        { value: "duotone", label: t`Duotone (two colours)` }]} onChange={(filter) => onChange({ filter })} />
    {layer.filter === "duotone" ? <div className="grid grid-cols-2 gap-2">
      <ColourInput label={t`Shadows`} value={layer.duotone_dark ?? "#142C2A"} disabled={disabled}
        onChange={(duotone_dark) => duotone_dark && onChange({ duotone_dark })} />
      <ColourInput label={t`Highlights`} value={layer.duotone_light ?? "#DFFF8F"} disabled={disabled}
        onChange={(duotone_light) => duotone_light && onChange({ duotone_light })} />
    </div> : null}
    <FramingControls zoom={layer.zoom} fx={layer.focal_x_pct} fy={layer.focal_y_pct} flip={layer.flip_x} disabled={disabled}
      onChange={(patch) => onChange(patch)} />
    <OutlineControls label={t`Sticker outline`} outline={layer.outline ?? null} disabled={disabled} onChange={(outline) => onChange({ outline })} />
    <ShadowControls shadow={layer.shadow ?? null} disabled={disabled} onChange={(shadow) => onChange({ shadow })} />
  </div>;
}

export function ImageInspector({ layer, disabled, onChange }: Props) {
  return <div className="grid gap-3">
    <SelectInput label={t`Fit`} value={layer.fit ?? "contain"} disabled={disabled}
      options={[{ value: "contain", label: t`Show the whole image` }, { value: "cover", label: t`Fill the box` },
        { value: "stretch", label: t`Stretch to the box` }]} onChange={(fit) => onChange({ fit })} />
    <MaskSelect value={layer.mask ?? "none"} disabled={disabled} onChange={(mask) => onChange({ mask })} />
    <FramingControls zoom={layer.zoom} fx={layer.focal_x_pct} fy={layer.focal_y_pct} flip={layer.flip_x} disabled={disabled}
      onChange={(patch) => onChange(patch)} />
    <Toggle label={t`Flip upside down`} checked={Boolean(layer.flip_y)} disabled={disabled} onChange={(flip_y) => onChange({ flip_y })} />
    <OutlineControls label={t`Outline`} outline={layer.outline ?? null} disabled={disabled} onChange={(outline) => onChange({ outline })} />
    <ShadowControls shadow={layer.shadow ?? null} disabled={disabled} onChange={(shadow) => onChange({ shadow })} />
  </div>;
}
