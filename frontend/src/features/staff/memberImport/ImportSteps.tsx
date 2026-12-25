import { ph, t } from "@lingui/core/macro";
import { Field, StatusPill } from "../../../components/ui";
import type { ImportPreview, ImportPreviewRow } from "../membershipLifecycleApi";
import { formatDate } from "../../../lib/format";
import { BoxArt } from "../../../components/BoxSpinner";
import { ScrollRegion } from "../../../components/ui/ScrollRegion";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const REASONS = (): Record<string, string> => ({
  email_invalid: t`Email missing or invalid`, starts_on_invalid: t`Start date not understood`, ends_on_invalid: t`End date not understood`,
  dates_out_of_order: t`End is not after start`, plan_unknown: t`No active plan by that name`, duplicate_email: t`Email repeated in the file`,
  duplicate_phone: t`Phone repeated in the file`, duplicate_member_number: t`Member number already used`,
  already_member: t`Already an active member here`,
  open_request_exists: t`An invitation or import for this person is already open`,
  state_code_invalid: t`State code not understood`, gstin_invalid: t`GSTIN is not valid`,
  text_invalid: t`A cell holds a character that cannot be stored`,
});

const CLEARED = (): Record<string, string> => ({
  name: t`Name`, phone: t`Phone`, member_number: t`Member number`, plan: t`Plan`, starts_on: t`Start date`,
  ends_on: t`End date`, state_code: t`State code`, gstin: t`GSTIN`, notes: t`Notes`,
});

/** Decision 2357: every value an empty cell would erase is named, per person, before anybody confirms. */
function ImportClears({ clears }: { clears: NonNullable<ImportPreview["clears"]> }) {
  const names = CLEARED();
  return <div className="rounded-xl border border-warn-line bg-panel p-3 text-sm text-ink">
    <p className="font-semibold">{t`Empty cells in this file will clear stored values:`}</p>
    <ul className="mt-2 max-h-60 list-disc space-y-1 overflow-y-auto pl-5 [overflow-wrap:anywhere]">
      {clears.map((item) => <li key={item.row}>{t`Row ${ph({ row: item.row })}, ${ph({ email: item.email })}: ${ph({ fields: item.fields.map((field) => names[field] ?? field).join(", ") })}`}</li>)}
    </ul>
  </div>;
}

function termText(term: ImportPreviewRow["term"]) {
  if (!term) return "";
  if (!term.starts_on) return t`No term: the end date has passed`;
  const start = formatDate(term.starts_on);
  if (!term.ends_on) return t`From ${ph({ start })}, never ends`;
  const end = formatDate(term.ends_on);
  return term.ended ? t`${ph({ start })} to ${ph({ end })} (already ended)` : t`${ph({ start })} to ${ph({ end })}`;
}

export function ImportIntro() {
  return <p className="text-sm text-muted">{t`Each row becomes a pending membership. The person gets an emailed invitation and joins by signing in with that email; existing accounts are never linked for them. Rows marked “record only” are kept in the register without an invitation.`}</p>;
}

export function ImportFilePicker({ file, onFile }: { file: File | null; onFile: (file: File | null) => void }) {
  return <div className="grid gap-3">
    <Field label={t`Member file`} hint={t`CSV, TSV or Excel (.xlsx), up to 5 MB and 5,000 rows. The first row holds the column names.`}>
      <input className="desk-input" type="file" accept=".csv,.tsv,.xlsx,text/csv"
        onChange={(event) => onFile(event.target.files?.[0] ?? null)} />
    </Field>
    {file ? <p className="text-sm text-ink">{t`Selected: ${ph({ fileName: file.name })}`}</p> : null}
  </div>;
}

