import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { getSessionGeneration } from "../../lib/api/sessionTokens";
import { downloadExport, exportStatus, requestExport, saveBlob } from "./api";
import { savedDetailsKey, type ExportJob } from "./types";
import { isRetryable, StructuredApiError } from "../../lib/api/errors";
import { PausedCopyHint } from "../platformNotices/OperatorContact";
import { LiveStatus } from "../../components/ui/LiveStatus";

function exportStateLabel(state: ExportJob["state"]) {
  const labels = {
    queued: t`waiting to be prepared`, building: t`being prepared`, ready: t`ready to download`,
    failed: t`preparation failed`, expired: t`expired`,
  };
  return labels[state] ?? t`status unavailable`;
}

export function SavedDetailsExport(props: { actorId: number }) {
  return <OwnerExport key={props.actorId} {...props} />;
}
function OwnerExport({ actorId }: { actorId: number }) {
  const [jobId, setJobId] = useState<string | null>(null);
  const operationId = useRef(crypto.randomUUID()), mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const create = useMutation({ mutationFn: async () => {
    const session = getSessionGeneration("person"), job = await requestExport(operationId.current);
    if (!mounted.current || session !== getSessionGeneration("person")) throw new DOMException("The account changed.", "AbortError");
    return job;
  }, onSuccess: job => { setJobId(job.job_id); download.reset(); operationId.current = crypto.randomUUID(); } });
  const status = useQuery({ queryKey: [...savedDetailsKey(actorId), "export", jobId], queryFn: () => exportStatus(jobId!), enabled: Boolean(jobId), gcTime: 0, retry: false,
    refetchInterval: query => ["queued", "building"].includes(query.state.data?.state || "") && document.visibilityState === "visible" ? 3000 : false });
  const download = useMutation({ mutationFn: async () => {
    if (!jobId) return;
    const session = getSessionGeneration("person"), blob = await downloadExport(jobId);
    if (mounted.current && session === getSessionGeneration("person")) saveBlob(blob, "saved-details.zip");
  } });
  const stateLabel = status.data ? exportStateLabel(status.data.state) : "";
  const error = create.error || status.error || download.error;
  const statusRefused = Boolean(status.error) && !isRetryable(status.error);
  const downloadExpired = download.error instanceof StructuredApiError && download.error.code === "export_expired";
  const awaiting = Boolean(jobId) && !statusRefused && (!status.data || ["queued", "building"].includes(status.data.state));
  return <div className="grid gap-3"><p>{t`Your archive includes private saved values and your ready résumé files. Event submissions have separate owner exports. Archives expire after 24 hours.`}</p>
    <div className="flex flex-wrap gap-2"><button className="desk-button" disabled={create.isPending || download.isPending || awaiting} onClick={() => create.mutate()}>{t`Create saved details archive`}</button>
      {!statusRefused && !downloadExpired && status.data?.state === "ready" ? <button className="desk-button-primary" disabled={create.isPending || download.isPending} onClick={() => download.mutate()}>{t`Download archive`}</button> : null}
      {jobId && status.error && isRetryable(status.error) ? <button type="button" className="desk-button" disabled={status.isFetching} onClick={() => void status.refetch()}>{t`Retry archive status`}</button> : null}</div>
    {jobId && !status.data && !status.error ? <LiveStatus>{t`Archive: checking status`}</LiveStatus> : null}
    {status.data ? <LiveStatus>{status.data.expires_at ? t`Archive: ${stateLabel} · expires ${ph({ expiresAt: new Date(status.data.expires_at).toLocaleString(formatLocale()) })}` : t`Archive: ${stateLabel}`}</LiveStatus> : null}
    {error && error.name !== "AbortError" ? <p role="alert" className="text-danger">{error.message}</p> : null}
    <div className="border-t border-line pt-3 text-sm text-muted"><p>{t`Each space keeps its own records about you. You find that copy in the space, under Your data. A paused space is closed.`}</p><PausedCopyHint /></div>
  </div>;
}
