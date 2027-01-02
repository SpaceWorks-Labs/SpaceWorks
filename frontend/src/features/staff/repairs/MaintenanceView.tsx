import { formatCalendarDate, localDateIn } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ListLayout } from "../../../components/layouts";
import { ErrorBlock, ListRow, StatusPill } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { capabilityOn } from "../../../lib/features";
import type { Makerspace } from "../panels/shared";
import { opsQueryState } from "../opsPresentation";
import { StepDialog } from "./StepDialog";
import { useSubjectOptions } from "./subjectsApi";
import { keyed, sendOnce } from "../eventProgramme/useOperationId";
import { COST_METHODS } from "../panels/machine/MaintenanceCostInput";
import { MaintenanceFeedControl } from "../panels/machine/MaintenanceFeedControl";

type Schedule = { id: number; subject_type: string; subject_id: number; subject_label: string; description: string;
  interval_days: number; next_due: string; is_active: boolean };
/** persona-fx-machines F9/F10: the server judges a machine schedule (date or usage meter) and says so. */
type MachineDue = { id: number; machine_id: number; machine_name: string; description: string; next_due: string;
  trigger?: "days" | "usage" | "both"; overdue?: boolean; usage_hours?: string | null; job_count?: number | null;
  meter_hours?: string | null; meter_jobs?: number | null; blocks_use?: boolean };
type Due = { kind: "machine" | "item"; id: number; label: string; description: string; next_due: string; schedule?: Schedule; machine?: MachineDue };

/** "32 of 50 h" / "4 of 10 jobs" for a usage schedule; null for a date-only one. */
function meterReading(row: MachineDue): string | null {
  if (row.trigger !== "usage" && row.trigger !== "both") return null;
  const parts = [];
  if (row.usage_hours != null && row.meter_hours != null) { const used = Number(row.meter_hours).toFixed(0); const limit = Number(row.usage_hours).toFixed(0); parts.push(t({ id: "maintenance.meter.hours", message: `${used} of ${limit} h` })); }
  if (row.job_count != null && row.meter_jobs != null) { const used = row.meter_jobs; const limit = row.job_count; parts.push(t({ id: "maintenance.meter.jobs", message: `${used} of ${limit} jobs` })); }
  return parts.length ? parts.join(" · ") : null;
}

/** m13: "today" is the space's local date, so Overdue / Due today agree with the server. */
const today = (timeZone?: string) => localDateIn(timeZone);

/**
 * Maintenance under each parent (#128 C-9): item and room schedules for their managers, and
 * for a Technician every schedule due in their coverage -- machines included -- to run and log.
 */
