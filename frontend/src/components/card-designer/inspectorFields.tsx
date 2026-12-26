// Small labelled inputs the inspector and background panel share.
import { t } from "@lingui/core/macro";
import { BrandSwatchRow } from "./brandKit";
import { DocumentColourRow, EyedropperButton } from "./EyedropperButton";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { HEX } from "./documentColours";
import { numberFromInput } from "../ui/NumberInput";

export function NumberInput({ label, value, min, max, step = 0.5, unit, onChange, disabled }: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string;
  onChange: (value: number) => void; disabled?: boolean;
}) {
  const [draft, setDraft] = useState(String(value));
  /** What was typed and not saved yet. */
  const typed = useRef<string | null>(null);
  useEffect(() => { typed.current = null; setDraft(String(value)); }, [value]);
  function commit(text: string) {
    typed.current = null;
    const parsed = numberFromInput(text);
    if (Number.isNaN(parsed)) { setDraft(String(value)); return; }
    const clamped = Math.min(max, Math.max(min, parsed));
    setDraft(String(clamped));
    if (clamped !== value) onChange(clamped);
  }
  // Choosing another layer on the canvas removes this field before its blur fires. What was typed still belongs to the
  // layer it was typed for, so it is saved with that layer's own `onChange` on the way out (screens-06 F1).
  const leave = useRef(() => undefined as void);
  leave.current = () => { if (typed.current !== null && !disabled) commit(typed.current); };
  useLayoutEffect(() => () => leave.current(), []);
  return <label className="grid gap-1 text-xs font-semibold text-muted">
    <span>{label}{unit ? <span className="font-normal"> ({unit})</span> : null}</span>
    <input className="desk-input min-h-11 tabular-nums" type="number" inputMode="decimal" min={min} max={max} step={step}
      value={draft} disabled={disabled} onChange={(event) => { typed.current = event.target.value; setDraft(event.target.value); }}
      onBlur={(event) => commit(event.target.value)}
      onKeyDown={(event) => { if (event.key === "Enter") commit((event.target as HTMLInputElement).value); }} />
  </label>;
}

export function ColourInput({ label, value, onChange, allowNone, disabled }: {
  label: string; value: string | null | undefined; onChange: (value: string | null) => void;
  allowNone?: boolean; disabled?: boolean;
}) {
  const [draft, setDraft] = useState(value ?? "");
  useEffect(() => setDraft(value ?? ""), [value]);
  return <div className="grid gap-1 text-xs font-semibold text-muted">
    <span>{label}</span>
    <div className="flex items-center gap-2">
      <input type="color" aria-label={t`${label} picker`} className="h-11 w-11 shrink-0 cursor-pointer rounded-control border border-line bg-panel p-1"
        value={HEX.test(draft) ? draft : "#FFFFFF"} disabled={disabled}
        onChange={(event) => { setDraft(event.target.value.toUpperCase()); onChange(event.target.value.toUpperCase()); }} />
      <input className="desk-input min-h-11 min-w-0 flex-1 code-text uppercase" aria-label={t`${label} hex`} value={draft}
        placeholder={allowNone ? t`None` : "#RRGGBB"} maxLength={7} disabled={disabled}
        onChange={(event) => {
          const next = event.target.value.startsWith("#") ? event.target.value : `#${event.target.value}`;
          setDraft(next);
          if (HEX.test(next)) onChange(next.toUpperCase());
        }}
        onBlur={() => { if (!HEX.test(draft)) setDraft(value ?? ""); }} />
      <EyedropperButton label={label} disabled={disabled} onPick={(hex) => { setDraft(hex); onChange(hex); }} />
      {allowNone && value ? <button type="button" className="desk-button-ghost min-h-11" disabled={disabled}
        onClick={() => onChange(null)}>{t`None`}</button> : null}
    </div>
    <BrandSwatchRow label={label} value={value} disabled={disabled} onPick={(hex) => { setDraft(hex); onChange(hex); }} />
    <DocumentColourRow label={label} value={value} disabled={disabled} onPick={(hex) => { setDraft(hex); onChange(hex); }} />
  </div>;
}

export function SelectInput<T extends string>({ label, value, options, onChange, disabled }: {
  label: string; value: T; options: { value: T; label: string }[]; onChange: (value: T) => void; disabled?: boolean;
}) {
  return <label className="grid gap-1 text-xs font-semibold text-muted">
    <span>{label}</span>
    <select className="desk-input min-h-11" value={value} disabled={disabled}
      onChange={(event) => onChange(event.target.value as T)}>
      {options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
    </select>
  </label>;
}

export function Toggle({ label, checked, onChange, disabled }: {
  label: string; checked: boolean; onChange: (value: boolean) => void; disabled?: boolean;
}) {
  return <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
    <input type="checkbox" className="h-5 w-5 accent-[rgb(var(--color-accent-ink))]" checked={checked} disabled={disabled}
      onChange={(event) => onChange(event.target.checked)} />
    {label}
  </label>;
}
