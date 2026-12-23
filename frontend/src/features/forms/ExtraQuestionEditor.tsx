import { ph, t } from "@lingui/core/macro";
import { Plus, Trash2 } from "lucide-react";
import { PATTERN_TYPES, type GridAxis, type Question } from "./types";

const newAxis = (label: string): GridAxis => ({ id: `g-${crypto.randomUUID().slice(0, 8)}`, label });

function AxisEditor({ title, items, onChange }: { title: string; items: GridAxis[]; onChange: (items: GridAxis[]) => void }) {
  return <fieldset className="grid gap-2"><legend className="text-sm font-semibold">{title}</legend>
    {items.map((item, index) => <div key={item.id} className="flex items-end gap-2">
      <label className="grid flex-1 gap-1 text-sm">{t`${title} ${ph({ number: index + 1 })}`}<input className="desk-input" required maxLength={200} value={item.label}
        onChange={e => onChange(items.map((row, i) => i === index ? { ...row, label: e.target.value } : row))} /></label>
      <button type="button" className="desk-button-danger-outline" disabled={items.length <= 1} aria-label={t`Remove ${title} ${ph({ number: index + 1 })}`}
        onClick={() => onChange(items.filter((_, i) => i !== index))}><Trash2 size={20} aria-hidden="true" /></button></div>)}
    <button type="button" className="desk-button justify-self-start" disabled={items.length >= 20} onClick={() => onChange([...items, newAxis(t`New`)])}>
      <Plus size={20} aria-hidden="true" />{t`Add to ${title}`}</button>
  </fieldset>;
}

/** Type-specific configuration for the JOIN-B question types (scale, rating, grids, consent) and the text pattern validator. */
export function ExtraQuestionEditor({ question: q, onChange }: { question: Question; onChange: (q: Question) => void }) {
  const update = (patch: Partial<Question>) => onChange({ ...q, ...patch });
  return <>
    {q.type === "linear_scale" ? <fieldset className="grid gap-3 sm:grid-cols-2"><legend className="text-sm font-semibold">{t`Scale`}</legend>
      <label className="grid gap-1 text-sm">{t`Starts at`}<select className="desk-input" value={q.scale?.min ?? 1} onChange={e => update({ scale: { max: 5, ...q.scale, min: Number(e.target.value) } })}><option value={0}>0</option><option value={1}>1</option></select></label>
      <label className="grid gap-1 text-sm">{t`Ends at`}<select className="desk-input" value={q.scale?.max ?? 5} onChange={e => update({ scale: { ...q.scale, max: Number(e.target.value) } })}>{[2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => <option key={n} value={n}>{n}</option>)}</select></label>
      {(["min_label", "max_label"] as const).map(key => <label key={key} className="grid gap-1 text-sm">{key === "min_label" ? t`Label for the low end` : t`Label for the high end`}
        <input className="desk-input" maxLength={60} value={q.scale?.[key] ?? ""} onChange={e => update({ scale: { max: 5, ...q.scale, [key]: e.target.value || undefined } })} /></label>)}
    </fieldset> : null}
    {q.type === "rating" ? <label className="grid gap-1 text-sm">{t`Number of steps`}<select className="desk-input" value={q.scale?.max ?? 5} onChange={e => update({ scale: { max: Number(e.target.value) } })}>{[3, 4, 5, 6, 7, 8, 9, 10].map(n => <option key={n} value={n}>{n}</option>)}</select></label> : null}
    {q.type === "grid_single" || q.type === "grid_multi" ? <div className="grid gap-3">
      <AxisEditor title={t`Row`} items={q.grid?.rows ?? []} onChange={rows => update({ grid: { columns: [], ...q.grid, rows } })} />
      <AxisEditor title={t`Column`} items={q.grid?.columns ?? []} onChange={columns => update({ grid: { rows: [], ...q.grid, columns } })} />
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={q.grid?.require_each_row ?? false}
        onChange={e => update({ grid: { rows: [], columns: [], ...q.grid, require_each_row: e.target.checked } })} />{t`Every row needs an answer`}</label>
    </div> : null}
    {q.type === "signature" ? <label className="grid gap-1 text-sm">{t`Statement the member agrees to`}
      <textarea className="desk-input min-h-24" required maxLength={2000} value={q.consent?.statement ?? ""} onChange={e => update({ consent: { statement: e.target.value } })} /></label> : null}
    {(PATTERN_TYPES as readonly string[]).includes(q.type) ? <fieldset className="grid gap-3 sm:grid-cols-2"><legend className="text-sm font-semibold">{t`Answer must match a pattern (optional)`}</legend>
      <label className="grid gap-1 text-sm">{t`Regular expression`}<input className="desk-input font-mono" maxLength={200} value={q.pattern ?? ""}
        onChange={e => update({ pattern: e.target.value || undefined, ...(e.target.value ? {} : { pattern_message: undefined }) })} /></label>
      <label className="grid gap-1 text-sm">{t`Message when it does not match`}<input className="desk-input" maxLength={200} disabled={!q.pattern} value={q.pattern_message ?? ""}
        onChange={e => update({ pattern_message: e.target.value || undefined })} /></label>
    </fieldset> : null}
  </>;
}
