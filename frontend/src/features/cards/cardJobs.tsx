// Bulk card jobs (all cards as one PDF, one PDF each in a ZIP, or one email each) run on
// the server in chunks. The page polls the job, shows progress, offers cancel, and fetches a
// short-lived private link once the file is ready (kept 7 days).
import { formatLocale } from "../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { LogoLoader } from "../../components/LogoLoader";

import type { CardJob as CardJobAnswer } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { requireUrl, safeStorageUrl } from "../../lib/urlSafety";
import { startDownload } from "../../lib/unsavedWork";

export type CardJobKind = "bulk_sheet" | "bulk_per_person" | "zip" | "email" | "programme_invites";

/** `unconfirmed`, of `failed`: invitations whose mail got no answer, so they may have arrived. */
export type CardJob = Partial<Pick<CardJobAnswer, "unconfirmed">> & {
  id: number; kind: CardJobKind | "photo_cleanup" | "wallet_issue" | "wallet_update"; scope: string; scope_id: number;
  state: "queued" | "running" | "succeeded" | "failed" | "cancelled"; total: number; done: number; failed: number;
  progress: number; error_code: string; download_ready: boolean; result_expires_at: string | null;
  created_at: string; started_at: string | null; finished_at: string | null;
};

export const JOB_LABELS: Record<CardJobKind, string> = {
  bulk_sheet: t`All cards (PDF)`, bulk_per_person: t`One PDF per card`, zip: t`All cards (ZIP)`, email: t`Email all cards`,
  programme_invites: t`Send programme invitations`,
};

const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);
export const isTerminal = (job: CardJob) => TERMINAL.has(job.state);

export function useCardJobs(listPath: string) {
  return useQuery({
    queryKey: ["card-jobs", listPath], retry: false,
    queryFn: () => staffRequest<CardJob[]>(listPath),
    refetchInterval: (query) => ((query.state.data ?? []).some((job) => !isTerminal(job)) ? 2000 : false),
  });
}

export function useStartCardJob(listPath: string, keyFor?: (path: string, body: unknown) => string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      staffRequest<CardJob>(listPath, { method: "POST", body: JSON.stringify(body),
        ...(keyFor ? { headers: { "Idempotency-Key": keyFor(listPath, body) } } : {}) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["card-jobs", listPath] }),
  });
}

export function useCancelCardJob(listPath: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => staffRequest<CardJob>(`/admin/card-jobs/${id}/cancel`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["card-jobs", listPath] }),
  });
}

export async function openJobResult(id: number) {
  const link = await staffRequest<{ url: string }>(`/admin/card-jobs/${id}/result`);
  startDownload(requireUrl(safeStorageUrl(link.url), t`The download address is invalid.`));
}

const STATE_LABELS: Record<CardJob["state"], string> = {
  queued: t`Waiting to start`, running: t`Working`, succeeded: t`Ready`, failed: t`Failed`, cancelled: t`Cancelled`,
};

/** "Try again" only where the same cards can work next time (backend-B17 r2 F8). */
function failureText({ error_code }: CardJob) {
  if (error_code === "result_too_large") return t({ id: "cards.jobs.tooLarge", message: "The file would be too large. Choose fewer cards, or use a smaller background image in the card design." });
  if (error_code === "nothing_rendered") return t({ id: "cards.jobs.nothingMade", message: "No card could be made. Check the card design and the chosen cards." });
  return t`The job stopped. Try again.`;
}

/** "3 of 10 cards made": one message with named counts (line-web-02-r2 F7). */
function jobProgressText({ kind, done, total }: CardJob) {
  if (kind === "programme_invites") return plural(total, { one: `${done} of # invitation sent`, other: `${done} of # invitations sent` });
  return plural(total, { one: `${done} of # card made`, other: `${done} of # cards made` });
}

