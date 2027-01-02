import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText, OverflowMenu, RelativeTime, StatusPill } from "../../../components/ui";
import { Pagination } from "../../../components/ui/Pagination";
import { isRetryable } from "../../../lib/api/errors";
import { usePaginatedQuery } from "../../../lib/usePaginatedQuery";
import type { ReportCatalogItem } from "./operationsReportsConfig";
import { emptyScheduleForm, ReportScheduleForm, scheduleToForm } from "./ReportScheduleForm";
import {
  cadences, comparisonOptions, createSchedule, deliveryStatusLabel,
  deleteSchedule,
  listChatDestinations,
  reportScheduleKeys,
  runScheduleNow,
  takeOverSchedule,
  type TakeOverConfirmation,
  scheduleErrorText,
  schedulesPath,
  updateSchedule,
  type ReportDelivery,
  type ReportSchedule,
  type ReportScheduleInput,
} from "./reportSchedulesApi";
import { reportFieldLabel } from "./reportFieldLabels";
import { pausedReasonText, withheldText } from "./reportScheduleNotes";
import { TakeOverDialog } from "./TakeOverDialog";
import { useUnitLimited } from "../units/unitLimit";
import { Panel } from "./shared";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const when = (value: string | null) => (value ? <RelativeTime date={value} /> : t`Never`);

