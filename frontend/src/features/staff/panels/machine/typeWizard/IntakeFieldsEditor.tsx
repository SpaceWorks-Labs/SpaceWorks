import { ph, t } from "@lingui/core/macro";
import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { ConfirmDialog } from "../../../../../components/ui";
import { staffRequest } from "../../../../../lib/api";
import { LoadedForm } from "../../../LoadedForm";
import { WholeSpaceFieldset } from "../../../units/unitLimit";
import { freeKey } from "./freeKey";
import type { IntakeFieldSpec } from "./templatesApi";
import { useReportUnsaved } from "./unsavedStep";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { hasBlankNumber, OptionalNumberInput } from "../../../../../components/ui/NumberInput";

export const TYPES = (): [IntakeFieldSpec["type"], string][] => [["text", t`Text`], ["number", t`Number`], ["integer", t`Whole number`], ["choice", t`Choice`], ["boolean", t`Yes or no`]];
export type Row = IntakeFieldSpec & { choicesText: string };
export const toRow = (field: IntakeFieldSpec): Row => ({ ...field, choicesText: (field.choices ?? []).join(", ") });
const keyFrom = (label: string) => label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+|_+$/g, "").slice(0, 40);

/** A limit that cannot be read is refused, never saved as "no limit" (line-web-04b r6). */
const unreadableLimit = (field: Pick<IntakeFieldSpec, "min" | "max">) => hasBlankNumber([field.min, field.max]);

/** A problem with the field list in words, or empty. Keys must be unique and a choice field needs choices. */
export function intakeProblem(rows: Row[]): string {
  const keys = new Set<string>();
  for (const row of rows) {
    if (!row.label.trim() || !/^[a-z][a-z0-9_]*$/.test(row.key)) return t`Every field needs a label and a key made of lowercase letters, digits and underscores.`;
    if (keys.has(row.key)) return t`Two fields use the key ${ph({ key: row.key })}.`;
    keys.add(row.key);
    if (unreadableLimit(row)) return t`The smallest and largest allowed value of ${ph({ label: row.label })} must be one number each, or empty.`;
    if (row.type === "choice" && !row.choicesText.split(",").some(choice => choice.trim())) return t`The choice field ${ph({ label: row.label })} needs at least one choice.`;
  }
  return "";
}

export const intakeSchemaFrom = (rows: Row[]) => ({ version: 1, fields: rows.map(({ choicesText, ...field }) => ({ ...field, required: !!field.required,
  ...(field.type === "choice" ? { choices: choicesText.split(",").map(choice => choice.trim()).filter(Boolean) } : { choices: undefined }) })) });

