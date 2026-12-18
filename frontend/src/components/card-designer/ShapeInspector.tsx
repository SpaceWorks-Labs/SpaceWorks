// Inspector for shape layers: shape, fill, gradient, outline, radius, shadow, line style. Lane L2 owns this file.
// The pattern and a band's gradient are inspector sections registered by laneElements.
import { t } from "@lingui/core/macro";

import type { GradientSpec, Layer } from "./cardTypes";
import { GradientEditor } from "./GradientEditor";
import { ColourInput, NumberInput, SelectInput, Toggle } from "./inspectorFields";
import { ShadowControls } from "./StudioEffectControls";

type Props = { layer: Layer; disabled: boolean; onChange: (patch: Partial<Layer>) => void };

export const defaultGradient = (colour: string | null | undefined): GradientSpec => ({ type: "linear", angle_deg: 135,
  stops: [{ colour: colour ?? "#006E63", at: 0, alpha_pct: 100 }, { colour: "#142C2A", at: 100, alpha_pct: 100 }] });

/** Gradient fill (2 to 6 stops, linear or radial) for a shape or a band. */
export function GradientFill({ layer, disabled, onChange }: Props) {
  const gradient = layer.fill_gradient;
  return <div className="grid gap-2">
    <Toggle label={t`Gradient fill`} checked={Boolean(gradient)} disabled={disabled}
      onChange={(on) => onChange({ fill_gradient: on ? defaultGradient(layer.fill) : null })} />
    {gradient ? <GradientEditor value={gradient} alpha readOnly={disabled} onChange={(fill_gradient) => onChange({ fill_gradient })} /> : null}
  </div>;
}

export function LineStyle({ layer, disabled, onChange }: Props) {
  return <div className="grid grid-cols-2 gap-2">
    <SelectInput label={t`Line style`} value={layer.dash ?? "solid"} disabled={disabled}
      options={[{ value: "solid", label: t`Solid` }, { value: "dashed", label: t`Dashed` }, { value: "dotted", label: t`Dotted` }]}
      onChange={(dash) => onChange({ dash: dash === "solid" ? undefined : dash })} />
    <SelectInput label={t`Arrowheads`} value={layer.arrow ?? "none"} disabled={disabled}
      options={[{ value: "none", label: t`None` }, { value: "start", label: t`At the start` }, { value: "end", label: t`At the end` },
        { value: "both", label: t`At both ends` }]} onChange={(arrow) => onChange({ arrow: arrow === "none" ? undefined : arrow })} />
  </div>;
}

export function ShapeInspector({ layer, disabled, onChange }: Props) {
  const stroke = typeof layer.stroke === "string" ? layer.stroke : null;
  const line = layer.shape === "line", accent = layer.shape === "bracket" || layer.shape === "ring";
  return <div className="grid gap-3">
    <SelectInput label={t`Shape`} value={layer.shape === "square" ? "rect" : layer.shape ?? "rect"} disabled={disabled}
      options={[{ value: "rect", label: t`Rectangle` }, { value: "rounded", label: t`Rounded rectangle` },
        { value: "circle", label: t`Circle` }, { value: "ellipse", label: t`Ellipse` }, { value: "arch", label: t`Arch` },
        { value: "line", label: t`Line` }, { value: "triangle", label: t`Triangle` }, { value: "diamond", label: t`Diamond` },
        { value: "hexagon", label: t`Hexagon` }, { value: "star", label: t`Star` },
        { value: "bracket", label: t`Corner accent` }, { value: "ring", label: t`Ring` }]}
      onChange={(shape) => onChange({ shape, ...(shape === "line" || shape === "bracket" || shape === "ring" ? { pattern: null } : {}),
        ...(shape !== "line" ? { arrow: undefined, dash: undefined } : {}) })} />
    {line ? <LineStyle layer={layer} disabled={disabled} onChange={onChange} /> : null}
    {accent ? <p className="text-xs text-muted">{t`Colour it with the outline. Mirror it to move it to another corner.`}</p>
      : <ColourInput label={t`Fill`} value={layer.fill} allowNone disabled={disabled} onChange={(fill) => onChange({ fill })} />}
    {line || accent ? null : <GradientFill layer={layer} disabled={disabled} onChange={onChange} />}
    <ColourInput label={line || accent ? t`Colour` : t`Outline`} value={stroke} allowNone={!line && !accent} disabled={disabled} onChange={(next) => onChange({ stroke: next })} />
    <div className="grid grid-cols-2 gap-2">
      <NumberInput label={line || accent ? t`Thickness` : t`Outline width`} unit="mm" value={layer.stroke_mm ?? 0.3} min={0} max={5} step={0.1} disabled={disabled}
        onChange={(stroke_mm) => onChange({ stroke_mm })} />
      {line || accent ? null : <NumberInput label={t`Corner radius`} unit="mm" value={layer.radius_mm ?? 0} min={0} max={20} disabled={disabled}
        onChange={(radius_mm) => onChange({ radius_mm })} />}
    </div>
    {line || accent ? null : <ShadowControls shadow={layer.shadow ?? null} disabled={disabled} onChange={(shadow) => onChange({ shadow })} />}
  </div>;
}
