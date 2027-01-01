import { ph, plural, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorBlock, Modal } from "../../../components/ui";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import { saveStaffDownload } from "../../../lib/api/requests";
import { formatDateTime, formatNumber } from "../../../lib/format";
import { savePreparedReport } from "./reportExportDownload";
import { LiveStatus } from "../../../components/ui/LiveStatus";

type Estimate = { row_count: number; at_least: boolean; background_available: boolean };
type Job = { id: string; status: "queued" | "ready" | "failed"; failure_code: string; expires_at: string };

export type ReportExportFormat = "csv" | "xlsx" | "pdf";
export type ExportSelection = { path: string; query: string; filename: string; title: string; format: ReportExportFormat };

function failureText(code: string) {
  switch (code) {
    case "report_unavailable": return t`The report or your access changed while the export was queued.`;
    case "storage_unavailable": return t`Report storage is temporarily unavailable.`;
    default: return t`The export could not be prepared.`;
  }
}

const isNotFound = (error: unknown) => error instanceof StructuredApiError && error.status === 404;

export function ReportExportDialog({ selection, onClose }: { selection: ExportSelection; onClose: () => void }) {
  const { path, query, title, filename, format } = selection;
  const client = useQueryClient();
  const jobsKey = ["report-export-jobs", path, query];
  const estimate = useQuery({
    queryKey: ["report-export-estimate", path, query],
    queryFn: () => staffRequest<Estimate>(`${path}/estimate?${query}`),
    retry: false,
  });
  const existing = useQuery({
    queryKey: jobsKey, enabled: estimate.data?.background_available === true,
    queryFn: () => staffRequest<{ results: Job[] }>(`${path}/jobs?${query}`),
    retry: false,
  });
  const create = useMutation({
    mutationFn: () => staffRequest<Job>(`${path}/jobs?${query}`, { method: "POST" }),
    onSuccess: job => { client.setQueryData(jobsKey, { results: [job] }); },
  });
  const initial = create.data ?? existing.data?.results[0];
  const progress = useQuery({
    queryKey: ["report-export-job", path, initial?.id],
    queryFn: () => staffRequest<Job>(`${path}/jobs/${initial?.id}`),
    enabled: initial?.status === "queued",
    refetchInterval: result => result.state.status === "error" || ["ready", "failed"].includes(result.state.data?.status ?? "")
      ? false : 2000,
    retry: false,
  });
  const download = useMutation({
    mutationFn: async (jobId?: string) => {
      if (jobId) return savePreparedReport(`${path}/jobs/${jobId}/download`, filename);
      await saveStaffDownload(`${path}?${query}`, filename);
      return "started" as const;
    },
  });
  // An export lives one hour. One that expired while this dialog was open is gone for good, so a new one is offered.
  const expired = isNotFound(progress.error)
    || (!!download.variables && isNotFound(download.error) && (!initial || initial.id === download.variables));
  const job = expired ? undefined : progress.data ?? initial;
  const background = estimate.data?.background_available === true;
  const loading = estimate.isPending || (background && existing.isPending);

  return <Modal open title={t`Export ${title}`} onClose={onClose} busy={create.isPending || download.isPending}>
    <div className="grid gap-3">
      {estimate.isPending ? <LiveStatus>{t`Estimating rows…`}</LiveStatus> : null}
      {estimate.data ? <LiveStatus>
        {estimate.data.at_least ? t`Estimated rows: at least ${ph({ rowCount: formatNumber(estimate.data.row_count) })}.`
          : plural(ph({ rowCount: estimate.data.row_count }), { one: "# estimated row.", other: "# estimated rows." })}
      </LiveStatus> : null}
      <ErrorBlock error={estimate.error} onRetry={() => { void estimate.refetch(); }} />
      <ErrorBlock error={existing.error} onRetry={() => { void existing.refetch(); }} />
      <ErrorBlock error={create.error} onRetry={() => create.mutate()} />
      <ErrorBlock error={expired ? null : progress.error} onRetry={() => { void progress.refetch(); }} />
      <ErrorBlock error={expired ? null : download.error} onRetry={() => download.mutate(job?.id)} />
      {job?.status === "queued" && !progress.error ? <LiveStatus>{t`Preparing your file. You can close this dialog and return to the export later.`}</LiveStatus> : null}
      {expired ? <p role="alert" className="text-danger">{t`This export has expired. Prepare a new one.`}</p> : null}
      {job?.status === "failed" ? <p role="alert" className="text-danger">{failureText(job.failure_code)}</p> : null}
      {job?.status === "ready" ? <LiveStatus>{t`Your file is ready. It expires at ${ph({ expiresAt: formatDateTime(job.expires_at) })}.`}</LiveStatus> : null}
      {estimate.data && !loading ? <div className="flex flex-wrap gap-2">
        {background && (!job || job.status === "failed") ? <button type="button" className="desk-button-primary min-h-11"
          disabled={create.isPending || !!existing.error} onClick={() => { download.reset(); create.mutate(); }}>{t`Prepare ${ph({ format: format.toUpperCase() })} in background`}</button> : null}
        {background && job?.status === "ready" ? <button type="button" className="desk-button min-h-11"
          disabled={create.isPending} onClick={() => { download.reset(); create.mutate(); }}>{t`Prepare a fresh file`}</button> : null}
        {(!background || job?.status === "ready") ? <button type="button" className="desk-button-primary min-h-11"
          disabled={download.isPending || !!progress.error}
          onClick={() => download.mutate(job?.id)}>{t`Download ${ph({ format: format.toUpperCase() })}`}</button> : null}
        {download.data ? <LiveStatus className="self-center text-sm text-success-ink">
          {download.data === "saved" ? t`File saved` : t`Download started`}
        </LiveStatus> : null}
      </div> : null}
    </div>
  </Modal>;
}
