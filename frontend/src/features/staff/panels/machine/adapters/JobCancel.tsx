import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ConfirmDialog } from "../../../../../components/ui";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { logLabel } from "./adapterCopy";
import { adaptersApi, type BindingJob } from "./adaptersApi";
import { StopFailed } from "./StopFailed";
import { useStopCheck } from "./useStopCheck";

/**
 * Calls one job back (screens-02b-r5 F1): before it starts, the server cancels it; a job the bridge already took is
 * stopped by the bridge, and counts as cancelled only when the bridge says so (F3). Each job follows its own stop.
 */
export function JobCancel({ adapterId, bindingId, job, name, disabled, reload, stopped }: {
  adapterId: string; bindingId: string; job: BindingJob; name: string; disabled: boolean; reload: () => Promise<BindingJob[] | undefined>;
  /** Tells the page the id of the stop that was stored. */
  stopped: (stopId: string) => void;
}) {
  const [asking, setAsking] = useState(false);
  const jobName = job.service_request_name;
  const check = useStopCheck("machine", adapterId, `job:${job.id}`, `${name} (${jobName})`);
  const send = () => adaptersApi.command(bindingId, "job.dispatch", "cancel_job", { job_id: job.id }, crypto.randomUUID()).then(row => { stopped(row.id); return row; });
  const cancel = useMutation({ networkMode: "always", mutationFn: send,
    onError: error => { check.fail({ error }, send); void reload(); },
    onSuccess: row => {
      check.follow(row, send);
      // Never handed to the bridge: the server called it back, so there is nothing to wait for.
      void reload().then(rows => { if (rows?.some(item => item.id === job.id && item.state === "cancelled" && !item.command_attempts)) check.reset(); });
    } });
  return <>
    {job.state === "awaiting" ? <button type="button" className="desk-button min-h-11" disabled={disabled} onClick={() => setAsking(true)}>{logLabel("cancel_job")}</button> : null}
    {check.state === "failed" ? <div className="w-full"><StopFailed what="machine" end={check.end} error={check.error} /></div>
      : cancel.isSuccess ? <LiveStatus className="w-full text-muted">{check.state === "sent" ? t`The adapter was told to cancel ${ph({ jobName })}.` : t`${ph({ jobName })} is cancelled.`}</LiveStatus> : null}
    <ConfirmDialog open={asking} tone="danger" title={t`Cancel ${ph({ jobName })}?`} confirmLabel={logLabel("cancel_job")} cancelLabel={t`Keep`}
      message={t`This can stop work that is in progress. The command goes to the bridge and is recorded in the audit log with your name.`}
      onCancel={() => setAsking(false)} onConfirm={() => { cancel.mutate(); setAsking(false); }} />
  </>;
}