export function MaintenanceView({ makerspace, manager }: { makerspace: Makerspace; manager: boolean }) {
  const client = useQueryClient();
  const key = ["repairs", "maintenance", makerspace.id];
  const query = useQuery({ queryKey: key, queryFn: () => staffRequest<{ machine_schedules: MachineDue[]; schedules: Schedule[] }>(
    `/admin/makerspaces/${makerspace.id}/my-maintenance`) });
  const [running, setRunning] = useState<Due | null>(null);
  const [adding, setAdding] = useState<"inventory_product" | "bookable_space" | null>(null);
  const [editing, setEditing] = useState<Schedule | null>(null);
  const itemMaintenanceOn = capabilityOn(makerspace, "inventory.maintenance");
  const subjectVisible = (subjectType: string) => subjectType === "bookable_space" || itemMaintenanceOn;
  const run = useMutation({
    mutationFn: ({ due, body }: { due: Due; body: Record<string, unknown> }) => {
      const path = due.kind === "machine" ? `/admin/maintenance/schedules/${due.id}/run` : `/admin/subject-maintenance/${due.id}/run`;
      return sendOnce(path, body, sent => staffRequest(path, { method: "POST", body: JSON.stringify(body), ...keyed(sent) })); // money-once
    },
    onSuccess: () => setRunning(null),
    onSettled: () => { void client.invalidateQueries({ queryKey: key }); }, // after a lost answer too: it may have been saved
  });
  const rows: Due[] = [
    ...(query.data?.machine_schedules ?? []).map(row => ({ kind: "machine" as const, id: row.id, label: row.machine_name, description: row.description, next_due: row.next_due, machine: row })),
    // Managers also see paused schedules, so they can edit and resume them.
    ...(query.data?.schedules ?? []).filter(row => subjectVisible(row.subject_type) && (row.is_active || manager))
      .map(row => ({ kind: "item" as const, id: row.id, label: row.subject_label, description: row.description, next_due: row.next_due, schedule: row })),
  ].sort((a, b) => a.next_due.localeCompare(b.next_due));
  // Decision 220(d)3: a covering Technician subscribes to the machines they cover (the
  // server returns machine rows only to them, and the feed rechecks coverage on every read).
  const coveredFeed = (makerspace.enabled_features ?? []).includes("maintenance.calendar_feed")
    && (query.data?.machine_schedules ?? []).length > 0;
  return <>
    <ListLayout header={{ title: t`Maintenance`, subtitle: t`Scheduled maintenance on items, units and rooms, and what is due in your coverage.`,
      primary: manager && itemMaintenanceOn ? { label: t`Item schedule`, icon: "Plus", onClick: () => setAdding("inventory_product") } : undefined,
      secondary: manager ? { label: t`Room schedule`, onClick: () => setAdding("bookable_space") } : undefined }}
      state={opsQueryState(query, t`maintenance`)} isEmpty={!rows.length} empty={{ message: t`Nothing is scheduled here yet.` }}
      body={{ kind: "rows", rows: rows.map(row => <ListRow key={`${row.kind}-${row.id}`} title={row.description}
        onClick={() => row.schedule && !row.schedule.is_active ? setEditing(row.schedule) : setRunning(row)}
        identity={{ kind: "icon", icon: "Wrench", tone: "accent" }} meta={dueMeta(row)}
        right={<span className="flex flex-wrap items-center gap-2">
          {row.schedule && !row.schedule.is_active ? <StatusPill tone="neutral" label={t`Paused`} />
            : row.machine?.overdue !== undefined ? machinePill(row.machine, today(makerspace.timezone))
            : row.next_due < today(makerspace.timezone) ? <StatusPill tone="danger" label={t`Overdue`} /> : row.next_due === today(makerspace.timezone) ? <StatusPill tone="warn" label={t`Due today`} /> : null}
          {manager && row.schedule ? <button type="button" className="desk-button-ghost min-h-11" aria-label={t`Edit schedule: ${ph({ description: row.description })}`}
            onClick={() => setEditing(row.schedule ?? null)}>{t`Edit`}</button> : null}
        </span>} />) }} />
    {running && (!running.schedule || subjectVisible(running.schedule.subject_type)) ? <StepDialog title={t`Log: ${ph({ description: running.description })}`} submitLabel={t`Log maintenance`} makerspaceId={makerspace.id}
      fields={[{ name: "summary", label: t`What was done`, kind: "textarea", required: true }, { name: "parts_note", label: t`Parts and notes (optional)`, kind: "textarea" },
        { name: "cost", label: t`Cost (optional)`, kind: "number" }, { name: "cost_method", label: t`Paid by`, kind: "select", options: COST_METHODS }]}
      note={t`A cost is recorded as maintenance spending in the finance ledger.`}
      pending={run.isPending} error={run.error?.message} onClose={() => setRunning(null)} onSubmit={body => run.mutate({ due: running, body })} /> : null}
    {editing && subjectVisible(editing.subject_type) ? <EditSchedule key={editing.id} schedule={editing} makerspaceId={makerspace.id} onClose={() => setEditing(null)}
      onSaved={() => { setEditing(null); void client.invalidateQueries({ queryKey: key }); }} /> : null}
    {adding && subjectVisible(adding) ? <NewSchedule kind={adding} makerspaceId={makerspace.id} timeZone={makerspace.timezone} onClose={() => setAdding(null)}
      onSaved={() => { setAdding(null); void client.invalidateQueries({ queryKey: key }); }} /> : null}
    {coveredFeed ? <div className="mt-4"><MaintenanceFeedControl makerspaceId={makerspace.id} /></div> : null}
  </>;
}

