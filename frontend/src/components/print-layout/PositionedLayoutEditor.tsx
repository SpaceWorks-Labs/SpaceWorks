import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

import { layoutFits, snapMillimetres, type PositionedElement } from "./positionedLayout";

type Props = {
  widthMm: number; heightMm: number; gridMm: number; elements: PositionedElement[];
  onChange: (elements: PositionedElement[]) => void;
  onGridChange?: (grid: number) => void;
  labels?: Record<string, string>; disabled?: boolean;
};

function NumericField({ label, value, min, max, step = 1, onCommit }: {
  label: string; value: number; min: number; max: number; step?: number; onCommit: (value: number) => number;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => { setDraft(String(value)); }, [value]);
  return <label className="grid min-w-0 gap-1 text-sm font-semibold text-ink">{label}
    <input className="desk-input w-full min-w-0 font-normal" type="number" min={min} max={max} step={step} value={draft}
      onChange={(event) => setDraft(event.target.value)} onBlur={(event) => {
        const next = event.currentTarget.valueAsNumber;
        setDraft(String(Number.isFinite(next) ? onCommit(Math.max(min, Math.min(max, next))) : value));
      }} onKeyDown={(event) => {
        if (event.key === "Enter") { event.preventDefault(); event.currentTarget.blur(); }
      }} />
    <span className="text-xs font-normal text-muted">{t`${min} to ${max}`}</span>
  </label>;
}

/** Shared by domain designers. The server PDF remains the authoritative font/overflow preview. */
export function PositionedLayoutEditor({ widthMm, heightMm, gridMm, elements, onChange,
  onGridChange, labels = {}, disabled = false }: Props) {
  const [selected, setSelected] = useState(0);
  const index = Math.min(selected, Math.max(0, elements.length - 1));
  const current = elements[index];
  const update = (patch: Partial<PositionedElement>) => onChange(elements.map((item, i) => i === index ? { ...item, ...patch } : item));
  const fieldLabel = (field: string) => labels[field] ?? t`Field`;
  const bounds = current && { x_mm: widthMm - current.width_mm, y_mm: heightMm - current.height_mm,
    width_mm: widthMm - current.x_mm, height_mm: heightMm - current.y_mm };
  return <fieldset className="grid min-w-0 gap-4" disabled={disabled}>
    <legend className="mb-1 text-sm font-semibold text-ink">{t`Positioned layout`}</legend>
    <p className="text-sm text-muted">{t`Positions start at the top-left. Numeric controls snap to the grid; use arrow keys to move by one grid step. PDF preview checks the final text layout.`}</p>
    {onGridChange ? <NumericField label={t`Grid (mm)`} value={gridMm} min={0.5} max={10} step={0.5}
      onCommit={(value) => { if (gridMm !== value) onGridChange(value); return value; }} /> : null}
    <div role="img" aria-label={t`Layout preview, ${widthMm} by ${heightMm} millimetres. Select an element below to edit.`}
      className="relative w-full overflow-hidden rounded-control border border-line bg-surface"
      style={{ aspectRatio: `${Math.max(1, widthMm)} / ${Math.max(1, heightMm)}`,
        backgroundSize: `${gridMm / widthMm * 100}% ${gridMm / heightMm * 100}%`,
        backgroundImage: "linear-gradient(to right, rgb(var(--color-line)) 1px, transparent 1px), linear-gradient(to bottom, rgb(var(--color-line)) 1px, transparent 1px)" }}>
      {elements.map((item, i) => <div key={item.field} aria-hidden="true" className={`absolute overflow-hidden border ${index === i ? "border-2 border-accent-ink" : "border-line"}`}
        style={{ left: `${item.x_mm / widthMm * 100}%`, top: `${item.y_mm / heightMm * 100}%`,
          width: `${item.width_mm / widthMm * 100}%`, height: `${item.height_mm / heightMm * 100}%`,
          fontFamily: item.font === "serif" ? "serif" : "sans-serif", fontWeight: item.bold ? 700 : 400,
          textAlign: item.align, color: item.colour, fontSize: `${item.font_size_pt}px` }}>
        {fieldLabel(item.field)}
      </div>)}
    </div>
    {current && bounds ? <>
      <label className="grid min-w-0 gap-1 text-sm font-semibold text-ink">{t`Element`}<select className="desk-input w-full min-w-0 font-normal" value={index} onChange={(event) => setSelected(Number(event.target.value))}>
        {elements.map((item, i) => <option key={item.field} value={i}>{fieldLabel(item.field)}</option>)}
      </select></label>
      <div key={current.field} className="grid grid-cols-2 gap-3">
        {([["x_mm", t`Left (mm)`], ["y_mm", t`Top (mm)`], ["width_mm", t`Width (mm)`], ["height_mm", t`Height (mm)`]] as const).map(([key, label]) => {
          const max = Math.max(0, bounds[key]);
          const min = key === "width_mm" || key === "height_mm" ? Math.min(1, max) : 0;
          return <NumericField key={key} label={label} value={current[key]} step={gridMm} min={min} max={max}
            onCommit={(value) => {
              const snapped = snapMillimetres(value, gridMm, max, min);
              if (current[key] !== snapped) update({ [key]: snapped });
              return snapped;
            }} />;
        })}
        <label className="grid min-w-0 gap-1 text-sm font-semibold text-ink">{t`Font`}<select className="desk-input w-full min-w-0 font-normal" value={current.font} onChange={(event) => update({ font: event.target.value as PositionedElement["font"] })}>
          <option value="sans">{t`Sans`}</option><option value="serif">{t`Serif`}</option>
        </select></label>
        <NumericField label={t`Font size (pt)`} value={current.font_size_pt} min={6} max={48}
          onCommit={(value) => { if (current.font_size_pt !== value) update({ font_size_pt: value }); return value; }} />
        <label className="grid min-w-0 gap-1 text-sm font-semibold text-ink">{t`Alignment`}<select className="desk-input w-full min-w-0 font-normal" value={current.align} onChange={(event) => update({ align: event.target.value as PositionedElement["align"] })}>
          <option value="left">{t`Left`}</option><option value="center">{t`Centre`}</option><option value="right">{t`Right`}</option>
        </select></label>
        <label className="grid min-w-0 gap-1 text-sm font-semibold text-ink">{t`Text colour`}<input className="desk-input w-full min-w-0 p-1" type="color" value={current.colour} onChange={(event) => update({ colour: event.target.value })} /></label>
      </div>
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={current.bold} onChange={(event) => update({ bold: event.target.checked })} />{t`Bold`}</label>
    </> : null}
    {!layoutFits(elements, widthMm, heightMm) ? <p role="alert" className="text-sm text-danger">{t`An element extends outside the printable area. Adjust its position or size before saving.`}</p> : null}
  </fieldset>;
}
