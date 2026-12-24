import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { ConfirmDialog } from "../../../../../components/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { setOpenToAll } from "../../../../machine-access/api";
import { MachineAccessPanel } from "../../../../machine-access/MachineAccessPanel";
import { ErrorText } from "../../../../../components/ui/ErrorText";
import { isRetryable } from "../../../../../lib/api/errors";
import { getMachines, machineKeys } from "../../../machinesApi";
import { yesNo } from "./ReadOnlyStep";
import type { StepProps } from "./wizardTypes";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

/** Step 6: who may use machines of this type, through the decision-319 screens (grants) and the per-machine open-to-all switch. */
export function StepAccess({ ctx }: StepProps) {
  const type = ctx.machineType!;
  const client = useQueryClient();
  const machines = useQuery({ queryKey: machineKeys.list(ctx.makerspaceId), queryFn: () => getMachines(ctx.makerspaceId) });
  const mine = (machines.data?.results ?? []).filter(machine => machine.machine_type.id === type.id);
  const access = ctx.prefill?.access ?? ctx.spec?.access;
  const [confirmOpen, setConfirmOpen] = useState(false);
  const openAll = useMutation({
    mutationFn: async (open: boolean) => {
      const results = await Promise.allSettled(mine.map(machine => setOpenToAll(machine.id, open)));
      await Promise.all([
        client.invalidateQueries({ queryKey: machineKeys.list(ctx.makerspaceId) }),
        ...mine.map(machine => client.invalidateQueries({ queryKey: machineKeys.detail(machine.id) })),
      ]);
      return results.flatMap((result, index) => result.status === "rejected"
        ? [{ id: mine[index].id, name: mine[index].name, reason: result.reason instanceof Error ? result.reason.message : t`Access could not be updated.` }] : []);
    },
  });
  return <div className="grid gap-4">
    {access ? <p className="text-sm text-muted">{t`The template suggests: open to all members ${ph({ yesNo: yesNo(access.open_to_all_members) })}, supervised use ${ph({ supervised: yesNo(access.supervised) })}.`}</p> : null}
    <div className="grid gap-2 rounded-lg border border-line p-3">
      <p className="text-sm text-muted">{t`Open to all members lets any active member use a machine without being given access. It is set per machine.`}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button min-h-11" disabled={!mine.length || openAll.isPending} onClick={() => setConfirmOpen(true)}>{t`Open every machine of this type`}</button>
        <button type="button" className="desk-button-ghost min-h-11" disabled={!mine.length || openAll.isPending} onClick={() => openAll.mutate(false)}>{t`Require access for every machine`}</button></div>
      {machines.isError ? <ErrorText message={t`The machine list could not be loaded.`} onRetry={isRetryable(machines.error) ? () => { void machines.refetch(); } : undefined} /> : null}
      {!mine.length && machines.isSuccess ? <p className="text-xs text-muted">{t`No machines of this type yet. Add them in the last step, then come back.`}</p> : null}
      <ConfirmDialog open={confirmOpen} title={t`Open every machine of this type?`}
        message={plural(ph({ mineCount: mine.length }), { one: "# machine will be open to every active member.", other: "# machines will be open to every active member." })}
        confirmLabel={t`Open machines`} onCancel={() => setConfirmOpen(false)}
        onConfirm={() => { setConfirmOpen(false); openAll.mutate(true); }} />
      {openAll.data?.length ? <ul role="alert" className="text-sm text-danger">
        {openAll.data.map(failure => <li key={failure.id}>{failure.name} · {failure.reason}</li>)}
      </ul> : null}
      {openAll.isSuccess && !openAll.data.length ? <LiveStatus className="text-sm text-success-ink">{t`Access updated.`}</LiveStatus> : null}
      {openAll.error ? <p role="alert" className="text-sm text-danger">{openAll.error.message}</p> : null}
    </div>
    <MachineAccessPanel makerspaceId={ctx.makerspaceId} machineTypeId={type.id}
      targets={{ types: [{ id: type.id, name: type.name }], machines: mine.map(row => ({ id: row.id, name: row.name, machine_type: type.id })) }} />
  </div>;
}