/** Recurring exports. `reports` is the catalog already filtered to exportable + available. */
export function ReportSchedules({ makerspaceId, reports }: { makerspaceId: number; reports: ReportCatalogItem[] }) {
  const client = useQueryClient();
  const schedules = usePaginatedQuery<ReportSchedule>({ key: [...reportScheduleKeys.list(makerspaceId)], path: schedulesPath(makerspaceId),
    resetKey: String(makerspaceId) });
  const destinations = useQuery({
    queryKey: reportScheduleKeys.destinations(makerspaceId),
    queryFn: () => listChatDestinations(makerspaceId),
  });
  const [editing, setEditing] = useState<ReportSchedule | null>(null);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<ReportSchedule | null>(null);
  const [runResult, setRunResult] = useState<{ id: number; delivery: ReportDelivery } | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: reportScheduleKeys.list(makerspaceId) });
  const save = useMutation({
    mutationFn: ({ id, input }: { id: number | null; input: ReportScheduleInput }) =>
      id === null ? createSchedule(makerspaceId, input) : updateSchedule(id, input),
    onSuccess: () => {
      setEditing(null);
      setCreating(false);
      refresh();
    },
  });
  const toggle = useMutation({
    mutationFn: ({ id, input }: { id: number; input: Partial<ReportScheduleInput> & { is_active?: boolean } }) => updateSchedule(id, input),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: number) => deleteSchedule(id),
    onSuccess: () => {
      setDeleting(null);
      refresh();
    },
  });
  const [takingOver, setTakingOver] = useState<ReportSchedule | null>(null);
  const takeOver = useMutation({
    mutationFn: ({ id, confirmation }: { id: number; confirmation: TakeOverConfirmation }) => takeOverSchedule(id, confirmation),
    onSuccess: () => { setTakingOver(null); refresh(); },
  });
  const run = useMutation({
    mutationFn: (id: number) => runScheduleNow(id),
    onSuccess: (delivery, id) => {
      setRunResult({ id, delivery });
      refresh();
    },
  });
  const title = (key: string) => reports.find((report) => report.key === key)?.title ?? key;
  const destinationLabel = (id: number | null) =>
    id == null ? null : destinations.data?.find((destination) => destination.id === id)?.label ?? t`destination #${id}`;
  const error = save.error ?? toggle.error ?? run.error;
  const canRetrySave = (creating || editing) && save.variables?.id === (editing?.id ?? null);
  const retry = () => {
    if (save.error && save.variables && canRetrySave) save.mutate(save.variables);
    else if (toggle.error && toggle.variables) toggle.mutate(toggle.variables);
    else if (run.error && run.variables !== undefined) run.mutate(run.variables);
  };
  const chatDestinations = (destinations.data ?? []).filter((destination) => destination.is_active);

  const roomLimit = useUnitLimited(makerspaceId)
    ? t`Your role is limited to one unit, so you can't send reports to a chat room of the whole space.` : "";
  /** What is posted to a room is the whole space's: only pausing the schedule and taking the room out stay open. */
  const roomLocked = (schedule: ReportSchedule) => Boolean(roomLimit && schedule.destination);
  const toggling = (schedule: ReportSchedule) => toggle.isPending && toggle.variables?.id === schedule.id;
  const hasOtherRecipient = (schedule: ReportSchedule) =>
    Boolean(schedule.recipient_emails.length || schedule.recipient_roles?.length || schedule.recipient_actions?.length);

  return (
    <Panel title={t`Scheduled reports`}>
      <p className="mb-3 text-sm text-muted">
        {t`Generate an export on a cadence and deliver it to a chat destination, by email, or both. Files expire after the retention window.`}</p>
      {schedules.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
      {schedules.isError ? <ErrorText message={scheduleErrorText(schedules.error, t`Could not load schedules.`)}
        onRetry={isRetryable(schedules.error) ? () => void schedules.refetch() : undefined} /> : null}
      {schedules.data && schedules.count === 0 ? <EmptyState message={t`No schedules yet. Create your first scheduled report.`} /> : null}
      {schedules.results.map((schedule) => (
        <div key={schedule.id} className="border-t border-line py-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-semibold text-ink">{title(schedule.report_key)}</p>
              <p className="text-xs text-muted">
                {[cadences().find(([value]) => value === schedule.cadence)?.[1], schedule.format.toUpperCase(), reportFieldLabel(schedule.grain)].filter(Boolean).join(" · ")}
                {schedule.filters?.period ? ` · ${t`previous calendar month`}` : ""}
                {schedule.filters?.window_days ? ` · ${plural(ph({ windowDays: Number(schedule.filters.window_days) }), { one: "last day", other: "last # days" })}` : ""}
                {destinationLabel(schedule.destination) ? ` · ${destinationLabel(schedule.destination)}` : ""}
                {schedule.recipient_emails.length ? ` · ${schedule.recipient_emails.join(", ")}` : ""}
                {schedule.recipient_roles?.length ? t` · roles: ${ph({ recipientRoles: schedule.recipient_roles.join(", ") })}` : ""}
                {schedule.recipient_actions?.length ? t` · actions: ${ph({ recipientActions: schedule.recipient_actions.join(", ") })}` : ""}
                {schedule.condition?.non_empty ? t` · non-empty only` : ""}
                {schedule.condition?.metric ? ` · ${reportFieldLabel(schedule.condition.metric)} ${comparisonOptions.find(([value]) => value === schedule.condition?.operator)?.[1] ?? ""} ${schedule.condition.value} ${schedule.condition.currency ?? ""}` : ""}
              </p>
              <p className="text-xs text-muted">{t`Next run `}{when(schedule.next_run_at)} {t` · last run `}{when(schedule.last_run_at)}</p>
              {schedule.last_delivery?.download_url ? (
                <a className="text-xs underline" href={schedule.last_delivery.download_url} target="_blank" rel="noreferrer">
                  {t`Download last delivery`}</a>
              ) : withheldText(schedule.last_delivery?.download_withheld) ? (
                <p className="text-xs text-muted">{withheldText(schedule.last_delivery?.download_withheld)}</p>
              ) : null}
              {roomLocked(schedule) ? <p className="text-xs text-muted">{roomLimit}</p> : null}
              {schedule.blocked_reason ? <p className="text-xs text-ink">{pausedReasonText(schedule.blocked_reason)}</p> : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill tone={schedule.is_active && !schedule.blocked_reason ? "success" : "neutral"}
                label={schedule.is_active && !schedule.blocked_reason ? t`Active` : t`Paused`} />
              {schedule.can_take_over ? (
                <button className="desk-button" type="button" onClick={() => { takeOver.reset(); setTakingOver(schedule); }}>{t`Take over`}</button>
              ) : null}
              <button className="desk-button" type="button" disabled={(run.isPending && run.variables === schedule.id) || roomLocked(schedule)} onClick={() => run.mutate(schedule.id)}>{run.isPending && run.variables === schedule.id ? t`Running…` : t`Run now`}</button>
              <OverflowMenu label={t`Actions for ${ph({ title: title(schedule.report_key) })}`} actions={[
                { label: t`Edit`, disabled: save.isPending || roomLocked(schedule), disabledReason: roomLocked(schedule) ? roomLimit : undefined, onClick: () => { save.reset(); setCreating(false); setEditing(schedule); } },
                { label: schedule.is_active ? t`Pause` : t`Resume`, disabled: toggling(schedule) || (roomLocked(schedule) && !schedule.is_active),
                  disabledReason: toggling(schedule) ? t`Updating this schedule.` : roomLocked(schedule) && !schedule.is_active ? roomLimit : undefined,
                  onClick: () => toggle.mutate({ id: schedule.id, input: { is_active: !schedule.is_active } }) },
                ...(roomLocked(schedule) ? [{ label: t`Stop posting to the room`, disabled: toggling(schedule) || !hasOtherRecipient(schedule),
                  disabledReason: hasOtherRecipient(schedule) ? undefined : t`Nobody else receives this report. Pause or delete the schedule instead.`,
                  onClick: () => toggle.mutate({ id: schedule.id, input: { destination: null } }) }] : []),
                { label: t`Delete`, tone: "danger", onClick: () => { remove.reset(); setDeleting(schedule); } },
              ]} />
            </div>
          </div>
          {runResult?.id === schedule.id ? (
            <LiveStatus className="mt-2 text-sm text-ink">
              {deliveryStatusLabel(runResult.delivery.status)}{" · "}
              {runResult.delivery.download_url ? (
                <a className="underline" href={runResult.delivery.download_url} target="_blank" rel="noreferrer">{t`Download the file`}</a>
              ) : withheldText(runResult.delivery.download_withheld) ?? (runResult.delivery.error || t`No file was produced.`)}
            </LiveStatus>
          ) : null}
          {editing?.id === schedule.id ? (
            <div className="mt-3">
              <ReportScheduleForm
                key={schedule.id}
                reports={reports}
                destinations={chatDestinations}
                roomLimit={roomLimit}
                initial={scheduleToForm(schedule)}
                editing
                pending={save.isPending}
                onSubmit={(input) => { if (!save.isPending) save.mutate({ id: schedule.id, input }); }}
                onCancel={() => setEditing(null)}
              />
            </div>
          ) : null}
        </div>
      ))}
      <Pagination page={schedules.page} totalPages={schedules.totalPages} count={schedules.count} pageSize={schedules.pageSize} onChange={schedules.setPage} />
      <div className="mt-4 border-t border-line pt-4">
        {creating ? (
          <ReportScheduleForm
            reports={reports}
            destinations={chatDestinations}
            roomLimit={roomLimit}
            initial={emptyScheduleForm(reports)}
            editing={false}
            pending={save.isPending}
            onSubmit={(input) => { if (!save.isPending) save.mutate({ id: null, input }); }}
            onCancel={() => setCreating(false)}
          />
        ) : (
          <button className="desk-button-primary" type="button" disabled={!reports.length || save.isPending} title={!reports.length ? t`Choose an available schedulable report.` : undefined} onClick={() => { save.reset(); setEditing(null); setCreating(true); }}>
            {t`New schedule`}</button>
        )}
      </div>
      {error ? <ErrorText message={scheduleErrorText(error, t`Could not update the schedule.`)}
        onRetry={isRetryable(error) && (!save.error || canRetrySave) ? retry : undefined} /> : null}
      {takingOver ? (
        <TakeOverDialog schedule={takingOver} roomLabel={destinationLabel(takingOver.destination)}
          pending={takeOver.isPending} error={takeOver.error}
          onConfirm={(confirmation) => { if (!takeOver.isPending) takeOver.mutate({ id: takingOver.id, confirmation }); }}
          onCancel={() => setTakingOver(null)} />
      ) : null}
      <ConfirmDialog
        open={Boolean(deleting)}
        title={t`Delete schedule`}
        message={deleting ? t`Delete the ${ph({ title: title(deleting.report_key) })} schedule? Its stored deliveries are removed too.` : ""}
        confirmLabel={remove.error && isRetryable(remove.error) ? t`Retry` : t`Delete schedule`}
        tone="danger"
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() => { if (deleting && !remove.isPending) remove.mutate(deleting.id); }}
        onCancel={() => setDeleting(null)}
      />
    </Panel>
  );
}
