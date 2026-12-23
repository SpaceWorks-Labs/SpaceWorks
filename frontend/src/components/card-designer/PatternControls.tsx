// Controls for a vector pattern (K5): kind, colour, scale, thickness, angle (lines and crosshatch), opacity. Used for a side
// (Elements panel) and for a shape or band (inspector section). The scale is held above the server's primitive budget for the
// area, so a pattern too fine for the size cannot be saved by mistake.
import { ph, t } from "@lingui/core/macro";

import type { Pattern, PatternKind } from "./cardTypes";
import { ColourInput, NumberInput, SelectInput, Toggle } from "./inspectorFields";
import { DEFAULT_PATTERN, MAX_SCALE_MM, minScaleFor } from "./patternSpec";

const kinds = (): { value: PatternKind; label: string }[] => [
  { value: "dots", label: t`Dots` }, { value: "lines", label: t`Lines` }, { value: "grid", label: t`Grid` },
  { value: "crosshatch", label: t`Crosshatch` }, { value: "chevron", label: t`Chevrons` }, { value: "waves", label: t`Waves` },
  { value: "hex", label: t`Hexagons` }];

export function PatternControls({ value, onChange, width, height, disabled, label }: {
  value: Pattern | null | undefined; onChange: (value: Pattern | null) => void; width: number; height: number;
  disabled?: boolean; label?: string;
}) {
  const floor = minScaleFor(width, height);
  const set = (patch: Partial<Pattern>) => value && onChange({ ...value, ...patch });
  return <div className="grid gap-2">
    <Toggle label={label ?? t`Pattern`} checked={Boolean(value)} disabled={disabled}
      onChange={(on) => onChange(on ? { ...DEFAULT_PATTERN, scale_mm: Math.max(DEFAULT_PATTERN.scale_mm, floor) } : null)} />
    {value ? <div className="grid gap-2">
      <SelectInput label={t`Pattern style`} value={value.kind} disabled={disabled} options={kinds()}
        onChange={(kind) => set({ kind, ...(kind === "lines" || kind === "crosshatch" ? {} : { angle_deg: undefined }) })} />
      <ColourInput label={t`Pattern colour`} value={value.colour} disabled={disabled} onChange={(colour) => colour && set({ colour })} />
      <div className="grid grid-cols-2 gap-2">
        <NumberInput label={t`Spacing`} unit="mm" value={value.scale_mm} min={floor} max={MAX_SCALE_MM} step={0.5} disabled={disabled}
          onChange={(scale_mm) => set({ scale_mm })} />
        <NumberInput label={t`Thickness`} unit="%" value={value.thickness_pct ?? 20} min={5} max={50} step={5} disabled={disabled}
          onChange={(thickness_pct) => set({ thickness_pct })} />
        {value.kind === "lines" || value.kind === "crosshatch"
          ? <NumberInput label={t`Angle`} unit="°" value={value.angle_deg ?? 0} min={0} max={180} step={5} disabled={disabled}
            onChange={(angle_deg) => set({ angle_deg })} /> : null}
        <NumberInput label={t`Pattern opacity`} unit="%" value={value.opacity_pct ?? 100} min={5} max={100} step={5} disabled={disabled}
          onChange={(opacity_pct) => set({ opacity_pct })} />
      </div>
      {floor > 1.5 ? <p className="text-xs text-muted">{t`The finest spacing for this size is ${ph({ finestSpacing: floor })} mm.`}</p> : null}
    </div> : null}
  </div>;
}
