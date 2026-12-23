// Import people from a CSV (or, with `sheetImport`, a public Google Sheet, L13): upload or link ->
// map columns (auto-mapped) -> preview 20 rows with counts -> confirm. Every created person gets an
// emailed invite; nothing links until they accept.
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock } from "../../../components/ui";
import { SheetLinkField, SourcePicker, sheetLinkProblem, type ImportSource } from "../../staff/memberImport/SheetSource";
import { useImportCommit, useImportPreview, type ImportInput, type ImportPreview, type Programme } from "./api";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { ScrollRegion } from "../../../components/ui/ScrollRegion";

const REASONS = (): Record<string, string> => ({ no_name: t`no name`, bad_email: t`email not valid`, duplicate_in_file: t`repeated in the file`,
  already_in_programme: t`already in this programme` });

export function ProgrammeImport({ programme, onDone, sheetImport = false }: {
  programme: Programme; onDone: () => void; sheetImport?: boolean;
}) {
  const preview = useImportPreview(programme.id);
  const commit = useImportCommit(programme.id);
  const dryRun = useImportCommit(programme.id);
  const [fileError, setFileError] = useState("");
  const [reading, setReading] = useState(false);
  const [content, setContent] = useState("");
  const [source, setSource] = useState<ImportSource>("file");
  const [url, setUrl] = useState("");
  const [mapping, setMapping] = useState<Record<string, number | null>>({});
  const [approve, setApprove] = useState(false);
  const data: ImportPreview | undefined = preview.data;
  const input: ImportInput = source === "google_sheet" ? { source, url: url.trim(), sheet_sha256: data?.sheet_sha256 } : { content };
  const run = (next: ImportInput) => preview.mutate(next, { onSuccess: (result) => setMapping(result.mapping) });
  const restart = () => { preview.reset(); dryRun.reset(); commit.reset(); };
  const mapped = mapping.name != null && mapping.email != null;
  const changed = Boolean(data && JSON.stringify(mapping) !== JSON.stringify(data.mapping));
  const projected = dryRun.data && dryRun.variables?.mapping === mapping
    ? { count: dryRun.data.would_create, skipped: dryRun.data.skipped }
    : data && !changed ? { count: data.to_create, skipped: data.skipped } : null;
  const remap = (next: typeof mapping) => {
    setMapping(next);
    dryRun.reset();
    if (next.name != null && next.email != null) dryRun.mutate({ ...input, mapping: next, approve: false, dry_run: true });
  };
  const fields = [{ key: "name", label: t`Name` }, { key: "email", label: t`Email` },
    ...programme.form_schema.map((question) => ({ key: `field:${question.key}`, label: question.label }))];

  return <div className="grid max-w-3xl gap-4">
    {sheetImport ? <SourcePicker value={source} onChange={(next) => { if (!reading) { setSource(next); setFileError(""); restart(); } }} /> : null}
    {source === "google_sheet" ? <div className="grid gap-3">
      <SheetLinkField url={url} onUrl={(next) => { setUrl(next); restart(); }} />
      <div><button type="button" className="desk-button min-h-11" disabled={preview.isPending || Boolean(sheetLinkProblem(url))}
        onClick={() => run({ source: "google_sheet", url: url.trim() })}>{preview.isPending ? <><BoxArt size={16} mono />{t`Reading the sheet…`}</> : t`Preview`}</button></div>
    </div> : <label className="grid gap-1 text-sm font-semibold text-ink"><span>{t`CSV file (UTF-8, up to 2 MB)`}</span>
      <input type="file" accept=".csv,text/csv" className="desk-input" disabled={reading || preview.isPending || commit.isPending} onChange={async (event) => {
        const file = event.currentTarget.files?.[0];
        event.currentTarget.value = "";
        if (!file) return;
        restart();
        setFileError("");
        setContent("");
        if (file.size > 2 * 1024 * 1024) { setFileError(t`Choose a CSV file up to 2 MB.`); return; }
        setReading(true);
        try {
          const text = await file.text();
          setContent(text);
          run({ content: text });
        } catch { setFileError(t`Could not read the CSV file. Choose it again.`); }
        finally { setReading(false); }
      }} /></label>}
    {source === "file" && fileError ? <p role="alert" className="text-sm text-danger">{fileError}</p> : null}
    {preview.error ? <ErrorBlock error={preview.error} /> : null}
    {data ? <>
      <fieldset className="grid gap-2 sm:grid-cols-2" disabled={commit.isPending || commit.isSuccess}><legend className="mb-2 text-sm font-semibold text-ink">{t`Match the columns`}</legend>
        {fields.map((field) => <label key={field.key} className="grid gap-1 text-xs font-semibold text-muted"><span>{field.label}</span>
          <select className="desk-input min-h-11" value={mapping[field.key] ?? ""}
            onChange={(event) => remap({ ...mapping, [field.key]: event.target.value === "" ? null : Number(event.target.value) })}>
            <option value="">{t`Not in the file`}</option>
            {data.headers.map((header, index) => <option key={index} value={index}>{header}</option>)}
          </select></label>)}
      </fieldset>
      {dryRun.isPending ? <LiveStatus>{t`Checking the new column mapping…`}</LiveStatus>
        : projected ? <p className="text-sm text-ink">{t`${ph({ rowsTotal: data.rows_total })} rows. ${ph({ projectedCount: projected.count })} will be added and ${ph({ skippedCount: projected.skipped.length })} skipped.`}</p> : null}
      {dryRun.error ? <ErrorBlock error={dryRun.error} /> : null}
      {projected?.skipped.length ? <ul className="max-h-32 overflow-y-auto text-xs text-muted">
        {projected.skipped.slice(0, 50).map((row) => <li key={row.row}>{t`Row ${ph({ row: row.row })}: ${ph({ reason: REASONS()[row.reason] ?? row.reason })}`}</li>)}
        {projected.skipped.length > 50 ? <li>{t`and ${ph({ hiddenRows: projected.skipped.length - 50 })} more`}</li> : null}</ul> : null}
      <ScrollRegion label={t`Import preview`} className="rounded-card border border-line">
        <table className="w-full text-left text-xs"><thead className="bg-surface text-muted"><tr>
          {data.headers.map((header, index) => <th key={index} className="p-2">{header}</th>)}</tr></thead>
          <tbody>{data.rows.map((row, index) => <tr key={index} className="border-t border-line">
            {row.map((cell, cellIndex) => <td key={cellIndex} className="p-2">{cell}</td>)}</tr>)}</tbody></table>
      </ScrollRegion>
      <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
        <input type="checkbox" className="h-5 w-5" checked={approve} onChange={(event) => setApprove(event.target.checked)} />
        {t`Approve everyone added (they get their card once they accept the invite)`}</label>
      {commit.error ? <ErrorBlock error={commit.error} /> : null}
      {commit.data ? <LiveStatus className="text-sm text-success-ink">{t`Added ${ph({ created: commit.data.created })}. Invites are on their way.`}</LiveStatus> : null}
      <div className="flex gap-2">
        <button type="button" className="desk-button-primary min-h-11" disabled={commit.isPending || commit.isSuccess || dryRun.isPending || Boolean(dryRun.error) || !mapped || !projected?.count}
          onClick={() => commit.mutate({ ...input, mapping, approve }, { onSuccess: onDone })}>
          {commit.isPending ? <><BoxArt size={16} mono />{t`Importing…`}</> : projected
            ? plural(ph({ projectedCount: projected.count }), { one: "Add # person", other: "Add # people" }) : t`Add people`}</button>
      </div>
    </> : null}
  </div>;
}