function dueMeta(row: Due) {
  const reading = row.machine ? meterReading(row.machine) : null;
  const label = row.label;
  if (reading && row.machine?.trigger === "usage") return t({ id: "maintenance.meta.usage", message: `${label} · ${reading}` });
  const date = formatCalendarDate(row.next_due);
  return reading ? t({ id: "maintenance.meta.both", message: `${label} · due ${date} · ${reading}` }) : t`${label} · due ${date}`;
}

/** The server's verdict for a machine schedule; on the due day a locking schedule says so (F10). */
function machinePill(row: MachineDue, day: string) {
  if (!row.overdue) return null;
  const dateDue = row.trigger !== "usage" && row.next_due === day;
  if (dateDue && row.blocks_use) return <StatusPill tone="danger" label={t({ id: "maintenance.locksToday", message: "Locks today" })} />;
  return dateDue ? <StatusPill tone="warn" label={t`Due today`} /> : <StatusPill tone="danger" label={t`Overdue`} />;
}

function NewSchedule({ kind, makerspaceId, timeZone, onClose, onSaved }: {
  kind: "inventory_product" | "bookable_space"; makerspaceId: number; timeZone?: string; onClose: () => void; onSaved: () => void;
}) {
  const { options, error: loadError, retry } = useSubjectOptions(makerspaceId, kind);
  const save = useMutation({ mutationFn: (body: Record<string, unknown>) => staffRequest(`/admin/makerspaces/${makerspaceId}/subject-maintenance`,
    { method: "POST", body: JSON.stringify(body) }), onSuccess: onSaved });
  return <StepDialog title={kind === "bookable_space" ? t`New room schedule` : t`New item schedule`}
    submitLabel={t`Add schedule`} makerspaceId={makerspaceId} pending={save.isPending} error={save.error?.message} onClose={onClose}
    notice={<ErrorBlock error={loadError} resource={t`the list to choose from`} onRetry={retry} />}
    fields={[
      { name: "subject_id", label: kind === "bookable_space" ? t`Room` : t`Item`, kind: "select", required: true,
        options: [{ value: "", label: t`Choose` }, ...options.map(row => ({ value: String(row.id), label: row.label }))] },
      { name: "description", label: t`What to do`, kind: "text", required: true },
      { name: "interval_days", label: t`Every (days)`, kind: "number", required: true, initial: "30" },
      { name: "next_due", label: t`First due`, kind: "date", required: true, initial: today(timeZone) }]}
    onSubmit={body => save.mutate({ ...body, subject_type: kind, subject_id: Number(body.subject_id),
      interval_days: Math.round(Number(body.interval_days)) })} />;
}

/** PATCH an item or room schedule: what to do, how often, the next due date, or pause it. */
function EditSchedule({ schedule, makerspaceId, onClose, onSaved }: {
  schedule: Schedule; makerspaceId: number; onClose: () => void; onSaved: () => void;
}) {
  const save = useMutation({ mutationFn: (body: Record<string, unknown>) => staffRequest(`/admin/subject-maintenance/${schedule.id}`,
    { method: "PATCH", body: JSON.stringify(body) }), onSuccess: onSaved });
  return <StepDialog title={t`Edit schedule: ${ph({ subjectLabel: schedule.subject_label })}`} submitLabel={t`Save schedule`} makerspaceId={makerspaceId}
    pending={save.isPending} error={save.error?.message} onClose={onClose}
    fields={[
      { name: "description", label: t`What to do`, kind: "text", required: true, initial: schedule.description },
      { name: "interval_days", label: t`Every (days)`, kind: "number", required: true, initial: String(schedule.interval_days) },
      { name: "next_due", label: t`Next due`, kind: "date", required: true, initial: schedule.next_due },
      { name: "is_active", label: t`Active (untick to pause)`, kind: "checkbox", initial: schedule.is_active ? "true" : "false" }]}
    onSubmit={body => save.mutate({ ...body, interval_days: Math.round(Number(body.interval_days)) })} />;
}
