import { ph, t } from "@lingui/core/macro";
import { useRef } from "react";
import { Field } from "../../../components/ui";
import { CommaListField } from "../../events/stagedForms/CommaListField";
import type { CustomField, FieldType, FieldVisibility } from "./types";

const TYPES = (): Record<FieldType, string> => ({ short_text: t`Short text`, long_text: t`Long text`, choice: t`Choice`, url: t`Link (URL)` });
const VISIBILITY = (): Record<FieldVisibility, string> => ({ staff_and_judges: t`Staff and judges`, staff_only: t`Staff only`,
  public: t`Public (choice fields also filter the gallery)` });

/** #178 custom required fields per stage, with S7 visibility. */
export function CustomFieldsEditor({ value, onChange, label }: { value: CustomField[]; onChange: (next: CustomField[]) => void; label: string }) {
  const update = (index: number, patch: Partial<CustomField>) => onChange(value.map((field, i) => i === index ? { ...field, ...patch } : field));
  // One stable key per question, so removing one never moves another's half-typed choices into its row.
  const keys = useRef<number[]>([]), next = useRef(0);
  while (keys.current.length < value.length) keys.current.push(next.current++);
  keys.current.length = value.length;
  return <fieldset className="grid gap-3"><legend className="font-semibold text-ink">{t`Questions for ${label}`}</legend>
    {value.map((field, index) => <div key={keys.current[index]} className="grid gap-3 rounded-2xl border border-line p-3 md:grid-cols-2">
      <Field label={t`Question ${ph({ number: index + 1 })}`}><input className="desk-input min-h-11" maxLength={120} value={field.label}
        onChange={e => update(index, { label: e.target.value })}
        onBlur={() => { if (!field.key && slug(field.label)) update(index, { key: slug(field.label) }); }} /></Field>
      <Field label={t`Question ${ph({ number: index + 1 })} key`} hint={t`Lowercase letters, numbers and underscores.`}><input className="desk-input min-h-11"
        maxLength={40} value={field.key} onChange={e => update(index, { key: typedKey(e.target.value) })} onBlur={() => { if (field.key !== slug(field.key)) update(index, { key: slug(field.key) }); }} /></Field>
      <Field label={t`Question ${ph({ number: index + 1 })} answer type`}><select className="desk-input min-h-11" value={field.type}
        onChange={e => update(index, { type: e.target.value as FieldType })}>
        {Object.entries(TYPES()).map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select></Field>
      <Field label={t`Who can read question ${ph({ number: index + 1 })}`}><select className="desk-input min-h-11" value={field.visible_to}
        onChange={e => update(index, { visible_to: e.target.value as FieldVisibility })}>
        {Object.entries(VISIBILITY()).map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select></Field>
      {field.type === "choice" ? <CommaListField label={t`Question ${ph({ number: index + 1 })} choices`} hint={t`Separate choices with commas (at least two).`}
        values={field.choices} onChange={choices => update(index, { choices })} /> : null}
      <Field label={t`Question ${ph({ number: index + 1 })} help`}><input className="desk-input min-h-11" maxLength={300} value={field.help}
        onChange={e => update(index, { help: e.target.value })} /></Field>
      <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={field.required}
        onChange={e => update(index, { required: e.target.checked })} />{t`Required to submit`}</label>
      <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => { keys.current.splice(index, 1); onChange(value.filter((_, i) => i !== index)); }}>
        {t`Remove question ${ph({ number: index + 1 })}`}</button>
    </div>)}
    <button type="button" className="desk-button min-h-11 justify-self-start" disabled={value.length >= 20}
      onClick={() => onChange([...value, { key: "", label: "", type: "short_text", required: false, choices: [], help: "", visible_to: "staff_and_judges" }])}>
      {t`Add a question`}</button>
  </fieldset>;
}

/** While typing, a trailing underscore stays ("tech_" on the way to "tech_stack"); `slug` tidies it on blur. */
const typedKey = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+/, "").slice(0, 40);

export function slug(text: string) {
  return typedKey(text).replace(/_+$/, "");
}
