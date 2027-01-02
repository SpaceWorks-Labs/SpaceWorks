import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { invalidateInventoryViews } from "../queryInvalidation";
import { allowancesKey } from "../allowances/allowancesApi";

import { ErrorText, Field } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { consoleSessionHref } from "../../../lib/api/sessionContext";
import { useTenantPath } from "../../../lib/tenant";
import { getJobSession, trackJob } from "../../../components/ui/jobStore";
import {
  fields,
  hasQrConflicts,
  importFileError,
  mapRow,
  parseDelimited,
  parseFileSample,
  suggestMapping,
  type BulkImportJob,
  type ImportResult,
  type Mapping,
  type RawRow,
} from "./BulkImportHelpers";
import { type Makerspace } from "./shared";
import { FlowLayout } from "../../../components/layouts";
import { ImportSummary, ImportProgress } from "./BulkImportResults";
import { BulkImportMapStep } from "./BulkImportMapStep";
import { templateCsv } from "./bulkImportFieldLabels";
import { isRetryable } from "../../../lib/api/errors";

export function BulkImport({ makerspace }: { makerspace: Makerspace }) {
  const tenantPath = useTenantPath(makerspace.slug, "central");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [rawJson, setRawJson] = useState('[{"name":"New Kit","total_quantity":"1","available_quantity":"1"}]');
  const [tableText, setTableText] = useState("");
  const [headers, setHeaders] = useState<string[]>([]);
  const [sourceRows, setSourceRows] = useState<RawRow[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const samplingFile = useRef<File | null>(null);
  const [mapping, setMapping] = useState<Mapping>({});
  const [step, setStep] = useState("upload");
  const [source, setSource] = useState<"table" | "file" | "json">("table");
  const [jobId, setJobId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const queryClient = useQueryClient();
  // UX-B: an applied import changes the catalogue; without this "View inventory" showed the pre-import list.
  const refreshInventory = () => {
    void invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
    void queryClient.invalidateQueries({ queryKey: ["categories", makerspace.id] });
    void queryClient.invalidateQueries({ queryKey: allowancesKey(makerspace.id) });
  };
  const syncMutation = useMutation({
    mutationFn: ({ apply, rows }: { apply: boolean; rows: RawRow[] }) =>
      staffRequest<ImportResult>(`/admin/makerspace/${makerspace.id}/inventory/import/${apply ? "apply" : "preview"}`, {
        method: "POST",
        body: JSON.stringify({ rows }),
      }),
    onMutate: () => setJobId(null),
    onSuccess: (_data, variables) => { setStep(variables.apply ? "import" : "review"); if (variables.apply) refreshInventory(); },
  });
  const jobMutation = useMutation({
    onMutate: getJobSession,
    mutationFn: ({ file, mode }: { file: File; mode: "preview" | "apply" }) => {
      const body = new FormData();
      body.append("mode", mode);
      body.append("file", file);
      body.append("mapping", JSON.stringify(mapping));
      return staffRequest<BulkImportJob>(`/admin/makerspace/${makerspace.id}/inventory/import/jobs`, { method: "POST", body });
    },
    onSuccess: (job, _variables, session) => { setStep(job.mode === "apply" ? "import" : "review"); setJobId(job.id); trackJob({ key: `import:${makerspace.id}:${job.id}`, label: t`Inventory ${ph({ mode: job.mode })} #${ph({ jobId: job.id })}`, makerspaceId: makerspace.id, status: job.status, endpoint: `/admin/makerspace/${makerspace.id}/inventory/import/jobs/${job.id}` }, session); },
  });
  const jobQuery = useQuery({
    queryKey: ["bulk-import-job", makerspace.id, jobId],
    queryFn: () => staffRequest<BulkImportJob>(`/admin/makerspace/${makerspace.id}/inventory/import/jobs/${jobId}`),
    enabled: jobId !== null,
    refetchInterval: (query) => isRunning(query.state.data as BulkImportJob | undefined) ? 1000 : false,
  });
  const activeJob = jobQuery.data ?? jobMutation.data;
  const appliedJobDone = activeJob?.mode === "apply" && !isRunning(activeJob) ? activeJob.id : null;
  // eslint-disable-next-line react-hooks/exhaustive-deps -- refresh once per finished apply job
  useEffect(() => { if (appliedJobDone !== null) refreshInventory(); }, [appliedJobDone]);
  const pending = syncMutation.isPending || jobMutation.isPending || isRunning(activeJob);
  const result = activeJob ? activeJob.result && Object.keys(activeJob.result).length ? activeJob.result : undefined : syncMutation.data;
  const mappedRows = () => sourceRows.map((row) => mapRow(row, mapping));

  const submitRows = (apply: boolean, rows: RawRow[]) => {
    setError("");
    syncMutation.mutate({ apply, rows });
  };
  const startFileJob = (mode: "preview" | "apply") => {
    if (!selectedFile) {
      setError(t`Select a CSV, TSV, or XLSX file first.`);
      return;
    }
    setError("");
    jobMutation.mutate({ file: selectedFile, mode });
  };
  const submitJson = (apply: boolean) => {
    try {
      const parsed = JSON.parse(rawJson);
      if (!Array.isArray(parsed) || parsed.some((row) => !row || typeof row !== "object" || Array.isArray(row))) {
        setError(t`Advanced JSON must be an array of row objects.`);
        return;
      }
      submitRows(apply, parsed as RawRow[]);
    } catch {
      setError(t`Advanced JSON could not be parsed. Check commas, quotes, and brackets.`);
    }
  };
  const loadRows = (rows: RawRow[]) => {
    if (!rows.length) {
      setError(t`No rows were found.`);
      return;
    }
    const nextHeaders = Object.keys(rows[0]);
    setSourceRows(rows);
    setHeaders(nextHeaders);
    setMapping(suggestMapping(nextHeaders));
    setStep("map");
    setError("");
  };
  const chooseFile = async (file: File) => {
    samplingFile.current = file;
    setSource("file");
    setSelectedFile(null);
    setError("");
    try {
      const rows = await parseFileSample(file, makerspace.id);
      if (samplingFile.current !== file) return;
      if (rows.length) setSelectedFile(file);
      loadRows(rows);
    } catch (error) {
      if (samplingFile.current === file) setError(importFileError(error));
    }
  };
  const errors = result?.summary?.errors ?? result?.errors?.length ?? 0;
  const qrBlocked = step === "review" && hasQrConflicts(result);
  const finish = step === "import" && !pending && Boolean(result) && result?.applied !== false && activeJob?.status !== "failed";
  const preview = () => selectedFile ? startFileJob("preview") : submitRows(false, mappedRows());
  const apply = () => selectedFile ? startFileJob("apply") : source === "json" ? submitJson(true) : submitRows(true, mappedRows());
  const apiError = syncMutation.error ?? jobMutation.error ?? jobQuery.error;
  const needsFile = step === "upload" && source === "file" && !selectedFile;
  const failure = error || (apiError ? importFileError(apiError) : "") || (activeJob?.status === "failed" ? activeJob.error || t`Import job failed.` : "");
  return <FlowLayout title={t`Bulk import`} subject={t`Add or update inventory from a spreadsheet. Review every change before importing.`} standalone={false}
    state={{ status: "ready" }} current={step} steps={[{ key: "upload", label: t`Upload` }, { key: "map", label: t`Match columns` }, { key: "review", label: t`Review` }, { key: "import", label: t`Import` }].map((item, index) => ({ ...item, state: item.key === step ? "current" : index < ["upload", "map", "review", "import"].indexOf(step) ? "done" : "todo" }))}
    onCancel={() => { samplingFile.current = null; setStep("upload"); setSourceRows([]); setSelectedFile(null); setJobId(null); syncMutation.reset(); jobMutation.reset(); }}
    leaveGuard={sourceRows.length && !finish ? t`Leave this import? Your selected file and mapping will be cleared. A running import continues in the background.` : undefined}
    footer={{ back: step === "import" && failure && !pending ? { label: t`Review and try again`, onClick: () => setStep(source === "json" ? "upload" : "map") } : step !== "upload" && step !== "import" ? { label: t`Back`, disabled: pending, onClick: () => setStep(step === "review" ? source === "json" ? "upload" : "map" : "upload") } : undefined,
      next: { label: step === "upload" ? t`Match columns` : step === "map" ? t`Preview` : step === "review" ? errors > 0 ? plural(ph({ total: Math.max(0, (result?.summary?.total ?? sourceRows.length) - errors) }), { one: `Import # valid row, skip ${errors}`, other: `Import # valid rows, skip ${errors}` }) : plural(ph({ total: result?.summary?.total ?? sourceRows.length }), { one: "Import # row", other: "Import # rows" }) : t`Importing…`,
        pending, pendingLabel: step === "review" ? t`Importing…` : t`Preparing…`, disabled: step === "review" ? !result || qrBlocked : step === "import" || needsFile,
        disabledReason: step === "import" ? t`Wait for the import to finish.` : qrBlocked ? t`Fix the QR code problems in your file, then preview again. QR codes are never skipped or reassigned.` : needsFile ? t`Choose a readable file to continue.` : undefined,
        onClick: () => { if (step === "upload") { if (source === "json") submitJson(false); else if (selectedFile) setStep("map"); else loadRows(parseDelimited(tableText)); } else if (step === "map") preview(); else if (step === "review") { setStep("import"); apply(); } } } }}
    result={finish ? { tone: "success", title: t`Import complete`, summary: <><p>{t`Your inventory is ready to review.`}</p>{result ? <ImportSummary result={result} /> : null}</>, next: { label: t`View inventory →`, href: consoleSessionHref(tenantPath("admin/inventory")) } } : undefined}
    work={<div className="grid gap-6">
      {step === "upload" ? <>
        <div onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); const file = event.dataTransfer.files[0]; if (file && !pending) chooseFile(file); }}>
        <a className="desk-button-ghost mb-2 inline-flex" download="inventory-template.csv"
          href={`data:text/csv;charset=utf-8,${encodeURIComponent(templateCsv(fields))}`}>{t`Download template`}</a>
        <Field label={t`Upload CSV or XLSX`} hint={t`Drop a CSV or Excel file here, or choose a file.`}><input className="desk-input min-h-32 border-dashed" type="file" accept=".csv,.tsv,.xlsx" disabled={pending}
          onChange={event => { const file = event.target.files?.[0]; if (file) chooseFile(file); }} /></Field></div>
        <Field label={t`Paste table`}><textarea className="desk-input min-h-32" value={tableText} onChange={event => { samplingFile.current = null; setSource("table"); setSelectedFile(null); setTableText(event.target.value); }} /></Field>
        <details open={advancedOpen} onToggle={event => setAdvancedOpen(event.currentTarget.open)}><summary className="desk-button-ghost">{t`Use JSON instead`}</summary>
          <Field label={t`JSON rows`}><textarea className="desk-input min-h-32 code-text" value={rawJson} onChange={event => { samplingFile.current = null; setSource("json"); setSelectedFile(null); setRawJson(event.target.value); }} /></Field>
          <button className="desk-button" disabled={pending} onClick={() => { samplingFile.current = null; setSource("json"); setSelectedFile(null); submitJson(false); }}>{t`Preview JSON`}</button>
        </details>
      </> : null}
      {step === "map" ? <BulkImportMapStep headers={headers} mapping={mapping} onChange={(field, header) => setMapping(current => ({ ...current, [field]: header }))} /> : null}
      {pending || activeJob ? <ImportProgress job={activeJob} loading={pending} /> : null}
      {(step === "review" || step === "import") && result ? <ImportSummary result={result} /> : null}
      <ErrorText message={failure} />{jobQuery.error ? (isRetryable(jobQuery.error) ? <button className="desk-button" onClick={() => { void jobQuery.refetch(); }}>{t`Retry`}</button> : null) : null}
    </div>} />;
}
function isRunning(job?: BulkImportJob) { return job?.status === "pending" || job?.status === "running"; }
