import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { LiveStatus } from "../../components/ui/LiveStatus";
import { quiesceSource, tenantMigrationKeys, type MigrationExportJob } from "./tenantMigrationApi";

const LONGEST_WAIT_SECONDS = 600;
const RETRY_WAIT_SECONDS = 60;

/** Renews the source's write freeze while the move screen is open, on every step of the move. */
export function useSourceFreezeRenewal(makerspaceId: number, jobs: MigrationExportJob[]) {
  const client = useQueryClient();
  const { mutate, isPending, submittedAt } = useMutation({
    mutationFn: (jobId: string) => quiesceSource(makerspaceId, jobId),
    // A refusal means the freeze was lost: the fresh record says how, and the screen shows that.
    onSettled: (_data, _error, jobId) => client.invalidateQueries({ queryKey: tenantMigrationKeys.export(makerspaceId, jobId) }),
  });
  const held = jobs.find((job) => job.source_freeze === "held");
  const heldId = held?.id;
  const secondsLeft = held?.source_freeze_seconds_left ?? 0;
  useEffect(() => {
    if (!heldId || isPending) return;
    const wait = Math.max(submittedAt ? RETRY_WAIT_SECONDS : 0, Math.min(LONGEST_WAIT_SECONDS, secondsLeft / 3));
    const timer = window.setTimeout(() => mutate(heldId), wait * 1000);
    return () => window.clearTimeout(timer);
  }, [heldId, secondsLeft, isPending, submittedAt, mutate]);
}

/** Why this export can no longer move the space, or undefined while it still can. */
export function freezeLostReason(job: MigrationExportJob) {
  return job.source_freeze === "expired" || job.source_freeze === "stale" ? t`Export again and pair again first.` : undefined;
}

export function SourceFreezeStatus({ job, tenantName }: { job: MigrationExportJob; tenantName: string }) {
  if (job.source_freeze === "held") {
    return <p className="mt-2 text-sm text-ink">{t`Changes to ${tenantName} are paused. Keep this page open until the switch-over is done, so the pause does not run out.`}</p>;
  }
  if (job.source_freeze === "expired") {
    return <p className="mt-2 text-sm text-danger" role="alert">{t`The pause on ${tenantName} ran out before the switch-over. Nobody can make changes there yet. Ask the person who runs this server to reopen the space, then export again and pair again.`}</p>;
  }
  if (job.source_freeze === "stale") {
    return <LiveStatus className="mt-2 text-sm text-danger">{t`${tenantName} may have changed since this export was made, so it can no longer be used to switch over. Export again and pair again.`}</LiveStatus>;
  }
  return null;
}
