import { formatDateTime, formatTime } from "../../lib/format";
import { ErrorBlock, Pagination, StatusPill } from "../../components/ui";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { accountKey, exportDownload, ownExports, requestExport } from "./memberAccountApi";
import { StructuredApiError } from "../../lib/api/errors";
import { DataRequestPaused } from "./DataRequestPaused";
import { LogoLoader } from "../../components/LogoLoader";
import { useStepBackPage } from "../../lib/useStepBackPage";

const exportStatusLabel = (status: string) => {
  switch (status) {
    case "expired": return t`Expired`;
    case "pending": return t`Queued`;
    case "running": return t`Preparing`;
    case "available": return t`Ready`;
    case "failed": return t`Failed`;
    default: return t`Unknown`;
  }
};
function exportFailureLabel(code?: string) {
  switch (code) {
    case "deadline_exceeded": return t`This export took too long. Request a new export to try again.`;
    case "storage_error": return t`Export storage was unavailable. Request a new export to try again.`;
    case "quota_exceeded": return t`This space reached its data export limit.`;
    default: return t`Could not prepare your records.`;
  }
}

const exportStatusTone = (status: string) => (status === "available" ? "success" : status === "failed" ? "danger" : status === "expired" ? "neutral" : "warn");

/** The server keeps saying "available" after the file is gone; the expiry time decides (screens-05 F20). */
const shownStatus = (job: { status: string; expires_at: string }) =>
  job.status === "available" && new Date(job.expires_at).getTime() <= Date.now() ? "expired" : job.status;

/** `canRequest` is false where the space keeps the member's own export off: only files staff prepared are listed (2125). */
export function MemberAccountExports({ makerspaceId, canRequest = true }: { makerspaceId: number; canRequest?: boolean }) {
  const [page, setPage] = useState(1);
  const client = useQueryClient();
  const rows = useQuery({ queryKey: [...accountKey(makerspaceId), "exports", page], queryFn: () => ownExports(makerspaceId, page), retry: false,
    refetchInterval: (query) => query.state.data?.results.some((job) => ["pending", "running"].includes(job.status)) ? 5000 : false });
  useStepBackPage(rows, page, setPage);
  const create = useMutation({ mutationFn: () => requestExport(makerspaceId), onSuccess: () => { setPage(1); void client.invalidateQueries({ queryKey: [...accountKey(makerspaceId), "exports"] }); } });
  const download = useMutation({ mutationFn: (id: string) => exportDownload(makerspaceId, id) });
  const dailyLimit = create.error instanceof StructuredApiError && create.error.status === 429;
  // The space keeps the own export off and staff have prepared nothing: say so instead of "this item doesn't exist".
  const nothingHere = !canRequest && rows.error instanceof StructuredApiError && rows.error.status === 404;
  // Rendered inside the account page's Your data settings section, which owns the card and the heading.
  return <div className="grid min-w-0 gap-3">
    {canRequest ? <><p className="text-sm text-muted">{t`Download your profile, membership, history and payment records held by this makerspace as JSON in a ZIP. Export requests are limited to one per day. Files expire automatically.`}</p>
      <button type="button" className="desk-button-brand w-full sm:w-auto" disabled={create.isPending} onClick={() => create.mutate()}>{t`Request data export`}</button></>
      : nothingHere ? <p className="text-sm text-muted">{t`There is no file for you here. Ask this space for a copy of your data: its staff can prepare one.`}</p>
      : <p className="text-sm text-muted">{t`The makerspace prepared this copy of your data for you. Files expire automatically.`}</p>}
    {rows.isLoading ? <LogoLoader label={t`Loading exports…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={nothingHere ? null : rows.error} onRetry={() => void rows.refetch()} />
    <ErrorBlock error={create.error} onRetry={dailyLimit ? undefined : () => { if (!create.isPending) create.mutate(); }} />
    <ErrorBlock error={download.error} onRetry={() => { if (!download.isPending && download.variables) download.mutate(download.variables); }} />
    <DataRequestPaused errors={[create.error, download.error]} />
    {canRequest && rows.data?.results.length === 0 ? <p className="text-sm text-muted">{t`No data exports yet.`}</p> : null}
    {rows.data?.results.map((job) => <div key={job.id} className="border-t border-line pt-3"><p className="flex flex-wrap items-center gap-2 break-words text-sm text-ink">{t`Requested ${ph({ createdAt: formatDateTime(job.created_at) })}`}<StatusPill tone={exportStatusTone(shownStatus(job))} label={exportStatusLabel(shownStatus(job))} /></p>
      {job.status === "failed" ? <p role="alert" className="text-sm text-danger">{exportFailureLabel(job.failure_code)}</p> : null}
      {shownStatus(job) === "expired" ? <p className="text-sm text-muted">{canRequest ? t`This file is no longer available. Request a new export.` : t`This file is no longer available. Ask the makerspace for a new one.`}</p> : null}
      {shownStatus(job) === "available" ? <button type="button" className="desk-button mt-2" disabled={download.isPending} onClick={() => download.mutate(job.id)}>{t`Prepare download link`}</button> : null}
    </div>)}
    {download.data ? <p className="flex flex-wrap items-center gap-3 text-sm text-muted"><a className="desk-button-primary w-full sm:w-auto" href={download.data.url} rel="noreferrer">{t`Download ZIP`}</a><span>{t`This link expires at ${ph({ expiresAt: formatTime(download.data.expires_at) })}.`}</span></p> : null}
    <Pagination page={page} hasNext={Boolean(rows.data?.next)} onChange={setPage} />
  </div>;
}