/** What did not go out. A mail that got no answer may have arrived, so it is never counted as not sent (decision 2257). */
function jobFailedText({ kind, failed, unconfirmed = 0 }: CardJob) {
  if (kind !== "programme_invites") return plural(ph({ failed }), { one: "# card could not be made", other: "# cards could not be made" });
  const notSent = failed - unconfirmed;
  return [
    notSent ? plural(ph({ notSent }), { one: "# invitation not sent", other: "# invitations not sent" }) : "",
    unconfirmed ? plural(ph({ unconfirmed }), { one: "# invitation not confirmed: it may have arrived", other: "# invitations not confirmed: they may have arrived" }) : "",
  ].filter(Boolean).join(" · ");
}

/** The latest few jobs with their progress; the newest unfinished one first. */
export function CardJobList({ listPath }: { listPath: string }) {
  const jobs = useCardJobs(listPath);
  const cancel = useCancelCardJob(listPath);
  const downloading = useRef(false);
  const download = useMutation({ mutationFn: openJobResult, onSettled: () => { downloading.current = false; } });
  const requestDownload = (id: number) => {
    if (downloading.current) return;
    downloading.current = true;
    download.mutate(id);
  };
  const [stopping, setStopping] = useState<number | null>(null);
  const cancelling = useRef(false);
  const rows = (jobs.data ?? []).slice(0, 5);
  const cancelRefused = cancel.error && !isRetryable(cancel.error);
  return <>
    {jobs.isLoading ? <LogoLoader label={t`Loading card jobs…`} size={48} className="min-h-16 py-3" /> : null}
    {jobs.isError ? <ErrorBlock error={jobs.error} onRetry={() => void jobs.refetch()} /> : null}
    {jobs.isSuccess && !rows.length ? <p className="text-sm text-muted">{t`No card jobs yet.`}</p> : null}
    {rows.length ? <ul className="grid gap-2" aria-label={t`Card jobs`}>
    {rows.map((job) => <li key={job.id} className="grid gap-1 rounded-control border border-line bg-panel p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-ink">{JOB_LABELS[job.kind as CardJobKind] ?? t`Card job`}</span>
        <span className="text-muted">{STATE_LABELS[job.state]}{job.total ? <>{" · "}{jobProgressText(job)}</> : null}
          {job.failed ? <>{" · "}{jobFailedText(job)}</> : null}</span>
      </div>
      {!isTerminal(job) ? <div className="h-2 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuemin={0}
        aria-valuemax={100} aria-valuenow={job.progress} aria-label={t`Progress`}>
        <div className="h-full bg-accent-ink motion-safe:transition-[width]" style={{ width: `${job.progress}%` }} />
      </div> : null}
      <div className="flex flex-wrap gap-2">
        {!isTerminal(job) ? <button type="button" className="desk-button-ghost min-h-11" disabled={cancel.isPending}
          onClick={() => { cancel.reset(); setStopping(job.id); }}>{t`Cancel`}</button> : null}
        {job.download_ready ? <button type="button" className="desk-button min-h-11" disabled={download.isPending}
          onClick={() => requestDownload(job.id)}>{t`Download`}</button> : null}
        {job.download_ready && job.result_expires_at ? <span className="self-center text-xs text-muted">
          {t`Kept until ${ph({ date: new Date(job.result_expires_at).toLocaleDateString(formatLocale()) })}`}</span> : null}
        {job.state === "failed" ? <span className="self-center text-xs text-danger">{failureText(job)}</span> : null}
      </div>
      {download.error && download.variables === job.id ? <ErrorBlock error={download.error}
        onRetry={job.download_ready && !download.isPending ? () => requestDownload(job.id) : undefined} /> : null}
    </li>)}
  </ul> : null}
    <ConfirmDialog open={stopping !== null} title={t`Cancel this card job?`} tone="danger"
      message={t`This stops the remaining work. You can start a new job, but you can't resume this one.`}
      confirmLabel={cancelRefused ? t`Close` : cancel.error ? t`Retry` : t`Cancel job`} cancelLabel={t`Keep job`}
      pending={cancel.isPending} error={cancel.error} onCancel={() => setStopping(null)}
      onConfirm={() => {
        if (cancelRefused) { setStopping(null); return; }
        if (stopping === null || cancelling.current) return;
        cancelling.current = true;
        cancel.mutate(stopping, {
          onSuccess: () => setStopping(null),
          onSettled: () => { cancelling.current = false; },
        });
      }} />
  </>;
}