/** The field rows and the "Add a field" button, shared by the live editor and the template spec editor. */
export function IntakeRows({ rows, setRows, extra }: { rows: Row[]; setRows: (update: (current: Row[]) => Row[]) => void; extra?: ReactNode }) {
  const patch = (index: number, change: Partial<Row>) => setRows(current => current.map((row, at) => at === index ? { ...row, ...change } : row));
  const autoKey = (label: string, index: number) => keyFrom(label) || (label.trim() ? freeKey("field", rows.filter((_, at) => at !== index).map(row => row.key)) : "");
  return <>
    {rows.map((row, index) => <div key={index} className="grid gap-2 rounded-lg border border-line p-3 sm:grid-cols-2">
      <label className="grid gap-1 text-sm">{t`Label`}<input className="desk-input" value={row.label} maxLength={80}
        onChange={event => patch(index, { label: event.target.value, ...(row.key === autoKey(row.label, index) ? { key: autoKey(event.target.value, index) } : {}) })} /></label>
      <label className="grid gap-1 text-sm">{t`Key`}<input className="desk-input code-text" value={row.key} onChange={event => patch(index, { key: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Type`}<select className="desk-input" value={row.type} onChange={event => patch(index, { type: event.target.value as Row["type"], ...(unreadableLimit(row) ? { min: undefined, max: undefined } : {}) })}>
        {TYPES().map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={!!row.required} onChange={event => patch(index, { required: event.target.checked })} />{t`Required`}</label>
      {row.type === "choice" ? <label className="grid gap-1 text-sm sm:col-span-2">{t`Choices, separated by commas`}<input className="desk-input" value={row.choicesText} onChange={event => patch(index, { choicesText: event.target.value })} /></label> : null}
      {row.type === "number" || row.type === "integer" ? <>
        <label className="grid gap-1 text-sm">{t`Smallest allowed`}<OptionalNumberInput step="any" value={row.min ?? null} onChange={next => patch(index, { min: next ?? undefined })} /></label>
        <label className="grid gap-1 text-sm">{t`Largest allowed`}<OptionalNumberInput step="any" value={row.max ?? null} onChange={next => patch(index, { max: next ?? undefined })} /></label></> : null}
      <div className="sm:col-span-2"><button type="button" className="desk-button-danger min-h-11" onClick={() => setRows(current => current.filter((_, at) => at !== index))}>{t`Remove field`}</button></div>
    </div>)}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button min-h-11" onClick={() => setRows(current => [...current, toRow({ key: "", label: "", type: "text" })])}>{t`Add a field`}</button>
      {extra}</div>
  </>;
}

type SavedIntake = { intake_schema: { fields?: IntakeFieldSpec[] } | null };
const intakePath = (makerspaceId: number, typeId: number) => `/admin/makerspaces/${makerspaceId}/machine-types/${typeId}/intake`;
const intakeKey = (makerspaceId: number, typeId: number) => ["staff-intake", makerspaceId, typeId];

function IntakeForm({ makerspaceId, typeId, saved }: { makerspaceId: number; typeId: number; saved: IntakeFieldSpec[] }) {
  const client = useQueryClient();
  const [draft, setDraft] = useState<Row[] | null>(null);
  const [clearing, setClearing] = useState(false);
  const rows = draft ?? saved.map(toRow);
  const save = useMutation({ mutationFn: (sent: Row[]) => staffRequest(intakePath(makerspaceId, typeId),
    { method: "PUT", body: JSON.stringify({ intake_schema: sent.length ? intakeSchemaFrom(sent) : {} }) }),
    onSuccess: async (_result, sent) => {
      setClearing(false);
      await client.invalidateQueries({ queryKey: intakeKey(makerspaceId, typeId) });
      setDraft(current => current === sent ? null : current);
    } });
  const problem = intakeProblem(rows);
  useReportUnsaved(draft !== null);
  const submit = () => { save.reset(); if (!rows.length && saved.length) setClearing(true); else save.mutate(rows); };
  return <>
    <IntakeRows rows={rows} setRows={update => { save.reset(); setDraft(update(rows)); }}
      extra={<button type="button" className="desk-button-primary min-h-11" disabled={!!problem || save.isPending} onClick={submit}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save intake fields`}</button>} />
    {problem ? <LiveStatus className="text-sm text-muted">{problem}</LiveStatus> : null}
    {save.error && !clearing ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
    {save.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Intake fields saved.`}</LiveStatus> : null}
    <ConfirmDialog open={clearing} tone="danger" safePrimary title={t`Remove every question?`} confirmLabel={t`Remove questions`}
      message={t`Members will no longer be asked anything when they request a job on this machine type.`}
      pending={save.isPending} error={save.error} onCancel={() => { save.reset(); setClearing(false); }} onConfirm={() => save.mutate(rows)} />
  </>;
}

/** What members are asked when they request a job on this type (the existing structured-intake endpoint). */
export function IntakeFieldsEditor({ makerspaceId, typeId }: { makerspaceId: number; typeId: number }) {
  const saved = useQuery({ queryKey: intakeKey(makerspaceId, typeId), queryFn: () => staffRequest<SavedIntake>(intakePath(makerspaceId, typeId)), retry: false });
  return <section className="grid gap-3" aria-label={t`Intake fields`}>
    <h3 className="title-panel">{t`Questions for the member`}</h3>
    <LoadedForm query={saved} label={t`Loading intake fields…`}>{data =>
      <WholeSpaceFieldset makerspaceId={makerspaceId}><IntakeForm key={typeId} makerspaceId={makerspaceId} typeId={typeId} saved={data.intake_schema?.fields ?? []} /></WholeSpaceFieldset>}</LoadedForm>
  </section>;
}
