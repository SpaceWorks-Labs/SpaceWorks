import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { DangerZone } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { formatDateTime } from "../../lib/format";
import { useMigrationConfirmation } from "./MigrationConfirmation";
import { endSourcePause, getSourcePause, sourcePauseKey, type SourcePause } from "./sourceReopenApi";
import { tenantMigrationKeys } from "./tenantMigrationApi";
import { ErrorText } from "./tenantMigrationUi";

/** The way out of a move that is not going on: people can change the space again (decision 2269). */
export function ReopenPausedSpace({ makerspaceId, tenantName }: { makerspaceId: number; tenantName: string }) {
  const client = useQueryClient();
  const [confirm, confirmation] = useMigrationConfirmation();
  const pause = useQuery({ queryKey: sourcePauseKey(makerspaceId), queryFn: () => getSourcePause(makerspaceId), refetchInterval: 60_000 });
  const reopen = useMutation({
    mutationFn: (token: number) => endSourcePause(makerspaceId, { confirm: tenantName, fencing_token: token }),
    onSuccess: (next) => client.setQueryData(sourcePauseKey(makerspaceId), next),
    onSettled: () => Promise.all([
      client.invalidateQueries({ queryKey: sourcePauseKey(makerspaceId) }),
      client.invalidateQueries({ queryKey: tenantMigrationKeys.exports(makerspaceId) }),
    ]),
  });
  const current = pause.data;
  const title = t`Reopen ${ph({ spaceName: tenantName })}`;
  return <>
    {reopen.isSuccess && current?.state === "open" ? <LiveStatus className="mt-3 text-sm text-success-ink">{t`People can change ${ph({ spaceName: tenantName })} again. To move it, export again and pair again.`}</LiveStatus> : null}
    {current?.state === "paused" ? <DangerZone title={title}
      consequence={t`Ends the pause without moving the space. Files exported before can then no longer be used: do not import them, because later changes are not in them.`}
      action={{ label: title, disabled: !current.can_reopen, disabledReason: waitReason(current), pending: reopen.isPending, pendingLabel: t`Reopening…`,
        onClick: () => confirm({ title, name: tenantName, onConfirm: () => reopen.mutate(current.fencing_token),
          consequence: t`People can change ${ph({ spaceName: tenantName })} again at once. To move it later, export again and pair again.` }) }} /> : null}
    <ErrorText error={reopen.error ?? pause.error} />
    {confirmation}
  </>;
}

function waitReason(pause: SourcePause) {
  if (pause.can_reopen) return undefined;
  if (pause.reason === "running" || !pause.lease_expires_at) return t`An export, a restore or the switch-over is still working on this space. Wait until it has finished.`;
  return t`The pause has not run out yet. You can reopen the space after ${ph({ time: formatDateTime(pause.lease_expires_at) })}.`;
}