export function ImportMapping({ fields, headers, mapping, onMapping, pending, onRefresh }: {
  fields: [string, string][]; headers: string[]; mapping: Record<string, string>;
  onMapping: (mapping: Record<string, string>) => void; pending: boolean; onRefresh: () => void;
}) {
  return <fieldset className="grid gap-3 sm:grid-cols-2">
    <legend className="title-section mb-2">{t`Match your columns`}</legend>
    {fields.map(([field, label]) => <Field key={field} label={label}>
      <select className="desk-input max-w-full" disabled={pending} value={mapping[field] ?? ""}
        onChange={(event) => onMapping({ ...mapping, [field]: event.target.value })}>
        <option value="">{t`Not in the file`}</option>
        {headers.map((header) => <option key={header} value={header}>{header}</option>)}
      </select>
    </Field>)}
    <div className="sm:col-span-2"><button className="desk-button" type="button" disabled={pending} onClick={onRefresh}>
      {pending ? <><BoxArt size={16} mono />{t`Checking…`}</> : t`Check again with these columns`}</button></div>
  </fieldset>;
}

export function ImportPreviewTable({ preview, recordOnly, skip, onRecordOnly, onSkip }: {
  preview?: ImportPreview; recordOnly: number[]; skip: number[];
  onRecordOnly: (rows: number[]) => void; onSkip: (rows: number[]) => void;
}) {
  if (!preview) return null;
  const toggle = (list: number[], row: number) => list.includes(row) ? list.filter((value) => value !== row) : [...list, row];
  return <section aria-label={t`Import preview`} className="grid gap-3">
    <LiveStatus className="text-sm text-ink">{t`Dry run: ${ph({ create: preview.counts.create })} new, ${ph({ update: preview.counts.update })} updated, ${ph({ skip: preview.counts.skip })} skipped (${ph({ totalRows: preview.total_rows })} rows`}{preview.total_rows > preview.rows.length ? t`; showing the first ${ph({ rowsCount: preview.rows.length })}` : ""}).</LiveStatus>
    {preview.clears?.length ? <ImportClears clears={preview.clears} /> : null}
    {/* Named apart from its section, so the page does not hold two regions called the same (aud-a11y-r2 F8). */}
    <ScrollRegion label={t`Rows to import`}><table className="w-full min-w-[36rem] text-left text-sm">
      <thead><tr className="text-muted"><th scope="col" className="p-2">{t`Row`}</th><th scope="col" className="p-2">{t`Email`}</th>
        <th scope="col" className="p-2">{t`Outcome`}</th><th scope="col" className="p-2">{t`Term`}</th><th scope="col" className="p-2">{t`Record only`}</th><th scope="col" className="p-2">{t`Skip`}</th></tr></thead>
      <tbody>{preview.rows.map((item) => <tr key={item.row} className="border-t border-line">
        <td className="p-2">{item.row}</td><td className="p-2 [overflow-wrap:anywhere]">{String(item.data.email ?? "")}</td>
        <td className="p-2"><StatusPill tone={item.action === "skip" ? "warn" : "success"}
          label={item.action === "skip" ? item.number_owner ? t`Member number belongs to ${ph({ owner: item.number_owner })}. Change it and import that row again.` : REASONS()[item.reason] ?? item.reason : item.action === "create" ? t`New` : t`Update`} /></td>
        <td className="p-2">{termText(item.term)}</td>
        <td className="p-2"><input className="h-4 w-4" type="checkbox" aria-label={t`Row ${ph({ row: item.row })} record only`}
          disabled={item.action !== "create"} checked={recordOnly.includes(item.row) || Boolean(item.data.record_only)}
          onChange={() => onRecordOnly(toggle(recordOnly, item.row))} /></td>
        <td className="p-2"><input className="h-4 w-4" type="checkbox" aria-label={t`Skip row ${ph({ row: item.row })}`}
          disabled={item.action === "skip"} checked={skip.includes(item.row)} onChange={() => onSkip(toggle(skip, item.row))} /></td>
      </tr>)}</tbody>
    </table></ScrollRegion>
  </section>;
}
