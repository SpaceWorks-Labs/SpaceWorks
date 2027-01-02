import { t } from "@lingui/core/macro";
import type { CompoundInputProps } from "./types";

const record = (value: unknown): Record<string, unknown> => value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};

/** The v2 types added for the builder (JOIN-B): scale, rating, grids, dropdown, time and signature. Each answers in the server's own shape. */
export function ExtraQuestionInput({ question: q, value, onChange, invalid, describedBy }: CompoundInputProps) {
  const id = `question-${q.id}`;
  const common = { "aria-invalid": invalid || undefined, "aria-describedby": describedBy };
  if (q.type === "dropdown") {
    const chosen = record(value).option_id;
    return <select {...common} id={id} aria-label={q.label} required={q.required} className="desk-input w-full font-normal" value={typeof chosen === "string" ? chosen : ""}
      onChange={e => onChange(e.target.value ? { option_id: e.target.value } : undefined)}>
      <option value="">{t`Choose an answer`}</option>{q.options?.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}</select>;
  }
  if (q.type === "time") return <input {...common} id={id} aria-label={q.label} type="time" required={q.required} className="desk-input w-full font-normal"
    value={typeof value === "string" ? value : ""} onChange={e => onChange(e.target.value || undefined)} />;
  if (q.type === "linear_scale" || q.type === "rating") {
    const low = q.type === "rating" ? 1 : q.scale?.min ?? 1;
    const steps = Array.from({ length: (q.scale?.max ?? 5) - low + 1 }, (_, index) => low + index);
    return <div role="radiogroup" aria-label={q.label} {...common} className="flex flex-wrap items-center gap-2">
      {q.type === "linear_scale" && q.scale?.min_label ? <span className="text-sm text-muted">{q.scale.min_label}</span> : null}
      {steps.map(step => <label key={step} className="flex min-h-11 min-w-11 cursor-pointer flex-col items-center justify-center gap-1 text-sm font-normal">
        <input type="radio" name={id} required={q.required} checked={value === step} onChange={() => onChange(step)} />{step}</label>)}
      {q.type === "linear_scale" && q.scale?.max_label ? <span className="text-sm text-muted">{q.scale.max_label}</span> : null}
    </div>;
  }
  if (q.type === "signature") {
    const object = record(value);
    return <div className="grid gap-3">
      <p className="whitespace-pre-line text-sm text-ink">{q.consent?.statement}</p>
      <label className="flex min-h-11 items-center gap-3 font-normal"><input type="checkbox" required={q.required} checked={object.agreed === true}
        onChange={e => onChange({ typed_name: String(object.typed_name ?? ""), agreed: e.target.checked })} />{t`I agree`}</label>
      <label className="grid gap-1 text-sm">{t`Type your full name to sign`}
        <input {...common} id={id} className="desk-input" maxLength={200} required={q.required} autoComplete="name" value={String(object.typed_name ?? "")}
          onChange={e => onChange({ typed_name: e.target.value, agreed: object.agreed === true })} /></label>
    </div>;
  }
  // grid_single / grid_multi: one row of choices per grid row.
  const multi = q.type === "grid_multi";
  const answers = record(value);
  const setRow = (rowId: string, next: string | string[] | undefined) => {
    const rest = Object.fromEntries(Object.entries(answers).filter(([key]) => key !== rowId));
    onChange(next === undefined || (Array.isArray(next) && !next.length) ? (Object.keys(rest).length ? rest : undefined) : { ...rest, [rowId]: next });
  };
  const each = Boolean(q.grid?.require_each_row);
  // aud-a11y-r2 F8: focusable itself, so the grid still scrolls by keyboard when every input in it is disabled.
  return <div role="group" aria-label={q.label} {...common} tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
    <table className="w-full min-w-max border-collapse text-sm"><thead><tr><th scope="col"><span className="sr-only">{t`Row`}</span></th>{q.grid?.columns.map(column => <th key={column.id} scope="col" className="px-3 py-2 font-semibold">{column.label}</th>)}</tr></thead>
      <tbody>{q.grid?.rows.map(row => {
        const picked = multi ? (Array.isArray(answers[row.id]) ? answers[row.id] as string[] : []) : answers[row.id];
        return <tr key={row.id} className="border-t border-line"><th scope="row" className="px-3 py-2 text-left font-normal">{row.label}</th>
          {q.grid?.columns.map(column => <td key={column.id} className="px-3 py-1 text-center">
            <input type={multi ? "checkbox" : "radio"} name={`${id}-${row.id}`} aria-label={`${row.label}: ${column.label}`} required={each && !multi}
              checked={multi ? (picked as string[]).includes(column.id) : picked === column.id}
              onChange={e => multi ? setRow(row.id, e.target.checked ? [...picked as string[], column.id] : (picked as string[]).filter(item => item !== column.id)) : setRow(row.id, column.id)} /></td>)}</tr>;
      })}</tbody></table></div>;
}
