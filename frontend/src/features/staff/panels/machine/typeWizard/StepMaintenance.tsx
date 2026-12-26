import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { staffRequest } from "../../../../../lib/api";
import { ErrorText } from "../../../../../components/ui/ErrorText";
import { knownZone, localDateIn } from "../../../../../lib/format";
import { StaffListContext } from "../../../StaffListContext";
import { isRetryable } from "../../../../../lib/api/errors";
import { getMachines, machineKeys } from "../../../machinesApi";
import { collectPublicPages } from "../../../../../lib/collectPublicPages";
import type { PaginatedResponse } from "../../../../../types/inventory";
import type { MaintenanceSchedule, ScheduleInput } from "../maintenanceApi";
import type { MaintenanceSpec } from "./templatesApi";
import type { StepProps } from "./wizardTypes";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

const DAY = 86_400_000;
const intervalText = (item: MaintenanceSpec) => item.trigger === "days" ? t`every ${ph({ interval: item.interval })} days` : item.trigger === "usage_hours" ? t`every ${ph({ interval: item.interval })} machine hours` : t`every ${ph({ interval: item.interval })} jobs`;

/** A template maintenance row as the existing schedule body; hour and job triggers keep a 30-day calendar fallback.
 *  The days are counted from today in the space (space-clock-r6 F2). */
export function scheduleBody(item: MaintenanceSpec, now = new Date(), timeZone?: string): ScheduleInput {
  const days = item.trigger === "days" ? item.interval : 30;
  return { description: item.title, interval_days: days, anchor: "completion", next_due: new Date(Date.parse(localDateIn(timeZone, now)) + days * DAY).toISOString().slice(0, 10),
    trigger: item.trigger === "days" ? "days" : "usage", ...(item.trigger === "usage_hours" ? { usage_hours: String(item.interval) } : {}), ...(item.trigger === "job_count" ? { job_count: item.interval } : {}) };
}

/** Step 9: the template's maintenance checklist; each row is created on every machine of the type through the existing schedule endpoint. */
export function StepMaintenance({ ctx }: StepProps) {
  const type = ctx.machineType!;
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const client = useQueryClient();
  const machines = useQuery({ queryKey: machineKeys.list(ctx.makerspaceId), queryFn: () => getMachines(ctx.makerspaceId) });
  const mine = (machines.data?.results ?? []).filter(machine => machine.machine_type.id === type.id && machine.is_active);
  const items = ctx.prefill?.maintenance ?? ctx.spec?.maintenance ?? [];
  const [done, setDone] = useState<string[]>([]);
  const create = useMutation({ mutationFn: async (item: MaintenanceSpec) => {
    const body = scheduleBody(item, new Date(), spaceZone);
    const results = await Promise.allSettled(mine.map(async machine => {
      const path = `/admin/makerspaces/${ctx.makerspaceId}/machines/${machine.id}/maintenance/schedules/`;
      const schedules = await collectPublicPages(page => staffRequest<PaginatedResponse<MaintenanceSchedule>>(
        page === 1 ? path : `${path}?page=${page}`,
      ));
      // The recurring trigger and interval identify the schedule. The next due date advances with work.
      if (schedules.some(row => row.is_active && row.description === body.description
        && row.interval_days === body.interval_days && (row.anchor ?? "completion") === body.anchor
        && (row.trigger ?? "days") === body.trigger && Number(row.usage_hours ?? 0) === Number(body.usage_hours ?? 0)
        && (row.job_count ?? null) === (body.job_count ?? null))) return;
      await staffRequest(path, { method: "POST", body: JSON.stringify(body) });
    }));
    await client.invalidateQueries({ queryKey: ["maintenance"] });
    const failed = results.flatMap((result, index) => result.status === "rejected" ? [
      result.reason instanceof Error ? `${mine[index].name} · ${result.reason.message}` : mine[index].name,
    ] : []);
    if (failed.length) throw new Error(t`Schedules could not be saved for ${ph({ failed: failed.join(", ") })}`);
    return item.title;
  }, onSuccess: title => setDone(current => [...current, title]) });
  return <div className="grid gap-3">
    <p className="text-sm text-muted">{t`Schedules belong to single machines. Create a checklist item here to add it to every machine of this type that exists now; add machines first, or come back after.`}</p>
    {!items.length ? <p className="text-sm text-muted">{t`The template has no maintenance checklist. Add schedules on each machine's Maintenance tab.`}</p> : null}
    <ul className="grid gap-2">{items.map(item => <li key={item.title} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3 text-sm">
      <span className="min-w-0 break-words"><strong>{item.title}</strong> <span className="text-muted">{intervalText(item)}</span></span>
      {done.includes(item.title) ? <LiveStatus as="span" className="text-success-ink">{t`Created`}</LiveStatus> :
        <button type="button" className="desk-button min-h-11" disabled={!mine.length || create.isPending} onClick={() => create.mutate(item)}>
          {create.isPending && create.variables === item ? <><BoxArt size={16} mono />{t`Creating…`}</> : t`Create on every machine`}</button>}
    </li>)}</ul>
    {machines.isError ? <ErrorText message={t`The machine list could not be loaded.`} onRetry={isRetryable(machines.error) ? () => { void machines.refetch(); } : undefined} /> : null}
    {!mine.length && machines.isSuccess && items.length ? <p className="text-xs text-muted">{t`No machines of this type yet.`}</p> : null}
    {create.error ? <p role="alert" className="text-sm text-danger">{create.error.message}</p> : null}
  </div>;
}
